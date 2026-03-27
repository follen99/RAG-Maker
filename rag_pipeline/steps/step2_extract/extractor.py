import logging
import os
import re

from config import (
    RAW_DIR, PROCESSED_DIR, 
    STEP2_ENABLE_LLM_CLEAN, STEP2_MIN_FILES_DEDUP
)
from utils import get_site_name

from .link_filter import LinkFilter
from .cleaners import build_line_blacklist, apply_static_clean, call_ollama_cleaner
from .semantic_chunker import chunk_document
from .models import DocumentMetadata, SemanticChunk
from .pdf_extractor import process_pdf

logger = logging.getLogger(__name__)

class ExtractionStep:
    def __init__(self, sitemap_url: str, process_pdfs: bool = True, **kwargs):
        self.site_name = get_site_name(sitemap_url)
        
        self.input_dir = os.path.join(RAW_DIR, self.site_name)
        self.downloads_dir = os.path.join(self.input_dir, "downloads")
        self.output_dir = os.path.join(PROCESSED_DIR, self.site_name, "chunks")
        self.overwrite = kwargs.get("overwrite", False)
        
        os.makedirs(self.output_dir, exist_ok=True)
        self.link_filter = LinkFilter()
        self.process_pdfs = process_pdfs

    def _extract_url(self, raw_text: str) -> tuple[str, str]:
        """Estrae l'URL sorgente inserito dallo Step 1 (se presente)."""
        match = re.search(r"^---\nurl:\s*(.+)\n---\n(.*)", raw_text, re.DOTALL)
        if match:
            return match.group(1).strip(), match.group(2).strip()
        return "", raw_text

    async def run(self):
        # Aggiunto "async" per compatibilità con il main.py
        logger.info(f"=== STEP 2: EXTRACTION [{self.site_name}] ===")

        if self.overwrite:
            import shutil
            if os.path.exists(self.output_dir):
                logger.info(f"[Extraction] Modalità overwrite — svuoto la cartella chunk: {self.output_dir}")
                shutil.rmtree(self.output_dir)
            os.makedirs(self.output_dir, exist_ok=True)
        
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
                continue
                
            valid_contents[filename] = text
            urls[filename] = url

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
                continue

            self._process_and_save_chunks(clean_text, filename, urls[filename], "web")

        # --- FASE 3: Elaborazione PDF (Opzionale) ---
        if self.process_pdfs and os.path.isdir(self.downloads_dir):
            pdf_files = [f for f in os.listdir(self.downloads_dir) if f.endswith(".pdf")]
            if pdf_files:
                logger.info(f"Fase 3: Elaborazione di {len(pdf_files)} PDF (tramite Ollama Vision)...")
                for pdf_file in pdf_files:
                    logger.info(f"Processando PDF: {pdf_file}")
                    pdf_path = os.path.join(self.downloads_dir, pdf_file)
                    
                    pdf_text = process_pdf(pdf_path)
                    
                    # Usa il cleaner testuale LLM anche sul testo estratto dai PDF se attivo
                    if STEP2_ENABLE_LLM_CLEAN and pdf_text:
                        pdf_text = call_ollama_cleaner(pdf_text)
                        
                    if pdf_text:
                        self._process_and_save_chunks(pdf_text, pdf_file, "", "pdf")

        logger.info("=== STEP 2 COMPLETATO ===")

    def _process_and_save_chunks(self, text: str, filename: str, url: str, source_type: str):
        import os
        from .semantic_chunker import chunk_document
        from .models import DocumentMetadata, SemanticChunk
        
        raw_chunks = chunk_document(text)
        meta = DocumentMetadata(source_file=filename, source_url=url, source_type=source_type)
        
        for i, chunk_text in enumerate(raw_chunks):
            chunk = SemanticChunk(
                chunk_id=f"{filename}__chunk_{i:04d}",
                text=chunk_text,
                metadata=meta,
                chunk_index=i,
                total_chunks=len(raw_chunks)
            )
            
            filepath = os.path.join(self.output_dir, f"{chunk.chunk_id}.md")
            
            # YAML Frontmatter standard: compatibile al 100% con lo Step 3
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