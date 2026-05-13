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

    provider = (config.LLM_PROVIDER or "ollama").strip().lower()
    if provider in {"openai", "openai-compatible", "openrouter"}:
        provider = "openai"
        model = config.OPENAI_MODEL
    elif provider in {"google", "gemini"}:
        provider = "google"
        model = config.GOOGLE_MODEL
    else:
        provider = "ollama"
        model = config.OLLAMA_MODEL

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
        f"  Provider      : {provider}\n"
        f"  Modello       : {model or '—'}\n"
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