"""
chunk_deduplicator.py — Sub-step 2.5b: Deduplicazione chunk post-chunking.

Rimuove chunk near-duplicate *all'interno dello stesso documento* prima che
vengano arricchiti e salvati. Gestisce due classi di problemi distinti:

  1. INTRA-CHUNK — blocchi ripetuti dentro lo stesso chunk (clean_intra):
     Tipicamente allucinazioni LLM su PDF che ripetono lo stesso paragrafo
     decine di volte. Opera sui singoli blocchi (paragrafi) del testo.
     Soglia fissa: _INTRA_BLOCK_SIMILARITY = 0.85 (solo ripetizioni quasi-esatte).

  2. INTER-CHUNK — chunk quasi-identici nello stesso documento (deduplicate):
     Sezioni con boilerplate comune, o chunk prodotti da testo già ripetuto
     che ha superato la pulizia intra. Soglia configurabile (default 0.72).

Ordine di esecuzione in extractor._sub_chunk_dedup:
    per ogni chunk → clean_intra() → poi deduplicate() sull'intera lista

Strategia: MinHash Jaccard su shingle di 4 parole.
Fallback a Jaccard esatto se datasketch non è installato.

Hardware-aware: CPU-only, O(n²) su n chunk per documento (tipic. 5-30).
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

# Soglia per la pulizia intra-chunk (blocchi ripetuti nello stesso chunk).
# Fissa e più alta della soglia inter: vogliamo solo ripetizioni quasi-esatte.
_INTRA_BLOCK_SIMILARITY = 0.85

# Lunghezza minima di un blocco (caratteri) per essere candidato alla dedup intra.
# Blocchi troppo corti (titoli, label) vengono sempre conservati.
_INTRA_MIN_BLOCK_CHARS = 30


# ── Helpers condivisi ─────────────────────────────────────────────────────────

def _normalize(text: str) -> str:
    """Normalizzazione leggera: lowercase, rimozione punteggiatura, whitespace."""
    text = text.lower()
    text = re.sub(r"[^\w\s]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _shingles(text: str, size: int = _SHINGLE_SIZE) -> List[str]:
    words = text.split()
    if len(words) < size:
        return [text]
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


def _jaccard(norm_a: str, norm_b: str, fp_a=None, fp_b=None) -> float:
    """Calcola similarità usando MinHash se disponibile, altrimenti Jaccard esatto."""
    if _MINHASH_AVAILABLE and fp_a is not None and fp_b is not None:
        return fp_a.jaccard(fp_b)
    return _jaccard_exact(norm_a, norm_b)


# ── Intra-chunk: pulizia blocchi ripetuti ─────────────────────────────────────

def _split_into_blocks(text: str) -> List[str]:
    """
    Divide il testo in blocchi logici (separati da riga vuota).
    Blocchi sotto _INTRA_MIN_BLOCK_CHARS vengono ignorati dalla dedup
    ma conservati nell'output.
    """
    return re.split(r"\n{2,}", text)


def _clean_intra(text: str) -> Tuple[str, int]:
    """
    Rimuove blocchi ripetuti all'interno di un singolo testo.

    Ogni blocco viene confrontato con tutti i blocchi già accettati.
    Se la similarità supera _INTRA_BLOCK_SIMILARITY, viene scartato.
    Blocchi troppo corti vengono sempre conservati senza confronto.

    Returns:
        (testo_pulito, n_blocchi_rimossi)
    """
    blocks = _split_into_blocks(text)
    if len(blocks) < 2:
        return text, 0

    kept: List[str] = []
    kept_norms: List[str] = []
    kept_fps: List = []
    removed = 0

    for block in blocks:
        stripped = block.strip()

        # Blocchi corti: conserva sempre senza confronto
        if len(stripped) < _INTRA_MIN_BLOCK_CHARS:
            kept.append(block)
            continue

        norm = _normalize(stripped)
        fp   = _minhash_for(norm) if _MINHASH_AVAILABLE else None

        is_dup = any(
            _jaccard(norm, kept_norms[j], fp, kept_fps[j]) >= _INTRA_BLOCK_SIMILARITY
            for j in range(len(kept_norms))
        )

        if is_dup:
            removed += 1
            logger.debug(f"    [INTRA-DEDUP] blocco rimosso: {stripped[:80]!r}")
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

    Istanziato una sola volta in ExtractionStep e riutilizzato per ogni file
    (stateless: non mantiene stato tra documenti diversi).

    Args:
        threshold: Soglia Jaccard inter-chunk. Default 0.72.
    """

    def __init__(self, threshold: float = 0.72):
        self.threshold = threshold

    # ── API pubblica ──────────────────────────────────────────────────────────

    def clean_intra(self, text: str) -> Tuple[str, int]:
        """
        Rimuove blocchi ripetuti all'interno di un singolo testo di chunk.

        Chiamare su ogni chunk PRIMA di deduplicate() — così la dedup inter
        opera su testi già puliti, aumentando la precisione.

        Returns:
            (testo_pulito, n_blocchi_rimossi)
        """
        return _clean_intra(text)

    def deduplicate(
        self, chunks: List[Tuple[str, str]]
    ) -> Tuple[List[Tuple[str, str]], int]:
        """
        Rimuove chunk near-duplicate dalla lista (inter-chunk).

        Il primo chunk di una coppia near-dup viene conservato;
        il secondo scartato.

        Args:
            chunks: Lista di (heading, text) prodotta dal chunker.

        Returns:
            (chunks_unici, n_rimossi)
        """
        if len(chunks) < 2:
            return chunks, 0

        fingerprints = []
        for _, text in chunks:
            norm = _normalize(text)
            fingerprints.append(_minhash_for(norm) if _MINHASH_AVAILABLE else norm)

        kept_indices: List[int] = []
        removed = 0

        for i in range(len(chunks)):
            is_dup = False
            for j in kept_indices:
                sim = self._similarity(fingerprints[i], fingerprints[j], chunks[i][1], chunks[j][1])
                if sim >= self.threshold:
                    logger.debug(
                        f"    [INTER-DEDUP] chunk {i} ≈ chunk {j} "
                        f"(sim={sim:.2f}) — scartato"
                    )
                    is_dup = True
                    removed += 1
                    break
            if not is_dup:
                kept_indices.append(i)

        return [chunks[i] for i in kept_indices], removed

    def deduplicate_with_indices(
        self, chunks: List[Tuple[str, str]]
    ) -> Tuple[List[Tuple[str, str]], List[int], List[int]]:
        """
        Come deduplicate(), ma restituisce anche gli indici originali.
        Usato da run_chunk_dedup_only per correlare chunk con entità nel DB.

        Returns:
            (chunks_unici, kept_indices, removed_indices)
        """
        if len(chunks) < 2:
            return chunks, list(range(len(chunks))), []

        fingerprints = []
        for _, text in chunks:
            norm = _normalize(text)
            fingerprints.append(_minhash_for(norm) if _MINHASH_AVAILABLE else norm)

        kept_indices: List[int] = []
        removed_indices: List[int] = []

        for i in range(len(chunks)):
            is_dup = False
            for j in kept_indices:
                sim = self._similarity(fingerprints[i], fingerprints[j], chunks[i][1], chunks[j][1])
                if sim >= self.threshold:
                    logger.debug(
                        f"    [INTER-DEDUP] chunk {i} ≈ chunk {j} (sim={sim:.2f}) — rimosso"
                    )
                    is_dup = True
                    removed_indices.append(i)
                    break
            if not is_dup:
                kept_indices.append(i)

        return [chunks[i] for i in kept_indices], kept_indices, removed_indices

    # ── helpers ───────────────────────────────────────────────────────────────

    def _similarity(self, fp_a, fp_b, text_a: str, text_b: str) -> float:
        if _MINHASH_AVAILABLE:
            return fp_a.jaccard(fp_b)
        return _jaccard_exact(_normalize(text_a), _normalize(text_b))