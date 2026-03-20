"""
chatbot.py — Step 4: Chatbot RAG.

Logica pura: retrieval + chiamata LLM + gestione history.
Non contiene I/O (né CLI né HTTP server) — quelli stanno in cli.py e api.py.
"""

from __future__ import annotations

import logging
import re
import sys
import os

from openai import AsyncOpenAI

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from .retriever import Retriever, RetrievedChunk

logger = logging.getLogger(__name__)

Message = dict[str, str]


class RAGChatbot:
    def __init__(self, sitemap_url: str) -> None:
        self.retriever = Retriever(sitemap_url)
        self._openai   = AsyncOpenAI(
            base_url=config.OLLAMA_BASE_URL,
            api_key="ollama",
        )
        self._history: list[Message] = []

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

    def _strip_thinking(self, text: str) -> str:
        """Rimuove <think>...</think> prodotto dai modelli reasoning."""
        cleaned = re.sub(r"<think>.*?</think>\n*", "", text, flags=re.DOTALL)
        if "<think>" in cleaned and "</think>" not in cleaned:
            return ""
        return cleaned.strip()

    def _ollama_extra_body(self) -> dict:
        return {
            "options": {
                "num_ctx":     config.CTX_WINDOW,
                "num_predict": config.RAG_MAX_TOKENS,
            },
            "think": config.RAG_THINKING,   # Possibilità di attivare/disattivare il reasoning (in sviluppo, non ancora stabile)
        }

    def _update_history(self, user_query: str, answer: str) -> None:
        self._history.append({"role": "user",      "content": user_query})
        self._history.append({"role": "assistant", "content": answer})
        max_turns = config.RAG_MAX_HISTORY_TURNS * 2
        if len(self._history) > max_turns:
            self._history = self._history[-max_turns:]

    # ── API pubblica ──────────────────────────────────────────────────────────

    async def answer(self, user_query: str) -> str:
        """Risposta testuale pura — usata dalla CLI diretta (se mai serve)."""
        chunks = await self.retriever.retrieve(
            query=user_query,
            top_k=config.RAG_TOP_K,
            score_threshold=config.RAG_SCORE_THRESHOLD,
        )
        ctx_chunks = chunks[: config.RAG_MAX_CTX_CHUNKS]
        context    = self._build_context(ctx_chunks)
        messages   = self._build_messages(user_query, context)

        response = await self._openai.chat.completions.create(
            model=config.OLLAMA_MODEL,
            messages=messages,
            temperature=config.RAG_TEMPERATURE,
            max_tokens=config.RAG_MAX_TOKENS,
            extra_body=self._ollama_extra_body(),
        )

        raw_text    = response.choices[0].message.content or ""
        answer_text = self._strip_thinking(raw_text)

        if not answer_text:
            answer_text = (
                "⚠️ [Token esauriti nel reasoning — aumenta RAG_MAX_TOKENS]"
                if "<think>" in raw_text
                else "⚠️ [Il modello ha restituito una risposta vuota]"
            )

        self._update_history(user_query, answer_text)
        return answer_text

    async def answer_for_ui(self, user_query: str) -> dict:
        """Risposta strutturata per il backend HTTP (api.py)."""
        chunks = await self.retriever.retrieve(
            query=user_query,
            top_k=config.RAG_TOP_K,
            score_threshold=config.RAG_SCORE_THRESHOLD,
        )
        ctx_chunks = chunks[: config.RAG_MAX_CTX_CHUNKS]
        context    = self._build_context(ctx_chunks)
        messages   = self._build_messages(user_query, context)

        response = await self._openai.chat.completions.create(
            model=config.OLLAMA_MODEL,
            messages=messages,
            temperature=config.RAG_TEMPERATURE,
            max_tokens=config.RAG_MAX_TOKENS,
            extra_body=self._ollama_extra_body(),
        )

        raw_text    = response.choices[0].message.content or ""
        answer_text = self._strip_thinking(raw_text)

        if not answer_text:
            answer_text = (
                "⚠️ [Token esauriti nel reasoning — aumenta RAG_MAX_TOKENS]"
                if "<think>" in raw_text
                else "⚠️ [Il modello ha restituito una risposta vuota]"
            )

        self._update_history(user_query, answer_text)

        seen_urls: set[str] = set()
        sources = []
        for c in ctx_chunks:
            if c.source_url and c.source_url not in seen_urls:
                seen_urls.add(c.source_url)
                sources.append({
                    "title": c.title or "Documento",
                    "url":   c.source_url,
                    "score": round(c.score * 100, 1),
                })

        return {"answer": answer_text, "sources": sources}

    def reset_history(self) -> None:
        self._history.clear()
        logger.info("History azzerata.")