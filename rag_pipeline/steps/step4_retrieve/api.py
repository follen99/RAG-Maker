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
import llm_registry
from rate_limiter import RateLimitExceeded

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
    """Inizializza il chatbot globale. Chiamata all'avvio del server e ad ogni soft-restart."""
    global _chatbot, _sitemap_url
    llm_registry.init_db()
    llm_registry.seed_from_env(config)
    llm_registry.apply_to_config(config)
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
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc))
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


def _mask_api_key(value: str | None) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if len(value) <= 4:
        return "•" * len(value)
    return "•" * (len(value) - 4) + value[-4:]


def _model_to_public_dict(model: dict, active_id: int | None) -> dict[str, Any]:
    key_fp = llm_registry.key_fp_for_provider(model["provider"])
    usage = llm_registry.usage_snapshot(model["id"], key_fp)
    return {
        "id": model["id"],
        "provider": model["provider"],
        "api_model": model["api_model"],
        "tpm": model.get("tpm"),
        "rpm": model.get("rpm"),
        "rpd": model.get("rpd"),
        "is_builtin": bool(model.get("is_builtin")),
        "is_active": active_id is not None and model["id"] == active_id,
        "usage": usage,
    }


def _list_models_public() -> list[dict[str, Any]]:
    active = llm_registry.get_active_model()
    active_id = active["id"] if active else None
    return [_model_to_public_dict(m, active_id) for m in llm_registry.list_models()]


def _provider_to_public_dict(cfg: dict) -> dict[str, Any]:
    return {
        "provider": cfg["provider"],
        "base_url": cfg.get("base_url") or "",
        "has_api_key": bool((cfg.get("api_key") or "").strip()),
        "api_key_masked": _mask_api_key(cfg.get("api_key")),
    }


def _list_providers_public() -> list[dict[str, Any]]:
    return [_provider_to_public_dict(c) for c in llm_registry.list_provider_configs()]


# Chiavi "di sistema" modificabili da /api/system-update; ognuna è specchiata
# su un global di config (per compatibilità con codice che lo legge
# direttamente, es. embedder) oltre che persistita nel registry.
_SYSTEM_SETTING_KEYS: dict[str, tuple[str, str]] = {
    "ollama_url":      ("OLLAMA_URL",      "text"),
    "embedding_model": ("EMBEDDING_MODEL", "text"),
    "rag_top_k":       ("RAG_TOP_K",       "number"),
    "rag_thinking":    ("RAG_THINKING",    "bool"),
}


def _system_info_items() -> list[dict[str, Any]]:
    active = llm_registry.get_active_model()
    model_options = [
        {"value": str(m["id"]), "label": f"{m['provider']}/{m['api_model']}"}
        for m in llm_registry.list_models()
    ]

    items: list[dict[str, Any]] = [
        {
            "key": "active_model",
            "label": "Modello attivo",
            "value": str(active["id"]) if active else "",
            "editable": True,
            "input_type": "select",
            "options": model_options,
            "secret": False,
        },
    ]
    for key, (attr, input_type) in _SYSTEM_SETTING_KEYS.items():
        label = {
            "ollama_url": "URL Ollama",
            "embedding_model": "Embedding model",
            "rag_top_k": "RAG top-k",
            "rag_thinking": "Thinking mode",
        }[key]
        items.append({
            "key": key,
            "label": label,
            "value": getattr(config, attr),
            "editable": True,
            "input_type": input_type,
            "options": [],
            "secret": False,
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


async def _fetch_openai_models(cfg: dict) -> list[str]:
    api_key = (cfg.get("api_key") or "").strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="Configura prima la API key del provider OpenAI-compatible")
    base_url = (cfg.get("base_url") or config.OPENAI_BASE_URL or "").rstrip("/")
    if not base_url:
        raise HTTPException(status_code=400, detail="Configura prima la base URL del provider OpenAI-compatible")
    url = f"{base_url}/models"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {api_key}"})
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"Il provider ha risposto {exc.response.status_code}: verifica la API key")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Impossibile contattare il provider: {exc}")

    entries = data.get("data") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    names = [e.get("id") for e in entries if isinstance(e, dict) and e.get("id")]
    return sorted(set(names))


async def _fetch_google_models(cfg: dict) -> list[str]:
    api_key = (cfg.get("api_key") or "").strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="Configura prima la API key del provider Google")
    url = "https://generativelanguage.googleapis.com/v1beta/models"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, params={"key": api_key})
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"Il provider ha risposto {exc.response.status_code}: verifica la API key")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Impossibile contattare il provider: {exc}")

    entries = data.get("models") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    names = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        methods = e.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        name = (e.get("name") or "").removeprefix("models/")
        if name:
            names.append(name)
    return sorted(set(names))


async def _fetch_available_models(provider: str) -> list[str]:
    if provider == "ollama":
        return await _fetch_ollama_models()
    if provider == "openai":
        return await _fetch_openai_models(llm_registry.get_provider_config("openai"))
    if provider == "google":
        return await _fetch_google_models(llm_registry.get_provider_config("google"))
    raise HTTPException(status_code=400, detail=f"Provider non valido: {provider}")


