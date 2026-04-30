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
        answer_text = await self._call_ollama(messages)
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
        answer_text = await self._call_ollama(messages)
        self._update_history(user_query, answer_text)

        seen_urls: set[str] = set()
        sources = []
        for c in ctx_chunks:
            if c.source_url and c.source_url not in seen_urls:
                seen_urls.add(c.source_url)
                
                # Prende solo un frammento (snippet) del testo per non appesantire la risposta UI
                full_text = getattr(c, "text", "")
                snippet = full_text[:config.RAG_SOURCE_SNIPPET_CHARS]
                if len(full_text) > config.RAG_SOURCE_SNIPPET_CHARS:
                    snippet += "..."

                sources.append({
                    "title": c.title or "Documento",
                    "url":   c.source_url,
                    "score": round(c.score * 100, 1),
                    "text":  snippet,
                })

        return {"answer": answer_text, "sources": sources}

    def reset_history(self) -> None:
        self._history.clear()
        logger.info("History azzerata.")