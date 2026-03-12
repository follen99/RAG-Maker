"""
deduplicator.py — Sub-step 2.2: Deduplicazione documenti intra-sito.

Scenario target: stesso sito, stesso run — una notizia pubblicata in più
categorie, o pagine con contenuto quasi identico (es. versione stampabile).

Strategie (sempre attive quando il sub-step è abilitato):
  1. Hash esatto (SHA-256): documenti identici al 100%.
  2. MinHash + LSH (Jaccard su shingle di 5 parole): near-duplicates.
     Se datasketch non è installato, MinHash viene disabilitato con un warning
     e solo l'hash esatto rimane attivo.

Lo stato è in-memory per la durata dello step. Non viene persistito su
disco perché la deduplicazione cross-run non è un requisito.

NOTA ATOMICITÀ (fix v2):
  check_and_register() esegue is_duplicate() + register() sotto un singolo
  lock esterno. Il chiamante (extractor._sub_deduplicate) deve usare
  *esclusivamente* questo metodo e NON chiamare is_duplicate/register
  separatamente con lock distinti — altrimenti due file paralleli quasi-identici
  possono passare entrambi il check prima che uno venga registrato.
"""

import hashlib
import logging
import re
from typing import Dict, Optional, Set, Tuple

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


class Deduplicator:
    """
    Deduplicatore in-memory per un singolo sito / run.

    Uso corretto (atomico):
        dedup = Deduplicator()
        async with dedup_lock:
            is_dup, reason = dedup.check_and_register(text, doc_id="page.md")

    Uso legacy (NON atomico, deprecato):
        is_dup, reason = dedup.is_duplicate(text, doc_id)
        # ← RACE CONDITION se usato in contesto parallelo senza lock esterno
        dedup.register(text, doc_id)
    """

    def __init__(
        self,
        threshold: float = 0.85,
        num_perm: int = 128,
    ):
        self.threshold = threshold
        self.num_perm = num_perm

        # sha256 → doc_id
        self._exact_hashes: Dict[str, str] = {}

        self._lsh: Optional["MinHashLSH"] = None
        if _MINHASH_AVAILABLE:
            self._lsh = MinHashLSH(threshold=self.threshold, num_perm=self.num_perm)

        self._registered: Set[str] = set()

    # ── API atomica (RACCOMANDATA in contesti paralleli) ─────────────────────

    def check_and_register(self, text: str, doc_id: str) -> Tuple[bool, str]:
        """
        Controlla se il documento è un duplicato E, se non lo è, lo registra
        atomicamente.

        Deve essere chiamato sotto il lock esterno (dedup_lock) per garantire
        che check e register siano un'operazione indivisibile in contesti async.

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
        """
        Controlla se il testo è duplicato.

        Returns:
            (True, motivo) se duplicato, (False, "") altrimenti.

        ATTENZIONE: non registra il documento. In contesti paralleli usare
        check_and_register() sotto lock esterno.
        """
        clean = self._normalize(text)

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
        """
        Registra il documento nel fingerprint store.

        ATTENZIONE: in contesti paralleli usare check_and_register() sotto
        lock esterno per evitare race condition.
        """
        if doc_id in self._registered:
            return
        clean = self._normalize(text)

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
        return self._sha256(self._normalize(text))

    # ── helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _normalize(text: str) -> str:
        text = text.lower()
        text = re.sub(r"[^\w\s]", "", text)
        return re.sub(r"\s+", " ", text).strip()

    @staticmethod
    def _sha256(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _minhash(self, text: str) -> "MinHash":
        mh = MinHash(num_perm=self.num_perm)
        words = text.split()
        shingles = {" ".join(words[i: i + 5]) for i in range(max(1, len(words) - 4))}
        for s in shingles:
            mh.update(s.encode("utf-8"))
        return mh