"""
llm_registry.py — Registro persistente SQLite per modelli LLM, impostazioni di
sistema e consumo (rate limiting) del chatbot RAG (Step 4).

Sostituisce l'uso di rag_pipeline/.env come unica fonte di verità per la
configurazione LLM. Il file .env resta valido come seed iniziale: viene letto
una sola volta, quando la tabella ``models`` è vuota (primo avvio). Da quel
momento in poi il DB è la fonte di verità e sopravvive al respawn del chat
server come subprocess (a differenza delle mutazioni in-memory su ``config``).

Posizione: ``data/llm_settings.db`` — non è per-sito come pipeline_registry.py,
perché i modelli LLM sono condivisi da tutta l'installazione.

Schema
──────
providers    — configurazione condivisa da tutti i modelli di un provider
    provider   TEXT PK   — "openai" | "google" (Ollama non ha config: usa
                           l'URL Ollama globale, settings["ollama_url"])
    base_url   TEXT      — usato solo per "openai" (OpenRouter/OpenAI/altro
                           endpoint compatibile); vuoto = default
    api_key    TEXT      — vuoto = non configurato

models
    id            INTEGER PK AUTOINCREMENT
    provider      TEXT         — "ollama" | "openai" | "google"
    api_model     TEXT         — stringa inviata all'API del provider, scelta
                                  da un menu a tendina popolato dal vivo
    tpm           INTEGER      — token/minuto, NULL = illimitato
    rpm           INTEGER      — richieste/minuto, NULL = illimitato
    rpd           INTEGER      — richieste/giorno, NULL = illimitato
    is_builtin    INTEGER      — 1 = generato dal seed .env, non cancellabile
    created_at    TEXT         — ISO-8601 UTC
    UNIQUE (provider, api_model)

settings
    key   TEXT PK
    value TEXT
    -- chiavi note: active_model_id, ollama_url, embedding_model, rag_top_k, rag_thinking

usage_events        — finestra scorrevole (60s) per il controllo RPM/TPM
    id        INTEGER PK AUTOINCREMENT
    model_id  INTEGER
    key_fp    TEXT     — fingerprint della api_key del provider al momento
                          della chiamata
    ts        REAL     — epoch seconds
    tokens    INTEGER

usage_daily          — contatori giornalieri (giorno locale) per il controllo RPD
    model_id  INTEGER
    key_fp    TEXT
    day       TEXT     — YYYY-MM-DD locale
    requests  INTEGER
    tokens    INTEGER
    PRIMARY KEY (model_id, key_fp, day)

La api_key vive a livello di **provider**, non di modello: tutti i modelli
dello stesso provider condividono la stessa chiave. ``key_fp`` lega i
contatori a (modello, fingerprint della chiave del provider): cambiando la
chiave del provider, i contatori di *tutti* i suoi modelli ripartono
automaticamente da zero (nuovo fingerprint), senza perdere lo storico della
chiave precedente. Il reset manuale (``reset_usage``) cancella comunque tutte
le righe del singolo modello, indipendente dal fingerprint.
"""

from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Any, Generator, Optional

logger = logging.getLogger(__name__)

PROVIDERS = ("ollama", "openai", "google")


class ModelValidationError(ValueError):
    pass

_SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous  = NORMAL;

