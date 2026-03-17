"""
deduplicator.py — Deduplicazione a livello documento e a livello chunk.

Contiene due classi con responsabilità distinte:

  Deduplicator       — Sub-step 2.2: dedup cross-documento (in-memory per run).
                       Strategie: SHA-256 esatto + MinHash/LSH near-duplicate.
                       Deve essere eseguita PRIMA del chunking, sul testo normalizzato.

  ChunkDeduplicator  — Sub-step 2.5b: dedup post-chunking per singolo documento.
                       1. Intra-chunk: rimuove paragrafi ripetuti dentro un chunk.
                       2. Inter-chunk: rimuove chunk near-duplicate nello stesso doc.
                       Stateless tra documenti: può essere riutilizzato senza reset.

NOTA ATOMICITÀ (Deduplicator):
  check_and_register() esegue is_duplicate() + register() atomicamente.
  Deve essere chiamato sotto un asyncio.Lock() esterno in contesti paralleli.
"""

import hashlib
import logging
import re
from typing import Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)

try:
    from datasketch import MinHash, MinHashLSH
    _MINHASH_AVAILABLE = True
except ImportError:
    _MINHASH_AVAILABLE = False
    logger.warning(
        "datasketch non installato: MinHash/LSH disabilitato. "
        "Installa con: pip install datasketch"
    )


# ══════════════════════════════════════════════════════════════════════════════
# Helpers condivisi
# ══════════════════════════════════════════════════════════════════════════════

