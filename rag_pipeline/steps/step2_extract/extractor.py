"""
extractor.py — Step 2: ExtractionStep, orchestratore principale.

Pipeline per file .md (da Crawl4AI):
  normalize → link_filter → deduplicate → chunk → llm_clean → lang_filter
  → chunk_dedup → enrich_save

Pipeline per file .pdf:
  pdf_extract → chunk → llm_clean → lang_filter → chunk_dedup → enrich_save

CAMBIAMENTO ARCHITETTURALE rispetto alla versione precedente:
  Prima: i FILE venivano processati in parallelo (semaforo MAX_PARALLEL_FILES).
         L'LLM riceveva l'intero documento (potenzialmente 3000-6000 token),
         che veniva internamente ri-splittato se troppo grande.

  Ora:   il chunking avviene PRIMA dell'LLM. L'LLM riceve chunk già delimitati
         (~100-1500 token), che può elaborare in parallelo (semaforo LLM_CONCURRENCY).
         Questo significa:
         - Contesto minimo per ogni chiamata LLM → modello più efficiente.
         - Parallelismo sui chunk (non sui file) → saturazione ottimale di LM Studio.
         - I file vengono ancora processati con un semaforo (FILE_CONCURRENCY)
           per controllare il I/O e la dedup in-memory.

Regole di ordine importanti:
  - deduplicate  deve precedere chunk: confronta il testo normalizzato stabile.
  - chunk        deve precedere llm_clean: l'LLM riceve unità già delimitate.
  - llm_clean    opera sui chunk (non sul documento): ogni chunk è indipendente.
  - lang_filter  dopo llm_clean: il testo è già pulito, la rilevazione è più precisa.
  - chunk_dedup  deve essere sempre l'ultimo sub-step prima di enrich_save.
  - enrich_save  deve essere sempre presente per produrre output per Step 3.
"""

import asyncio
import logging
import os
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple

from config import (
    CHUNK_DEDUP_THRESHOLD,
    DEDUP_MINHASH_THRESHOLD,
    DEDUP_MINHASH_NUM_PERM,
    LANG_FILTER_MIN_CONFIDENCE,
    MIN_TOKENS,
    OVERWRITE_EXISTING,
    PROCESSED_DIR,
    RAW_DIR,
    MAX_PARALLEL_FILES,
    STEP2_ENABLED_SUBSTEPS,
)
from utils import get_site_name
from pipeline_registry import PipelineRegistry

from .deduplicator import Deduplicator, ChunkDeduplicator
from .language_filter import LanguageFilter
from .link_filter import LinkFilter
from .llm_client import check_lm_studio_status
from .llm_extractor import ChunkCleaner, extract_metadata
from .metadata_enricher import MetadataEnricher
from .models import DocumentMetadata
from .normalizer import Normalizer
from .pdf_extractor import PdfLLMExtractor, check_pdf_deps
from .semantic_chunker import chunk_document
from .token_utils import count_tokens

logger = logging.getLogger(__name__)

_MD_EXT  = ".md"
_PDF_EXT = ".pdf"

# ── Sub-step ID canonici ──────────────────────────────────────────────────────

SUBSTEP_NORMALIZE    = "normalize"
SUBSTEP_LINK_FILTER  = "link_filter"
SUBSTEP_DEDUP        = "deduplicate"
SUBSTEP_CHUNK        = "chunk"
SUBSTEP_LLM_CLEAN    = "llm_clean"
SUBSTEP_LANG_FILTER  = "lang_filter"
SUBSTEP_CHUNK_DEDUP  = "chunk_dedup"
SUBSTEP_ENRICH_SAVE  = "enrich_save"
SUBSTEP_PDF_EXTRACT  = "pdf_extract"

