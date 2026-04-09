# Project Context: step4_retrieve

================================================================================
### PROJECT STRUCTURE ###
================================================================================

> Total Size: 31.12 KB | Est. Tokens: ~7,966
📁 step4_retrieve/
├── 📄 __init__.py (12.9% | ~1.0k t)
├── 📄 api.py (13.8% | ~1.1k t)
├── 📄 chatbot.py (18.3% | ~1.5k t)
├── 📄 cli.py (23.2% | ~1.9k t)
├── 📄 commands.py (17.1% | ~1.4k t)
└── 📄 retriever.py (14.8% | ~1.2k t)


================================================================================
### FILE CONTENTS ###
================================================================================

--- START OF FILE: __init__.py ---

"""
steps/step4_retrieve/__init__.py

RetrievalStep avvia il backend FastAPI (subprocess uvicorn) e poi
entra nel loop CLI interattivo. I due processi sono disaccoppiati:
la CLI comunica col backend esclusivamente via HTTP.

Struttura:
    api.py       — FastAPI backend (chat, reset, status)
    chatbot.py   — RAGChatbot (logica LLM + retrieval)
    cli.py       — Loop CLI interattivo + comandi slash
    commands.py  — Registry comandi /slash (estendibile)
    retriever.py — Retrieval ibrido su Qdrant
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import subprocess

from .cli import run_cli
from .retriever import Retriever, RetrievedChunk

logger = logging.getLogger(__name__)

# Porta di default del backend — modificabile via env
BACKEND_PORT = int(os.getenv("RAG_BACKEND_PORT", 5000))
BACKEND_HOST = os.getenv("RAG_BACKEND_HOST", "127.0.0.1")



class RetrievalStep:
    """
    Punto d'ingresso per lo step 4 della pipeline RAG.

    Avvia il backend FastAPI in un subprocess e poi entra nel loop CLI.
    Alla fine (uscita dalla CLI o errore) termina il subprocess.

    Uso (da main.py):
        step = RetrievalStep(sitemap_url)
        await step.run()
    """

    def __init__(self, sitemap_url: str) -> None:
        self.sitemap_url  = sitemap_url
        self.backend_url  = f"http://{BACKEND_HOST}:{BACKEND_PORT}"
        self._server_proc: subprocess.Popen | None = None

    async def run(self) -> None:
        self._start_backend()
        try:
            await run_cli(base_url=self.backend_url)
        finally:
            self._stop_backend()

    # ── Backend lifecycle ─────────────────────────────────────────────────────

    def _start_backend(self) -> None:
        """Avvia api.py come subprocess e attende che risponda (health check attivo)."""
        api_module = os.path.join(os.path.dirname(os.path.abspath(__file__)), "api.py")
        cmd = [
            sys.executable, api_module,
            self.sitemap_url,
            "--host", BACKEND_HOST,
            "--port", str(BACKEND_PORT),
        ]
        logger.info(f"Avvio backend RAG su {self.backend_url} …")
        self._server_proc = subprocess.Popen(cmd)
        self._wait_for_backend()

    def _wait_for_backend(self, timeout: float = 60.0, interval: float = 1.0) -> None:
        """Polling su /api/status finché il backend non risponde o scade il timeout."""
        import time
        import urllib.request
        import urllib.error

        status_url = f"{self.backend_url}/api/status"
        deadline   = time.monotonic() + timeout
        attempt    = 0

        print("⏳ Attesa avvio backend", end="", flush=True)

        while time.monotonic() < deadline:
            # Controlla che il processo non sia crashato
            if self._server_proc.poll() is not None:
                print()
                raise RuntimeError(
                    f"Il processo backend è terminato inaspettatamente "
                    f"(exit code {self._server_proc.returncode})."
                )

            try:
                with urllib.request.urlopen(status_url, timeout=2) as resp:
                    if resp.status == 200:
                        print(f" pronto! ({attempt + 1}s)")
                        return
            except Exception:
                pass  # Non ancora pronto

            attempt += 1
            print(".", end="", flush=True)
            time.sleep(interval)

        print()
        raise TimeoutError(f"Backend non risponde dopo {timeout}s. Controlla i log.")

    def _stop_backend(self) -> None:
        if self._server_proc and self._server_proc.poll() is None:
            logger.info("Chiusura backend RAG…")
            self._server_proc.terminate()
            try:
                self._server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._server_proc.kill()


__all__ = ["RetrievalStep", "Retriever", "RetrievedChunk"]

--- END OF FILE: __init__.py ---
----------------------------------------

--- START OF FILE: api.py ---

"""
api.py — Backend FastAPI per il chatbot RAG.

