"""
chunk_deduplicator.py — Deduplicazione chunk post-chunking.

Gestisce due classi di problemi:

  1. INTRA-CHUNK — blocchi ripetuti dentro lo stesso chunk (clean_intra):
     Paragrafi quasi-identici all'interno di un singolo chunk, tipicamente
     prodotti da allucinazioni LLM.
     Soglia fissa: 0.85 (solo ripetizioni quasi-esatte).

  2. INTER-CHUNK — chunk quasi-identici nello stesso documento (deduplicate):
     Chunk prodotti da sezioni boilerplate comuni o da testo già ripetuto
     che ha superato la pulizia intra.
     Soglia configurabile: CHUNK_DEDUP_THRESHOLD (default 0.72).

NOTA: questo deduplicatore opera *per documento* (stateless tra documenti).
La dedup cross-documento è responsabilità di Deduplicator (deduplicator.py),
che deve essere eseguita PRIMA della pulizia LLM.

Strategia: MinHash Jaccard su shingle di 4 parole.
Fallback a Jaccard esatto se datasketch non è installato.
"""

import logging
import re
from typing import List, Set, Tuple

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

_SHINGLE_SIZE = 4
_NUM_PERM = 64

# Soglia similarità per la pulizia intra-chunk
_INTRA_SIMILARITY = 0.85
# Lunghezza minima blocco per candidatura alla dedup intra
_INTRA_MIN_CHARS = 30


# ── Helpers ───────────────────────────────────────────────────────────────────

def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _shingles(text: str) -> List[str]:
    words = text.split()
    if len(words) < _SHINGLE_SIZE:
        return [text] if text else []
    return [" ".join(words[i: i + _SHINGLE_SIZE]) for i in range(len(words) - _SHINGLE_SIZE + 1)]


def _make_fingerprint(norm_text: str):
    """Crea un MinHash o None (usato come flag per Jaccard esatto)."""
    if not _MINHASH_AVAILABLE:
        return None
    mh = MinHash(num_perm=_NUM_PERM)
    for s in _shingles(norm_text):
        mh.update(s.encode("utf-8"))
    return mh


def _similarity(norm_a: str, norm_b: str, fp_a=None, fp_b=None) -> float:
    if _MINHASH_AVAILABLE and fp_a is not None and fp_b is not None:
        return fp_a.jaccard(fp_b)
    # Jaccard esatto su set di shingle
    sa: Set[str] = set(_shingles(norm_a))
    sb: Set[str] = set(_shingles(norm_b))
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


# ── Intra-chunk ───────────────────────────────────────────────────────────────

def clean_intra(text: str) -> Tuple[str, int]:
    """
    Rimuove paragrafi ripetuti all'interno di un singolo testo.

    Returns:
        (testo_pulito, n_blocchi_rimossi)
    """
    blocks = re.split(r"\n{2,}", text)
    if len(blocks) < 2:
        return text, 0

    kept: List[str] = []
    kept_norms: List[str] = []
    kept_fps: List = []
    removed = 0

    for block in blocks:
        stripped = block.strip()

        if len(stripped) < _INTRA_MIN_CHARS:
            kept.append(block)
            continue

        norm = _normalize(stripped)
        fp = _make_fingerprint(norm)

        is_dup = any(
            _similarity(norm, kept_norms[j], fp, kept_fps[j]) >= _INTRA_SIMILARITY
            for j in range(len(kept_norms))
        )

        if is_dup:
            removed += 1
            logger.debug(f"  [INTRA-DEDUP] rimosso: {stripped[:80]!r}")
        else:
            kept.append(block)
            kept_norms.append(norm)
            kept_fps.append(fp)

    if removed == 0:
        return text, 0

    return "\n\n".join(kept), removed


# ══════════════════════════════════════════════════════════════════════════════

class ChunkDeduplicator:
    """
    Deduplicatore di chunk per singolo documento.

    Stateless tra documenti: può essere istanziato una sola volta
    e riutilizzato per più file senza side-effect.

    Args:
        threshold: Soglia Jaccard inter-chunk. Default 0.72.
    """

    def __init__(self, threshold: float = 0.72):
        self.threshold = threshold

    def run(self, chunks: List[Tuple[str, str]]) -> Tuple[List[Tuple[str, str]], int, int]:
        """
        Esegue dedup intra-chunk e inter-chunk sull'intera lista.

        Ordine:
          1. clean_intra()   su ogni chunk  (rimuove blocchi ripetuti interni)
          2. deduplicate()   sull'intera lista (rimuove chunk near-duplicate)

        Returns:
            (chunks_puliti, n_blocchi_intra_rimossi, n_chunk_inter_rimossi)
        """
        if not chunks:
            return chunks, 0, 0

        # ── Fase 1: pulizia intra-chunk ───────────────────────────────────────
        cleaned: List[Tuple[str, str]] = []
        total_intra = 0
        for heading, text in chunks:
            clean_text, n = clean_intra(text)
            cleaned.append((heading, clean_text))
            total_intra += n

        # ── Fase 2: dedup inter-chunk ─────────────────────────────────────────
        deduped, total_inter = self._deduplicate(cleaned)

        return deduped, total_intra, total_inter

    # ── helpers ───────────────────────────────────────────────────────────────

    def _deduplicate(
        self, chunks: List[Tuple[str, str]]
    ) -> Tuple[List[Tuple[str, str]], int]:
        if len(chunks) < 2:
            return chunks, 0

        fingerprints = []
        norms = []
        for _, text in chunks:
            norm = _normalize(text)
            norms.append(norm)
            fingerprints.append(_make_fingerprint(norm))

        kept_indices: List[int] = []
        removed = 0

        for i in range(len(chunks)):
            is_dup = False
            for j in kept_indices:
                sim = _similarity(norms[i], norms[j], fingerprints[i], fingerprints[j])
                if sim >= self.threshold:
                    logger.debug(
                        f"  [INTER-DEDUP] chunk {i} ≈ chunk {j} "
                        f"(sim={sim:.2f}) — scartato"
                    )
                    is_dup = True
                    removed += 1
                    break
            if not is_dup:
                kept_indices.append(i)

        return [chunks[i] for i in kept_indices], removed