# Ordine canonico per logging e validazione
ALL_SUBSTEPS: Tuple[str, ...] = (
    SUBSTEP_NORMALIZE,
    SUBSTEP_LINK_FILTER,
    SUBSTEP_DEDUP,
    SUBSTEP_CHUNK,
    SUBSTEP_LLM_CLEAN,
    SUBSTEP_LANG_FILTER,
    SUBSTEP_CHUNK_DEDUP,
    SUBSTEP_ENRICH_SAVE,
    SUBSTEP_PDF_EXTRACT,
)

# Sub-step che richiedono LM Studio attivo
_LLM_SUBSTEPS: frozenset = frozenset({SUBSTEP_LLM_CLEAN, SUBSTEP_PDF_EXTRACT})


# ── Timing ────────────────────────────────────────────────────────────────────

class StepTimer:
    """Accumula i tempi di esecuzione per sub-step."""

    def __init__(self) -> None:
        self._totals: Dict[str, float] = defaultdict(float)
        self._counts: Dict[str, int]   = defaultdict(int)

    class _Ctx:
        __slots__ = ("_timer", "_name", "_t0")

        def __init__(self, timer: "StepTimer", name: str) -> None:
            self._timer = timer
            self._name  = name
            self._t0    = 0.0

        def __enter__(self) -> "_Ctx":
            self._t0 = time.perf_counter()
            return self

        def __exit__(self, *_) -> None:
            self._timer._totals[self._name] += time.perf_counter() - self._t0
            self._timer._counts[self._name] += 1

    def measure(self, name: str) -> "_Ctx":
        return self._Ctx(self, name)

    def log_summary(self, total_elapsed: float) -> None:
        logger.info("┌─ Timing sub-step ──────────────────────────────────────────")
        for name in ALL_SUBSTEPS:
            if name not in self._totals:
                continue
            t   = self._totals[name]
            n   = self._counts[name]
            avg = t / n if n else 0.0
            pct = (t / total_elapsed * 100) if total_elapsed > 0 else 0.0
            logger.info(
                f"│  {name:<15}  {t:8.2f}s tot  {avg:6.2f}s/file  "
                f"{n:4d} file  {pct:5.1f}%"
            )
        logger.info(f"└─ Totale Step 2 : {total_elapsed:.2f}s")


# ── Stato per file ────────────────────────────────────────────────────────────

@dataclass
class _FileCtx:
    """Contesto accumulato durante il processing di un singolo file."""
    filename:        str
    source_type:     str                          # "web" | "pdf"
    raw_content:     str         = ""
    source_url:      str         = ""
    text:            str         = ""             # testo corrente (dopo normalize)
    metadata:        Optional[DocumentMetadata] = None
    raw_chunks:      List[Tuple[str, str]]        = field(default_factory=list)
    content_hash:    str         = ""
    filtered_reason: Optional[str] = None         # non-None → interrompi pipeline


# ── Helpers ───────────────────────────────────────────────────────────────────

def _build_language_filter() -> LanguageFilter:
    site_lang     = os.getenv("LANG_SITE_LANGUAGE") or None
    raw_secondary = os.getenv("LANG_ACCEPTED_SECONDARY", "en")
    accepted      = {l.strip() for l in raw_secondary.split(",") if l.strip()}
    return LanguageFilter(
        site_language=site_lang,
        accepted_secondary=accepted,
        min_confidence=LANG_FILTER_MIN_CONFIDENCE,
    )


def _validate_config(enabled: Set[str]) -> None:
    """Valida la configurazione e logga warning in caso di incoerenze."""
    if not enabled:
        return
    if SUBSTEP_ENRICH_SAVE not in enabled:
        logger.warning(
            "[Config] 'enrich_save' mancante: Step 3 non troverà dati nel DB."
        )
    if SUBSTEP_CHUNK_DEDUP in enabled and SUBSTEP_CHUNK not in enabled:
        logger.warning(
            "[Config] 'chunk_dedup' abilitato senza 'chunk': sarà no-op."
        )
    if SUBSTEP_LLM_CLEAN in enabled and SUBSTEP_CHUNK not in enabled:
        logger.warning(
            "[Config] 'llm_clean' abilitato senza 'chunk': "
            "l'LLM non ha chunk su cui operare — sarà no-op."
        )