CREATE TABLE IF NOT EXISTS providers (
    provider   TEXT PRIMARY KEY,
    base_url   TEXT NOT NULL DEFAULT '',
    api_key    TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS models (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    provider      TEXT NOT NULL,
    api_model     TEXT NOT NULL,
    tpm           INTEGER,
    rpm           INTEGER,
    rpd           INTEGER,
    is_builtin    INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    UNIQUE (provider, api_model)
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS usage_events (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    model_id  INTEGER NOT NULL,
    key_fp    TEXT NOT NULL DEFAULT '',
    ts        REAL NOT NULL,
    tokens    INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_usage_events_model_ts
    ON usage_events (model_id, key_fp, ts);

CREATE TABLE IF NOT EXISTS usage_daily (
    model_id  INTEGER NOT NULL,
    key_fp    TEXT NOT NULL DEFAULT '',
    day       TEXT NOT NULL,
    requests  INTEGER NOT NULL DEFAULT 0,
    tokens    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (model_id, key_fp, day)
);
"""

_db_path: Optional[str] = None


def _resolve_db_path() -> str:
    global _db_path
    if _db_path is None:
        import config
        _db_path = getattr(config, "LLM_SETTINGS_DB", os.path.join(config.DATA_DIR, "llm_settings.db"))
        os.makedirs(os.path.dirname(_db_path), exist_ok=True)
    return _db_path


@contextmanager
def _conn() -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(_resolve_db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous  = NORMAL;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def _immediate_conn() -> Generator[sqlite3.Connection, None, None]:
    """
    Connessione con transazione ``BEGIN IMMEDIATE``: serializza le operazioni
    di lettura-verifica-scrittura del rate limiter anche tra processi diversi
    (il DB è condiviso, non solo in-processo).
    """
    conn = sqlite3.connect(_resolve_db_path(), timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("BEGIN IMMEDIATE;")
        yield conn
        conn.execute("COMMIT;")
    except Exception:
        conn.execute("ROLLBACK;")
        raise
    finally:
        conn.close()


def _migrate_legacy_models_table(conn: sqlite3.Connection) -> None:
    """
    Migra la vecchia tabella ``models`` (schema pre-redesign: ``label`` UNIQUE
    + ``base_url``/``api_key`` per riga) al nuovo schema (``provider``/``api_model``
    soli; api_key/base_url spostati a livello di provider). No-op se la tabella
    non esiste ancora o è già nel formato nuovo — sicura da chiamare ad ogni avvio.
    """
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(models)")}
    if not cols or "label" not in cols:
        return

    logger.info("[LLMRegistry] Migrazione schema legacy 'models' (api_key/base_url per-modello -> per-provider)")
    old_rows = conn.execute("SELECT * FROM models").fetchall()

    # Porta la prima api_key/base_url non vuota trovata per provider a livello
    # di provider (nel vecchio schema erano comunque ripetute su ogni modello).
    for provider in ("openai", "google"):
        for row in old_rows:
            if row["provider"] != provider:
                continue
            base_url = row["base_url"] or ""
            api_key = row["api_key"] or ""
            if base_url or api_key:
                conn.execute(
                    """
                    INSERT INTO providers (provider, base_url, api_key) VALUES (?, ?, ?)
                    ON CONFLICT (provider) DO UPDATE SET
                        base_url = CASE WHEN excluded.base_url != '' THEN excluded.base_url ELSE providers.base_url END,
                        api_key  = CASE WHEN excluded.api_key  != '' THEN excluded.api_key  ELSE providers.api_key  END
                    """,
                    (provider, base_url, api_key),
                )
                break

    conn.execute("ALTER TABLE models RENAME TO models_legacy")
    conn.execute(
        """
        CREATE TABLE models (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            provider      TEXT NOT NULL,
            api_model     TEXT NOT NULL,
            tpm           INTEGER,
            rpm           INTEGER,
            rpd           INTEGER,
            is_builtin    INTEGER NOT NULL DEFAULT 0,
            created_at    TEXT NOT NULL,
            UNIQUE (provider, api_model)
        )
        """
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO models (id, provider, api_model, tpm, rpm, rpd, is_builtin, created_at)
        SELECT id, provider, api_model, tpm, rpm, rpd, is_builtin, created_at FROM models_legacy
        """
    )
    conn.execute("DROP TABLE models_legacy")
    logger.info(f"[LLMRegistry] Migrazione completata: {len(old_rows)} modelli portati al nuovo schema")


def init_db() -> None:
    with _conn() as conn:
        conn.executescript(_SCHEMA)
        _migrate_legacy_models_table(conn)
    logger.debug(f"[LLMRegistry] DB inizializzato: {_resolve_db_path()}")


def _now_iso() -> str:
    return datetime.now().isoformat()


def key_fingerprint(api_key: str | None) -> str:
    if not api_key:
        return ""
    return hashlib.sha256(api_key.strip().encode("utf-8")).hexdigest()[:16]


# ══════════════════════════════════════════════════════════════════════════
# Settings
# ══════════════════════════════════════════════════════════════════════════

def get_setting(key: str, default: str | None = None) -> str | None:
    with _conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: Any) -> None:
    with _conn() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT (key) DO UPDATE SET value = excluded.value
            """,
            (key, str(value)),
        )


def get_all_settings() -> dict[str, str]:
    with _conn() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return {r["key"]: r["value"] for r in rows}


# ══════════════════════════════════════════════════════════════════════════
# Provider — configurazione condivisa (base_url + api_key) per provider
# ══════════════════════════════════════════════════════════════════════════

PROVIDERS_WITH_CONFIG = ("openai", "google")


def get_provider_config(provider: str) -> dict:
    with _conn() as conn:
        row = conn.execute("SELECT * FROM providers WHERE provider = ?", (provider,)).fetchone()
    if row:
        return dict(row)
    return {"provider": provider, "base_url": "", "api_key": ""}


def list_provider_configs() -> list[dict]:
    return [get_provider_config(p) for p in PROVIDERS_WITH_CONFIG]


def upsert_provider_config(provider: str, *, base_url: str | None = None, api_key: str | None = None) -> dict:
    """
    ``base_url``/``api_key``: ``None`` = non modificare il valore esistente;
    stringa (anche vuota) = imposta il nuovo valore.
    """
    provider = (provider or "").strip().lower()
    if provider not in PROVIDERS_WITH_CONFIG:
        raise ModelValidationError(
            f"'{provider}' non richiede configurazione di provider "
            "(Ollama usa l'URL Ollama nella sezione Sistema)"
        )
    current = get_provider_config(provider)
    final_base_url = current["base_url"] if base_url is None else base_url.strip()
    final_api_key = current["api_key"] if api_key is None else api_key.strip()
    with _conn() as conn:
        conn.execute(
            """
            INSERT INTO providers (provider, base_url, api_key) VALUES (?, ?, ?)
            ON CONFLICT (provider) DO UPDATE SET base_url = excluded.base_url, api_key = excluded.api_key
            """,
            (provider, final_base_url, final_api_key),
        )
    return get_provider_config(provider)


def key_fp_for_provider(provider: str) -> str:
    if provider not in PROVIDERS_WITH_CONFIG:
        return ""
    return key_fingerprint(get_provider_config(provider)["api_key"])


# ══════════════════════════════════════════════════════════════════════════
# Models — CRUD
# ══════════════════════════════════════════════════════════════════════════

def list_models() -> list[dict]:
    with _conn() as conn:
        rows = conn.execute("SELECT * FROM models ORDER BY provider, api_model").fetchall()
    return [dict(r) for r in rows]


def get_model(model_id: int) -> Optional[dict]:
    with _conn() as conn:
        row = conn.execute("SELECT * FROM models WHERE id = ?", (model_id,)).fetchone()
    return dict(row) if row else None


def _with_provider_config(model: dict) -> dict:
    """Arricchisce un model row con api_key/base_url risolti dal suo provider."""
    cfg = get_provider_config(model["provider"])
    return {**model, "api_key": cfg["api_key"], "base_url": cfg["base_url"]}


def get_active_model() -> Optional[dict]:
    active_id = get_setting("active_model_id")
    if active_id is None:
        return None
    try:
        model = get_model(int(active_id))
    except (TypeError, ValueError):
        return None
    return _with_provider_config(model) if model else None


def set_active_model(model_id: int) -> None:
    if get_model(model_id) is None:
        raise ValueError(f"Modello {model_id} inesistente")
    set_setting("active_model_id", model_id)


def upsert_model(
    *,
    model_id: int | None,
    provider: str,
    api_model: str,
    tpm: int | None = None,
    rpm: int | None = None,
    rpd: int | None = None,
) -> dict:
    """Crea (``model_id is None``) o aggiorna i limiti di un modello."""
    provider = (provider or "").strip().lower()
    api_model = (api_model or "").strip()

    if provider not in PROVIDERS:
        raise ModelValidationError(f"Provider non valido: {provider}")
    if not api_model:
        raise ModelValidationError("Il modello API è obbligatorio")
    for name, val in (("tpm", tpm), ("rpm", rpm), ("rpd", rpd)):
        if val is not None and (not isinstance(val, int) or val < 0):
            raise ModelValidationError(f"{name.upper()} deve essere un intero >= 0 oppure vuoto")

    with _conn() as conn:
        dup = conn.execute(
            "SELECT id FROM models WHERE provider = ? AND api_model = ? AND id IS NOT ?",
            (provider, api_model, model_id if model_id is not None else -1),
        ).fetchone()
        if dup:
            raise ModelValidationError(f"Il modello '{api_model}' è già configurato per '{provider}'")

        if model_id is None:
            cur = conn.execute(
                """
                INSERT INTO models (provider, api_model, tpm, rpm, rpd, is_builtin, created_at)
                VALUES (?, ?, ?, ?, ?, 0, ?)
                """,
                (provider, api_model, tpm, rpm, rpd, _now_iso()),
            )
            new_id = cur.lastrowid
        else:
            existing = conn.execute("SELECT id FROM models WHERE id = ?", (model_id,)).fetchone()
            if existing is None:
                raise ModelValidationError(f"Modello {model_id} inesistente")
            conn.execute(
                "UPDATE models SET provider = ?, api_model = ?, tpm = ?, rpm = ?, rpd = ? WHERE id = ?",
                (provider, api_model, tpm, rpm, rpd, model_id),
            )
            new_id = model_id

    return get_model(new_id)  # type: ignore[return-value]


def delete_model(model_id: int) -> None:
    model = get_model(model_id)
    if model is None:
        raise ModelValidationError(f"Modello {model_id} inesistente")
    if model["is_builtin"]:
        raise ModelValidationError("Impossibile eliminare un modello builtin")
    active_id = get_setting("active_model_id")
    if active_id is not None and str(active_id) == str(model_id):
        raise ModelValidationError("Impossibile eliminare il modello attivo: attivane un altro prima")
    with _conn() as conn:
        conn.execute("DELETE FROM models WHERE id = ?", (model_id,))
        conn.execute("DELETE FROM usage_events WHERE model_id = ?", (model_id,))
        conn.execute("DELETE FROM usage_daily WHERE model_id = ?", (model_id,))


# ══════════════════════════════════════════════════════════════════════════
# Seed da .env / config.py — solo al primo avvio (tabella models vuota)
# ══════════════════════════════════════════════════════════════════════════

def seed_from_env(cfg) -> None:
    if list_models():
        return  # DB già popolato: il DB è la fonte di verità, .env viene ignorato

    logger.info("[LLMRegistry] Prima inizializzazione: seed da .env/config.py")
    now = _now_iso()
    rows: list[tuple] = []

    ollama_model = (getattr(cfg, "OLLAMA_MODEL", "") or "").strip()
    if ollama_model:
        rows.append(("ollama", ollama_model, None, None, None, 1))

    openai_model = (getattr(cfg, "OPENAI_MODEL", "") or "").strip()
    openai_base = (getattr(cfg, "OPENAI_BASE_URL", "") or "").strip()
    openai_key = (getattr(cfg, "OPENAI_API_KEY", "") or "").strip()
    seen_openai = set()
    if openai_model:
        rows.append(("openai", openai_model, None, None, None, 1))
        seen_openai.add(openai_model)
    for extra in getattr(cfg, "OPENAI_MODELS", []) or []:
        extra = extra.strip()
        if extra and extra not in seen_openai:
            rows.append(("openai", extra, None, None, None, 0))
            seen_openai.add(extra)

    google_model = (getattr(cfg, "GOOGLE_MODEL", "") or "").strip()
    google_key = (getattr(cfg, "GOOGLE_API_KEY", "") or "").strip()
    seen_google = set()
    if google_model:
        rows.append(("google", google_model, None, None, None, 1))
        seen_google.add(google_model)
    for extra in getattr(cfg, "GOOGLE_MODELS", []) or []:
        extra = extra.strip()
        if extra and extra not in seen_google:
            rows.append(("google", extra, None, None, None, 0))
            seen_google.add(extra)

    if not rows:
        # Nessuna configurazione preesistente: crea comunque un builtin Ollama
        # di default così la UI ha sempre almeno un modello selezionabile.
        rows.append(("ollama", "qwen3.5:4b-q4_K_M", None, None, None, 1))

    with _conn() as conn:
        conn.executemany(
            """
            INSERT OR IGNORE INTO models (provider, api_model, tpm, rpm, rpd, is_builtin, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [(*r, now) for r in rows],
        )
        if openai_base or openai_key:
            conn.execute(
                """
                INSERT INTO providers (provider, base_url, api_key) VALUES ('openai', ?, ?)
                ON CONFLICT (provider) DO UPDATE SET base_url = excluded.base_url, api_key = excluded.api_key
                """,
                (openai_base, openai_key),
            )
        if google_key:
            conn.execute(
                """
                INSERT INTO providers (provider, base_url, api_key) VALUES ('google', '', ?)
                ON CONFLICT (provider) DO UPDATE SET api_key = excluded.api_key
                """,
                (google_key,),
            )

    provider = (getattr(cfg, "LLM_PROVIDER", "ollama") or "ollama").strip().lower()
    if provider in {"openai", "openai-compatible", "openrouter"}:
        wanted_provider, wanted_model = "openai", openai_model
    elif provider in {"google", "gemini"}:
        wanted_provider, wanted_model = "google", google_model
    else:
        wanted_provider, wanted_model = "ollama", ollama_model

    active = None
    for m in list_models():
        if m["provider"] == wanted_provider and (not wanted_model or m["api_model"] == wanted_model):
            active = m
            break
    if active is None:
        all_models = list_models()
        active = next((m for m in all_models if m["provider"] == wanted_provider), None) or (all_models[0] if all_models else None)
    if active is not None:
        set_setting("active_model_id", active["id"])

    set_setting("ollama_url", getattr(cfg, "OLLAMA_URL", "") or "")
    set_setting("embedding_model", getattr(cfg, "EMBEDDING_MODEL", "") or "")
    set_setting("rag_top_k", getattr(cfg, "RAG_TOP_K", 8))
    set_setting("rag_thinking", "true" if getattr(cfg, "RAG_THINKING", False) else "false")


def apply_to_config(cfg) -> None:
    """
    Sincronizza i globals di ``config`` con lo stato del registry, per
    compatibilità con il codice che li legge direttamente (embedder, step2
    cleaners, PDF OCR — fuori dallo scope del rate limiting per scelta).
    """
    active = get_active_model()
    if active is not None:
        cfg.LLM_PROVIDER = active["provider"]
        if active["provider"] == "ollama":
            cfg.OLLAMA_MODEL = active["api_model"]
        elif active["provider"] == "openai":
            cfg.OPENAI_MODEL = active["api_model"]
            if active["base_url"]:
                cfg.OPENAI_BASE_URL = active["base_url"]
            if active["api_key"]:
                cfg.OPENAI_API_KEY = active["api_key"]
        elif active["provider"] == "google":
            cfg.GOOGLE_MODEL = active["api_model"]
            if active["api_key"]:
                cfg.GOOGLE_API_KEY = active["api_key"]

    ollama_url = get_setting("ollama_url")
    if ollama_url:
        cfg.OLLAMA_URL = ollama_url
    embedding_model = get_setting("embedding_model")
    if embedding_model:
        cfg.EMBEDDING_MODEL = embedding_model
    rag_top_k = get_setting("rag_top_k")
    if rag_top_k is not None:
        try:
            cfg.RAG_TOP_K = int(rag_top_k)
        except ValueError:
            pass
    rag_thinking = get_setting("rag_thinking")
    if rag_thinking is not None:
        cfg.RAG_THINKING = rag_thinking.strip().lower() in {"1", "true", "yes", "on"}


# ══════════════════════════════════════════════════════════════════════════
# Consumo / rate limiting
# ══════════════════════════════════════════════════════════════════════════

WINDOW_SECONDS = 60
_PRUNE_AFTER_SECONDS = WINDOW_SECONDS * 2


def _today_str(now_ts: float) -> str:
    return date.fromtimestamp(now_ts).isoformat()


def _next_local_midnight_ts(now_ts: float) -> float:
    now_dt = datetime.fromtimestamp(now_ts)
    tomorrow = (now_dt + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return tomorrow.timestamp()


def reserve_slot(
    model_id: int,
    key_fp: str,
    estimated_tokens: int,
    *,
    tpm: int | None,
    rpm: int | None,
    rpd: int | None,
    now_ts: float | None = None,
) -> dict:
    """
    Verifica atomicamente i limiti e, se rispettati, registra la prenotazione.

    Ritorna sempre un dict:
        {"ok": True, "event_id": int}
        {"ok": False, "reason": "rpd"|"rpm"|"tpm", "retry_after": float|None, "reset_at": float|None}

    ``retry_after=None`` indica un'attesa inutile (es. RPD esaurito, o una
    singola richiesta che da sola eccede il limite TPM): va segnalata come
    errore immediato, non attesa.
    """
    now_ts = now_ts if now_ts is not None else time.time()
    today = _today_str(now_ts)
    window_start = now_ts - WINDOW_SECONDS

    with _immediate_conn() as conn:
        conn.execute(
            "DELETE FROM usage_events WHERE ts < ?",
            (now_ts - _PRUNE_AFTER_SECONDS,),
        )

        if rpd is not None:
            row = conn.execute(
                "SELECT requests FROM usage_daily WHERE model_id = ? AND key_fp = ? AND day = ?",
                (model_id, key_fp, today),
            ).fetchone()
            daily_requests = row["requests"] if row else 0
            if daily_requests >= rpd:
                return {
                    "ok": False,
                    "reason": "rpd",
                    "retry_after": None,
                    "reset_at": _next_local_midnight_ts(now_ts),
                }

        window_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt, COALESCE(SUM(tokens), 0) AS tok, MIN(ts) AS oldest
            FROM usage_events WHERE model_id = ? AND key_fp = ? AND ts >= ?
            """,
            (model_id, key_fp, window_start),
        ).fetchone()
        window_requests = window_row["cnt"] or 0
        window_tokens = window_row["tok"] or 0
        oldest_ts = window_row["oldest"]
        retry_after = (oldest_ts + WINDOW_SECONDS - now_ts) if oldest_ts is not None else None

        if rpm is not None and window_requests + 1 > rpm:
            return {
                "ok": False,
                "reason": "rpm",
                "retry_after": retry_after if retry_after and retry_after > 0 else None,
                "reset_at": (oldest_ts + WINDOW_SECONDS) if oldest_ts is not None else None,
            }
        if tpm is not None and window_tokens + estimated_tokens > tpm:
            if oldest_ts is None:
                # Nessun evento nella finestra: la richiesta da sola eccede il limite,
                # aspettare non risolverebbe nulla.
                return {"ok": False, "reason": "tpm", "retry_after": None, "reset_at": None}
            return {
                "ok": False,
                "reason": "tpm",
                "retry_after": retry_after if retry_after and retry_after > 0 else None,
                "reset_at": oldest_ts + WINDOW_SECONDS,
            }

        cur = conn.execute(
            "INSERT INTO usage_events (model_id, key_fp, ts, tokens) VALUES (?, ?, ?, ?)",
            (model_id, key_fp, now_ts, estimated_tokens),
        )
        conn.execute(
            """
            INSERT INTO usage_daily (model_id, key_fp, day, requests, tokens)
            VALUES (?, ?, ?, 1, ?)
            ON CONFLICT (model_id, key_fp, day) DO UPDATE SET
                requests = requests + 1,
                tokens   = tokens + excluded.tokens
            """,
            (model_id, key_fp, today, estimated_tokens),
        )
        return {"ok": True, "event_id": cur.lastrowid, "day": today}


def reconcile_actual_tokens(
    event_id: int, model_id: int, key_fp: str, day: str, estimated_tokens: int, actual_tokens: int
) -> None:
    """Corregge la stima registrata in reserve_slot con il conteggio reale della risposta."""
    delta = actual_tokens - estimated_tokens
    if delta == 0:
        return
    with _conn() as conn:
        conn.execute(
            "UPDATE usage_events SET tokens = tokens + ? WHERE id = ?",
            (delta, event_id),
        )
        conn.execute(
            """
            UPDATE usage_daily SET tokens = tokens + ?
            WHERE model_id = ? AND key_fp = ? AND day = ?
            """,
            (delta, model_id, key_fp, day),
        )


def usage_snapshot(model_id: int, key_fp: str, now_ts: float | None = None) -> dict:
    now_ts = now_ts if now_ts is not None else time.time()
    today = _today_str(now_ts)
    window_start = now_ts - WINDOW_SECONDS
    with _conn() as conn:
        window_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt, COALESCE(SUM(tokens), 0) AS tok, MIN(ts) AS oldest
            FROM usage_events WHERE model_id = ? AND key_fp = ? AND ts >= ?
            """,
            (model_id, key_fp, window_start),
        ).fetchone()
        daily_row = conn.execute(
            "SELECT requests, tokens FROM usage_daily WHERE model_id = ? AND key_fp = ? AND day = ?",
            (model_id, key_fp, today),
        ).fetchone()
    oldest_ts = window_row["oldest"]
    return {
        "rpm_used": window_row["cnt"] or 0,
        "tpm_used": window_row["tok"] or 0,
        "rpd_used": daily_row["requests"] if daily_row else 0,
        "tpd_used": daily_row["tokens"] if daily_row else 0,
        "window_reset_at": (oldest_ts + WINDOW_SECONDS) if oldest_ts is not None else None,
        "daily_reset_at": _next_local_midnight_ts(now_ts),
    }


def reset_usage(model_id: int) -> None:
    with _conn() as conn:
        conn.execute("DELETE FROM usage_events WHERE model_id = ?", (model_id,))
        conn.execute("DELETE FROM usage_daily WHERE model_id = ?", (model_id,))
