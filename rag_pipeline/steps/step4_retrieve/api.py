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
import asyncio
import sys
import os
import logging
import time
from typing import Any
from urllib.parse import urlparse

import uvicorn
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# Aggiunge la root della pipeline al path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from steps.step4_retrieve.chatbot import RAGChatbot
from steps.step4_retrieve.commands import get as get_command
import config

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
_sitemap_url: str | None = None

# Serializza gli aggiornamenti di configurazione + soft-restart per evitare stati incoerenti.
_system_update_lock = asyncio.Lock()


def init_chatbot(sitemap_url: str) -> None:
    """Inizializza il chatbot globale. Chiamata all'avvio del server."""
    global _chatbot, _sitemap_url
    logger.info(f"Inizializzazione RAGChatbot per: {sitemap_url}")
    _sitemap_url = sitemap_url
    _chatbot = RAGChatbot(sitemap_url)


def get_chatbot() -> RAGChatbot:
    if _chatbot is None:
        raise RuntimeError("Chatbot non inizializzato. Chiama init_chatbot() prima di avviare il server.")
    return _chatbot


def _soft_restart_chatbot() -> None:
    if not _sitemap_url:
        raise RuntimeError("Impossibile riavviare il chatbot: sitemap_url mancante")
    logger.info("Soft-restart RAGChatbot in corso...")
    init_chatbot(_sitemap_url)


# ── Schemi ────────────────────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None

class ResetRequest(BaseModel):
    session_id: str | None = None

class ChatResponse(BaseModel):
    """
    Risposta del chatbot.
    
    - **answer**: il testo generato dall'LLM.
    - **sources**: lista di sorgenti (dizionari), ciascuno con:
        - **title** (string): titolo del documento.
        - **url** (string): link alla sorgente.
        - **score** (float): punteggio di rilevanza (0-100).
        - **text** (string): il testo del chunk utilizzato per il contesto RAG.
    """
    answer: str
    sources: list[dict]

class StatusResponse(BaseModel):
    status: str
    info: dict
    thinking: bool

class ThinkingRequest(BaseModel):
    enabled: bool


class SystemUpdateRequest(BaseModel):
    updates: dict[str, Any]


class OpenAIChatRequest(BaseModel):
    model: str | None = None
    messages: list[dict[str, Any]]
    stream: bool | None = False
    temperature: float | None = None
    max_tokens: int | None = None


# ── Endpoint ──────────────────────────────────────────────────────────────────

@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Messaggio vuoto")
    session_id = (req.session_id or "default").strip() or "default"
    try:
        result = await get_chatbot().answer_for_ui(req.message, session_id)
        return ChatResponse(**result)
    except Exception as exc:
        logger.exception("Errore durante answer_for_ui")
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/api/reset")
async def reset(req: ResetRequest | None = None) -> dict:
    session_id = ((req.session_id if req else None) or "default").strip() or "default"
    get_chatbot().reset_history(session_id)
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


def _normalize_provider(value: str | None) -> str:
    provider = (value or "ollama").strip().lower()
    if provider in {"openai", "openai-compatible", "openrouter"}:
        return "openai"
    if provider in {"google", "gemini"}:
        return "google"
    return "ollama"


def _model_attr_for_provider(provider: str) -> str:
    if provider == "openai":
        return "OPENAI_MODEL"
    if provider == "google":
        return "GOOGLE_MODEL"
    return "OLLAMA_MODEL"


def _model_options_for_provider(provider: str, ollama_options: list[str]) -> list[str]:
    if provider == "openai":
        return list(config.OPENAI_MODELS)
    if provider == "google":
        return list(config.GOOGLE_MODELS)
    return ollama_options


def _system_info_items(provider: str, model_options: list[str]) -> list[dict[str, Any]]:
    model_attr = _model_attr_for_provider(provider)
    fields = [
        {
            "key": "llm_provider",
            "label": "LLM provider",
            "attr": "LLM_PROVIDER",
            "editable": True,
            "input_type": "text",
            "options": ["ollama", "openai", "google"],
        },
        {
            "key": "llm_model",
            "label": "LLM model",
            "attr": model_attr,
            "editable": True,
            "input_type": "text",
            "options": model_options,
        },
        {
            "key": "ollama_url",
            "label": "URL Ollama",
            "attr": "OLLAMA_URL",
            "editable": True,
            "input_type": "text",
        },
        {
            "key": "openai_api_key",
            "label": "OpenAI-compatible API key",
            "attr": "OPENAI_API_KEY",
            "editable": False,
            "input_type": "text",
            "secret": True,
        },
        {
            "key": "google_api_key",
            "label": "Google API key",
            "attr": "GOOGLE_API_KEY",
            "editable": False,
            "input_type": "text",
            "secret": True,
        },
        {
            "key": "embedding_model",
            "label": "Embedding model",
            "attr": "EMBEDDING_MODEL",
            "editable": False,
            "input_type": "text",
        },
        {
            "key": "rag_top_k",
            "label": "RAG top-k",
            "attr": "RAG_TOP_K",
            "editable": True,
            "input_type": "number",
        },
        {
            "key": "rag_thinking",
            "label": "Thinking mode",
            "attr": "RAG_THINKING",
            "editable": True,
            "input_type": "bool",
        },
    ]

    items: list[dict[str, Any]] = []
    for field in fields:
        value = getattr(config, field["attr"])
        if field["key"] == "llm_provider":
            value = _normalize_provider(str(value))
        items.append({
            "key": field["key"],
            "label": field["label"],
            "value": value,
            "editable": field["editable"],
            "input_type": field["input_type"],
            "options": field.get("options", []),
            "secret": field.get("secret", False),
            "attr": field["attr"],
        })
    return items


