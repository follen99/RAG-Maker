"""
extractor.py — Orchestratore Step 2: Extraction & Cleaning.

Sub-step in sequenza per ogni file .md prodotto da step1:

  2.1  Normalizer         — UTF-8, unicode NFC, whitespace, caratteri tipografici
  2.2  Deduplicator       — SHA-256 esatto + MinHash/LSH (in-memory, intra-sito)
  2.3  LLMExtractor       — Pulizia boilerplate LLM + metadati deterministici
  2.4  LanguageFilter     — Lingua sito pre-impostata o auto-rilevata;
                            parti EN in sito IT vengono conservate
  2.5  SemanticChunker    — Split su heading/paragrafi, fallback token-based
  2.6  MetadataEnricher   — Iniezione metadati nei chunk + manifest.json

Output:
  data/processed/<sito>/chunks/       — Un .md per chunk con YAML header
  data/processed/<sito>/manifest.json — Indice filtrabile per retrieval
"""

import asyncio
import logging
import os

from config import (
    DEDUP_EXACT_HASH,
    DEDUP_MINHASH_ENABLED,
    DEDUP_MINHASH_THRESHOLD,
    DEDUP_MINHASH_NUM_PERM,
    LANG_FILTER_ENABLED,
    LANG_FILTER_MIN_CONFIDENCE,
    LANG_FILTER_MAX_SECONDARY,
    MIN_TOKENS,
    PROCESSED_DIR,
    RAW_DIR,
)
from utils import get_site_name

from .deduplicator import Deduplicator
from .language_filter import LanguageFilter
from .llm_extractor import LLMExtractor
from .metadata_enricher import MetadataEnricher
from .normalizer import Normalizer
from .semantic_chunker import chunk_document
from .token_utils import count_tokens

logger = logging.getLogger(__name__)


def _build_language_filter(enabled: bool) -> "LanguageFilter | None":
    """
    Costruisce il LanguageFilter con le impostazioni appropriate per un sito
    principalmente italiano con possibili parti in inglese.

    La lingua del sito può essere pre-impostata via LANG_SITE_LANGUAGE nel .env,
    altrimenti viene auto-rilevata dai primi documenti.
    """
    if not enabled:
        return None

    import os
    site_lang = os.getenv("LANG_SITE_LANGUAGE") or None  # es. "it"

    # Lingue secondarie accettate come contenuto legittimo a livello paragrafo.
    # "en" è sempre incluso perché documentazione tecnica e citazioni in inglese
    # sono comuni anche in siti prevalentemente italiani.
    raw_secondary = os.getenv("LANG_ACCEPTED_SECONDARY", "en")
    accepted = {l.strip() for l in raw_secondary.split(",") if l.strip()}

    return LanguageFilter(
        site_language=site_lang,
        accepted_secondary=accepted,
        min_confidence=LANG_FILTER_MIN_CONFIDENCE,
    )


