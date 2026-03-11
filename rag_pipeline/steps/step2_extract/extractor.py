"""
extractor.py — Orchestratore Step 2: Extraction & Cleaning.

Sub-step per file .md (da Crawl4AI):
  2.1  Normalizer         — UTF-8, unicode NFC, whitespace, caratteri tipografici
  2.2  Deduplicator       — SHA-256 esatto + MinHash/LSH (in-memory, intra-sito)
  2.3  LLMExtractor       — Pulizia boilerplate LLM + metadati deterministici
  2.4  LanguageFilter     — Lingua sito pre-impostata o auto-rilevata
  2.5  SemanticChunker    — Split su heading/paragrafi, fallback token-based
  2.6  MetadataEnricher   — Iniezione metadati nei chunk + manifest.json

Sub-step per file .pdf (scaricati da Crawl4AI):
  2.3b PdfLLMExtractor    — Rendering PNG + estrazione LLM vision + metadati
  2.5  SemanticChunker    — identico al path .md
  2.6  MetadataEnricher   — identico al path .md; chunk_id contiene il
                            prefisso ``PDF__`` per tracciabilità sull'origine

Funzionalità aggiuntive:
  • PipelineRegistry   — Database SQLite (pipeline.db) condiviso con Step 3;
                         checkpoint atomico dopo ogni file; tracking incrementale
                         per saltare file già processati.
  • overwrite mode     — Se True, azzera il registro e ri-processa tutto.

Ottimizzazioni v2:
  • Parallelismo inter-documento via asyncio.Semaphore (MAX_PARALLEL_FILES).
  • LM Studio health-check eseguito una sola volta prima del loop.
  • Deduplicatore protetto da asyncio.Lock per evitare race conditions.
  • asyncio.sleep di cortesia rimossi/ridotti.

Output:
  data/processed/<sito>/chunks/              — Un .md per chunk con YAML header
  data/processed/<sito>/pipeline.db          — Registro SQLite (sostituisce
                                               manifest.json + processing_registry.json)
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
    OVERWRITE_EXISTING,
    PDF_EXTRACTION_ENABLED,
    PROCESSED_DIR,
    RAW_DIR,
    MAX_PARALLEL_FILES,   # <-- nuovo parametro di config (default 3)
)
from utils import get_site_name

from .deduplicator import Deduplicator
from .language_filter import LanguageFilter
from .llm_client import build_agent, check_lm_studio_status
from .llm_extractor import LLMExtractor
from .metadata_enricher import MetadataEnricher
from .normalizer import Normalizer
from .pdf_extractor import PdfLLMExtractor, check_pdf_deps
from .processing_registry import ProcessingRegistry  # shim → PipelineRegistry
from .semantic_chunker import chunk_document
from .token_utils import count_tokens

logger = logging.getLogger(__name__)

# Estensioni gestite da questo step
_MD_EXT  = ".md"
_PDF_EXT = ".pdf"


def _build_language_filter(enabled: bool) -> "LanguageFilter | None":
    """
    Costruisce il LanguageFilter con le impostazioni appropriate per un sito
    principalmente italiano con possibili parti in inglese.
    """
    if not enabled:
        return None

    site_lang = os.getenv("LANG_SITE_LANGUAGE") or None

    raw_secondary = os.getenv("LANG_ACCEPTED_SECONDARY", "en")
    accepted = {lang.strip() for lang in raw_secondary.split(",") if lang.strip()}

    return LanguageFilter(
        site_language=site_lang,
        accepted_secondary=accepted,
        min_confidence=LANG_FILTER_MIN_CONFIDENCE,
    )


class ExtractionStep:
    """
    Step 2 della pipeline RAG.
    Ogni istanza gestisce un singolo sito.
    Elabora sia file .md (output di Crawl4AI) che .pdf (allegati scaricati).

    Il processing avviene in parallelo su MAX_PARALLEL_FILES file alla volta
    tramite asyncio.Semaphore; il Deduplicator è protetto da asyncio.Lock.
    """

    def __init__(self, sitemap_url: str, overwrite: bool = OVERWRITE_EXISTING):
        self.site_name     = get_site_name(sitemap_url)
        self.input_dir     = os.path.join(RAW_DIR,       self.site_name)
        self.downloads_dir = os.path.join(self.input_dir, "downloads")
        self.output_dir    = os.path.join(PROCESSED_DIR, self.site_name)
        self.overwrite     = overwrite
        os.makedirs(self.output_dir, exist_ok=True)

        self._normalizer    = Normalizer()
        self._deduplicator  = Deduplicator(
            threshold=DEDUP_MINHASH_THRESHOLD,
            num_perm=DEDUP_MINHASH_NUM_PERM,
            exact_enabled=DEDUP_EXACT_HASH,
            minhash_enabled=DEDUP_MINHASH_ENABLED,
        )
        # Lock per proteggere il Deduplicator (non thread-safe) in contesto async
        self._dedup_lock    = asyncio.Lock()

        self._llm_extractor = LLMExtractor()
        self._pdf_extractor = PdfLLMExtractor()
        self._lang_filter   = _build_language_filter(LANG_FILTER_ENABLED)
        # Registry SQLite condiviso tra estrazione (step 2) ed embedding (step 3)
        self._registry      = ProcessingRegistry(self.site_name, self.output_dir)
        self._enricher      = MetadataEnricher(self.output_dir, self._registry)

        # Semaforo: limita le chiamate LLM concorrenti verso LM Studio
        _parallelism = max(1, getattr(__import__("config"), "MAX_PARALLEL_FILES", 3))
        self._semaphore = asyncio.Semaphore(_parallelism)

    # ── Entry point ──────────────────────────────────────────────────────────

    async def run(self) -> None:
        logger.info("=" * 60)
        logger.info(f"STEP 2: EXTRACTION & CLEANING [{self.site_name}]")
        logger.info("=" * 60)

        if not os.path.exists(self.input_dir):
            logger.error(f"Directory non trovata: {self.input_dir}")
            return

        # ── Overwrite: azzera il registro e ri-processa tutto ────────────────
        if self.overwrite:
            logger.info("[Registry] Modalità overwrite attiva — registro azzerato.")
            self._registry.clear()

        # ── Health-check LM Studio UNA SOLA VOLTA ───────────────────────────
        is_ready, msg = check_lm_studio_status()
        if not is_ready:
            logger.error(f"LM Studio non raggiungibile: {msg}. Aborting step 2.")
            return
        logger.info(f"[LM Studio] OK — {msg}")

        # ── Raccolta file ────────────────────────────────────────────────────
        all_files = sorted(os.listdir(self.input_dir))
        md_files  = [f for f in all_files if f.endswith(_MD_EXT)]

        # I PDF vengono scaricati da step1 nella sotto-cartella downloads/
        if PDF_EXTRACTION_ENABLED and os.path.isdir(self.downloads_dir):
            pdf_files = sorted(f for f in os.listdir(self.downloads_dir) if f.endswith(_PDF_EXT))
        else:
            pdf_files = []

        if not md_files and not pdf_files:
            logger.warning(
                f"Nessun file .md in {self.input_dir} "
                f"e nessun .pdf in {self.downloads_dir}"
            )
            return

        logger.info(
            f"File trovati: {len(md_files)} .md  |  {len(pdf_files)} .pdf"
            + (" (PDF disabilitati o downloads/ assente)" if not pdf_files and PDF_EXTRACTION_ENABLED else "")
        )

        # Controllo dipendenze PDF una sola volta
        if pdf_files:
            deps_ok, deps_msg = check_pdf_deps()
            if not deps_ok:
                logger.warning(f"[PDF] Estrazione PDF saltata — {deps_msg}")
                pdf_files = []

        # Statistiche registro
        reg_stats = self._registry.stats()
        if any(reg_stats.values()):
            logger.info(
                f"[Registry] Già nel registro — "
                f"ok={reg_stats['ok']}  "
                f"filtrati={reg_stats['filtered']}  "
                f"errori={reg_stats['error']}"
            )

        # ── Elaborazione parallela .md ───────────────────────────────────────
        md_tasks = [self._process_md_file(f) for f in md_files]
        md_results = await asyncio.gather(*md_tasks, return_exceptions=True)

        # ── Elaborazione parallela .pdf ──────────────────────────────────────
        pdf_tasks = [self._process_pdf_file(f) for f in pdf_files]
        pdf_results = await asyncio.gather(*pdf_tasks, return_exceptions=True)

        # ── Conteggio risultati ──────────────────────────────────────────────
        counts = {"processed": 0, "skipped": 0, "filtered": 0, "error": 0}
        for outcome in list(md_results) + list(pdf_results):
            if isinstance(outcome, Exception):
                counts["error"] += 1
            else:
                counts[outcome] = counts.get(outcome, 0) + 1

        logger.info("=" * 60)
        logger.info(
            f"Completato | "
            f"processati={counts['processed']}  "
            f"skip={counts['skipped']}  "
            f"filtrati={counts['filtered']}  "
            f"errori={counts['error']}"
        )
        logger.info("=" * 60)

    # ── Pipeline per file .md ─────────────────────────────────────────────────

    async def _process_md_file(self, filename: str) -> str:
        """
        Elabora un singolo file .md attraverso i sub-step 2.1 – 2.6.
        L'accesso al semaforo limita la concorrenza verso LM Studio.
        """
        # Controllo fast-path PRIMA di acquisire il semaforo
        if self._registry.is_processed(filename):
            logger.info(f"[SKIP] {filename} (già nel registro)")
            return "skipped"

        async with self._semaphore:
            input_path = os.path.join(self.input_dir, filename)
            logger.info(f"\nProcessing .md: {filename}")

            try:
                with open(input_path, "r", encoding="utf-8") as fh:
                    raw_content = fh.read()

                # ── 2.1 Normalizzazione ──────────────────────────────────────────
                source_url, normalized = self._normalizer.normalize(raw_content)
                if not normalized.strip() or count_tokens(normalized) < MIN_TOKENS:
                    logger.info(f"  [SKIP] {filename} — vuoto o troppo corto")
                    self._registry.mark(filename, "filtered", source_type="web")
                    return "filtered"
                logger.info("  [2.1] Normalizzato")

                # ── 2.2 Deduplicazione (protetta da lock) ────────────────────────
                async with self._dedup_lock:
                    is_dup, dup_reason = self._deduplicator.is_duplicate(normalized, filename)
                if is_dup:
                    logger.info(f"  [DEDUP] {filename} — {dup_reason}")
                    self._registry.mark(filename, "filtered", source_type="web")
                    return "filtered"

                async with self._dedup_lock:
                    content_hash = self._deduplicator.content_hash(normalized)
                logger.info("  [2.2] Deduplicazione OK")

                # ── 2.3 LLM: pulizia + metadati deterministici ──────────────────
                logger.info("  [2.3] Pulizia LLM…")
                cleaned_text, metadata = await self._llm_extractor.process(
                    normalized, filename, source_url
                )
                if not cleaned_text.strip():
                    logger.info(f"  [EMPTY] {filename} dopo pulizia LLM")
                    self._registry.mark(filename, "filtered", source_type="web")
                    return "filtered"

                metadata.content_hash = content_hash
                metadata.char_count   = len(cleaned_text)
                metadata.token_count  = count_tokens(cleaned_text)
                metadata.source_type  = "web"
                logger.info(
                    f"  [2.3] Pulito | titolo='{metadata.title}' "
                    f"tipo={metadata.doc_type} data={metadata.date or '—'}"
                )

                # ── 2.4 Filtro lingua ────────────────────────────────────────────
                cleaned_text = self._apply_language_filter(filename, cleaned_text, metadata)
                if cleaned_text is None:
                    self._registry.mark(filename, "filtered", source_type="web")
                    return "filtered"

                # ── 2.5 Chunking semantico ───────────────────────────────────────
                raw_chunks = chunk_document(cleaned_text)
                logger.info(f"  [2.5] {len(raw_chunks)} chunk")

                # ── 2.6 Arricchimento e salvataggio ─────────────────────────────
                semantic_chunks = self._enricher.enrich(raw_chunks, metadata)
                self._enricher.save_chunks(semantic_chunks)
                logger.info("  [2.6] Salvati + manifest aggiornato")

                # Registra nel deduplicatore PRIMA di segnare nel registry
                async with self._dedup_lock:
                    self._deduplicator.register(normalized, filename)

                self._registry.mark(
                    filename, "ok",
                    chunks=len(semantic_chunks),
                    source_type="web",
                )

                logger.info(f"  [DONE] {filename}")
                return "processed"

            except Exception as exc:
                logger.error(f"[FAILED] {filename}: {exc}", exc_info=True)
                self._registry.mark(filename, "error", source_type="web")
                if "Connection refused" in str(exc):
                    await asyncio.sleep(5)
                return "error"

    # ── Pipeline per file .pdf ────────────────────────────────────────────────

    async def _process_pdf_file(self, filename: str) -> str:
        """
        Elabora un singolo file .pdf:
          2.3b PdfLLMExtractor → testo Markdown
          2.4  LanguageFilter  (opzionale)
          2.5  SemanticChunker
          2.6  MetadataEnricher

        Il source_file nei metadati è impostato a ``PDF__<stem>`` in modo
        che i chunk abbiano un ID che identifica inequivocabilmente l'origine PDF.
        """
        if self._registry.is_processed(filename):
            logger.info(f"[SKIP] {filename} (già nel registro)")
            return "skipped"

        async with self._semaphore:
            pdf_path = os.path.join(self.downloads_dir, filename)
            # Prefisso "PDF__" nel source_file → chunk_id = "PDF__docname__chunk_0000"
            tagged_name = f"PDF__{os.path.splitext(filename)[0]}"

            logger.info(f"\nProcessing .pdf: {filename}")

            try:
                # ── 2.3b LLM vision: rendering + estrazione Markdown ────────────
                logger.info("  [2.3b] Estrazione LLM vision…")
                extracted_text, metadata = await self._pdf_extractor.process(
                    pdf_path, tagged_name, source_url=""
                )

                if not extracted_text.strip():
                    logger.info(f"  [EMPTY] {filename} — nessun contenuto estratto")
                    self._registry.mark(filename, "filtered", source_type="pdf")
                    return "filtered"

                if count_tokens(extracted_text) < MIN_TOKENS:
                    logger.info(f"  [SKIP] {filename} — contenuto troppo breve")
                    self._registry.mark(filename, "filtered", source_type="pdf")
                    return "filtered"

                logger.info(
                    f"  [2.3b] Estratto | titolo='{metadata.title}' "
                    f"token={metadata.token_count}"
                )

                # ── 2.4 Filtro lingua (opzionale, stesso comportamento dei .md) ──
                extracted_text = self._apply_language_filter(filename, extracted_text, metadata)
                if extracted_text is None:
                    self._registry.mark(filename, "filtered", source_type="pdf")
                    return "filtered"

                # ── 2.5 Chunking semantico ───────────────────────────────────────
                raw_chunks = chunk_document(extracted_text)
                logger.info(f"  [2.5] {len(raw_chunks)} chunk")

                # ── 2.6 Arricchimento e salvataggio ─────────────────────────────
                semantic_chunks = self._enricher.enrich(raw_chunks, metadata)
                self._enricher.save_chunks(semantic_chunks)
                logger.info("  [2.6] Salvati + manifest aggiornato")

                self._registry.mark(
                    filename, "ok",
                    chunks=len(semantic_chunks),
                    source_type="pdf",
                )

                logger.info(f"  [DONE] {filename}")
                return "processed"

            except Exception as exc:
                logger.error(f"[FAILED] {filename}: {exc}", exc_info=True)
                self._registry.mark(filename, "error", source_type="pdf")
                if "Connection refused" in str(exc):
                    await asyncio.sleep(5)
                return "error"

    # ── Helpers condivisi ─────────────────────────────────────────────────────

    def _apply_language_filter(
        self, filename: str, text: str, metadata
    ) -> "str | None":
        """
        Applica il filtro lingua (sub-step 2.4) al testo.

        Returns:
            Testo filtrato, oppure None se il documento va scartato.
        """
        if self._lang_filter is None:
            return text

        lang, conf = self._lang_filter.detect(text)
        if not metadata.language:
            metadata.language = lang

        should_drop, lang_reason = self._lang_filter.should_filter(text, lang, conf)
        if should_drop:
            logger.info(f"  [LANG] {filename} scartato — {lang_reason}")
            return None

        filtered = self._lang_filter.filter_paragraphs(text)
        logger.info(f"  [2.4] Lingua: {lang} (conf={conf:.2f})")
        return filtered