Espone:
    POST /api/chat      — invia un messaggio, riceve risposta + sorgenti
    POST /api/reset     — azzera la history della sessione
    GET  /api/status    — info diagnostiche sul vector store

Avviato come processo separato da __init__.py (via uvicorn).
Il frontend (app.py / Flask) e la CLI fanno chiamate HTTP a questo server.
"""

from __future__ import annotations

import argparse
import sys
import os
import logging

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# Aggiunge la root della pipeline al path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from steps.step4_retrieve.chatbot import RAGChatbot
from steps.step4_retrieve.commands import get as get_command

logger = logging.getLogger(__name__)

# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(title="RAG Chatbot API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Istanza globale del chatbot (inizializzata all'avvio tramite lifespan o CLI)
_chatbot: RAGChatbot | None = None


def init_chatbot(sitemap_url: str) -> None:
    """Inizializza il chatbot globale. Chiamata all'avvio del server."""
    global _chatbot
    logger.info(f"Inizializzazione RAGChatbot per: {sitemap_url}")
    _chatbot = RAGChatbot(sitemap_url)


def get_chatbot() -> RAGChatbot:
    if _chatbot is None:
        raise RuntimeError("Chatbot non inizializzato. Chiama init_chatbot() prima di avviare il server.")
    return _chatbot


# ── Schemi ────────────────────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    message: str

class ChatResponse(BaseModel):
    answer: str
    sources: list[dict]

class StatusResponse(BaseModel):
    status: str
    info: dict
    thinking: bool

class ThinkingRequest(BaseModel):
    enabled: bool


# ── Endpoint ──────────────────────────────────────────────────────────────────

@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Messaggio vuoto")
    try:
        result = await get_chatbot().answer_for_ui(req.message)
        return ChatResponse(**result)
    except Exception as exc:
        logger.exception("Errore durante answer_for_ui")
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/reset")
async def reset() -> dict:
    get_chatbot().reset_history()
    return {"status": "ok"}


@app.post("/api/thinking")
async def set_thinking(req: ThinkingRequest) -> dict:
    get_chatbot().set_thinking(req.enabled)
    return {"thinking": req.enabled}


@app.get("/api/status", response_model=StatusResponse)
async def status() -> StatusResponse:
    chatbot = get_chatbot()
    info    = chatbot.retriever.info()
    return StatusResponse(status="ok", info=info, thinking=chatbot.thinking)


# ── Entrypoint standalone ──────────────────────────────────────────────────────

def run_server(sitemap_url: str, host: str = "0.0.0.0", port: int = 5000) -> None:
    """Avvia il server uvicorn (bloccante). Usato dal subprocess in __init__.py."""
    init_chatbot(sitemap_url)
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Avvia il backend RAG")
    parser.add_argument("site_url", help="URL sitemap del sito indicizzato")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    run_server(args.site_url, args.host, args.port)

--- END OF FILE: api.py ---
----------------------------------------

--- START OF FILE: chatbot.py ---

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
                sources.append({
                    "title": c.title or "Documento",
                    "url":   c.source_url,
                    "score": round(c.score * 100, 1),
                })

        return {"answer": answer_text, "sources": sources}

    def reset_history(self) -> None:
        self._history.clear()
        logger.info("History azzerata.")

