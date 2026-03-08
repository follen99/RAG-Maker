"""
extractor.py — Classe principale ExtractionStep.

Coordina chunker, context manager e agente LLM per trasformare i file
Markdown grezzi (output di step1) in documenti puliti pronti per il RAG.
"""

import asyncio
import logging
import os
import re
from typing import List, Optional

from config import (
    CHUNK_SIZE_TOKENS,
    CHUNK_OVERLAP_TOKENS,
    MIN_TOKENS,
    PROCESSED_DIR,
    RAW_DIR,
    RETRY_DELAY,
    SUMMARY_TOKENS,
)
from utils import get_site_name

from .chunker import SmartChunker
from .context_manager import ContextManager
from .llm_client import extractor_agent, check_lm_studio_status
from .models import ChunkResult
from .token_utils import count_tokens, truncate_content

logger = logging.getLogger(__name__)


class ExtractionStep:
    """
    Step 2 della pipeline RAG: pulizia e riscrittura dei file Markdown.

    Flusso per ogni file:
    1. Health-check LM Studio
    2. Conta i token
    3a. File piccolo (≤ CHUNK_SIZE_TOKENS): single-shot
    3b. File grande: chunking intelligente con rolling summary
    4. Salva l'output in PROCESSED_DIR
    """

    def __init__(self, sitemap_url: str):
        self.site_name = get_site_name(sitemap_url)
        self.input_dir = os.path.join(RAW_DIR, self.site_name)
        self.output_dir = os.path.join(PROCESSED_DIR, self.site_name)
        os.makedirs(self.output_dir, exist_ok=True)

        self.chunker = SmartChunker()
        self.context_manager = ContextManager()

    # ── Pubblico ─────────────────────────────────────────────────────────────

    async def run(self) -> None:
        logger.info("=" * 60)
        logger.info(f"STEP 2: SMART CLEANING & REWRITING [{self.site_name}]")
        logger.info("=" * 60)
        logger.info(
            f"Config: chunk_size={CHUNK_SIZE_TOKENS}, overlap={CHUNK_OVERLAP_TOKENS}"
        )

        if not os.path.exists(self.input_dir):
            logger.error(f"Directory non trovata: {self.input_dir}")
            return

        files = sorted(f for f in os.listdir(self.input_dir) if f.endswith(".md"))

        if not files:
            logger.warning("Nessun file .md trovato.")
            return

        logger.info(f"File trovati: {len(files)}")

        for filename in files:
            await self.process_file(filename)

        logger.info("=" * 60)
        logger.info(f"Completati {len(files)} file")
        logger.info("=" * 60)

    async def process_file(self, filename: str) -> None:
        input_path = os.path.join(self.input_dir, filename)
        output_filename = filename.replace(".md", "_cleaned.md")
        output_path = os.path.join(self.output_dir, output_filename)

        if os.path.exists(output_path):
            logger.info(f"[SKIP] {filename} già processato")
            return

        logger.info(f"Processing: {filename}")

        # Health check LM Studio
        is_ready, msg = check_lm_studio_status()
        if not is_ready:
            logger.error(f"LM Studio non pronto: {msg}")
            await asyncio.sleep(RETRY_DELAY)
            return

        try:
            with open(input_path, "r", encoding="utf-8") as fh:
                raw_content = fh.read()

            if not raw_content.strip():
                logger.warning(f"[EMPTY] {filename}")
                return

            total_tokens = count_tokens(raw_content)
            logger.info(f"  Token totali: {total_tokens}")

            if total_tokens < MIN_TOKENS:
                logger.info(f"  [SKIP] {filename} — troppo corto ({total_tokens} token)")
                return

            if total_tokens <= CHUNK_SIZE_TOKENS:
                logger.info("  [MODE] Single-shot")
                final_output = await self._process_single_shot(filename, raw_content)
            else:
                n_chunks = (total_tokens // CHUNK_SIZE_TOKENS) + 1
                logger.info(f"  [MODE] Chunked ({n_chunks} chunk)")
                final_output = await self._process_chunked(filename, raw_content)

            with open(output_path, "w", encoding="utf-8") as fh:
                fh.write(final_output)

            logger.info(f"  [DONE] → {output_filename}")
            await asyncio.sleep(0.5)

        except Exception as exc:
            logger.error(f"[FAILED] {filename}: {exc}")
            if "Connection refused" in str(exc):
                await asyncio.sleep(10)

    # ── Modalità di processing ────────────────────────────────────────────────

    async def _process_single_shot(self, filename: str, raw_content: str) -> str:
        safe_content = truncate_content(raw_content)
        result = await extractor_agent.run(f"Input Markdown:\n\n{safe_content}")
        return self._format_single_output(filename, raw_content, result.output)

    async def _process_chunked(self, filename: str, raw_content: str) -> str:
        chunks = self.chunker.split_into_chunks(raw_content)
        chunk_results: List[ChunkResult] = []
        previous_summary: Optional[str] = None

        for i, chunk in enumerate(chunks):
            logger.info(f"    → Chunk {i + 1}/{len(chunks)}")
            result = await self._process_chunk(chunk, previous_summary)
            chunk_results.append(result)
            previous_summary = result.summary

            if not chunk["is_last"]:
                await asyncio.sleep(0.3)

        return self._combine_chunk_results(filename, raw_content, chunk_results)

    async def _process_chunk(
        self, chunk: dict, previous_summary: Optional[str] = None
    ) -> ChunkResult:
        prompt = self.chunker.create_chunk_prompt(chunk, previous_summary)

        try:
            result = await extractor_agent.run(prompt)
            summary, clean_output = self._extract_summary(result.output)

            # Tronca il summary se necessario
            max_chars = SUMMARY_TOKENS * 4
            if len(summary) > max_chars:
                summary = summary[:max_chars] + "..."

            return ChunkResult(
                chunk_index=chunk["index"],
                processed_text=clean_output,
                summary=summary,
                metadata={
                    "is_first": chunk["is_first"],
                    "is_last": chunk["is_last"],
                    "original_position": f"{chunk['start_token']}-{chunk['end_token']}",
                },
            )

        except Exception as exc:
            logger.error(f"  Errore chunk {chunk['index']}: {exc}")
            return ChunkResult(
                chunk_index=chunk["index"],
                processed_text=f"<!-- PROCESSING ERROR: {exc} -->\n{chunk['text'][:500]}...",
                summary="Errore nel processing del chunk precedente",
                metadata={"error": str(exc)},
            )

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _extract_summary(output: str) -> tuple[str, str]:
        """
        Estrae il tag [SUMMARY_FOR_NEXT: ...] dall'output del modello.
        Restituisce (summary, output_pulito).
        """
        match = re.search(
            r"\[SUMMARY_FOR_NEXT:\s*(.*?)\s*\](?:\s*$|\s*\n)",
            output,
            re.DOTALL | re.IGNORECASE,
        )
        if match:
            summary = match.group(1).strip()
            clean = re.sub(
                r"\[SUMMARY_FOR_NEXT:.*?\]\s*$", "", output, flags=re.DOTALL | re.IGNORECASE
            ).strip()
            return summary, clean

        # Fallback: prime 3 frasi
        sentences = output.split(".")[:3]
        fallback = ". ".join(sentences) + "." if sentences else "Continuazione del documento..."
        return fallback[:500], output

    @staticmethod
    def _format_single_output(filename: str, original: str, processed: str) -> str:
        return (
            f"---\n"
            f"source_file: {filename}\n"
            f"original_length: {len(original)}\n"
            f"processing_mode: single-shot\n"
            f"chunks: 1\n"
            f"---\n\n"
            f"{processed}"
        )

    @staticmethod
    def _combine_chunk_results(
        filename: str, original: str, results: List[ChunkResult]
    ) -> str:
        sections: List[str] = []
        for i, result in enumerate(results):
            text = result.processed_text
            # Evita intestazioni duplicate tra chunk sovrapposti
            if i > 0 and sections:
                lines = text.split("\n")
                if lines and lines[0].strip() == sections[-1].split("\n")[0].strip():
                    text = "\n".join(lines[1:]).strip()
            sections.append(text)

        combined = "\n\n".join(sections)
        chunk_map = "\n".join(
            f"  chunk_{r.chunk_index}: token {r.metadata.get('original_position', 'N/A')}"
            for r in results
        )

        return (
            f"---\n"
            f"source_file: {filename}\n"
            f"original_length: {len(original)}\n"
            f"processing_mode: chunked\n"
            f"chunks: {len(results)}\n"
            f"chunk_map:\n{chunk_map}\n"
            f"---\n\n"
            f"{combined}"
        )