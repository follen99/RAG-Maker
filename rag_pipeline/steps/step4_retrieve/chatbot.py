"""
chatbot.py — Step 4: Chatbot RAG interattivo.

Mantiene la cronologia della conversazione e, per ogni turno:
  1. Recupera i chunk rilevanti da ChromaDB (via Retriever)
  2. Assembla il contesto e la history
  3. Chiama l'LLM locale (LM Studio) per generare la risposta
  4. Stampa le sorgenti usate

Eseguito da RetrievalStep.run() (vedi __init__.py).
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys

from openai import AsyncOpenAI

# Aggiunge la root della pipeline al path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from .retriever import Retriever, RetrievedChunk

logger = logging.getLogger(__name__)

# ── Tipi ──────────────────────────────────────────────────────────────────────
Message = dict[str, str]   # {"role": "...", "content": "..."}

# ── Costanti ──────────────────────────────────────────────────────────────────
EXIT_COMMANDS = frozenset({"quit", "exit", "q", ":q", "esci"})

SEPARATOR = "─" * 60


class RAGChatbot:
    """
    Chatbot conversazionale con Retrieval-Augmented Generation.

    Mantiene la history della sessione e usa il Retriever per arricchire
    ogni domanda con il contesto recuperato dal vector store.
    """

    def __init__(self, sitemap_url: str) -> None:
        self.retriever = Retriever(sitemap_url)
        self._openai   = AsyncOpenAI(
            base_url=config.LM_STUDIO_URL,
            api_key=config.LM_STUDIO_API_KEY,
        )
        self._history: list[Message] = []

    # ──────────────────────────────────────────────────────────────────────────
    # Private helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _build_context(self, chunks: list[RetrievedChunk]) -> str:
        """Assembla i chunk recuperati in un blocco di contesto leggibile dall'LLM."""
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
        """Costruisce la lista di messaggi da inviare all'LLM."""
        messages: list[Message] = [
            {"role": "system", "content": config.RAG_SYSTEM_PROMPT},
        ]

        # Cronologia precedente (senza il system prompt)
        messages.extend(self._history)

        # Messaggio utente arricchito con il contesto
        if context:
            user_content = (
                f"Usa il seguente contesto per rispondere alla domanda.\n\n"
                f"=== CONTESTO ===\n{context}\n=== FINE CONTESTO ===\n\n"
                f"Domanda: {user_query}"
            )
        else:
            user_content = user_query

        messages.append({"role": "user", "content": user_content})
        return messages

    @staticmethod
    def _print_sources(chunks: list[RetrievedChunk]) -> None:
        """Stampa le sorgenti usate per generare la risposta."""
        if not chunks:
            print("\n⚠  Nessun documento rilevante trovato nel vector store.")
            return

        print(f"\n📚 Sorgenti usate ({len(chunks)}):")
        seen_urls: set[str] = set()
        for i, chunk in enumerate(chunks, 1):
            url = chunk.source_url or "URL sconosciuto"
            if url in seen_urls:
                continue
            seen_urls.add(url)
            title = chunk.title or "—"
            score_pct = f"{chunk.score * 100:.1f}%"
            print(f"  {i}. [{score_pct}] {title}")
            print(f"      {url}")

    # ──────────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────────

    async def answer(self, user_query: str) -> str:

    
        """
        Risponde a una singola domanda mantenendo aggiornata la history.

        Stampa le sorgenti su stdout prima di restituire la risposta.
        """
        # 1. Recupera i chunk rilevanti
        chunks = await self.retriever.retrieve(
            query=user_query,
            top_k=config.RAG_TOP_K,
            score_threshold=config.RAG_SCORE_THRESHOLD,
        )

        # Limita il numero di chunk da passare nel contesto
        ctx_chunks = chunks[: config.RAG_MAX_CTX_CHUNKS]

        # 2. Stampa le sorgenti
        self._print_sources(ctx_chunks)
        print()

        # 3. Assembla i messaggi
        context  = self._build_context(ctx_chunks)
        messages = self._build_messages(user_query, context)

        # 4. Chiama l'LLM
        response = await self._openai.chat.completions.create(
            model=config.MODEL_NAME,
            messages=messages,
            temperature=config.RAG_TEMPERATURE,
            max_tokens=config.RAG_MAX_TOKENS,
            extra_body={"think": False},   # disabilita il thinking per ollama
        )

        answer_text = response.choices[0].message.content or ""

        # 5. Aggiorna la history (conserva solo la domanda originale, non quella arricchita)
        self._history.append({"role": "user",      "content": user_query})
        self._history.append({"role": "assistant", "content": answer_text})

        # Tronca la history per non sforare il contesto
        max_turns = config.RAG_MAX_HISTORY_TURNS * 2   # *2 perché ogni turno = 2 messaggi
        if len(self._history) > max_turns:
            self._history = self._history[-max_turns:]

        return answer_text

    # Metodo usato dalla ui per ottenere le risposte
    async def answer_for_ui(self, user_query: str) -> dict:
        """
        Versione per l'interfaccia web. Restituisce sia il testo che le fonti
        strutturate in un dizionario.
        """
        chunks = await self.retriever.retrieve(
            query=user_query,
            top_k=config.RAG_TOP_K,
            score_threshold=config.RAG_SCORE_THRESHOLD,
        )
        ctx_chunks = chunks[: config.RAG_MAX_CTX_CHUNKS]

        context = self._build_context(ctx_chunks)
        messages = self._build_messages(user_query, context)

        response = await self._openai.chat.completions.create(
            model=config.MODEL_NAME,
            messages=messages,
            temperature=config.RAG_TEMPERATURE,
            max_tokens=config.RAG_MAX_TOKENS,
        )

        answer_text = response.choices[0].message.content or ""

        self._history.append({"role": "user", "content": user_query})
        self._history.append({"role": "assistant", "content": answer_text})

        max_turns = config.RAG_MAX_HISTORY_TURNS * 2
        if len(self._history) > max_turns:
            self._history = self._history[-max_turns:]

        # Raccoglie le fonti uniche
        seen_urls = set()
        sources = []
        for c in ctx_chunks:
            if c.source_url and c.source_url not in seen_urls:
                seen_urls.add(c.source_url)
                sources.append({
                    "title": c.title or "Documento",
                    "url": c.source_url,
                    "score": round(c.score * 100, 1)
                })

        return {
            "answer": answer_text,
            "sources": sources
        }

    def reset_history(self) -> None:
        """Azzera la cronologia della sessione."""
        self._history.clear()
        logger.info("History azzerata.")


