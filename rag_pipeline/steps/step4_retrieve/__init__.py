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
from utils import get_site_name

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
        self._reused = False  # True se riutilizziamo un backend già in ascolto

    async def run(self) -> None:
        self._start_backend()
        try:
            await run_cli(base_url=self.backend_url)
        finally:
            self._stop_backend()

    # ── Backend lifecycle ─────────────────────────────────────────────────────

    def _probe_existing_backend(self) -> str | None:
        """
        Se sulla porta risponde già un backend, ritorna il site_name che sta servendo
        (stringa, eventualmente vuota se non disponibile), altrimenti None.
        """
        import json
        import urllib.request

        try:
            with urllib.request.urlopen(f"{self.backend_url}/api/status", timeout=2) as resp:
                if resp.status != 200:
                    return None
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception:
            return None
        info = data.get("info", {}) if isinstance(data, dict) else {}
        return str(info.get("site_name", "")) if isinstance(info, dict) else ""

    def _start_backend(self) -> None:
        """
        Avvia api.py come subprocess e attende che risponda (health check attivo).

        Se un backend è già in ascolto sulla porta:
          - stesso sito  → lo riutilizza (nessun nuovo processo, nessuna contesa di porta);
          - sito diverso → errore chiaro invece di un crash silenzioso da bind fallito.
        """
        existing_site = self._probe_existing_backend()
        if existing_site is not None:
            my_site = get_site_name(self.sitemap_url)
            if existing_site == my_site:
                logger.info(
                    f"Backend RAG già in ascolto su {self.backend_url} per '{my_site}' — riuso."
                )
                self._reused = True
                return
            raise RuntimeError(
                f"La porta {BACKEND_PORT} è già occupata da un backend per '{existing_site}', "
                f"ma serve '{my_site}'. Arresta l'altro backend o imposta RAG_BACKEND_PORT."
            )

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
        if self._reused:
            # Non abbiamo avviato noi il backend: non lo terminiamo.
            return
        if self._server_proc and self._server_proc.poll() is None:
            logger.info("Chiusura backend RAG…")
            self._server_proc.terminate()
            try:
                self._server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._server_proc.kill()


__all__ = ["RetrievalStep", "Retriever", "RetrievedChunk"]