# ══════════════════════════════════════════════════════════════════════════════

class ExtractionStep:
    """
    Step 2 della pipeline RAG.

    Come aggiungere un sub-step:
      1. Scegliere un ID stringa univoco e aggiungerlo ad ALL_SUBSTEPS.
      2. Implementare: async def _sub_<id>(self, ctx: _FileCtx) -> None
      3. Registrarlo in self._substep_fns dentro __init__.
      4. Inserirlo nella pipeline corretta (_MD_PIPELINE e/o _PDF_PIPELINE).
      5. Aggiungerlo a STEP2_ENABLED_SUBSTEPS nel config per abilitarlo.
    """

    def __init__(
        self,
        sitemap_url: str,
        overwrite: bool = OVERWRITE_EXISTING,
        process_pdfs: bool = True,
    ):
        self.site_name     = get_site_name(sitemap_url)
        self.input_dir     = os.path.join(RAW_DIR,       self.site_name)
        self.downloads_dir = os.path.join(self.input_dir, "downloads")
        self.output_dir    = os.path.join(PROCESSED_DIR, self.site_name)
        self.overwrite     = overwrite
        self.process_pdfs  = process_pdfs
        os.makedirs(self.output_dir, exist_ok=True)

        # ── Componenti ────────────────────────────────────────────────────────
        self._normalizer         = Normalizer()
        self._link_filter        = LinkFilter()
        self._deduplicator       = Deduplicator(
            threshold=DEDUP_MINHASH_THRESHOLD,
            num_perm=DEDUP_MINHASH_NUM_PERM,
        )
        self._dedup_lock         = asyncio.Lock()
        self._chunk_deduplicator = ChunkDeduplicator(threshold=CHUNK_DEDUP_THRESHOLD)
        self._chunk_cleaner      = ChunkCleaner()
        self._pdf_extractor      = PdfLLMExtractor()
        self._lang_filter        = _build_language_filter()
        self._registry           = PipelineRegistry(self.site_name, self.output_dir)
        self._enricher           = MetadataEnricher(self.output_dir, self._registry)

        # Semaforo I/O + dedup (per file): limita il numero di file processati
        # in parallelo per evitare contesa sul lock della dedup in-memory.
        self._file_semaphore = asyncio.Semaphore(max(1, MAX_PARALLEL_FILES))

        # Semaforo LLM (per chunk): limita le chiamate concorrenti a LM Studio.
        # Usa lo stesso valore di MAX_PARALLEL_FILES per semplicità di config,
        # ma è indipendente e può essere differenziato in config.py se necessario.
        self._llm_semaphore = asyncio.Semaphore(max(1, MAX_PARALLEL_FILES))

        self._timer = StepTimer()

        # ── Registro sub-step ─────────────────────────────────────────────────
        self._substep_fns: Dict[str, Callable] = {
            SUBSTEP_NORMALIZE:   self._sub_normalize,
            SUBSTEP_LINK_FILTER: self._sub_link_filter,
            SUBSTEP_DEDUP:       self._sub_deduplicate,
            SUBSTEP_CHUNK:       self._sub_chunk,
            SUBSTEP_LLM_CLEAN:   self._sub_llm_clean,
            SUBSTEP_LANG_FILTER: self._sub_lang_filter,
            SUBSTEP_CHUNK_DEDUP: self._sub_chunk_dedup,
            SUBSTEP_ENRICH_SAVE: self._sub_enrich_save,
            SUBSTEP_PDF_EXTRACT: self._sub_pdf_extract,
        }

        # ── Sub-step abilitati da config ──────────────────────────────────────
        raw = STEP2_ENABLED_SUBSTEPS.strip()
        self._enabled: Set[str] = (
            {s.strip() for s in raw.split(",") if s.strip()} if raw else set()
        )
        unknown = self._enabled - set(ALL_SUBSTEPS)
        if unknown:
            logger.warning(f"[Config] Sub-step non riconosciuti ignorati: {unknown}")
            self._enabled -= unknown

        _validate_config(self._enabled)

        # ── Pipeline (ordine hardcoded, indipendente da STEP2_ENABLED_SUBSTEPS) ─
        # I sub-step non in self._enabled vengono saltati silenziosamente.
        self._MD_PIPELINE: Tuple[str, ...] = (
            SUBSTEP_NORMALIZE,
            SUBSTEP_LINK_FILTER,
            SUBSTEP_DEDUP,
            SUBSTEP_CHUNK,
            SUBSTEP_LLM_CLEAN,
            SUBSTEP_LANG_FILTER,
            SUBSTEP_CHUNK_DEDUP,
            SUBSTEP_ENRICH_SAVE,
        )
        self._PDF_PIPELINE: Tuple[str, ...] = (
            SUBSTEP_PDF_EXTRACT,
            SUBSTEP_CHUNK,
            SUBSTEP_LLM_CLEAN,
            SUBSTEP_LANG_FILTER,
            SUBSTEP_CHUNK_DEDUP,
            SUBSTEP_ENRICH_SAVE,
        )

        active = [s for s in ALL_SUBSTEPS if s in self._enabled]
        logger.info(
            "[Step 2] Sub-step attivi: "
            + (", ".join(active) if active else "— nessuno (step saltato)")
        )

    # ── Entry point ───────────────────────────────────────────────────────────

    async def run(self) -> None:
        step_start = time.perf_counter()

        logger.info("=" * 60)
        logger.info(f"STEP 2: EXTRACTION & CLEANING [{self.site_name}]")
        logger.info("=" * 60)

        if not self._enabled:
            logger.info("[Step 2] Nessun sub-step abilitato — step saltato.")
            return

        if not os.path.exists(self.input_dir):
            logger.error(f"Directory non trovata: {self.input_dir}")
            return

        if self.overwrite:
            logger.info("[Registry] Modalità overwrite — registro azzerato.")
            self._registry.clear()

        # Health-check LM Studio solo se almeno un sub-step LLM è abilitato
        if self._enabled & _LLM_SUBSTEPS:
            is_ready, msg = check_lm_studio_status()
            if not is_ready:
                logger.error(f"LM Studio non raggiungibile: {msg}. Aborting.")
                return
            logger.info(f"[LM Studio] OK — {msg}")

        # ── Raccolta file ─────────────────────────────────────────────────────
        md_files: List[str] = sorted(
            f for f in os.listdir(self.input_dir) if f.endswith(_MD_EXT)
        )
        pdf_files: List[str] = []
        if (
            self.process_pdfs
            and SUBSTEP_PDF_EXTRACT in self._enabled
            and os.path.isdir(self.downloads_dir)
        ):
            pdf_files = sorted(
                f for f in os.listdir(self.downloads_dir) if f.endswith(_PDF_EXT)
            )

        if not md_files and not pdf_files:
            logger.warning("Nessun file .md o .pdf trovato.")
            return

        logger.info(f"File trovati: {len(md_files)} .md  |  {len(pdf_files)} .pdf")

        if pdf_files:
            ok, msg = check_pdf_deps()
            if not ok:
                logger.warning(f"[PDF] Saltati — {msg}")
                pdf_files = []

        stats = self._registry.stats()
        if any(stats.values()):
            logger.info(
                f"[Registry] ok={stats['ok']}  "
                f"filtrati={stats['filtered']}  "
                f"errori={stats['error']}"
            )

        # ── Esecuzione parallela (per file) ───────────────────────────────────
        tasks = (
            [self._process_file(f, "web", self._MD_PIPELINE)  for f in md_files] +
            [self._process_file(f, "pdf", self._PDF_PIPELINE) for f in pdf_files]
        )
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # ── Report finale ─────────────────────────────────────────────────────
        counts: Dict[str, int] = defaultdict(int)
        for r in results:
            counts["error" if isinstance(r, Exception) else r] += 1

        total_elapsed = time.perf_counter() - step_start

        logger.info("=" * 60)
        logger.info(
            f"Completato | "
            f"processati={counts['processed']}  "
            f"skip={counts['skipped']}  "
            f"filtrati={counts['filtered']}  "
            f"errori={counts['error']}"
        )
        self._timer.log_summary(total_elapsed)
        logger.info("=" * 60)

    # ── Pipeline generica ─────────────────────────────────────────────────────

    async def _process_file(
        self,
        filename: str,
        source_type: str,
        pipeline: Tuple[str, ...],
    ) -> str:
        """
        Esegue i sub-step abilitati nell'ordine definito da `pipeline`.
        I sub-step non in self._enabled vengono saltati silenziosamente.
        """
        if self._registry.is_processed(filename):
            status = self._registry.get_status(filename)
            if status == "error":
                logger.info(f"[RETRY] {filename} (errore precedente)")
            else:
                logger.info(f"[SKIP] {filename} (già nel registro)")
                return "skipped"

        async with self._file_semaphore:
            ctx = _FileCtx(filename=filename, source_type=source_type)
            logger.info(f"\nProcessing [{source_type.upper()}]: {filename}")

            try:
                if source_type == "web":
                    path = os.path.join(self.input_dir, filename)
                    with open(path, "r", encoding="utf-8") as fh:
                        ctx.raw_content = fh.read()

                for substep_id in pipeline:
                    if substep_id not in self._enabled:
                        logger.debug(f"  [skip] {substep_id} (non abilitato)")
                        continue

                    with self._timer.measure(substep_id):
                        await self._substep_fns[substep_id](ctx)

                    if ctx.filtered_reason is not None:
                        logger.info(f"  [FILTERED] {filename} — {ctx.filtered_reason}")
                        self._registry.mark(filename, "filtered", source_type=source_type)
                        return "filtered"

                self._registry.mark(
                    filename, "ok",
                    chunks=len(ctx.raw_chunks),
                    source_type=source_type,
                )
                logger.info(f"  [DONE] {filename}")
                return "processed"

            except Exception as exc:
                logger.error(f"[FAILED] {filename}: {exc}", exc_info=True)
                self._registry.mark(filename, "error", source_type=source_type)
                if "Connection refused" in str(exc):
                    await asyncio.sleep(5)
                return "error"

    # ══════════════════════════════════════════════════════════════════════════
    # Sub-step
    # Firma:  async def _sub_<id>(self, ctx: _FileCtx) -> None
    # Per filtrare: ctx.filtered_reason = "<motivo>"  (interrompe la pipeline)
    # ══════════════════════════════════════════════════════════════════════════

    async def _sub_normalize(self, ctx: _FileCtx) -> None:
        """normalize — Normalizzazione UTF-8, unicode NFC, whitespace."""
        ctx.source_url, ctx.text = self._normalizer.normalize(ctx.raw_content)
        if not ctx.text.strip() or count_tokens(ctx.text) < MIN_TOKENS:
            ctx.filtered_reason = "vuoto o troppo corto dopo normalizzazione"
            return
        logger.info("  [normalize] OK")

    async def _sub_link_filter(self, ctx: _FileCtx) -> None:
        """link_filter — Scarta file composti quasi interamente da link."""
        should_drop, reason = self._link_filter.should_filter(
            ctx.text or ctx.raw_content
        )
        if should_drop:
            ctx.filtered_reason = f"contenuto insufficiente: {reason}"
            return
        logger.info("  [link_filter] OK")

    async def _sub_deduplicate(self, ctx: _FileCtx) -> None:
        """
        deduplicate — Deduplicazione SHA-256 + MinHash/LSH a livello documento.

        Eseguita sul testo normalizzato (stabile, confrontabile cross-run)
        PRIMA del chunking e della pulizia LLM.
        """
        text = ctx.text or ctx.raw_content
        async with self._dedup_lock:
            is_dup, reason = self._deduplicator.check_and_register(text, ctx.filename)
            if not is_dup:
                ctx.content_hash = self._deduplicator.content_hash(text)

        if is_dup:
            ctx.filtered_reason = reason
            return
        logger.info("  [deduplicate] OK")

    async def _sub_chunk(self, ctx: _FileCtx) -> None:
        """chunk — Chunking semantico su heading Markdown, fallback token-based."""
        text = ctx.text or ctx.raw_content
        ctx.raw_chunks = chunk_document(text)
        logger.info(f"  [chunk] {len(ctx.raw_chunks)} chunk")

    async def _sub_llm_clean(self, ctx: _FileCtx) -> None:
        """
        llm_clean — Pulizia boilerplate per chunk via LLM.

        I chunk vengono puliti in parallelo (limitati da _llm_semaphore).
        I chunk che risultano vuoti dopo la pulizia vengono scartati.
        Se tutti i chunk risultano vuoti, il file viene filtrato.
        """
        if not ctx.raw_chunks:
            return

        async def _clean_one(idx: int, heading: str, text: str) -> Optional[Tuple[str, str]]:
            async with self._llm_semaphore:
                logger.debug(
                    f"  [llm_clean] chunk {idx + 1}/{len(ctx.raw_chunks)} "
                    f"({count_tokens(text)} token)"
                )
                cleaned = await self._chunk_cleaner.clean(text)
                if not cleaned:
                    logger.debug(f"  [llm_clean] chunk {idx + 1} vuoto dopo pulizia — scartato")
                    return None
                return heading, cleaned

        tasks = [
            _clean_one(i, heading, text)
            for i, (heading, text) in enumerate(ctx.raw_chunks)
        ]
        results = await asyncio.gather(*tasks)

        cleaned_chunks = [r for r in results if r is not None]

        if not cleaned_chunks:
            ctx.filtered_reason = "nessun contenuto utile dopo pulizia LLM"
            return

        discarded = len(ctx.raw_chunks) - len(cleaned_chunks)
        if discarded:
            logger.info(f"  [llm_clean] {discarded} chunk vuoti scartati")

        ctx.raw_chunks = cleaned_chunks

        # Estrai i metadati deterministici dal testo completo post-pulizia
        # (usa il contenuto del primo chunk con heading, altrimenti il primo chunk)
        full_text = "\n\n".join(t for _, t in ctx.raw_chunks)
        metadata  = extract_metadata(full_text, ctx.filename, ctx.source_url)
        metadata.content_hash = ctx.content_hash
        metadata.char_count   = len(full_text)
        metadata.token_count  = count_tokens(full_text)
        metadata.source_type  = ctx.source_type
        ctx.metadata = metadata

        logger.info(
            f"  [llm_clean] OK | titolo='{metadata.title}' "
            f"tipo={metadata.doc_type} data={metadata.date or '—'}"
        )

    async def _sub_lang_filter(self, ctx: _FileCtx) -> None:
        """lang_filter — Rilevazione lingua e filtraggio paragrafi non attesi."""
        text = ctx.text or ctx.raw_content

        # Se ci sono chunk, usa il testo completo dei chunk (già puliti)
        if ctx.raw_chunks:
            text = "\n\n".join(t for _, t in ctx.raw_chunks)

        lang, conf = self._lang_filter.detect(text)

        if ctx.metadata and not ctx.metadata.language:
            ctx.metadata.language = lang

        should_drop, reason = self._lang_filter.should_filter(text, lang, conf)
        if should_drop:
            ctx.filtered_reason = f"lingua non accettata: {reason}"
            return

        # Filtra paragrafi nei chunk (se presenti)
        if ctx.raw_chunks:
            ctx.raw_chunks = [
                (heading, self._lang_filter.filter_paragraphs(chunk_text))
                for heading, chunk_text in ctx.raw_chunks
            ]
            # Rimuovi chunk diventati vuoti dopo il filtro paragrafi
            ctx.raw_chunks = [
                (h, t) for h, t in ctx.raw_chunks if t.strip()
            ]
        else:
            ctx.text = self._lang_filter.filter_paragraphs(text)

        logger.info(f"  [lang_filter] lingua={lang} conf={conf:.2f}")

    async def _sub_chunk_dedup(self, ctx: _FileCtx) -> None:
        """
        chunk_dedup — Deduplicazione chunk (intra + inter).
        DEVE essere l'ultimo sub-step prima di enrich_save.

        Fase 1 — INTRA: rimuove paragrafi ripetuti dentro ogni chunk.
        Fase 2 — INTER: rimuove chunk near-duplicate nello stesso documento.
        """
        if not ctx.raw_chunks:
            return

        original = len(ctx.raw_chunks)
        ctx.raw_chunks, n_intra, n_inter = self._chunk_deduplicator.run(ctx.raw_chunks)

        if n_intra:
            logger.info(f"  [chunk_dedup] Intra: {n_intra} blocchi ripetuti rimossi")
        if n_inter:
            logger.info(
                f"  [chunk_dedup] Inter: {n_inter} chunk rimossi "
                f"({original} → {len(ctx.raw_chunks)})"
            )
        if not n_intra and not n_inter:
            logger.debug("  [chunk_dedup] Nessun duplicato trovato")

    async def _sub_enrich_save(self, ctx: _FileCtx) -> None:
        """enrich_save — Iniezione metadati + salvataggio chunk su disco e DB SQLite."""
        # Fallback: se chunk è disabilitato, testo intero come chunk singolo
        if not ctx.raw_chunks:
            text = ctx.text or ctx.raw_content
            if text.strip():
                ctx.raw_chunks = [("", text)]
                logger.debug("  [enrich_save] nessun chunk: testo usato come chunk singolo")

        # Fallback metadati se llm_clean/pdf_extract sono stati saltati
        if ctx.metadata is None:
            full_text = "\n\n".join(t for _, t in ctx.raw_chunks) if ctx.raw_chunks else (
                ctx.text or ctx.raw_content
            )
            ctx.metadata = DocumentMetadata(
                source_file  = ctx.filename,
                source_url   = ctx.source_url,
                source_type  = ctx.source_type,
                char_count   = len(full_text),
                token_count  = count_tokens(full_text),
                content_hash = ctx.content_hash,
            )

        semantic_chunks = self._enricher.enrich(ctx.raw_chunks, ctx.metadata)
        self._enricher.save_chunks(semantic_chunks)
        logger.info(f"  [enrich_save] {len(semantic_chunks)} chunk salvati")

    async def _sub_pdf_extract(self, ctx: _FileCtx) -> None:
        """pdf_extract — Rendering pagine PDF + estrazione LLM vision."""
        pdf_path    = os.path.join(self.downloads_dir, ctx.filename)
        tagged_name = f"PDF__{os.path.splitext(ctx.filename)[0]}"

        extracted, metadata = await self._pdf_extractor.process(
            pdf_path, tagged_name, source_url=""
        )
        if not extracted.strip():
            ctx.filtered_reason = "nessun contenuto estratto dal PDF"
            return
        if count_tokens(extracted) < MIN_TOKENS:
            ctx.filtered_reason = "contenuto PDF troppo breve"
            return

        ctx.text     = extracted
        ctx.metadata = metadata
        logger.info(
            f"  [pdf_extract] OK | titolo='{metadata.title}' "
            f"token={metadata.token_count}"
        )