--- END OF FILE: chatbot.py ---
----------------------------------------

--- START OF FILE: cli.py ---

"""
cli.py — Loop CLI interattivo per il chatbot RAG.

Comunica col backend FastAPI via HTTP (httpx).
Supporta comandi slash (vedi commands.py) e domande libere al RAG.

Comandi built-in:
    /help      — lista comandi disponibili
    /status    — info vector store e modello
    /reset     — azzera la history della conversazione
"""

from __future__ import annotations

import asyncio
import logging

import httpx

from .commands import get as get_command, all_commands

logger = logging.getLogger(__name__)

SEPARATOR = "─" * 60
EXIT_COMMANDS = frozenset({"quit", "exit", "q", ":q", "esci"})


async def run_cli(base_url: str = "http://localhost:5000") -> None:
    """
    Loop CLI principale. Si connette al backend FastAPI su base_url.
    Presuppone che il server sia già avviato.
    """
    print()
    print(SEPARATOR)
    print("🤖  RAG CLI  —  digita /help per i comandi, 'quit' per uscire")
    print(SEPARATOR)

    turn = 0

    async with httpx.AsyncClient(timeout=180.0, base_url=base_url) as client:
        while True:
            print()
            try:
                user_input = input("🧑  Tu: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n\n👋  CLI terminata.")
                break

            if not user_input:
                continue

            # ── Uscita ────────────────────────────────────────────────────────
            if user_input.lower() in EXIT_COMMANDS:
                print("👋  Arrivederci.")
                break

            # ── Comandi slash ─────────────────────────────────────────────────
            if user_input.startswith("/"):
                parts = user_input.split()
                cmd_name = parts[0].lower()
                cmd_args = parts[1:]

                cmd = get_command(cmd_name)
                if cmd is None:
                    print(f"❓  Comando sconosciuto: '{cmd_name}'. Digita /help per la lista.")
                    continue

                # /reset e /clear: chiamata HTTP al backend
                if cmd_name in {"/reset", "/clear"}:
                    try:
                        await client.post("/api/reset")
                        print("🔄  History azzerata.")
                    except Exception as exc:
                        print(f"❌  Errore reset: {exc}")
                    continue

                # /thinking on|off
                if cmd_name == "/thinking":
                    if not cmd_args or cmd_args[0].lower() not in {"on", "off"}:
                        print("Uso: /thinking on  oppure  /thinking off")
                        continue
                    enabled = cmd_args[0].lower() == "on"
                    try:
                        await client.post("/api/thinking", json={"enabled": enabled})
                        stato = "✅ ON" if enabled else "⭕ OFF"
                        print(f"🧠  Thinking: {stato}")
                    except Exception as exc:
                        print(f"❌  Errore: {exc}")
                    continue

                # /status: chiamata HTTP al backend
                if cmd_name == "/status":
                    try:
                        resp = await client.get("/api/status")
                        resp.raise_for_status()
                        data = resp.json()
                        info     = data.get("info", {})
                        thinking = data.get("thinking", False)
                        if "error" in info:
                            print(f"⚠  {info['error']}")
                        else:
                            import config
                            thinking_label = "✅ ON" if thinking else "⭕ OFF"
                            print(
                                f"\n── Vector Store ─────────────────────────────\n"
                                f"  Sito          : {info.get('site_name', '—')}\n"
                                f"  Percorso DB   : {info.get('vector_db_path', '—')}\n"
                                f"  Collection    : {info.get('collection', '—')}\n"
                                f"  Chunk indiciz.: {info.get('document_count', '—')}\n\n"
                                f"── Modello LLM ──────────────────────────────\n"
                                f"  Modello       : {config.OLLAMA_MODEL}\n"
                                f"  URL           : {config.OLLAMA_BASE_URL}\n"
                                f"  Thinking      : {thinking_label}\n"
                                f"  Temperatura   : {config.RAG_TEMPERATURE}\n"
                                f"  Max tokens    : {config.RAG_MAX_TOKENS}\n"
                                f"  Context window: {config.CTX_WINDOW}\n\n"
                                f"── Retrieval ────────────────────────────────\n"
                                f"  Top-K         : {config.RAG_TOP_K}\n"
                                f"  Score soglia  : {config.RAG_SCORE_THRESHOLD}\n"
                                f"  Max chunk ctx : {config.RAG_MAX_CTX_CHUNKS}"
                            )
                    except Exception as exc:
                        print(f"❌  Errore status: {exc}")
                    continue

                # /help e altri comandi puramente locali (nessuna HTTP call)
                try:
                    result = await cmd.handler(None, cmd_args)
                    print(result)
                except Exception as exc:
                    print(f"❌  Errore nel comando {cmd_name}: {exc}")
                continue

            # ── Domanda al RAG ────────────────────────────────────────────────
            turn += 1
            print(f"\n{SEPARATOR}")
            print(f"Turno {turn} — elaborazione in corso…")

            try:
                resp = await client.post("/api/chat", json={"message": user_input})
                resp.raise_for_status()
                data = resp.json()

                answer = data.get("answer", "(Nessuna risposta)")
                sources = data.get("sources", [])

                print(f"\n🤖  Risposta:\n")
                print(answer)

                if sources:
                    print(f"\n📚  Fonti ({len(sources)}):")
                    for s in sources:
                        score = s.get("score", "—")
                        title = s.get("title", "—")
                        url   = s.get("url", "—")
                        print(f"  [{score}%] {title}")
                        print(f"         {url}")

                print(f"\n{SEPARATOR}")

            except httpx.HTTPStatusError as exc:
                logger.error("Errore HTTP dal backend: %s", exc)
                print(f"\n❌  Errore dal server: {exc.response.status_code}")
            except Exception as exc:
                logger.exception("Errore inatteso nella CLI")
                print(f"\n❌  Errore: {exc}")

