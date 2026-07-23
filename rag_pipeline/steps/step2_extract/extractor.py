import glob
import logging
import os
import re

from config import (
    RAW_DIR, PROCESSED_DIR,
    STEP2_ENABLE_LLM_CLEAN, STEP2_MIN_FILES_DEDUP, STEP2_ENABLE_AI_PDF,
)
from utils import get_site_name
from pipeline_registry import PipelineRegistry

from .link_filter import LinkFilter
from .cleaners import build_line_blacklist, apply_static_clean, call_ollama_cleaner
from .semantic_chunker import chunk_document
from .models import DocumentMetadata, SemanticChunk
from .pdf_extractor import process_pdf
from .token_utils import count_tokens

logger = logging.getLogger(__name__)

_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", re.MULTILINE)


class ExtractionStep:
    def __init__(self, sitemap_url: str, process_pdfs: bool = True, **kwargs):
        self.site_name = get_site_name(sitemap_url)

        self.input_dir = os.path.join(RAW_DIR, self.site_name)
        self.downloads_dir = os.path.join(self.input_dir, "downloads")
        self.processed_dir = os.path.join(PROCESSED_DIR, self.site_name)
        self.output_dir = os.path.join(self.processed_dir, "chunks")
        self.overwrite = kwargs.get("overwrite", False)

        os.makedirs(self.output_dir, exist_ok=True)
        self.link_filter = LinkFilter()
        self.process_pdfs = process_pdfs

        # Registro condiviso con Step 3 (unica fonte di verità).
        self._registry = PipelineRegistry(self.site_name, self.processed_dir)

    def _extract_url(self, raw_text: str) -> tuple[str, str]:
        """
        Estrae l'URL sorgente dal frontmatter inserito dallo Step 1 (se presente).

        Lo Step 1 salva un frontmatter con più chiavi (``url:`` e ``hash:``); qui
        estraiamo SOLO il valore di ``url`` (senza inglobare le righe successive) e
        restituiamo il corpo del documento.
        """
        match = re.match(r"^---\n(.*?)\n---\n(.*)", raw_text, re.DOTALL)
        if not match:
            return "", raw_text
        frontmatter, body = match.group(1), match.group(2)
        url = ""
        for line in frontmatter.splitlines():
            if line.strip().startswith("url:"):
                url = line.split(":", 1)[1].strip()
                break
        return url, body.strip()

    async def run(self):
        logger.info(f"=== STEP 2: EXTRACTION [{self.site_name}] ===")

        if self.overwrite:
            import shutil
            if os.path.exists(self.output_dir):
                logger.info(f"[Extraction] Modalità overwrite — svuoto la cartella chunk: {self.output_dir}")
                shutil.rmtree(self.output_dir)
            os.makedirs(self.output_dir, exist_ok=True)
            # Azzera anche il registro (files + chunks) per questo sito.
            self._registry.clear_extraction()

        md_files = [f for f in os.listdir(self.input_dir) if f.endswith(".md")]

        valid_contents = {}
        urls = {}

        # --- FASE 1: Lettura Markdown e Filtro Link ---
        logger.info("Fase 1: Analisi statica e Link Filtering...")
        for filename in md_files:
            filepath = os.path.join(self.input_dir, filename)
            with open(filepath, "r", encoding="utf-8") as f:
                raw_text = f.read()

            url, text = self._extract_url(raw_text)

            if self.link_filter.should_drop(text):
                logger.debug(f"[LINK FILTER] Scartato {filename}")
                self._registry.mark_extracted(filename, "filtered", source_type="web")
                continue

            valid_contents[filename] = text
            urls[filename] = url

        # Costruisce la blacklist boilerplate sull'intero corpus valido
        # (anche i file già estratti contribuiscono, per non degradare la qualità).
        blacklist = build_line_blacklist(valid_contents, STEP2_MIN_FILES_DEDUP)

        # --- FASE 2: Streaming MD ---
        logger.info(f"Fase 2: Processamento di {len(valid_contents)} file Markdown...")
        for filename, text in valid_contents.items():
            # Incrementale: salta i file già estratti con successo (a meno di overwrite).
            if not self.overwrite and self._registry.is_extracted(filename):
                logger.debug(f"[SKIP] già estratto: {filename}")
                continue

            logger.info(f"Processando: {filename}")

            clean_text = apply_static_clean(text, blacklist)

            if STEP2_ENABLE_LLM_CLEAN:
                clean_text = call_ollama_cleaner(clean_text)

            if not clean_text:
                self._registry.mark_extracted(filename, "filtered", source_type="web")
                continue

            self._process_and_save_chunks(clean_text, filename, urls[filename], "web")

        # --- FASE 3: Elaborazione PDF (Opzionale) ---
        if self.process_pdfs and os.path.isdir(self.downloads_dir):
            pdf_files = [f for f in os.listdir(self.downloads_dir) if f.endswith(".pdf")]
            if pdf_files:
                mode_label = "pdftotext" + (" + fallback AI" if STEP2_ENABLE_AI_PDF else "")
                logger.info(f"Fase 3: Elaborazione di {len(pdf_files)} PDF ({mode_label})...")
                for pdf_file in pdf_files:
                    if not self.overwrite and self._registry.is_extracted(pdf_file):
                        logger.debug(f"[SKIP] PDF già estratto: {pdf_file}")
                        continue

                    logger.info(f"Processando PDF: {pdf_file}")
                    pdf_path = os.path.join(self.downloads_dir, pdf_file)

                    pdf_text = process_pdf(pdf_path, use_ai=STEP2_ENABLE_AI_PDF)

                    if STEP2_ENABLE_LLM_CLEAN and pdf_text:
                        pdf_text = call_ollama_cleaner(pdf_text)

                    if pdf_text:
                        self._process_and_save_chunks(pdf_text, pdf_file, "", "pdf")
                    else:
                        self._registry.mark_extracted(pdf_file, "error", source_type="pdf")

        logger.info(f"[Registry] {self._registry.summary()}")
        logger.info("=== STEP 2 COMPLETATO ===")

    # ── Helpers metadati ────────────────────────────────────────────────────────

    def _derive_title(self, text: str, url: str, filename: str) -> str:
        """Titolo del documento: primo heading Markdown → ultimo segmento URL → filename."""
        m = _HEADING_RE.search(text)
        if m:
            return m.group(1).strip()
        if url:
            from urllib.parse import urlparse, unquote
            segment = unquote(urlparse(url).path.rstrip("/").split("/")[-1])
            if segment:
                return segment.replace("-", " ").replace("_", " ").strip()
        return os.path.splitext(filename)[0]

    def _detect_language(self, text: str) -> str:
        """Rileva la lingua del testo; stringa vuota in caso di fallimento."""
        try:
            from langdetect import detect
            sample = text.strip()[:2000]
            if not sample:
                return ""
            return detect(sample)
        except Exception:
            return ""

    def _remove_existing_chunks(self, filename: str) -> None:
        """Elimina i file chunk di una run precedente per questo file sorgente (anti-orfani)."""
        pattern = os.path.join(self.output_dir, f"{filename}__chunk_*.md")
        for path in glob.glob(pattern):
            try:
                os.remove(path)
            except OSError:
                pass
        self._registry.remove_chunks_for_file(filename)

    def _process_and_save_chunks(self, text: str, filename: str, url: str, doc_type: str):
        raw_chunks = chunk_document(text)

        # Se una re-estrazione produce meno chunk della precedente, rimuove gli orfani.
        self._remove_existing_chunks(filename)

        if not raw_chunks:
            self._registry.mark_extracted(filename, "filtered", source_type=doc_type)
            return

        meta = DocumentMetadata(source_file=filename, source_url=url, source_type=doc_type)
        title = self._derive_title(text, url, filename)
        language = self._detect_language(text)

        entries = []
        for i, chunk_text in enumerate(raw_chunks):
            chunk = SemanticChunk(
                chunk_id=f"{filename}__chunk_{i:04d}",
                text=chunk_text,
                metadata=meta,
                chunk_index=i,
                total_chunks=len(raw_chunks),
            )

            token_count = count_tokens(chunk_text)

            filepath = os.path.join(self.output_dir, f"{chunk.chunk_id}.md")
            content = (
                f"---\n"
                f"chunk_id: {chunk.chunk_id}\n"
                f"source_file: {meta.source_file}\n"
                f"source_url: {meta.source_url}\n"
                f"doc_type: {doc_type}\n"
                f"title: {title}\n"
                f"language: {language}\n"
                f"chunk_index: {chunk.chunk_index}\n"
                f"total_chunks: {chunk.total_chunks}\n"
                f"token_count: {token_count}\n"
                f"---\n\n"
                f"{chunk.text}\n"
            )
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(content)

            entries.append({
                "chunk_id": chunk.chunk_id,
                "source_file": meta.source_file,
                "source_url": meta.source_url,
                "title": title,
                "language": language,
                "doc_type": doc_type,
                "date": "",
                "chunk_index": chunk.chunk_index,
                "total_chunks": chunk.total_chunks,
                "token_count": token_count,
            })

        # Persistenza registro: chunk + stato file (transazioni atomiche).
        self._registry.save_chunks_batch(entries)
        self._registry.mark_extracted(
            filename, "ok", chunks=len(entries), source_type=doc_type
        )
