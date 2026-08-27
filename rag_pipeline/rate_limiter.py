"""
rate_limiter.py — Gestore dei limiti TPM/RPM/RPD per le chiamate LLM dello
Step 4 (chat). La persistenza e la serializzazione atomica delle prenotazioni
(anche tra processi diversi) vivono in ``llm_registry``; qui vive solo la
logica di attesa asincrona e la traduzione in errori leggibili.

Comportamento (deciso con l'utente):
    - TPM/RPM: attesa (throttle) fino a rientrare nel limite, con un tetto
      massimo (``config.LLM_RATE_LIMIT_MAX_WAIT``) oltre il quale si rinuncia
      con un errore esplicito.
    - RPD: nessuna attesa (aspettare ore non ha senso) — errore immediato con
      l'orario del prossimo reset e il suggerimento di cambiare API key
      (i contatori sono per-chiave: una chiave nuova riparte da zero) o di
      azzerare manualmente i contatori dalla schermata Info.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime

import config
import llm_registry

logger = logging.getLogger(__name__)


class RateLimitExceeded(RuntimeError):
    def __init__(self, message: str, *, reason: str, reset_at: float | None = None):
        super().__init__(message)
        self.reason = reason
        self.reset_at = reset_at


class RateLimitHandle:
    __slots__ = ("event_id", "model_id", "key_fp", "day", "estimated_tokens")

    def __init__(self, event_id: int, model_id: int, key_fp: str, day: str, estimated_tokens: int) -> None:
        self.event_id = event_id
        self.model_id = model_id
        self.key_fp = key_fp
        self.day = day
        self.estimated_tokens = estimated_tokens


def _format_wait(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    if seconds < 60:
        return f"{seconds}s"
    minutes, secs = divmod(seconds, 60)
    return f"{minutes}m{secs:02d}s"


def _format_reset(reset_at: float | None) -> str:
    if reset_at is None:
        return "n/d"
    return datetime.fromtimestamp(reset_at).strftime("%H:%M:%S")


async def acquire(model: dict, estimated_tokens: int) -> RateLimitHandle | None:
    """
    Attende finché la chiamata rientra nei limiti TPM/RPM del modello attivo,
    poi registra la prenotazione. Solleva ``RateLimitExceeded`` se l'RPD è
    esaurito o se l'attesa necessaria supera ``LLM_RATE_LIMIT_MAX_WAIT``.

    Ritorna ``None`` se il rate limiting è disabilitato globalmente: in quel
    caso la chiamata non viene tracciata né limitata.
    """
    if not getattr(config, "LLM_RATE_LIMIT_ENABLED", True):
        return None

    tpm, rpm, rpd = model.get("tpm"), model.get("rpm"), model.get("rpd")
    key_fp = llm_registry.key_fingerprint(model.get("api_key"))
    model_id = model["id"]
    label = model.get("label") or str(model_id)

    max_wait = float(getattr(config, "LLM_RATE_LIMIT_MAX_WAIT", 120))
    deadline = time.monotonic() + max_wait
    attempt = 0

    while True:
        result = llm_registry.reserve_slot(
            model_id, key_fp, estimated_tokens, tpm=tpm, rpm=rpm, rpd=rpd
        )
        if result["ok"]:
            return RateLimitHandle(
                event_id=result["event_id"],
                model_id=model_id,
                key_fp=key_fp,
                day=result["day"],
                estimated_tokens=estimated_tokens,
            )

        reason = result["reason"]
        retry_after = result.get("retry_after")
        reset_at = result.get("reset_at")

        if reason == "rpd":
            raise RateLimitExceeded(
                f"Limite giornaliero (RPD) raggiunto per il modello '{label}': riprova dopo il "
                f"reset ({_format_reset(reset_at)}), oppure cambia API key (i contatori ripartono "
                f"da zero) o azzerali manualmente dalla schermata Info.",
                reason=reason, reset_at=reset_at,
            )
        if retry_after is None:
            raise RateLimitExceeded(
                f"La richiesta (~{estimated_tokens} token stimati) eccede da sola il limite TPM "
                f"configurato per '{label}'. Alza il limite o riduci il contesto.",
                reason=reason, reset_at=reset_at,
            )

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RateLimitExceeded(
                f"Limite {reason.upper()} raggiunto per '{label}' e l'attesa massima "
                f"({_format_wait(max_wait)}) è stata superata. Riprova tra poco.",
                reason=reason, reset_at=reset_at,
            )

        wait_s = max(0.5, min(retry_after, remaining))
        attempt += 1
        logger.info(
            f"[RateLimiter] {reason.upper()} raggiunto per '{label}' (model_id={model_id}) — "
            f"attesa {_format_wait(wait_s)} (tentativo {attempt})"
        )
        await asyncio.sleep(wait_s)


def record(handle: RateLimitHandle | None, actual_tokens: int | None) -> None:
    """Riconcilia la prenotazione con il conteggio token reale della risposta."""
    if handle is None:
        return
    if actual_tokens is None:
        actual_tokens = handle.estimated_tokens
    llm_registry.reconcile_actual_tokens(
        handle.event_id, handle.model_id, handle.key_fp, handle.day,
        handle.estimated_tokens, actual_tokens,
    )
