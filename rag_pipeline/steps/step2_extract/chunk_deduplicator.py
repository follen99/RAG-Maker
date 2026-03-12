"""
chunk_deduplicator.py — Sub-step 2.5b: Deduplicazione chunk post-chunking.

Rimuove chunk near-duplicate *all'interno dello stesso documento* prima che
vengano arricchiti e salvati. Questo cattura due classi di problemi che la
dedup a livello-documento (2.2) non intercetta:

  1. Allucinazioni LLM in llm_clean che generano frasi ripetute → chunk
     quasi identici con testo leggermente riformulato.
  2. Overlap strutturale: sezioni con boilerplate comune (es. disclaimer
     ripetuto in fondo a ogni paragrafo) che sopravvivono al chunker.

Strategia: MinHash Jaccard su shingle di 4 parole, soglia separata e più
bassa rispetto alla dedup documento (default 0.72 vs 0.85).
Quando datasketch non è disponibile, fallback a Jaccard esatto su set di
shingle (più lento su chunk grandi ma funzionale).

Hardware-aware: nessun modello di embedding caricato — tutto CPU-only,
O(n²) sul numero di chunk per documento (tipicamente 5-30 chunk).
"""

import logging
import re
from typing import List, Tuple

logger = logging.getLogger(__name__)

try:
    from datasketch import MinHash
    _MINHASH_AVAILABLE = True
except ImportError:
    _MINHASH_AVAILABLE = False
    logger.warning(
        "[ChunkDedup] datasketch non disponibile: "
        "fallback a Jaccard esatto (più lento su chunk grandi)."
    )

# Dimensione degli shingle in parole
_SHINGLE_SIZE = 4
# Numero di permutazioni MinHash (trade-off velocità/accuratezza)
# 64 è sufficiente per chunk di 100-1500 token, risparmia ~50% vs 128
_NUM_PERM = 64


def _normalize(text: str) -> str:
    """Normalizzazione leggera: lowercase, rimozione punteggiatura, whitespace."""
    text = text.lower()
    text = re.sub(r"[^\w\s]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _shingles(text: str, size: int = _SHINGLE_SIZE) -> List[str]:
    words = text.split()
    if len(words) < size:
        return [text]  # testo troppo corto: usa il testo intero come shingle
    return [" ".join(words[i: i + size]) for i in range(len(words) - size + 1)]


def _minhash_for(text: str) -> "MinHash":
    mh = MinHash(num_perm=_NUM_PERM)
    for s in _shingles(text):
        mh.update(s.encode("utf-8"))
    return mh


def _jaccard_exact(text_a: str, text_b: str) -> float:
    """Jaccard esatto su set di shingle (fallback senza datasketch)."""
    sa = set(_shingles(text_a))
    sb = set(_shingles(text_b))
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


class ChunkDeduplicator:
    """
    Deduplicatore di chunk per singolo documento.

    Istanziato una sola volta in ExtractionStep e riutilizzato per ogni file
    (stateless: non mantiene stato tra documenti diversi).

    Args:
        threshold: Soglia Jaccard sopra cui due chunk sono considerati
                   near-duplicate. Default 0.72 (più aggressivo della dedup
                   documento a 0.85 perché i chunk sono già segmenti coerenti).
    """

    def __init__(self, threshold: float = 0.72):
        self.threshold = threshold

    def deduplicate(
        self, chunks: List[Tuple[str, str]]
    ) -> Tuple[List[Tuple[str, str]], int]:
        """
        Rimuove chunk near-duplicate dalla lista in input.

        Algoritmo: finestra scorrevole O(n²) — accettabile perché n è piccolo
        (tipicamente 5-30 chunk per documento su hardware limitato).
        Il primo chunk di una coppia near-dup viene conservato (posizione
        originale rispettata); il secondo scartato.

        Args:
            chunks: Lista di (heading, text) prodotta dal chunker.

        Returns:
            (chunks_unici, n_rimossi)
        """
        if len(chunks) < 2:
            return chunks, 0

        # Pre-calcola fingerprint una sola volta per chunk
        fingerprints = []
        for _, text in chunks:
            norm = _normalize(text)
            if _MINHASH_AVAILABLE:
                fingerprints.append(_minhash_for(norm))
            else:
                fingerprints.append(norm)  # testo normalizzato per Jaccard esatto

        kept_indices: List[int] = []
        removed = 0

        for i in range(len(chunks)):
            is_dup = False
            for j in kept_indices:
                similarity = self._similarity(fingerprints[i], fingerprints[j], chunks[i][1], chunks[j][1])
                if similarity >= self.threshold:
                    _, text_i = chunks[i]
                    _, text_j = chunks[j]
                    logger.debug(
                        f"    [CHUNK-DEDUP] chunk {i} ≈ chunk {j} "
                        f"(sim={similarity:.2f}) — scartato chunk {i} "
                        f"({len(text_i.split())} parole vs {len(text_j.split())})"
                    )
                    is_dup = True
                    removed += 1
                    break
            if not is_dup:
                kept_indices.append(i)

        return [chunks[i] for i in kept_indices], removed

    def _similarity(self, fp_a, fp_b, text_a: str, text_b: str) -> float:
        """Calcola similarità tra due fingerprint."""
        if _MINHASH_AVAILABLE:
            # fp_a e fp_b sono oggetti MinHash
            return fp_a.jaccard(fp_b)
        else:
            # fp_a e fp_b sono stringhe normalizzate
            return _jaccard_exact(fp_a, fp_b)