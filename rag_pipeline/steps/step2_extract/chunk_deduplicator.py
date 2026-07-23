"""
chunk_deduplicator.py — Deduplicazione near-duplicate tra chunk (inter-chunk).

Usa MinHash + LSH (datasketch) su shingle di parole per stimare la similarità
di Jaccard tra i testi dei chunk. È utilizzato da utils/run_chunk_dedup_only.py.

Contratto atteso dal chiamante (run_inter_chunk_dedup):
    dedup = ChunkDeduplicator(threshold=0.72)
    kept, kept_indices, removed_indices = dedup.deduplicate_with_indices(chunks)
dove `chunks` è una lista di tuple (qualsiasi, testo). Il confronto avviene sul
secondo elemento (il corpo del chunk). L'ordine è preservato e vince il primo
chunk incontrato (first-wins); gli indici rimossi sono relativi alla lista in input.
"""

from __future__ import annotations

import re
from typing import List, Tuple

from datasketch import MinHash, MinHashLSH

_SHINGLE_SIZE = 4  # n-gram di parole


class ChunkDeduplicator:
    def __init__(self, threshold: float = 0.72, num_perm: int = 128) -> None:
        self.threshold = threshold
        self.num_perm = num_perm

    # ── Helpers ─────────────────────────────────────────────────────────────────

    @staticmethod
    def _normalize(text: str) -> List[str]:
        text = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text.lower())).strip()
        return text.split()

    def _shingles(self, text: str) -> set[str]:
        words = self._normalize(text)
        if not words:
            return {""}
        if len(words) < _SHINGLE_SIZE:
            return {" ".join(words)}
        return {
            " ".join(words[i:i + _SHINGLE_SIZE])
            for i in range(len(words) - _SHINGLE_SIZE + 1)
        }

    def _minhash(self, text: str) -> MinHash:
        m = MinHash(num_perm=self.num_perm)
        for shingle in self._shingles(text):
            m.update(shingle.encode("utf-8"))
        return m

    # ── API pubblica ────────────────────────────────────────────────────────────

    def deduplicate_with_indices(
        self, chunks: List[Tuple[str, str]]
    ) -> Tuple[List[Tuple[str, str]], List[int], List[int]]:
        """
        Ritorna (kept_chunks, kept_indices, removed_indices).
        Un chunk è rimosso se near-duplicate (Jaccard stimato >= threshold) di uno
        dei chunk già mantenuti.
        """
        lsh = MinHashLSH(threshold=self.threshold, num_perm=self.num_perm)
        kept_indices: List[int] = []
        removed_indices: List[int] = []

        for i, item in enumerate(chunks):
            body = item[1] if len(item) > 1 else ""
            m = self._minhash(body)
            if lsh.query(m):
                removed_indices.append(i)
            else:
                lsh.insert(str(i), m)
                kept_indices.append(i)

        kept_chunks = [chunks[i] for i in kept_indices]
        return kept_chunks, kept_indices, removed_indices