@app.get("/api/system-info")
async def system_info() -> dict:
    return {
        "items": _system_info_items(),
        "models": _list_models_public(),
    }


@app.post("/api/system-update")
async def system_update(req: SystemUpdateRequest) -> dict:
    if not req.updates:
        raise HTTPException(status_code=400, detail="Nessun aggiornamento fornito")
    # Serializza aggiornamento + soft-restart: niente interleaving tra richieste concorrenti.
    async with _system_update_lock:
        return await _apply_system_update(req)


async def _apply_system_update(req: SystemUpdateRequest) -> dict:
    applied: dict[str, Any] = {}

    if "active_model" in req.updates:
        raw = req.updates["active_model"]
        try:
            model_id = int(raw)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Valore non valido per active_model")
        try:
            llm_registry.set_active_model(model_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        applied["active_model"] = model_id

    for key, raw_value in req.updates.items():
        if key == "active_model":
            continue
        if key not in _SYSTEM_SETTING_KEYS:
            raise HTTPException(status_code=400, detail=f"Chiave non supportata: {key}")
        attr, input_type = _SYSTEM_SETTING_KEYS[key]
        try:
            value = _coerce_value(raw_value, input_type)
        except Exception:
            raise HTTPException(status_code=400, detail=f"Valore non valido per {key}")
        llm_registry.set_setting(key, value)
        setattr(config, attr, value)
        applied[key] = value

    # Soft-restart per applicare i cambi in modo coerente (il vectorstore e la
    # modalità thinking sono risolti alla costruzione del chatbot/retriever).
    try:
        _soft_restart_chatbot()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    return {
        "status": "ok",
        "applied": applied,
        "soft_restarted": True,
        "items": _system_info_items(),
        "models": _list_models_public(),
    }


# ── Provider LLM — configurazione condivisa (base_url + api_key) ───────────

class LLMProviderUpdateRequest(BaseModel):
    provider: str
    base_url: str | None = None  # None = non modificare
    api_key: str | None = None   # None = non modificare


@app.get("/api/llm-providers")
async def list_llm_providers() -> dict:
    return {"providers": _list_providers_public()}


@app.post("/api/llm-providers")
async def upsert_llm_provider(req: LLMProviderUpdateRequest) -> dict:
    try:
        cfg = llm_registry.upsert_provider_config(req.provider, base_url=req.base_url, api_key=req.api_key)
    except llm_registry.ModelValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"status": "ok", "provider": _provider_to_public_dict(cfg), "providers": _list_providers_public()}


# ── Modelli LLM — CRUD + consumo ────────────────────────────────────────────

class LLMModelUpsertRequest(BaseModel):
    id: int | None = None
    provider: str
    api_model: str
    tpm: int | None = None
    rpm: int | None = None
    rpd: int | None = None


@app.get("/api/llm-models")
async def list_llm_models() -> dict:
    return {
        "models": _list_models_public(),
        "providers": list(llm_registry.PROVIDERS),
    }


@app.get("/api/llm-models/available")
async def available_llm_models(provider: str) -> dict:
    names = await _fetch_available_models(provider)
    return {"provider": provider, "models": names}


@app.post("/api/llm-models")
async def upsert_llm_model(req: LLMModelUpsertRequest) -> dict:
    try:
        model = llm_registry.upsert_model(
            model_id=req.id,
            provider=req.provider,
            api_model=req.api_model,
            tpm=req.tpm,
            rpm=req.rpm,
            rpd=req.rpd,
        )
    except llm_registry.ModelValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    active = llm_registry.get_active_model()
    return {
        "status": "ok",
        "model": _model_to_public_dict(model, active["id"] if active else None),
        "models": _list_models_public(),
    }


@app.delete("/api/llm-models/{model_id}")
async def delete_llm_model(model_id: int) -> dict:
    try:
        llm_registry.delete_model(model_id)
    except llm_registry.ModelValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"status": "ok", "models": _list_models_public()}


@app.post("/api/llm-models/{model_id}/reset-usage")
async def reset_llm_model_usage(model_id: int) -> dict:
    if llm_registry.get_model(model_id) is None:
        raise HTTPException(status_code=404, detail="Modello inesistente")
    llm_registry.reset_usage(model_id)
    active = llm_registry.get_active_model()
    model = llm_registry.get_model(model_id)
    return {
        "status": "ok",
        "model": _model_to_public_dict(model, active["id"] if active else None),  # type: ignore[arg-type]
    }


@app.get("/api/llm-usage")
async def llm_usage() -> dict:
    return {"models": _list_models_public()}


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
    except RateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    except Exception as exc:
        logger.exception("Errore durante openai_chat_completions")
        raise HTTPException(status_code=500, detail=str(exc))

    active_model = llm_registry.get_active_model()
    created_ts = int(time.time())
    return {
        "id": f"chatcmpl-{created_ts}",
        "object": "chat.completion",
        "created": created_ts,
        "model": req.model or (active_model["api_model"] if active_model else config.OLLAMA_MODEL),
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