--- END OF FILE: cli.py ---
----------------------------------------

--- START OF FILE: commands.py ---

"""
commands.py — Registry dei comandi slash per la CLI RAG.

Ogni comando è una funzione async che riceve il Retriever (per info sul DB)
e una lista di argomenti (tutto ciò che segue il nome del comando).

Per aggiungere un nuovo comando:
    1. Definisci una funzione async handle_*(retriever, args) -> str
    2. Registrala con @register("/nome", "descrizione breve")

Il comando /help è generato automaticamente dal registry.
"""


from __future__ import annotations

from typing import Callable, Awaitable
from dataclasses import dataclass

"""
TODO: implementare nuovi comandi slash utili per la CLI RAG

/model <nome>
  - cambia modello LLM a runtime senza riavviare.
  - utile per confrontare risposte tra modelli diversi.
  - architettura: potrebbe inviare richiesta HTTP al backend per aggiornare config runtime.

 /top-k <n>
  - regola quanti chunk recuperare (RAG_TOP_K).
  - utile per debug qualità retrieval.
  - logica locale: imposta valore in retriever/sessione.

 /threshold <0.0-1.0>
  - regola soglia di score per i chunk (RAG_SCORE_THRESHOLD).
  - abbassa se zero chunk, alza se troppi irrilevanti.
  - logica locale / HTTP backend.

 /history
  - mostra cronologia messaggi della sessione corrente.
  - preso da session state / conversation history.

 /sources last
  - mostra fonti dell'ultima risposta (senza nuova query).
  - richiede stato ultimo retrieval + metadata chunk.

 /debug
  - toggle verbose logging:
      retrieval time, LLM time, chunk scores, payload inviato.
  - utile per indagare i problemi di oggi.

 /chunk <n>
  - mostra testo grezzo dell'n-esimo chunk dell'ultima risposta.
  - aiuta a capire cosa sta leggendo il modello.

Comandi avanzati (fase successiva):

 /reindex
  - triggera step 3 embed in background (aggiorna vector store).
  - senza uscire dalla CLI.

 /sites
  - lista siti indicizzati disponibili.
  - permette switch site runtime senza riavviare.

Note:
  - implementare handler con @register("/nome", "descrizione").
  - /help è generato automaticamente.
"""