def _coerce_value(value: Any, input_type: str) -> Any:
    if input_type == "number":
        if isinstance(value, (int, float)):
            return int(value)
        return int(str(value).strip())
    if input_type == "bool":
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "on"}
    return str(value)


def _ollama_base_url() -> str:
    parsed = urlparse(config.OLLAMA_URL)
    if not parsed.scheme or not parsed.netloc:
        return "http://localhost:11434"
    return f"{parsed.scheme}://{parsed.netloc}"


def _extract_last_user_message(messages: list[dict[str, Any]]) -> str:
    for msg in reversed(messages):
        if msg.get("role") == "user" and isinstance(msg.get("content"), str):
            return msg["content"].strip()
    return ""


async def _fetch_ollama_models() -> list[str]:
    base_url = _ollama_base_url().rstrip("/")
    tags_url = f"{base_url}/api/tags"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(tags_url)
            if resp.status_code != 200:
                return []
            data = resp.json()
    except Exception:
        return []

    models = data.get("models") if isinstance(data, dict) else None
    if not isinstance(models, list):
        return []
    names = [m.get("name") for m in models if isinstance(m, dict) and m.get("name")]
    return sorted(set(_filter_ollama_models(names)))


def _filter_ollama_models(model_names: list[str]) -> list[str]:
    filtered: list[str] = []
    for name in model_names:
        lowered = name.lower()
        if "embed" in lowered or "embedding" in lowered:
            continue
        filtered.append(name)
    return filtered


@app.get("/api/system-info")
async def system_info() -> dict:
    provider = _normalize_provider(config.LLM_PROVIDER)
    ollama_options = await _fetch_ollama_models()
    model_options = _model_options_for_provider(provider, ollama_options)
    return {"items": _system_info_items(provider, model_options)}


@app.post("/api/system-update")
async def system_update(req: SystemUpdateRequest) -> dict:
    if not req.updates:
        raise HTTPException(status_code=400, detail="Nessun aggiornamento fornito")
    # Serializza aggiornamento + soft-restart: niente interleaving tra richieste concorrenti.
    async with _system_update_lock:
        return await _apply_system_update(req)


async def _apply_system_update(req: SystemUpdateRequest) -> dict:
    provider = _normalize_provider(config.LLM_PROVIDER)
    field_map = {item["key"]: item for item in _system_info_items(provider, [])}
    applied: dict[str, Any] = {}

    if "llm_provider" in req.updates:
        meta = field_map.get("llm_provider")
        if not meta or not meta["editable"]:
            raise HTTPException(status_code=400, detail="LLM provider non modificabile")
        try:
            value = _coerce_value(req.updates["llm_provider"], meta["input_type"])
        except Exception:
            raise HTTPException(status_code=400, detail="Valore non valido per llm_provider")
        setattr(config, meta["attr"], value)
        applied["llm_provider"] = value
        provider = _normalize_provider(value)

    field_map = {item["key"]: item for item in _system_info_items(provider, [])}

    for key, raw_value in req.updates.items():
        if key == "llm_provider":
            continue
        if key not in field_map:
            raise HTTPException(status_code=400, detail=f"Chiave non supportata: {key}")
        meta = field_map[key]
        if not meta["editable"]:
            raise HTTPException(status_code=400, detail=f"Chiave non modificabile: {key}")
        try:
            value = _coerce_value(raw_value, meta["input_type"])
        except Exception:
            raise HTTPException(status_code=400, detail=f"Valore non valido per {key}")
        setattr(config, meta["attr"], value)
        applied[key] = value

    # Soft-restart per applicare i cambi in modo coerente
    try:
        _soft_restart_chatbot()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    ollama_options = await _fetch_ollama_models()
    model_options = _model_options_for_provider(provider, ollama_options)
    return {
        "status": "ok",
        "applied": applied,
        "soft_restarted": True,
        "items": _system_info_items(provider, model_options),
    }


@app.post("/v1/chat/completions")
async def openai_chat_completions(req: OpenAIChatRequest) -> dict:
    if req.stream:
        raise HTTPException(status_code=400, detail="Streaming non supportato")

    user_message = _extract_last_user_message(req.messages)
    if not user_message:
        raise HTTPException(status_code=400, detail="Nessun messaggio utente valido")

    try:
        # Stateless: usa i messaggi forniti dal client, senza toccare la history interattiva.
        answer_text = await get_chatbot().answer_stateless(req.messages)
    except Exception as exc:
        logger.exception("Errore durante openai_chat_completions")
        raise HTTPException(status_code=500, detail=str(exc))

    created_ts = int(time.time())
    return {
        "id": f"chatcmpl-{created_ts}",
        "object": "chat.completion",
        "created": created_ts,
        "model": req.model or config.OLLAMA_MODEL,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": answer_text},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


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