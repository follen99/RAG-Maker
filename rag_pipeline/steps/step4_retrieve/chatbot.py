"""
chatbot.py — Step 4: Chatbot RAG.

Logica pura: retrieval + chiamata LLM + gestione history.
Usa l'API nativa Ollama (/api/chat) invece dell'endpoint OpenAI-compatible
per supportare correttamente "think": true/false.
"""

from __future__ import annotations

import asyncio
import logging
import re
import sys
import os

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
import llm_registry
import rate_limiter
from steps.step2_extract.token_utils import count_tokens
from .retriever import Retriever, RetrievedChunk

logger = logging.getLogger(__name__)

Message = dict[str, str]


class RAGChatbot:
    def __init__(self, sitemap_url: str) -> None:
        self.retriever = Retriever(sitemap_url)
        self.thinking  = config.RAG_THINKING
        # History e lock separati per sessione: sessioni diverse sono isolate e
        # le richieste della stessa sessione sono serializzate (niente race sulla history).
        self._histories: dict[str, list[Message]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _get_history(self, session_id: str) -> list[Message]:
        return self._histories.setdefault(session_id, [])

    def _get_lock(self, session_id: str) -> asyncio.Lock:
        lock = self._locks.get(session_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[session_id] = lock
        return lock

    def set_thinking(self, enabled: bool) -> None:
        self.thinking = enabled
        logger.info(f"Modalità thinking: {'ON' if enabled else 'OFF'}")

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _build_context(self, chunks: list[RetrievedChunk]) -> str:
        if not chunks:
            return ""
        parts = []
        for i, chunk in enumerate(chunks, 1):
            header = f"[Fonte {i}]"
            if chunk.title:
                header += f" {chunk.title}"
            if chunk.source_url:
                header += f" — {chunk.source_url}"
            parts.append(f"{header}\n{chunk.text.strip()}")
        return "\n\n".join(parts)

    def _augment_user(self, user_query: str, context: str) -> str:
        if not context:
            return user_query
        return (
            f"Usa il seguente contesto per rispondere alla domanda.\n\n"
            f"=== CONTESTO ===\n{context}\n=== FINE CONTESTO ===\n\n"
            f"Domanda: {user_query}"
        )

    def _build_messages(
        self, user_query: str, context: str, history: list[Message] | None = None
    ) -> list[Message]:
        messages: list[Message] = [
            {"role": "system", "content": config.RAG_SYSTEM_PROMPT},
        ]
        if history:
            messages.extend(history)
        messages.append({"role": "user", "content": self._augment_user(user_query, context)})
        return messages

    def _build_payload(self, messages: list[Message], model_name: str) -> dict:
        """Costruisce il payload per l'API nativa Ollama /api/chat."""
        return {
            "model":    model_name,
            "stream":   False,
            "think":    self.thinking,
            "messages": messages,
            "options": {
                "num_ctx":     config.CTX_WINDOW,
                "num_predict": config.RAG_MAX_TOKENS,
                "temperature": config.RAG_TEMPERATURE,
            },
        }

    def _provider(self) -> str:
        provider = (config.LLM_PROVIDER or "ollama").strip().lower()
        if provider in {"openai", "openai-compatible", "openrouter"}:
            return "openai"
        if provider in {"google", "gemini"}:
            return "google"
        return "ollama"

    def _resolve_active_model(self) -> dict:
        """
        Modello attivo dal registry persistente (data/llm_settings.db). Se il
        registry non è stato inizializzato (uso diretto di RAGChatbot fuori da
        api.py, es. in test), ripiega sui globals di ``config`` come prima —
        senza limiti applicati (model_id sentinella -1, mai persistito).
        """
        active = llm_registry.get_active_model()
        if active is not None:
            return active
        provider = self._provider()
        if provider == "openai":
            return {"id": -1, "label": "openai (.env)", "provider": "openai",
                     "api_model": config.OPENAI_MODEL, "base_url": config.OPENAI_BASE_URL,
                     "api_key": config.OPENAI_API_KEY, "tpm": None, "rpm": None, "rpd": None}
        if provider == "google":
            return {"id": -1, "label": "google (.env)", "provider": "google",
                     "api_model": config.GOOGLE_MODEL, "base_url": "",
                     "api_key": config.GOOGLE_API_KEY, "tpm": None, "rpm": None, "rpd": None}
        return {"id": -1, "label": "ollama (.env)", "provider": "ollama",
                 "api_model": config.OLLAMA_MODEL, "base_url": config.OLLAMA_URL,
                 "api_key": "", "tpm": None, "rpm": None, "rpd": None}

    def _estimate_tokens(self, messages: list[Message]) -> int:
        """Stima i token della richiesta (prompt + risposta attesa) per il TPM."""
        prompt_tokens = sum(count_tokens(m.get("content", "")) for m in messages)
        return prompt_tokens + config.RAG_MAX_TOKENS

    async def _post_with_retry(self, client: httpx.AsyncClient, url: str, **kwargs) -> httpx.Response:
        """
        Un solo retry su 429 se il provider indica un ``Retry-After`` breve
        (entro ``LLM_RATE_LIMIT_MAX_WAIT``) — corregge derive tra i nostri
        contatori e i limiti reali applicati dal provider.
        """
        resp = await client.post(url, **kwargs)
        if resp.status_code == 429:
            retry_after_hdr = resp.headers.get("Retry-After")
            wait_s = None
            if retry_after_hdr:
                try:
                    wait_s = float(retry_after_hdr)
                except ValueError:
                    wait_s = None
            max_wait = float(getattr(config, "LLM_RATE_LIMIT_MAX_WAIT", 120))
            if wait_s is not None and 0 < wait_s <= max_wait:
                logger.warning(f"LLM 429 — attesa {wait_s:.0f}s (Retry-After) prima di un secondo tentativo")
                await asyncio.sleep(wait_s)
                resp = await client.post(url, **kwargs)
        return resp

    def _parse_response(self, data: dict) -> str:
        """Estrae il testo dalla risposta Ollama."""
        content = data.get("message", {}).get("content", "").strip()
        if not content:
            return "⚠️ [Il modello ha restituito una risposta vuota]"
        return content

    def _update_history(self, session_id: str, user_query: str, answer: str) -> None:
        history = self._get_history(session_id)
        history.append({"role": "user",      "content": user_query})
        history.append({"role": "assistant", "content": answer})
        max_turns = config.RAG_MAX_HISTORY_TURNS * 2
        if len(history) > max_turns:
            self._histories[session_id] = history[-max_turns:]

    async def _call_ollama(self, messages: list[Message], model: dict) -> tuple[str, int | None]:
        """Chiamata async all'API nativa Ollama. Restituisce (testo, token reali)."""
        ollama_model = model.get("api_model") or config.OLLAMA_MODEL
        url = model.get("base_url") or config.OLLAMA_URL
        payload = self._build_payload(messages, ollama_model)
        logger.info(
            f"LLM call — model={ollama_model} "
            f"thinking={self.thinking} num_ctx={config.CTX_WINDOW}"
        )
        async with httpx.AsyncClient(timeout=config.RAG_LLM_TIMEOUT) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        actual = None
        if "prompt_eval_count" in data or "eval_count" in data:
            actual = int(data.get("prompt_eval_count", 0)) + int(data.get("eval_count", 0))
        return self._parse_response(data), actual

    async def _call_openai_compatible(self, messages: list[Message], model: dict) -> tuple[str, int | None]:
        api_model = (model.get("api_model") or config.OPENAI_MODEL or "").strip()
        api_key = (model.get("api_key") or config.OPENAI_API_KEY or "").strip()
        if not api_key:
            raise ValueError(f"API key mancante per il modello '{model.get('label', api_model)}'")
        if not api_model:
            raise ValueError("Modello API mancante")

        base_url = (model.get("base_url") or config.OPENAI_BASE_URL or "").rstrip("/")
        if not base_url:
            raise ValueError("Base URL mancante")

        payload = {
            "model": api_model,
            "messages": messages,
            "stream": False,
            "temperature": config.RAG_TEMPERATURE,
            "max_tokens": config.RAG_MAX_TOKENS,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        url = f"{base_url}/chat/completions"
        logger.info(f"LLM call — provider=openai model={api_model}")
        async with httpx.AsyncClient(timeout=config.RAG_LLM_TIMEOUT) as client:
            resp = await self._post_with_retry(client, url, json=payload, headers=headers)
            try:
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                detail = ""
                try:
                    payload_err = resp.json()
                    detail = payload_err.get("error", {}).get("message") or payload_err.get("message") or str(payload_err)
                except Exception:
                    detail = resp.text
                raise RuntimeError(f"OpenAI-compatible error {resp.status_code}: {detail}") from exc
            data = resp.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        content = content.strip()
        usage = data.get("usage") or {}
        actual = usage.get("total_tokens")
        actual = int(actual) if isinstance(actual, (int, float)) else None
        return content or "⚠️ [Il modello ha restituito una risposta vuota]", actual

    async def _call_google(self, messages: list[Message], model: dict) -> tuple[str, int | None]:
        api_model = (model.get("api_model") or config.GOOGLE_MODEL or "").strip()
        api_key = (model.get("api_key") or config.GOOGLE_API_KEY or "").strip()
        if not api_key:
            raise ValueError(f"API key mancante per il modello '{model.get('label', api_model)}'")
        if not api_model:
            raise ValueError("Modello API mancante")

        system_prompt = ""
        contents = []
        for msg in messages:
            role = msg.get("role")
            content = (msg.get("content") or "").strip()
            if not content:
                continue
            if role == "system" and not system_prompt:
                system_prompt = content
                continue
            mapped_role = "model" if role == "assistant" else "user"
            contents.append({"role": mapped_role, "parts": [{"text": content}]})

        if not contents:
            raise ValueError("Nessun contenuto valido per Google")

        payload: dict[str, object] = {
            "contents": contents,
            "generationConfig": {
                "temperature": config.RAG_TEMPERATURE,
                "maxOutputTokens": config.RAG_MAX_TOKENS,
            },
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{api_model}:generateContent"
        logger.info(f"LLM call — provider=google model={api_model}")
        async with httpx.AsyncClient(timeout=config.RAG_LLM_TIMEOUT) as client:
            resp = await self._post_with_retry(client, url, params={"key": api_key}, json=payload)
            try:
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                detail = ""
                try:
                    payload_err = resp.json()
                    detail = payload_err.get("error", {}).get("message") or payload_err.get("message") or str(payload_err)
                except Exception:
                    detail = resp.text
                raise RuntimeError(f"Google error {resp.status_code}: {detail}") from exc
            data = resp.json()

        usage_meta = data.get("usageMetadata") or {}
        actual = usage_meta.get("totalTokenCount")
        actual = int(actual) if isinstance(actual, (int, float)) else None

        candidates = data.get("candidates") or []
        if not candidates:
            return "⚠️ [Il modello ha restituito una risposta vuota]", actual
        parts = candidates[0].get("content", {}).get("parts", [])
        if not parts:
            return "⚠️ [Il modello ha restituito una risposta vuota]", actual
        text = parts[0].get("text", "").strip()
        return text or "⚠️ [Il modello ha restituito una risposta vuota]", actual

    async def _call_llm(self, messages: list[Message]) -> str:
        model = self._resolve_active_model()
        provider = model["provider"]
        estimated_tokens = self._estimate_tokens(messages)
        handle = await rate_limiter.acquire(model, estimated_tokens)
        if provider == "openai":
            text, actual = await self._call_openai_compatible(messages, model)
        elif provider == "google":
            text, actual = await self._call_google(messages, model)
        else:
            text, actual = await self._call_ollama(messages, model)
        rate_limiter.record(handle, actual)
        return text

    # ── API pubblica ──────────────────────────────────────────────────────────

    async def answer(self, user_query: str, session_id: str = "default") -> str:
        """Risposta testuale pura (con history di sessione)."""
        async with self._get_lock(session_id):
            chunks      = await self.retriever.retrieve(
                query=user_query,
                top_k=config.RAG_TOP_K,
                score_threshold=config.RAG_SCORE_THRESHOLD,
            )
            ctx_chunks  = chunks[: config.RAG_MAX_CTX_CHUNKS]
            history     = list(self._get_history(session_id))
            messages    = self._build_messages(user_query, self._build_context(ctx_chunks), history)
            answer_text = await self._call_llm(messages)
            self._update_history(session_id, user_query, answer_text)
            return answer_text

    async def answer_for_ui(self, user_query: str, session_id: str = "default") -> dict:
        """Risposta strutturata per il backend HTTP (api.py), con history di sessione."""
        async with self._get_lock(session_id):
            chunks      = await self.retriever.retrieve(
                query=user_query,
                top_k=config.RAG_TOP_K,
                score_threshold=config.RAG_SCORE_THRESHOLD,
            )
            ctx_chunks  = chunks[: config.RAG_MAX_CTX_CHUNKS]
            history     = list(self._get_history(session_id))
            messages    = self._build_messages(user_query, self._build_context(ctx_chunks), history)
            answer_text = await self._call_llm(messages)
            self._update_history(session_id, user_query, answer_text)

        seen_chunks: set[str] = set()
        sources = []
        for c in ctx_chunks:
            chunk_id = getattr(c, "chunk_id", "unknown")
            if chunk_id not in seen_chunks:
                seen_chunks.add(chunk_id)
                sources.append({
                    "title": c.title or chunk_id,
                    "url":   c.source_url,
                    "score": round(c.score * 100, 1),
                    "text":  getattr(c, "text", ""),
                })

        return {"answer": answer_text, "sources": sources}

    async def answer_stateless(self, messages: list[Message]) -> str:
        """
        Risposta senza stato server-side (per l'endpoint OpenAI-compatibile).
        La history è quella fornita nella richiesta; il contesto RAG viene
        recuperato sull'ultimo messaggio utente e iniettato in quel turno.
        Non tocca la history delle sessioni interattive.
        """
        user_query = ""
        for msg in reversed(messages):
            if msg.get("role") == "user" and isinstance(msg.get("content"), str):
                user_query = msg["content"].strip()
                break
        if not user_query:
            raise ValueError("Nessun messaggio utente valido")

        chunks     = await self.retriever.retrieve(
            query=user_query,
            top_k=config.RAG_TOP_K,
            score_threshold=config.RAG_SCORE_THRESHOLD,
        )
        ctx_chunks = chunks[: config.RAG_MAX_CTX_CHUNKS]
        context    = self._build_context(ctx_chunks)

        # Conserva i turni user/assistant forniti dal client, aumentando l'ultimo user col contesto.
        convo: list[Message] = [m for m in messages if m.get("role") in ("user", "assistant")]
        if convo and convo[-1].get("role") == "user":
            convo = convo[:-1] + [{"role": "user", "content": self._augment_user(user_query, context)}]

        final_messages: list[Message] = [{"role": "system", "content": config.RAG_SYSTEM_PROMPT}]
        final_messages.extend(convo)
        return await self._call_llm(final_messages)

    def reset_history(self, session_id: str = "default") -> None:
        self._histories[session_id] = []
        logger.info(f"History azzerata (sessione: {session_id}).")