class ExtractionStep:
    """
    Step 2 della pipeline RAG.
    Ogni istanza gestisce un singolo sito.
    """

    def __init__(self, sitemap_url: str):
        self.site_name  = get_site_name(sitemap_url)
        self.input_dir  = os.path.join(RAW_DIR,       self.site_name)
        self.output_dir = os.path.join(PROCESSED_DIR, self.site_name)
        os.makedirs(self.output_dir, exist_ok=True)

        self._normalizer    = Normalizer()
        self._deduplicator  = Deduplicator(
            threshold=DEDUP_MINHASH_THRESHOLD,
            num_perm=DEDUP_MINHASH_NUM_PERM,
            exact_enabled=DEDUP_EXACT_HASH,
            minhash_enabled=DEDUP_MINHASH_ENABLED,
        )
        self._llm_extractor = LLMExtractor()
        self._lang_filter   = _build_language_filter(LANG_FILTER_ENABLED)
        self._enricher      = MetadataEnricher(self.output_dir)

    # ── Entry point ──────────────────────────────────────────────────────────

    async def run(self) -> None:
        logger.info("=" * 60)
        logger.info(f"STEP 2: EXTRACTION & CLEANING [{self.site_name}]")
        logger.info("=" * 60)

        if not os.path.exists(self.input_dir):
            logger.error(f"Directory non trovata: {self.input_dir}")
            return

        files = sorted(f for f in os.listdir(self.input_dir) if f.endswith(".md"))
        if not files:
            logger.warning("Nessun file .md trovato.")
            return

        logger.info(f"File trovati: {len(files)}")
        counts = {"processed": 0, "skipped": 0, "filtered": 0, "error": 0}

        for filename in files:
            outcome = await self._process_file(filename)
            counts[outcome] = counts.get(outcome, 0) + 1

        logger.info("=" * 60)
        logger.info(
            f"Completato | "
            f"processati={counts['processed']} "
            f"skip={counts['skipped']} "
            f"filtrati={counts['filtered']} "
            f"errori={counts['error']}"
        )
        logger.info("=" * 60)

    # ── Processing per file ──────────────────────────────────────────────────

    async def _process_file(self, filename: str) -> str:
        input_path = os.path.join(self.input_dir, filename)

        if self._already_processed(filename):
            logger.info(f"[SKIP] {filename}")
            return "skipped"

        logger.info(f"\nProcessing: {filename}")

        try:
            with open(input_path, "r", encoding="utf-8") as fh:
                raw_content = fh.read()

            # ── 2.1 Normalizzazione ──────────────────────────────────────────
            source_url, normalized = self._normalizer.normalize(raw_content)
            if not normalized.strip() or count_tokens(normalized) < MIN_TOKENS:
                logger.info(f"  [SKIP] {filename} — vuoto o troppo corto")
                return "filtered"
            logger.info("  [2.1] Normalizzato")

            # ── 2.2 Deduplicazione ───────────────────────────────────────────
            is_dup, dup_reason = self._deduplicator.is_duplicate(normalized, filename)
            if is_dup:
                logger.info(f"  [DEDUP] {filename} — {dup_reason}")
                return "filtered"
            content_hash = self._deduplicator.content_hash(normalized)
            logger.info("  [2.2] Deduplicazione OK")

            # ── 2.3 LLM: pulizia + metadati deterministici ──────────────────
            logger.info("  [2.3] Pulizia LLM...")
            cleaned_text, metadata = await self._llm_extractor.process(
                normalized, filename, source_url
            )
            if not cleaned_text.strip():
                logger.info(f"  [EMPTY] {filename} dopo pulizia LLM")
                return "filtered"

            metadata.content_hash = content_hash
            metadata.char_count   = len(cleaned_text)
            metadata.token_count  = count_tokens(cleaned_text)
            logger.info(
                f"  [2.3] Pulito | titolo='{metadata.title}' "
                f"tipo={metadata.doc_type} data={metadata.date or '—'}"
            )

            # ── 2.4 Filtro lingua ────────────────────────────────────────────
            if self._lang_filter is not None:
                lang, conf = self._lang_filter.detect(cleaned_text)
                if not metadata.language:
                    metadata.language = lang

                should_drop, lang_reason = self._lang_filter.should_filter(
                    cleaned_text, lang, conf
                )
                if should_drop:
                    logger.info(f"  [LANG] {filename} scartato — {lang_reason}")
                    return "filtered"

                cleaned_text = self._lang_filter.filter_paragraphs(cleaned_text)
                logger.info(f"  [2.4] Lingua: {lang} (conf={conf:.2f})")

            # ── 2.5 Chunking semantico ───────────────────────────────────────
            raw_chunks = chunk_document(cleaned_text)
            logger.info(f"  [2.5] {len(raw_chunks)} chunk")

            # ── 2.6 Arricchimento e salvataggio ─────────────────────────────
            semantic_chunks = self._enricher.enrich(raw_chunks, metadata)
            self._enricher.save_chunks(semantic_chunks)
            logger.info(f"  [2.6] Salvati + manifest aggiornato")

            self._deduplicator.register(normalized, filename)

            logger.info(f"  [DONE] {filename}")
            await asyncio.sleep(0.3)
            return "processed"

        except Exception as exc:
            logger.error(f"[FAILED] {filename}: {exc}", exc_info=True)
            if "Connection refused" in str(exc):
                await asyncio.sleep(10)
            return "error"

    def _already_processed(self, filename: str) -> bool:
        chunks_dir = os.path.join(self.output_dir, "chunks")
        if not os.path.exists(chunks_dir):
            return False
        prefix = filename.replace(".md", "") + "__chunk_"
        return any(f.startswith(prefix) for f in os.listdir(chunks_dir))