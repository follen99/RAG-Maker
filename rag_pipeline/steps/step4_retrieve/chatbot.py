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
import re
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
        self._openai = AsyncOpenAI(
            base_url=config.OLLAMA_BASE_URL,
            api_key="ollama",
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

    def _strip_thinking(self, text: str) -> str:
        """Rimuove il blocco <think>...</think> prodotto dai modelli reasoning."""
        # Rimuove il tag completo se presente
        cleaned = re.sub(r"<think>.*?</think>\n*", "", text, flags=re.DOTALL)
        # Se il modello ha esaurito i token e non ha chiuso il tag </think>
        if "<think>" in cleaned and "</think>" not in cleaned:
            return "" # Restituiamo vuoto per far scattare l'avviso di limite token
        return cleaned.strip()

    # ──────────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────────

    async def answer(self, user_query: str) -> str:
        """
        Risponde a una singola domanda mantenendo aggiornata la history.
        Stampa le sorgenti su stdout prima di restituire la risposta.
        """
        chunks = await self.retriever.retrieve(
            query=user_query,
            top_k=config.RAG_TOP_K,
            score_threshold=config.RAG_SCORE_THRESHOLD,
        )

        ctx_chunks = chunks[: config.RAG_MAX_CTX_CHUNKS]
        self._print_sources(ctx_chunks)
        print()

        context  = self._build_context(ctx_chunks)
        messages = self._build_messages(user_query, context)

        # Rimuovi extra_body={"think": False} che rompe i modelli reasoning!
        response = await self._openai.chat.completions.create(
            model=config.OLLAMA_MODEL,
            messages=messages,
            temperature=config.RAG_TEMPERATURE,
            max_tokens=config.RAG_MAX_TOKENS,
            extra_body={
                "options": {
                    "num_ctx": config.CTX_WINDOW,
                    "num_predict": config.RAG_MAX_TOKENS,
                }
            }
        )

        raw_text = response.choices[0].message.content or ""
        
        
        # Puliamo i tag di ragionamento
        answer_text = self._strip_thinking(raw_text)

        # Se dopo aver pulito il ragionamento non c'è testo, significa che i token
        # sono finiti mentre il modello stava ancora pensando.
        if not answer_text:
            if "<think>" in raw_text:
                answer_text = "⚠️ [Errore: Il modello ha esaurito i token durante la fase di ragionamento. Aumenta RAG_MAX_TOKENS in config.py]"
            else:
                answer_text = "⚠️ [Errore: Il modello ha restituito una risposta vuota]"

        self._history.append({"role": "user",      "content": user_query})
        self._history.append({"role": "assistant", "content": answer_text})

        max_turns = config.RAG_MAX_HISTORY_TURNS * 2
        if len(self._history) > max_turns:
            self._history = self._history[-max_turns:]

        return answer_text

    async def answer_for_ui(self, user_query: str) -> dict:
        """Versione per l'interfaccia web."""
        chunks = await self.retriever.retrieve(
            query=user_query,
            top_k=config.RAG_TOP_K,
            score_threshold=config.RAG_SCORE_THRESHOLD,
        )
        ctx_chunks = chunks[: config.RAG_MAX_CTX_CHUNKS]

        context = self._build_context(ctx_chunks)
        messages = self._build_messages(user_query, context)

        # 4. Chiama l'LLM
        response = await self._openai.chat.completions.create(
            model=config.MODEL_NAME,
            messages=messages,
            temperature=config.RAG_TEMPERATURE,
            max_tokens=config.RAG_MAX_TOKENS,
            # Le opzioni in extra_body sono passate ad Ollama come parametri di "options"
            extra_body={
                "options": {
                    "num_ctx": config.CTX_WINDOW,  # Forza la finestra di contesto
                    "num_predict": config.RAG_MAX_TOKENS, # Equivalente di max_tokens
                }
            }
        )

        raw_text = response.choices[0].message.content or ""
        answer_text = self._strip_thinking(raw_text)

        if not answer_text and "<think>" in raw_text:
            answer_text = "⚠️ [Errore: Token esauriti nel reasoning. Aumenta RAG_MAX_TOKENS]"

        self._history.append({"role": "user", "content": user_query})
        self._history.append({"role": "assistant", "content": answer_text})

        max_turns = config.RAG_MAX_HISTORY_TURNS * 2
        if len(self._history) > max_turns:
            self._history = self._history[-max_turns:]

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
    Avvia l'endpoint tramite app.py e un client CLI interattivo,
    effettuando chiamate HTTP all'API (modalità disaccoppiata).
    """
    import subprocess
    import httpx
    import os
    import sys
    
    app_py_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "app.py")

    print(f"\n{SEPARATOR}")
    print("🚀 Avvio dell'API tramite app.py...")
    print(f"{SEPARATOR}")
    
    # Avvia app.py in background
    server_process = subprocess.Popen(
        [sys.executable, app_py_path, sitemap_url, "--port", "5000"]
    )
    
    print("\n⏳ Attesa avvio server (5s)...")
    await asyncio.sleep(5)
    
    print()
    print(SEPARATOR)
    print("🤖  RAG CLI Client (connesso all'API Flask locale)")
    print(SEPARATOR)
    print("  Digita la tua domanda, oppure 'quit' per uscire.")
    print(SEPARATOR)

    turn = 0
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            while True:
                print()
                try:
                    user_input = input("🧑 Tu: ").strip()
                except (EOFError, KeyboardInterrupt):
                    print("\n\n👋  Chatbot CLI terminato.")
                    break

                if not user_input:
                    continue

                if user_input.lower() in EXIT_COMMANDS:
                    print("👋  Chatbot CLI terminato.")
                    break

                if user_input.lower() in {"reset", "clear", "/reset"}:
                    try:
                        await client.post("http://localhost:5000/api/reset")
                        print("🔄  History azzerata sul server.")
                    except Exception as e:
                        print(f"❌  Errore reset API: {e}")
                    continue

                turn += 1
                print(f"\n{SEPARATOR}")
                print(f"Turno {turn} — invio all'API...")

                try:
                    resp = await client.post(
                        "http://localhost:5000/api/chat",
                        json={"message": user_input}
                    )
                    resp.raise_for_status()
                    data = resp.json()

                    print(f"🤖 Risposta:\n")
                    print(data.get("answer", "(Nessuna risposta dal server)"))
                    
                    sources = data.get("sources", [])
                    if sources:
                        print("\n[Fonti usate]:")
                        for s in sources:
                            print(f"  - {s}")
                    
                    print(f"\n{SEPARATOR}")
                    
                except Exception as exc:
                    logger.exception("Errore durante la comunicazione con l'API")
                    print(f"\n❌  Errore: {exc}")
                    continue

    finally:
        print("\n🛑  Chiusura del server API in background...")
        server_process.terminate()
        server_process.wait()
