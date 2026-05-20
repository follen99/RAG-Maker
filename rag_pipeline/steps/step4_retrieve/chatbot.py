"""
chatbot.py — Step 4: Chatbot RAG.

Logica pura: retrieval + chiamata LLM + gestione history.
Usa l'API nativa Ollama (/api/chat) invece dell'endpoint OpenAI-compatible
per supportare correttamente "think": true/false.
"""

from __future__ import annotations

import logging
import re
import sys
import os

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from .retriever import Retriever, RetrievedChunk

logger = logging.getLogger(__name__)

Message = dict[str, str]


class RAGChatbot:
    def __init__(self, sitemap_url: str) -> None:
        self.retriever = Retriever(sitemap_url)
        self.thinking  = config.RAG_THINKING
        self._history: list[Message] = []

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

    def _build_messages(self, user_query: str, context: str) -> list[Message]:
        messages: list[Message] = [
            {"role": "system", "content": config.RAG_SYSTEM_PROMPT},
        ]
        messages.extend(self._history)

        user_content = (
            f"Usa il seguente contesto per rispondere alla domanda.\n\n"
            f"=== CONTESTO ===\n{context}\n=== FINE CONTESTO ===\n\n"
            f"Domanda: {user_query}"
        ) if context else user_query

        messages.append({"role": "user", "content": user_content})
        return messages

    def _build_payload(self, messages: list[Message]) -> dict:
        """Costruisce il payload per l'API nativa Ollama /api/chat."""
        return {
            "model":    config.OLLAMA_MODEL,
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

    def _parse_response(self, data: dict) -> str:
        """Estrae il testo dalla risposta Ollama."""
        content = data.get("message", {}).get("content", "").strip()
        if not content:
            return "⚠️ [Il modello ha restituito una risposta vuota]"
        return content

    def _update_history(self, user_query: str, answer: str) -> None:
        self._history.append({"role": "user",      "content": user_query})
        self._history.append({"role": "assistant", "content": answer})
        max_turns = config.RAG_MAX_HISTORY_TURNS * 2
        if len(self._history) > max_turns:
            self._history = self._history[-max_turns:]

    async def _call_ollama(self, messages: list[Message]) -> str:
        """Chiamata async all'API nativa Ollama. Restituisce il testo della risposta."""
        payload = self._build_payload(messages)
        logger.info(
            f"LLM call — model={config.OLLAMA_MODEL} "
            f"thinking={self.thinking} num_ctx={config.CTX_WINDOW}"
        )
        async with httpx.AsyncClient(timeout=config.RAG_LLM_TIMEOUT) as client:
            resp = await client.post(config.OLLAMA_URL, json=payload)
            resp.raise_for_status()
            return self._parse_response(resp.json())

    async def _call_openai_compatible(self, messages: list[Message]) -> str:
        model = (config.OPENAI_MODEL or "").strip()
        api_key = (config.OPENAI_API_KEY or "").strip()
        if not api_key:
            raise ValueError("OPENAI_API_KEY mancante")
        if not model:
            raise ValueError("OPENAI_MODEL mancante")

        base_url = (config.OPENAI_BASE_URL or "").rstrip("/")
        if not base_url:
            raise ValueError("OPENAI_BASE_URL mancante")

        payload = {
            "model": model,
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
        logger.info(f"LLM call — provider=openai model={model}")
        async with httpx.AsyncClient(timeout=config.RAG_LLM_TIMEOUT) as client:
            resp = await client.post(url, json=payload, headers=headers)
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
        return content or "⚠️ [Il modello ha restituito una risposta vuota]"

    async def _call_google(self, messages: list[Message]) -> str:
        model = (config.GOOGLE_MODEL or "").strip()
        api_key = (config.GOOGLE_API_KEY or "").strip()
        if not api_key:
            raise ValueError("GOOGLE_API_KEY mancante")
        if not model:
            raise ValueError("GOOGLE_MODEL mancante")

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

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        logger.info(f"LLM call — provider=google model={model}")
        async with httpx.AsyncClient(timeout=config.RAG_LLM_TIMEOUT) as client:
            resp = await client.post(url, params={"key": api_key}, json=payload)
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

        candidates = data.get("candidates") or []
        if not candidates:
            return "⚠️ [Il modello ha restituito una risposta vuota]"
        parts = candidates[0].get("content", {}).get("parts", [])
        if not parts:
            return "⚠️ [Il modello ha restituito una risposta vuota]"
        text = parts[0].get("text", "").strip()
        return text or "⚠️ [Il modello ha restituito una risposta vuota]"

    async def _call_llm(self, messages: list[Message]) -> str:
        provider = self._provider()
        if provider == "openai":
            return await self._call_openai_compatible(messages)
        if provider == "google":
            return await self._call_google(messages)
        return await self._call_ollama(messages)

    # ── API pubblica ──────────────────────────────────────────────────────────

    async def answer(self, user_query: str) -> str:
        """Risposta testuale pura."""
        chunks      = await self.retriever.retrieve(
            query=user_query,
            top_k=config.RAG_TOP_K,
            score_threshold=config.RAG_SCORE_THRESHOLD,
        )
        ctx_chunks  = chunks[: config.RAG_MAX_CTX_CHUNKS]
        messages    = self._build_messages(user_query, self._build_context(ctx_chunks))
        answer_text = await self._call_llm(messages)
        self._update_history(user_query, answer_text)
        return answer_text

    async def answer_for_ui(self, user_query: str) -> dict:
        """Risposta strutturata per il backend HTTP (api.py)."""
        chunks      = await self.retriever.retrieve(
            query=user_query,
            top_k=config.RAG_TOP_K,
            score_threshold=config.RAG_SCORE_THRESHOLD,
        )
        ctx_chunks  = chunks[: config.RAG_MAX_CTX_CHUNKS]
        messages    = self._build_messages(user_query, self._build_context(ctx_chunks))
        answer_text = await self._call_llm(messages)
        self._update_history(user_query, answer_text)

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

    def reset_history(self) -> None:
        self._history.clear()
        logger.info("History azzerata.")