"""
processing_registry.py — Registro persistente dei file già processati.

Fornisce tracking incrementale per lo Step 2: ogni file sorgente (`.md`
o `.pdf`) viene registrato dopo il processing con il suo stato finale.
Alla run successiva i file già registrati con `status="ok"` vengono
saltati automaticamente, a meno che non sia attiva la modalità overwrite.

Il registro viene salvato su disco dopo ogni singolo file (checkpoint),
garantendo che un'interruzione imprevista (crash, SIGTERM, Ctrl-C) non
comporti la perdita del lavoro già fatto.

Formato del file JSON:
    {
      "nome_file.md": {
        "status":       "ok" | "filtered" | "error",
        "source_type":  "web" | "pdf",
        "processed_at": "2025-03-10T12:34:56.789012",
        "chunks":       4
      },
      ...
    }
"""

import json
import logging
import os
from datetime import datetime, timezone
from typing import Dict, Literal, Optional

from config import PROCESSING_REGISTRY_FILENAME

logger = logging.getLogger(__name__)

StatusType = Literal["ok", "filtered", "error"]


class ProcessingRegistry:
    """
    Registro JSON su disco dei file già processati dallo Step 2.

    Thread-safety: non richiesta (la pipeline è sequenziale per file).
    """

    def __init__(self, output_dir: str) -> None:
        """
        Args:
            output_dir: Directory dell'output del sito
                        (es. data/processed/cagliariportaaporta.it).
                        Il file del registro viene creato qui.
        """
        self._path: str = os.path.join(output_dir, PROCESSING_REGISTRY_FILENAME)
        self._data: Dict[str, dict] = self._load()

    # ── Lettura ───────────────────────────────────────────────────────────────

    def is_processed(self, filename: str) -> bool:
        """
        Restituisce True se il file è già stato processato con successo.

        Un file con `status="error"` o `status="filtered"` NON è considerato
        "processed": verrà ritentato alla run successiva.
        """
        entry = self._data.get(filename)
        return entry is not None and entry.get("status") == "ok"

    def get_entry(self, filename: str) -> Optional[dict]:
        """Restituisce l'entry del registro per `filename`, o None."""
        return self._data.get(filename)

    def stats(self) -> Dict[str, int]:
        """Conteggio degli stati nel registro."""
        counts: Dict[str, int] = {"ok": 0, "filtered": 0, "error": 0}
        for entry in self._data.values():
            s = entry.get("status", "error")
            counts[s] = counts.get(s, 0) + 1
        return counts

    # ── Scrittura ─────────────────────────────────────────────────────────────

    def mark(
        self,
        filename: str,
        status: StatusType,
        *,
        chunks: int = 0,
        source_type: str = "web",
    ) -> None:
        """
        Registra il risultato del processing di un file e salva su disco.

        Il salvataggio avviene immediatamente dopo ogni file (checkpoint):
        in caso di interruzione i file già marcati non vengono ri-processati.

        Args:
            filename:    Nome file sorgente (es. ``https___example_com_doc.pdf``).
            status:      Esito del processing.
            chunks:      Numero di chunk prodotti (0 se filtered/error).
            source_type: ``"web"`` per file .md, ``"pdf"`` per PDF.
        """
        self._data[filename] = {
            "status":       status,
            "source_type":  source_type,
            "processed_at": datetime.now(tz=timezone.utc).isoformat(),
            "chunks":       chunks,
        }
        self._save()

    def clear(self) -> None:
        """Svuota il registro e salva. Usato dalla modalità --overwrite."""
        self._data = {}
        self._save()
        logger.info(f"[Registry] Registro azzerato: {self._path}")

    # ── I/O ──────────────────────────────────────────────────────────────────

    def _load(self) -> Dict[str, dict]:
        if not os.path.exists(self._path):
            return {}
        try:
            with open(self._path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            logger.debug(f"[Registry] Caricate {len(data)} entry da {self._path}")
            return data
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning(
                f"[Registry] Impossibile leggere il registro ({exc}). "
                "Si ricomincia da zero."
            )
            return {}

    def _save(self) -> None:
        try:
            # Scrittura atomica: scrivi su temp file, poi rinomina
            tmp_path = self._path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, indent=2, ensure_ascii=False)
            os.replace(tmp_path, self._path)
        except OSError as exc:
            logger.error(f"[Registry] Impossibile salvare il registro: {exc}")
