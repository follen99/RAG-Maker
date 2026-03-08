"""
context_manager.py — Cache e memoria a breve termine tra chiamate al modello.
Implementa un rolling summary per mantenere continuità tra chunk.
"""

import logging
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class ContextManager:
    """
    Gestisce la cache e il contesto tra chiamate al modello.
    Implementa una memoria a breve termine con rolling summary.

    La cache è keyed per file_path e contiene:
    - last_summary: riassunto dell'ultimo chunk processato
    - current_chunk: indice del chunk corrente
    - results: lista dei ChunkResult parziali
    """

    def __init__(self, max_cache_size: int = 3):
        self._cache: Dict[str, Dict] = {}
        self.max_cache_size = max_cache_size

    # ── Public API ───────────────────────────────────────────────────────────

    def get_cached_summary(self, file_path: str) -> Optional[str]:
        """Restituisce l'ultimo summary carry-over per un file in elaborazione."""
        return self._cache.get(file_path, {}).get("last_summary")

    def update_cache(
        self, file_path: str, chunk_index: int, summary: str, result: str
    ) -> None:
        """Aggiorna la cache con il risultato dell'ultimo chunk processato."""
        if file_path not in self._cache:
            self._cache[file_path] = {"results": [], "metadata": {}}

        entry = self._cache[file_path]
        entry["last_summary"] = summary
        entry["current_chunk"] = chunk_index
        entry["results"].append(
            {"index": chunk_index, "content": result, "summary": summary}
        )

        self._evict_if_needed()

    def get_file_results(self, file_path: str) -> List[Dict]:
        """Restituisce tutti i risultati processati per un file."""
        return self._cache.get(file_path, {}).get("results", [])

    def clear_file_cache(self, file_path: str) -> None:
        """Rimuove dalla cache i dati di un file completato."""
        self._cache.pop(file_path, None)

    # ── Internal helpers ─────────────────────────────────────────────────────

    def _evict_if_needed(self) -> None:
        """Rimuove la entry più vecchia se la cache supera il limite."""
        if len(self._cache) > self.max_cache_size:
            oldest_key = min(
                self._cache,
                key=lambda k: self._cache[k].get("current_chunk", 0),
            )
            logger.debug(f"Cache piena: rimozione entry '{oldest_key}'")
            del self._cache[oldest_key]