# ── Tipi ──────────────────────────────────────────────────────────────────────

Handler = Callable[..., Awaitable[str]]


@dataclass
class Command:
    name: str
    description: str
    handler: Handler


_REGISTRY: dict[str, Command] = {}


def register(name: str, description: str) -> Callable[[Handler], Handler]:
    """Decorator per registrare un comando slash."""
    def decorator(fn: Handler) -> Handler:
        _REGISTRY[name.lower()] = Command(name=name, description=description, handler=fn)
        return fn
    return decorator


def get(name: str) -> Command | None:
    return _REGISTRY.get(name.lower())


def all_commands() -> list[Command]:
    return sorted(_REGISTRY.values(), key=lambda c: c.name)


# ── Comandi built-in ──────────────────────────────────────────────────────────

@register("/help", "Mostra questo messaggio")
async def handle_help(retriever, args: list[str]) -> str:
    lines = ["Comandi disponibili:\n"]
    for cmd in all_commands():
        lines.append(f"  {cmd.name:<16} {cmd.description}")
    return "\n".join(lines)


@register("/status", "Info sul vector store e sul modello LLM")
async def handle_status(retriever, args: list[str]) -> str:
    import config
    info = retriever.info()

    if "error" in info:
        db_section = f"  ⚠  Errore vector store: {info['error']}"
    else:
        db_section = (
            f"  Sito          : {info.get('site_name', '—')}\n"
            f"  Percorso DB   : {info.get('vector_db_path', '—')}\n"
            f"  Collection    : {info.get('collection', '—')}\n"
            f"  Chunk indiciz.: {info.get('document_count', '—')}"
        )

    return (
        "── Vector Store ─────────────────────────────\n"
        f"{db_section}\n\n"
        "── Modello LLM ──────────────────────────────\n"
        f"  Modello       : {config.OLLAMA_MODEL}\n"
        f"  URL           : {config.OLLAMA_BASE_URL}\n"
        f"  Temperatura   : {config.RAG_TEMPERATURE}\n"
        f"  Max tokens    : {config.RAG_MAX_TOKENS}\n"
        f"  Context window: {config.CTX_WINDOW}\n\n"
        "── Retrieval ────────────────────────────────\n"
        f"  Top-K         : {config.RAG_TOP_K}\n"
        f"  Score soglia  : {config.RAG_SCORE_THRESHOLD}\n"
        f"  Max chunk ctx : {config.RAG_MAX_CTX_CHUNKS}"
    )


@register("/reset", "Azzera la cronologia della conversazione")
async def handle_reset(retriever, args: list[str]) -> str:
    # Il chatbot viene passato come retriever quando serve resettare la history.
    # La CLI gestisce questo caso speciale (vedi cli.py).
    return "__RESET__"


@register("/clear", "Alias di /reset")
async def handle_clear(retriever, args: list[str]) -> str:
    return "__RESET__"


@register("/thinking", "Attiva o disattiva il ragionamento del modello  [on|off]")
async def handle_thinking(retriever, args: list[str]) -> str:
    # Gestito direttamente in cli.py (richiede chiamata HTTP).
    return "__THINKING__"

--- END OF FILE: commands.py ---
----------------------------------------

--- START OF FILE: retriever.py ---

"""
retriever.py — Step 4: Retrieval ibrido su Qdrant (BM25 + Dense).
"""

from __future__ import annotations

import logging
import time
import os
import sys
from dataclasses import dataclass, field
from typing import Any