def _normalize_text(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _shingles(text: str, size: int = 4) -> List[str]:
    words = text.split()
    if len(words) < size:
        return [text] if text else []
    return [" ".join(words[i: i + size]) for i in range(len(words) - size + 1)]


# ══════════════════════════════════════════════════════════════════════════════
# Deduplicator — livello documento
# ══════════════════════════════════════════════════════════════════════════════

class Deduplicator:
    """
    Deduplicatore in-memory per un singolo sito / run.

    Uso corretto (atomico in contesto async):
        dedup = Deduplicator()
        async with dedup_lock:
            is_dup, reason = dedup.check_and_register(text, doc_id="page.md")
    """

    _SHINGLE_SIZE = 5

    def __init__(self, threshold: float = 0.85, num_perm: int = 128):
        self.threshold = threshold
        self.num_perm  = num_perm

        self._exact_hashes: Dict[str, str] = {}  # sha256 → doc_id
        self._registered: Set[str] = set()

        self._lsh: Optional["MinHashLSH"] = None
        if _MINHASH_AVAILABLE:
            self._lsh = MinHashLSH(threshold=self.threshold, num_perm=self.num_perm)

    # ── API atomica (raccomandata in contesti paralleli) ──────────────────────

    def check_and_register(self, text: str, doc_id: str) -> Tuple[bool, str]:
        """
        Controlla se il documento è un duplicato e, se non lo è, lo registra.
        Deve essere chiamato sotto lock esterno per garantire l'atomicità.

        Returns:
            (True, motivo) se duplicato — il documento NON viene registrato.
            (False, "")    se nuovo    — il documento VIENE registrato.
        """
        is_dup, reason = self.is_duplicate(text, doc_id)
        if not is_dup:
            self.register(text, doc_id)
        return is_dup, reason

    # ── API pubblica ──────────────────────────────────────────────────────────

    def is_duplicate(self, text: str, doc_id: str) -> Tuple[bool, str]:
        clean = _normalize_text(text)

        h = self._sha256(clean)
        if h in self._exact_hashes:
            original = self._exact_hashes[h]
            logger.debug(f"[DEDUP] Esatto: {doc_id} == {original}")
            return True, f"exact_duplicate_of:{original}"

        if self._lsh is not None:
            mh = self._minhash(clean)
            results = self._lsh.query(mh)
            if results:
                original = results[0]
                logger.debug(f"[DEDUP] Near-dup: {doc_id} ≈ {original}")
                return True, f"near_duplicate_of:{original}"

        return False, ""

    def register(self, text: str, doc_id: str) -> None:
        if doc_id in self._registered:
            return
        clean = _normalize_text(text)

        self._exact_hashes[self._sha256(clean)] = doc_id

        if self._lsh is not None:
            key = doc_id.replace(" ", "_")
            try:
                self._lsh.insert(key, self._minhash(clean))
            except ValueError:
                pass  # chiave già presente

        self._registered.add(doc_id)

    def content_hash(self, text: str) -> str:
        """SHA-256 del testo normalizzato (usato come metadato del documento)."""
        return self._sha256(_normalize_text(text))

    # ── helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _sha256(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _minhash(self, text: str) -> "MinHash":
        mh = MinHash(num_perm=self.num_perm)
        for s in _shingles(text, self._SHINGLE_SIZE):
            mh.update(s.encode("utf-8"))
        return mh


# ══════════════════════════════════════════════════════════════════════════════
# ChunkDeduplicator — livello chunk (post-chunking, per singolo documento)
# ══════════════════════════════════════════════════════════════════════════════

_INTRA_SIMILARITY = 0.85   # soglia per la pulizia intra-chunk
_INTRA_MIN_CHARS  = 30     # lunghezza minima blocco candidato alla dedup intra
_NUM_PERM         = 64


def _make_fingerprint(norm_text: str) -> Optional["MinHash"]:
    if not _MINHASH_AVAILABLE:
        return None
    mh = MinHash(num_perm=_NUM_PERM)
    for s in _shingles(norm_text):
        mh.update(s.encode("utf-8"))
    return mh


def _jaccard_similarity(norm_a: str, norm_b: str, fp_a=None, fp_b=None) -> float:
    if _MINHASH_AVAILABLE and fp_a is not None and fp_b is not None:
        return fp_a.jaccard(fp_b)
    sa: Set[str] = set(_shingles(norm_a))
    sb: Set[str] = set(_shingles(norm_b))
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _clean_intra(text: str) -> Tuple[str, int]:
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

        norm = _normalize_text(stripped)
        fp   = _make_fingerprint(norm)

        is_dup = any(
            _jaccard_similarity(norm, kept_norms[j], fp, kept_fps[j]) >= _INTRA_SIMILARITY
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


class ChunkDeduplicator:
    """
    Deduplicatore di chunk per singolo documento.

    Stateless tra documenti: può essere istanziato una sola volta
    e riutilizzato per più file senza side-effect.

    Ordine:
      1. clean_intra() su ogni chunk (rimuove blocchi ripetuti interni)
      2. _deduplicate() sull'intera lista (rimuove chunk near-duplicate)
    """

    def __init__(self, threshold: float = 0.72):
        self.threshold = threshold

    def run(
        self, chunks: List[Tuple[str, str]]
    ) -> Tuple[List[Tuple[str, str]], int, int]:
        """
        Returns:
            (chunks_puliti, n_blocchi_intra_rimossi, n_chunk_inter_rimossi)
        """
        if not chunks:
            return chunks, 0, 0

        # Fase 1: pulizia intra-chunk
        cleaned: List[Tuple[str, str]] = []
        total_intra = 0
        for heading, text in chunks:
            clean_text, n = _clean_intra(text)
            cleaned.append((heading, clean_text))
            total_intra += n

        # Fase 2: dedup inter-chunk
        deduped, total_inter = self._deduplicate(cleaned)

        return deduped, total_intra, total_inter

    def _deduplicate(
        self, chunks: List[Tuple[str, str]]
    ) -> Tuple[List[Tuple[str, str]], int]:
        if len(chunks) < 2:
            return chunks, 0

        norms        = [_normalize_text(text) for _, text in chunks]
        fingerprints = [_make_fingerprint(n) for n in norms]

        kept_indices: List[int] = []
        removed = 0

        for i in range(len(chunks)):
            is_dup = False
            for j in kept_indices:
                sim = _jaccard_similarity(norms[i], norms[j], fingerprints[i], fingerprints[j])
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