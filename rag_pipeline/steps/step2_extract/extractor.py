"""
extractor.py — Orchestratore Step 2: Extraction & Cleaning.

Architettura a sub-step configurabili:
  Ogni sub-step è identificato da un ID stringa e mappato a un metodo.
  Aggiungere/rimuovere sub-step non richiede modifiche al codice,
  solo una modifica a STEP2_ENABLED_SUBSTEPS nel config.

Sub-step per file .md (da Crawl4AI):
  normalize     (2.1) — UTF-8, unicode NFC, whitespace + espansione tabelle KV
  link_filter   (2.1b)— Scarta file a basso contenuto (solo link / navigazione)
  deduplicate   (2.2) — SHA-256 esatto + MinHash/LSH  [ATOMICO in v2]
  llm_clean     (2.3) — Pulizia boilerplate LLM + metadati deterministici
  lang_filter   (2.4) — Rilevazione lingua e filtro paragrafi
  chunk         (2.5) — Split semantico / token-based
  chunk_dedup   (2.5b)— Rimozione chunk near-duplicate post-chunking  [NUOVO v2]
  enrich_save   (2.6) — Iniezione metadati + salvataggio disco/DB

Sub-step per file .pdf:
  pdf_extract  (2.3b) — Rendering PNG + estrazione LLM vision
  lang_filter   (2.4) — identico al path .md
  chunk         (2.5) — identico al path .md
  chunk_dedup   (2.5b)— identico al path .md  [NUOVO v2]
  enrich_save   (2.6) — identico al path .md

Configurazione (config.py / .env):
  STEP2_ENABLED_SUBSTEPS = "normalize,link_filter,deduplicate,llm_clean,pdf_extract,lang_filter,chunk,chunk_dedup,enrich_save"
  Stringa vuota ("") = salta l'intero Step 2.

  pdf_extract viene eseguito solo sui file .pdf presenti nella dir downloads/.
  Se pdf_extract non è in STEP2_ENABLED_SUBSTEPS, i file PDF vengono ignorati.

Regole di compatibilità con Step 3:
  - "enrich_save" deve essere sempre presente per produrre chunk nel DB.
  - Se "chunk" è assente ma "enrich_save" è presente, il testo viene salvato
    come chunk singolo (compatibilità garantita ma qualità RAG ridotta).
  - Se "normalize" è assente, il testo raw viene usato tal quale (sconsigliato).
  - Se "llm_clean" è assente, il testo normalizzato va direttamente al chunker.
  - "chunk_dedup" senza "chunk" è no-op (nessun chunk da deduplicare).

Fix v2:
  - Deduplicazione documento (2.2) ora atomica: check + register sotto lock unico.
  - Nuovo sub-step chunk_dedup (2.5b): MinHash inter-chunk per rimuovere
    near-duplicate prodotti da allucinazioni LLM o boilerplate strutturale.
  - Validazione ordine sub-step in config: warning se l'ordine è incoerente.

Timing:
  Al termine viene loggato il tempo totale e per ogni sub-step.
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

from .chunk_deduplicator import ChunkDeduplicator
from .deduplicator import Deduplicator
from .language_filter import LanguageFilter
from .link_filter import LinkFilter
from .llm_client import check_lm_studio_status
from .llm_extractor import LLMExtractor
from .metadata_enricher import MetadataEnricher
from .models import DocumentMetadata
from .normalizer import Normalizer
from .pdf_extractor import PdfLLMExtractor, check_pdf_deps
from .processing_registry import ProcessingRegistry
from .semantic_chunker import chunk_document
from .token_utils import count_tokens

logger = logging.getLogger(__name__)

_MD_EXT  = ".md"
_PDF_EXT = ".pdf"

# ── Sub-step ID canonici ──────────────────────────────────────────────────────

SUBSTEP_NORMALIZE    = "normalize"
SUBSTEP_LINK_FILTER  = "link_filter"
SUBSTEP_DEDUP        = "deduplicate"
SUBSTEP_LLM_CLEAN    = "llm_clean"
SUBSTEP_PDF_EXTRACT  = "pdf_extract"
SUBSTEP_LANG_FILTER  = "lang_filter"
SUBSTEP_CHUNK        = "chunk"
SUBSTEP_CHUNK_DEDUP  = "chunk_dedup"   # NUOVO v2
SUBSTEP_ENRICH_SAVE  = "enrich_save"

# Ordine canonico usato per il log del timing e la validazione
ALL_SUBSTEPS: Tuple[str, ...] = (
    SUBSTEP_NORMALIZE,
    SUBSTEP_LINK_FILTER,
    SUBSTEP_DEDUP,
    SUBSTEP_LLM_CLEAN,
    SUBSTEP_PDF_EXTRACT,
    SUBSTEP_LANG_FILTER,
    SUBSTEP_CHUNK,
    SUBSTEP_CHUNK_DEDUP,
    SUBSTEP_ENRICH_SAVE,
)

# Ordine atteso dei sub-step: usato per validare la config
# (solo i sub-step con vincoli di precedenza stretta)
_SUBSTEP_ORDER_CONSTRAINTS: Tuple[Tuple[str, str], ...] = (
    (SUBSTEP_NORMALIZE,   SUBSTEP_LINK_FILTER),
    (SUBSTEP_NORMALIZE,   SUBSTEP_DEDUP),
    (SUBSTEP_NORMALIZE,   SUBSTEP_LLM_CLEAN),
    (SUBSTEP_NORMALIZE,   SUBSTEP_LANG_FILTER),
    (SUBSTEP_LLM_CLEAN,   SUBSTEP_CHUNK),
    (SUBSTEP_PDF_EXTRACT, SUBSTEP_CHUNK),
    (SUBSTEP_CHUNK,       SUBSTEP_CHUNK_DEDUP),
    (SUBSTEP_CHUNK_DEDUP, SUBSTEP_ENRICH_SAVE),
    (SUBSTEP_CHUNK,       SUBSTEP_ENRICH_SAVE),
)

# Sub-step che richiedono LM Studio attivo
_LLM_SUBSTEPS: frozenset = frozenset({SUBSTEP_LLM_CLEAN, SUBSTEP_PDF_EXTRACT})


# ── Timing ────────────────────────────────────────────────────────────────────

class StepTimer:
    """Accumula i tempi di esecuzione per sub-step (thread/async safe per append)."""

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
            elapsed = time.perf_counter() - self._t0
            self._timer._totals[self._name] += elapsed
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
    """
    Contesto accumulato durante il processing di un singolo file.
    Ogni sub-step legge e/o modifica questo oggetto.
    """
    filename:    str
    source_type: str                        # "web" | "pdf"
    raw_content: str        = ""            # contenuto grezzo letto da disco
    source_url:  str        = ""
    text:        str        = ""            # testo corrente (dopo normalize/clean)
    metadata:    Optional[DocumentMetadata] = None
    raw_chunks:  List[Tuple[str, str]]      = field(default_factory=list)
    content_hash: str       = ""
    filtered_reason: Optional[str]          = None   # non-None → interrompi pipeline


# ── Helper ────────────────────────────────────────────────────────────────────

def _build_language_filter() -> LanguageFilter:
    """Costruisce il LanguageFilter leggendo la config di ambiente."""
    site_lang     = os.getenv("LANG_SITE_LANGUAGE") or None
    raw_secondary = os.getenv("LANG_ACCEPTED_SECONDARY", "en")
    accepted      = {l.strip() for l in raw_secondary.split(",") if l.strip()}
    return LanguageFilter(
        site_language=site_lang,
        accepted_secondary=accepted,
        min_confidence=LANG_FILTER_MIN_CONFIDENCE,
    )


def _validate_substep_order(enabled: Set[str]) -> None:
    """
    Verifica che i sub-step abilitati rispettino i vincoli di precedenza.
    Emette warning (non blocca) in caso di configurazione incoerente.

    Controlla solo i vincoli dichiarati in _SUBSTEP_ORDER_CONSTRAINTS,
    non tutti i possibili ordinamenti.
    """
    enabled_ordered = [s for s in ALL_SUBSTEPS if s in enabled]
    index = {s: i for i, s in enumerate(enabled_ordered)}

    for before, after in _SUBSTEP_ORDER_CONSTRAINTS:
        if before in index and after in index:
            if index[before] > index[after]:
                logger.warning(
                    f"[Config] Ordine sub-step incoerente: "
                    f"'{before}' deve precedere '{after}' ma è dopo. "
                    f"L'ordine effettivo è definito dalle pipeline interne, "
                    f"non da STEP2_ENABLED_SUBSTEPS."
                )


# ══════════════════════════════════════════════════════════════════════════════

class ExtractionStep:
    """
    Step 2 della pipeline RAG.

    Come aggiungere un sub-step:
      1. Scegliere un ID stringa univoco (es. "my_filter")
      2. Aggiungere l'ID a ALL_SUBSTEPS nell'ordine desiderato
      3. Implementare: async def _sub_my_filter(self, ctx: _FileCtx) -> None
      4. Registrarlo in self._substep_fns dentro __init__
      5. Inserirlo nella pipeline corretta (_MD_PIPELINE e/o _PDF_PIPELINE)
      6. Aggiungere eventuali vincoli di precedenza a _SUBSTEP_ORDER_CONSTRAINTS
      7. Aggiungerlo a STEP2_ENABLED_SUBSTEPS nel config per abilitarlo

    Come disabilitare un sub-step:
      Rimuovere il suo ID da STEP2_ENABLED_SUBSTEPS — zero modifiche al codice.
    """

    def __init__(self, sitemap_url: str, overwrite: bool = OVERWRITE_EXISTING):
        self.site_name     = get_site_name(sitemap_url)
        self.input_dir     = os.path.join(RAW_DIR,       self.site_name)
        self.downloads_dir = os.path.join(self.input_dir, "downloads")
        self.output_dir    = os.path.join(PROCESSED_DIR, self.site_name)
        self.overwrite     = overwrite
        os.makedirs(self.output_dir, exist_ok=True)

        # ── Componenti ────────────────────────────────────────────────────────
        self._normalizer    = Normalizer()
        self._link_filter   = LinkFilter()
        self._deduplicator  = Deduplicator(
            threshold=DEDUP_MINHASH_THRESHOLD,
            num_perm=DEDUP_MINHASH_NUM_PERM,
        )
        # Lock unico per tutte le operazioni sul deduplicatore documento.
        # check_and_register() deve essere eseguito interamente sotto questo lock.
        self._dedup_lock        = asyncio.Lock()
        self._chunk_deduplicator = ChunkDeduplicator(threshold=CHUNK_DEDUP_THRESHOLD)
        self._llm_extractor     = LLMExtractor()
        self._pdf_extractor     = PdfLLMExtractor()
        self._lang_filter       = _build_language_filter()
        self._registry          = ProcessingRegistry(self.site_name, self.output_dir)
        self._enricher          = MetadataEnricher(self.output_dir, self._registry)
        self._semaphore         = asyncio.Semaphore(max(1, MAX_PARALLEL_FILES))
        self._timer             = StepTimer()

        # ── Registro sub-step ─────────────────────────────────────────────────
        self._substep_fns: Dict[str, Callable] = {
            SUBSTEP_NORMALIZE:   self._sub_normalize,
            SUBSTEP_LINK_FILTER: self._sub_link_filter,
            SUBSTEP_DEDUP:       self._sub_deduplicate,
            SUBSTEP_LLM_CLEAN:   self._sub_llm_clean,
            SUBSTEP_PDF_EXTRACT: self._sub_pdf_extract,
            SUBSTEP_LANG_FILTER: self._sub_lang_filter,
            SUBSTEP_CHUNK:       self._sub_chunk,
            SUBSTEP_CHUNK_DEDUP: self._sub_chunk_dedup,   # NUOVO v2
            SUBSTEP_ENRICH_SAVE: self._sub_enrich_save,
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

        # ── Validazione coerenza ───────────────────────────────────────────────
        if self._enabled and SUBSTEP_ENRICH_SAVE not in self._enabled:
            logger.warning(
                "[Config] 'enrich_save' non è in STEP2_ENABLED_SUBSTEPS: "
                "Step 3 non troverà dati nel DB. Aggiungilo o svuota la lista."
            )
        if SUBSTEP_CHUNK in self._enabled and SUBSTEP_ENRICH_SAVE not in self._enabled:
            logger.warning(
                "[Config] 'chunk' attivo senza 'enrich_save': i chunk prodotti "
                "non verranno salvati."
            )
        if SUBSTEP_CHUNK_DEDUP in self._enabled and SUBSTEP_CHUNK not in self._enabled:
            logger.warning(
                "[Config] 'chunk_dedup' abilitato senza 'chunk': "
                "non ci saranno chunk da deduplicare — sub-step sarà no-op."
            )

        # Validazione ordine sub-step
        _validate_substep_order(self._enabled)

        # ── Ordine di esecuzione per tipo file ─────────────────────────────────
        # I sub-step non in self._enabled vengono silenziosamente saltati in
        # _process_file: non serve duplicare la logica di abilitazione qui.
        self._MD_PIPELINE: Tuple[str, ...] = (
            SUBSTEP_NORMALIZE,
            SUBSTEP_LINK_FILTER,
            SUBSTEP_DEDUP,
            SUBSTEP_LLM_CLEAN,
            SUBSTEP_LANG_FILTER,
            SUBSTEP_CHUNK,
            SUBSTEP_CHUNK_DEDUP,   # NUOVO v2
            SUBSTEP_ENRICH_SAVE,
        )
        self._PDF_PIPELINE: Tuple[str, ...] = (
            SUBSTEP_PDF_EXTRACT,
            SUBSTEP_LANG_FILTER,
            SUBSTEP_CHUNK,
            SUBSTEP_CHUNK_DEDUP,   # NUOVO v2
            SUBSTEP_ENRICH_SAVE,
        )

        active = [s for s in ALL_SUBSTEPS if s in self._enabled]
        logger.info(
            "[Step 2] Sub-step attivi: "
            + (", ".join(active) if active else "— nessuno (step saltato)")
        )

    # ── Entry point ──────────────────────────────────────────────────────────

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

        # ── Raccolta file ────────────────────────────────────────────────────
        md_files: List[str] = sorted(
            f for f in os.listdir(self.input_dir) if f.endswith(_MD_EXT)
        )
        # I PDF vengono raccolti solo se pdf_extract è abilitato
        pdf_files: List[str] = []
        if SUBSTEP_PDF_EXTRACT in self._enabled and os.path.isdir(self.downloads_dir):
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

        # ── Esecuzione parallela ──────────────────────────────────────────────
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
        I sub-step non abilitati vengono saltati silenziosamente.
        """
        if self._registry.is_processed(filename):
            status = self._registry.get_status(filename)
            if status == "error":
                logger.info(f"[RETRY] {filename} (errore precedente)")
            else:
                logger.info(f"[SKIP] {filename} (già nel registro)")
                return "skipped"

        async with self._semaphore:
            ctx = _FileCtx(filename=filename, source_type=source_type)
            logger.info(f"\nProcessing [{source_type.upper()}]: {filename}")

            try:
                # Lettura raw per i file .md (i PDF vengono letti da _sub_pdf_extract)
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
        """2.1 — Normalizzazione UTF-8, unicode NFC, whitespace + espansione tabelle KV."""
        ctx.source_url, ctx.text = self._normalizer.normalize(ctx.raw_content)
        if not ctx.text.strip() or count_tokens(ctx.text) < MIN_TOKENS:
            ctx.filtered_reason = "vuoto o troppo corto dopo normalizzazione"
            return
        logger.info("  [2.1] Normalizzato")

    async def _sub_link_filter(self, ctx: _FileCtx) -> None:
        """2.1b — Scarta file composti quasi interamente da link (menu, navigazione)."""
        text = ctx.text or ctx.raw_content
        should_drop, reason = self._link_filter.should_filter(text)
        if should_drop:
            ctx.filtered_reason = f"contenuto insufficiente: {reason}"
            return
        logger.info("  [2.1b] Link filter OK")

    async def _sub_deduplicate(self, ctx: _FileCtx) -> None:
        """
        2.2 — Deduplicazione SHA-256 + MinHash/LSH.

        FIX v2: check e register avvengono sotto un unico lock (check_and_register),
        eliminando la race condition in cui due file paralleli quasi-identici
        passavano entrambi il check prima che uno venisse registrato.

        content_hash viene calcolato internamente da check_and_register() via
        Deduplicator.content_hash() — non richiede un secondo lock separato.
        """
        text = ctx.text or ctx.raw_content
        async with self._dedup_lock:
            is_dup, reason = self._deduplicator.check_and_register(text, ctx.filename)
            if not is_dup:
                ctx.content_hash = self._deduplicator.content_hash(text)

        if is_dup:
            ctx.filtered_reason = reason
            return

        logger.info("  [2.2] Deduplicazione OK")

    async def _sub_llm_clean(self, ctx: _FileCtx) -> None:
        """2.3 — Pulizia boilerplate via LLM + metadati deterministici."""
        text = ctx.text or ctx.raw_content
        cleaned, metadata = await self._llm_extractor.process(
            text, ctx.filename, ctx.source_url
        )
        if not cleaned.strip():
            ctx.filtered_reason = "nessun contenuto utile dopo pulizia LLM"
            return
        metadata.content_hash = ctx.content_hash
        metadata.char_count   = len(cleaned)
        metadata.token_count  = count_tokens(cleaned)
        metadata.source_type  = ctx.source_type
        ctx.text     = cleaned
        ctx.metadata = metadata
        logger.info(
            f"  [2.3] Pulito | titolo='{metadata.title}' "
            f"tipo={metadata.doc_type} data={metadata.date or '—'}"
        )

    async def _sub_pdf_extract(self, ctx: _FileCtx) -> None:
        """2.3b — Rendering pagine PDF + estrazione LLM vision."""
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
            f"  [2.3b] Estratto | titolo='{metadata.title}' "
            f"token={metadata.token_count}"
        )

    async def _sub_lang_filter(self, ctx: _FileCtx) -> None:
        """2.4 — Rilevazione lingua e filtraggio paragrafi non attesi."""
        text = ctx.text or ctx.raw_content
        lang, conf = self._lang_filter.detect(text)
        if ctx.metadata and not ctx.metadata.language:
            ctx.metadata.language = lang
        should_drop, reason = self._lang_filter.should_filter(text, lang, conf)
        if should_drop:
            ctx.filtered_reason = f"lingua non accettata: {reason}"
            return
        # filter_paragraphs usa _is_paragraph_acceptable() — non ri-chiama detect()
        # sul documento intero, solo sui singoli paragrafi (fix v2 language_filter)
        ctx.text = self._lang_filter.filter_paragraphs(text)
        logger.info(f"  [2.4] Lingua: {lang} (conf={conf:.2f})")

    async def _sub_chunk(self, ctx: _FileCtx) -> None:
        """2.5 — Chunking semantico su heading Markdown, fallback token-based."""
        text = ctx.text or ctx.raw_content
        ctx.raw_chunks = chunk_document(text)
        logger.info(f"  [2.5] {len(ctx.raw_chunks)} chunk")

    async def _sub_chunk_dedup(self, ctx: _FileCtx) -> None:
        """
        2.5b — Pulizia intra-chunk + rimozione chunk near-duplicate (inter).

        Fase 1 — INTRA: per ogni chunk, rimuove blocchi (paragrafi) ripetuti
          al suo interno. Cattura allucinazioni LLM su PDF che ripetono lo
          stesso testo decine di volte nello stesso chunk.
          Soglia fissa: 0.85 (solo ripetizioni quasi-esatte).

        Fase 2 — INTER: confronta i chunk (già puliti) tra loro e rimuove
          i near-duplicate nello stesso documento.
          Soglia configurabile: CHUNK_DEDUP_THRESHOLD (default 0.72).

        Hardware: CPU-only, O(n²) su n chunk — ~10ms su 30 chunk tipici.
        """
        if not ctx.raw_chunks:
            return

        # ── Fase 1: pulizia intra-chunk ───────────────────────────────────────
        cleaned_chunks = []
        total_blocks_removed = 0

        for heading, text in ctx.raw_chunks:
            clean_text, n_removed = self._chunk_deduplicator.clean_intra(text)
            cleaned_chunks.append((heading, clean_text))
            total_blocks_removed += n_removed

        ctx.raw_chunks = cleaned_chunks

        if total_blocks_removed:
            logger.info(
                f"  [2.5b] Intra-dedup: {total_blocks_removed} blocchi ripetuti rimossi"
            )

        # ── Fase 2: dedup inter-chunk ─────────────────────────────────────────
        if len(ctx.raw_chunks) < 2:
            return

        original_count = len(ctx.raw_chunks)
        ctx.raw_chunks, removed = self._chunk_deduplicator.deduplicate(ctx.raw_chunks)

        if removed:
            logger.info(
                f"  [2.5b] Inter-dedup: {removed} chunk rimossi "
                f"({original_count} → {len(ctx.raw_chunks)})"
            )
        else:
            logger.debug("  [2.5b] Inter-dedup: nessun duplicato trovato")

    async def _sub_enrich_save(self, ctx: _FileCtx) -> None:
        """2.6 — Iniezione metadati + salvataggio chunk su disco e DB SQLite."""
        # Fallback: se chunk è disabilitato, testo intero come chunk singolo
        if not ctx.raw_chunks:
            text = ctx.text or ctx.raw_content
            if text.strip():
                ctx.raw_chunks = [("", text)]
                logger.debug("  [2.6] nessun chunk: testo intero usato come chunk singolo")

        # Fallback: metadati minimi se llm_clean (e pdf_extract) sono stati saltati
        if ctx.metadata is None:
            ctx.metadata = DocumentMetadata(
                source_file  = ctx.filename,
                source_url   = ctx.source_url,
                source_type  = ctx.source_type,
                char_count   = len(ctx.text or ctx.raw_content),
                token_count  = count_tokens(ctx.text or ctx.raw_content),
                content_hash = ctx.content_hash,
            )

        semantic_chunks = self._enricher.enrich(ctx.raw_chunks, ctx.metadata)
        self._enricher.save_chunks(semantic_chunks)

        logger.info(f"  [2.6] {len(semantic_chunks)} chunk salvati")