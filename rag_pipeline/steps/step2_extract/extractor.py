import logging
import os
import re

from config import (
    RAW_DIR, PROCESSED_DIR,
    STEP2_ENABLE_LLM_CLEAN, STEP2_MIN_FILES_DEDUP, STEP2_ENABLE_AI_PDF,
)
from utils import get_site_name

from .link_filter import LinkFilter
from .cleaners import build_line_blacklist, apply_static_clean, call_ollama_cleaner
from .semantic_chunker import chunk_document
from .models import DocumentMetadata, SemanticChunk
from .pdf_extractor import process_pdf
from pipeline_registry import PipelineRegistry

logger = logging.getLogger(__name__)

class ExtractionStep:
    def __init__(self, sitemap_url: str, process_pdfs: bool = True, **kwargs):
        self.site_name = get_site_name(sitemap_url)

        self.input_dir = os.path.join(RAW_DIR, self.site_name)
        self.downloads_dir = os.path.join(self.input_dir, "downloads")
        self.processed_site_dir = os.path.join(PROCESSED_DIR, self.site_name)
        self.output_dir = os.path.join(self.processed_site_dir, "chunks")
        self.overwrite = kwargs.get("overwrite", False)

        os.makedirs(self.output_dir, exist_ok=True)
        self.link_filter = LinkFilter()
        self.process_pdfs = process_pdfs
        self._registry = PipelineRegistry(self.site_name, self.processed_site_dir)

    def _iter_domain_files(self, extension: str, only_downloads: bool = False) -> list[tuple[str, str]]:
        """
        Raccoglie i file del dominio corrente.
        - Include: RAW/<dominio> e RAW/<dominio>/downloads
        - Esclude: qualsiasi path sotto RAW/<dominio>/ignored
        """
        if not os.path.isdir(self.input_dir):
            return []

        ext = extension.lower()
        collected: list[tuple[str, str]] = []

        for root, dirs, files in os.walk(self.input_dir):
            rel_root = os.path.relpath(root, self.input_dir)
            rel_root_posix = rel_root.replace(os.sep, "/")

            # Esclude sempre la directory ignored ovunque compaia.
            dirs[:] = [d for d in dirs if d != "ignored"]

            # Limita l'esplorazione a root dominio e subtree downloads.
            if rel_root == ".":
                dirs[:] = [d for d in dirs if d == "downloads"]
                in_downloads = False
            else:
                in_downloads = rel_root_posix == "downloads" or rel_root_posix.startswith("downloads/")
                if not in_downloads:
                    dirs[:] = []
                    continue

            if only_downloads and not in_downloads:
                continue

            for name in files:
                if name.lower().endswith(ext):
                    abs_path = os.path.join(root, name)
                    source_name = os.path.relpath(abs_path, self.input_dir).replace(os.sep, "/")
                    collected.append((source_name, abs_path))

        collected.sort(key=lambda item: item[0])
        return collected

    def _safe_chunk_prefix(self, source_name: str) -> str:
        """Sanitizza il nome sorgente per usarlo in chunk_id e path output."""
        safe = source_name.replace("/", "__")
        safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", safe)
        return safe

    def _extract_url(self, raw_text: str) -> tuple[str, str]:
        """Estrae l'URL sorgente inserito dallo Step 1 (se presente)."""
        match = re.search(r"^---\nurl:\s*(.+)\n---\n(.*)", raw_text, re.DOTALL)
        if match:
            return match.group(1).strip(), match.group(2).strip()
        return "", raw_text

    async def run(self):
        logger.info(f"=== STEP 2: EXTRACTION [{self.site_name}] ===")

        if self.overwrite:
            import shutil
            if os.path.exists(self.output_dir):
                logger.info(f"[Extraction] Modalità overwrite — svuoto la cartella chunk: {self.output_dir}")
                shutil.rmtree(self.output_dir)
            os.makedirs(self.output_dir, exist_ok=True)
            self._registry.clear_extraction()

        md_files = self._iter_domain_files(".md", only_downloads=False)
        pdf_files = self._iter_domain_files(".pdf", only_downloads=True) if self.process_pdfs else []
        active_files = {name for name, _ in md_files} | {name for name, _ in pdf_files}
        self._registry.prune_to_active_files(sorted(active_files))

        valid_contents = {}
        urls = {}

        # --- FASE 1: Lettura Markdown e Filtro Link ---
        logger.info("Fase 1: Analisi statica e Link Filtering...")
        for source_name, filepath in md_files:
            with open(filepath, "r", encoding="utf-8") as f:
                raw_text = f.read()

            url, text = self._extract_url(raw_text)

            if self.link_filter.should_drop(text):
                logger.debug(f"[LINK FILTER] Scartato {source_name}")
                self._registry.remove_chunks_for_file(source_name)
                self._registry.mark_extracted(source_name, "filtered", chunks=0, source_type="web")
                continue

            valid_contents[source_name] = text
            urls[source_name] = url

        # Costruisce la blacklist boilerplate
        blacklist = build_line_blacklist(valid_contents, STEP2_MIN_FILES_DEDUP)

        # --- FASE 2: Streaming MD ---
        logger.info(f"Fase 2: Processamento di {len(valid_contents)} file Markdown...")
        for filename, text in valid_contents.items():
            logger.info(f"Processando: {filename}")

            clean_text = apply_static_clean(text, blacklist)

            if STEP2_ENABLE_LLM_CLEAN:
                clean_text = call_ollama_cleaner(clean_text)

            if not clean_text:
                self._registry.remove_chunks_for_file(filename)
                self._registry.mark_extracted(filename, "filtered", chunks=0, source_type="web")
                continue

            try:
                chunks_count = self._process_and_save_chunks(clean_text, filename, urls[filename], "web")
                status = "ok" if chunks_count > 0 else "filtered"
                self._registry.mark_extracted(filename, status, chunks=chunks_count, source_type="web")
            except Exception:
                logger.exception(f"Errore durante estrazione chunk per {filename}")
                self._registry.remove_chunks_for_file(filename)
                self._registry.mark_extracted(filename, "error", chunks=0, source_type="web")

        # --- FASE 3: Elaborazione PDF (Opzionale) ---
        if self.process_pdfs and os.path.isdir(self.downloads_dir):
            if pdf_files:
                mode_label = "pdftotext" + (" + fallback AI" if STEP2_ENABLE_AI_PDF else "")
                logger.info(f"Fase 3: Elaborazione di {len(pdf_files)} PDF ({mode_label})...")
                for pdf_name, pdf_path in pdf_files:
                    logger.info(f"Processando PDF: {pdf_name}")

                    try:
                        pdf_text = process_pdf(pdf_path, use_ai=STEP2_ENABLE_AI_PDF)

                        if STEP2_ENABLE_LLM_CLEAN and pdf_text:
                            pdf_text = call_ollama_cleaner(pdf_text)

                        if not pdf_text:
                            self._registry.remove_chunks_for_file(pdf_name)
                            self._registry.mark_extracted(pdf_name, "filtered", chunks=0, source_type="pdf")
                            continue

                        chunks_count = self._process_and_save_chunks(pdf_text, pdf_name, "", "pdf")
                        status = "ok" if chunks_count > 0 else "filtered"
                        self._registry.mark_extracted(pdf_name, status, chunks=chunks_count, source_type="pdf")

                    except Exception:
                        logger.exception(f"Errore durante elaborazione PDF {pdf_name}")
                        self._registry.remove_chunks_for_file(pdf_name)
                        self._registry.mark_extracted(pdf_name, "error", chunks=0, source_type="pdf")

        logger.info("=== STEP 2 COMPLETATO ===")

    def _process_and_save_chunks(self, text: str, filename: str, url: str, source_type: str):
        raw_chunks = chunk_document(text)
        meta = DocumentMetadata(source_file=filename, source_url=url, source_type=source_type)
        chunk_prefix = self._safe_chunk_prefix(filename)
        entries = []

        # Rimuove eventuali chunk precedenti del file per evitare residui
        # quando il contenuto cambia (numero chunk o ID diversi).
        self._registry.remove_chunks_for_file(filename)

        for i, chunk_text in enumerate(raw_chunks):
            chunk = SemanticChunk(
                chunk_id=f"{chunk_prefix}__chunk_{i:04d}",
                text=chunk_text,
                metadata=meta,
                chunk_index=i,
                total_chunks=len(raw_chunks)
            )

            filepath = os.path.join(self.output_dir, f"{chunk.chunk_id}.md")

            content = (
                f"---\n"
                f"chunk_id: {chunk.chunk_id}\n"
                f"source_file: {meta.source_file}\n"
                f"source_url: {meta.source_url}\n"
                f"source_type: {meta.source_type}\n"
                f"chunk_index: {chunk.chunk_index}\n"
                f"total_chunks: {chunk.total_chunks}\n"
                f"---\n\n"
                f"{chunk.text}\n"
            )

            with open(filepath, "w", encoding="utf-8") as f:
                f.write(content)

            entries.append(
                {
                    "chunk_id": chunk.chunk_id,
                    "source_file": meta.source_file,
                    "source_url": meta.source_url,
                    "chunk_index": chunk.chunk_index,
                    "total_chunks": chunk.total_chunks,
                    "token_count": len(chunk.text.split()),
                    "doc_type": source_type,
                }
            )

        if entries:
            self._registry.save_chunks_batch(entries)

        return len(entries)