from qdrant_client import QdrantClient
from langchain_qdrant import QdrantVectorStore, RetrievalMode, FastEmbedSparse
from langchain_openai import OpenAIEmbeddings

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from utils import get_site_name

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    chunk_id: str
    text: str
    score: float
    distance: float
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def source_url(self) -> str:
        return self.metadata.get("source_url", "")

    @property
    def title(self) -> str:
        return self.metadata.get("title", "")

    @property
    def doc_type(self) -> str:
        return self.metadata.get("doc_type", "")

    @property
    def language(self) -> str:
        return self.metadata.get("language", "")


class Retriever:
    def __init__(self, sitemap_url: str) -> None:
        self.site_name      = get_site_name(sitemap_url)
        self.vector_db_path = os.path.join(config.VECTOR_DB_DIR, self.site_name)
        self._vectorstore: QdrantVectorStore | None = None

    def _get_vectorstore(self) -> QdrantVectorStore:
        if self._vectorstore is not None:
            return self._vectorstore

        if not os.path.exists(self.vector_db_path):
            raise FileNotFoundError(
                f"Vector store non trovato in: {self.vector_db_path}\n"
                "Esegui prima gli step 1-3 per indicizzare il sito."
            )

        collection_name = self.site_name.replace(".", "_").replace("-", "_")
        client = QdrantClient(path=self.vector_db_path)

        if not client.collection_exists(collection_name):
            raise ValueError(
                f"Collection '{collection_name}' non trovata.\n"
                "Esegui prima lo step 3 (Embedding)."
            )

        dense_embeddings = OpenAIEmbeddings(
            openai_api_base=config.OLLAMA_BASE_URL,
            openai_api_key="ollama",
            model=config.EMBEDDING_MODEL,
            check_embedding_ctx_length=False,
        )
        sparse_embeddings = FastEmbedSparse(model_name="Qdrant/bm25")

        self._vectorstore = QdrantVectorStore(
            client=client,
            collection_name=collection_name,
            embedding=dense_embeddings,
            sparse_embedding=sparse_embeddings,
            retrieval_mode=RetrievalMode.HYBRID,
        )
        return self._vectorstore

    async def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        score_threshold: float | None = None,
        where: dict[str, Any] | None = None,
    ) -> list[RetrievedChunk]:
        top_k           = top_k           if top_k           is not None else config.RAG_TOP_K
        score_threshold = score_threshold if score_threshold is not None else config.RAG_SCORE_THRESHOLD

        vectorstore  = self._get_vectorstore()
        search_query = f"query: {query}" if "e5" in config.EMBEDDING_MODEL.lower() else query

        logger.debug(f"Query Qdrant (Hybrid, top_k={top_k})…")

        t0 = time.monotonic() # Timing per debug
        results = vectorstore.similarity_search_with_score(search_query, k=top_k)
        logger.info(f"Qdrant ha risposto in {time.monotonic() - t0:.2f} secondi.")

        chunks: list[RetrievedChunk] = []
        for doc, score in results:
            text = doc.page_content
            if "[---KEYWORDS---]" in text:
                text = text.split("[---KEYWORDS---]")[0].strip()

            if score < score_threshold:
                continue

            chunks.append(RetrievedChunk(
                chunk_id=doc.metadata.get("chunk_id", "unknown"),
                text=text,
                score=float(score),
                distance=1.0 - float(score),
                metadata=doc.metadata,
            ))

        logger.info("Retrieval: %d chunk sopra soglia (query=%r)", len(chunks), query[:60])
        return chunks

    def info(self) -> dict[str, Any]:
        try:
            vs   = self._get_vectorstore()
            info = vs.client.get_collection(vs.collection_name)
            return {
                "site_name":      self.site_name,
                "vector_db_path": self.vector_db_path,
                "collection":     vs.collection_name,
                "document_count": info.points_count,
            }
        except Exception as exc:
            return {"error": str(exc)}

--- END OF FILE: retriever.py ---
----------------------------------------