# ── Loop interattivo ───────────────────────────────────────────────────────────

async def run_chat_loop(sitemap_url: str) -> None:
    """
    Loop interattivo principale del chatbot RAG.

    Lancia il chatbot su terminale, turno per turno, fino a che l'utente
    digita un comando di uscita o preme Ctrl+C.
    """
    chatbot = RAGChatbot(sitemap_url)

    # Mostra informazioni diagnostiche sul vector store
    info = chatbot.retriever.info()
    if "error" in info:
        print(f"\n❌  {info['error']}")
        return

    print()
    print(SEPARATOR)
    print("🤖  RAG Chatbot")
    print(SEPARATOR)
    print(f"  Sito         : {info['site_name']}")
    print(f"  Collection   : {info['collection']}")
    print(f"  Documenti    : {info['document_count']}")
    print(f"  Modello LLM  : {config.MODEL_NAME}")
    print(f"  Embedding    : {config.EMBEDDING_MODEL}")
    print(f"  Top-K        : {config.RAG_TOP_K}")
    print(SEPARATOR)
    print("  Digita la tua domanda, oppure 'quit' per uscire.")
    print(SEPARATOR)

    turn = 0
    while True:
        print()
        try:
            user_input = input("🧑 Tu: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\n👋  Chatbot terminato.")
            break

        if not user_input:
            continue

        if user_input.lower() in EXIT_COMMANDS:
            print("👋  Chatbot terminato.")
            break

        if user_input.lower() in {"reset", "clear", "/reset"}:
            chatbot.reset_history()
            print("🔄  History azzerata. Puoi iniziare una nuova conversazione.")
            continue

        turn += 1
        print(f"\n{SEPARATOR}")
        print(f"Turno {turn} — recupero dei chunk rilevanti...")

        try:
            answer_text = await chatbot.answer(user_input)
        except Exception as exc:
            logger.exception("Errore durante la generazione della risposta")
            print(f"\n❌  Errore: {exc}")
            continue

        print(f"🤖 Risposta:\n")
        print(answer_text)
        print(f"\n{SEPARATOR}")
