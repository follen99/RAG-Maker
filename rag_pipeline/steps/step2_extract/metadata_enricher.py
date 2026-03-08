"""
metadata_enricher.py — Sub-step 2.6: Arricchimento chunk e scrittura manifest.

Responsabilità:
  1. Assegna a ogni chunk i metadati del documento padre (lingua, topic, ecc.)
     completandoli con informazioni locali (heading, posizione, token count).
  2. Costruisce l'enriched_text: testo del chunk preceduto da un prefisso
     strutturato con i metadati chiave. Questo prefisso migliora la qualità
     dell'embedding contestualizzando il chunk per il retrieval.
  3. Aggiorna il manifest.json del sito: un indice piatto di tutti i chunk
     con i metadati filtrabili (lingua, topic, doc_type, date, source_url...).
     Il manifest è pensato per essere caricato dal vector store del prossimo
     step e usato per il retrieval con filtri (es. "solo articoli in italiano
     pubblicati nel 2024 sul topic X").

Formato enriched_text (iniettato prima del testo del chunk):
    [Documento: <titolo>]
    [Fonte: <url>]
    [Lingua: <lang>] [Tipo: <doc_type>] [Topic: <topic1>, <topic2>]
    [Sezione: <heading>] [Chunk: <N>/<TOT>]
    ---
    <testo del chunk>
"""

import json
import logging
import os
from typing import List

from config import MANIFEST_FILENAME, METADATA_INJECT_IN_CHUNK

from .models import DocumentMetadata, SemanticChunk
from .token_utils import count_tokens

logger = logging.getLogger(__name__)


class MetadataEnricher:
    """
    Arricchisce i chunk con metadati e gestisce il manifest del sito.
    """

    def __init__(self, output_dir: str):
        self.output_dir = output_dir
        self.chunks_dir = os.path.join(output_dir, "chunks")
        self.manifest_path = os.path.join(output_dir, MANIFEST_FILENAME)
        os.makedirs(self.chunks_dir, exist_ok=True)

        # Carica manifest esistente (per run incrementali)
        self._manifest: List[dict] = self._load_manifest()

    # ── API pubblica ──────────────────────────────────────────────────────────

    def enrich(
        self,
        raw_chunks: List[tuple],         # Lista di (heading, testo)
        metadata: DocumentMetadata,
    ) -> List[SemanticChunk]:
        """
        Converte i chunk grezzi in SemanticChunk arricchiti.

        Args:
            raw_chunks: Output di semantic_chunker.chunk_document().
            metadata: Metadati del documento padre.

        Returns:
            Lista di SemanticChunk pronti per la serializzazione.
        """
        total = len(raw_chunks)
        result: List[SemanticChunk] = []

        for i, (heading, text) in enumerate(raw_chunks):
            chunk_id = f"{metadata.source_file}__chunk_{i:04d}"
            tok = count_tokens(text)

            enriched = (
                self._build_enriched_text(text, metadata, heading, i, total)
                if METADATA_INJECT_IN_CHUNK
                else text
            )

            chunk = SemanticChunk(
                chunk_id=chunk_id,
                text=text,
                enriched_text=enriched,
                metadata=metadata,
                chunk_index=i,
                total_chunks=total,
                token_count=tok,
                heading=heading,
            )
            result.append(chunk)

        return result

    def save_chunks(self, chunks: List[SemanticChunk]) -> None:
        """
        Salva ogni chunk come file .md individuale nella dir chunks/
        e aggiorna il manifest.json.
        """
        for chunk in chunks:
            self._save_chunk_file(chunk)
            entry = chunk.to_manifest_entry()
            # Rimuovi eventuale entry precedente dello stesso chunk_id
            self._manifest = [
                e for e in self._manifest if e.get("chunk_id") != chunk.chunk_id
            ]
            self._manifest.append(entry)

        self._save_manifest()
        logger.info(
            f"  [ENRICH] {len(chunks)} chunk salvati | manifest: {len(self._manifest)} entry totali"
        )

    # ── helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _build_enriched_text(
        text: str,
        meta: DocumentMetadata,
        heading: str,
        chunk_index: int,
        total_chunks: int,
    ) -> str:
        """
        Costruisce il testo arricchito con prefisso metadati.
        Il prefisso è leggibile dall'embedder e migliora il retrieval
        semantico senza richiedere metadata filtering obbligatorio.
        """
        topics_str = ", ".join(meta.topics) if meta.topics else ""

        lines = []
        if meta.title:
            lines.append(f"[Documento: {meta.title}]")
        if meta.source_url:
            lines.append(f"[Fonte: {meta.source_url}]")

        flags = []
        if meta.language:
            flags.append(f"Lingua: {meta.language}")
        if meta.doc_type:
            flags.append(f"Tipo: {meta.doc_type}")
        if topics_str:
            flags.append(f"Topic: {topics_str}")
        if flags:
            lines.append("[" + " | ".join(flags) + "]")

        position_parts = []
        if heading:
            position_parts.append(f"Sezione: {heading}")
        position_parts.append(f"Chunk: {chunk_index + 1}/{total_chunks}")
        lines.append("[" + " | ".join(position_parts) + "]")

        prefix = "\n".join(lines)
        return f"{prefix}\n---\n{text}"

    def _save_chunk_file(self, chunk: SemanticChunk) -> None:
        """Salva il chunk come file Markdown con header YAML."""
        meta = chunk.metadata
        topics_yaml = (
            "\n".join(f"  - {t}" for t in meta.topics)
            if meta.topics
            else "  []"
        )

        content = (
            f"---\n"
            f"chunk_id: {chunk.chunk_id}\n"
            f"chunk_index: {chunk.chunk_index}\n"
            f"total_chunks: {chunk.total_chunks}\n"
            f"heading: \"{chunk.heading}\"\n"
            f"token_count: {chunk.token_count}\n"
            f"source_file: {meta.source_file}\n"
            f"source_url: {meta.source_url}\n"
            f"title: \"{meta.title}\"\n"
            f"language: {meta.language}\n"
            f"doc_type: {meta.doc_type}\n"
            f"date: \"{meta.date}\"\n"
            f"topics:\n{topics_yaml}\n"
            f"---\n\n"
            f"{chunk.enriched_text}\n"
        )

        filename = chunk.chunk_id.replace("/", "_").replace("\\", "_") + ".md"
        filepath = os.path.join(self.chunks_dir, filename)
        with open(filepath, "w", encoding="utf-8") as fh:
            fh.write(content)

    def _load_manifest(self) -> List[dict]:
        if os.path.exists(self.manifest_path):
            try:
                with open(self.manifest_path, "r", encoding="utf-8") as fh:
                    return json.load(fh)
            except Exception as exc:
                logger.warning(f"[MANIFEST] Impossibile caricare: {exc}")
        return []

    def _save_manifest(self) -> None:
        with open(self.manifest_path, "w", encoding="utf-8") as fh:
            json.dump(self._manifest, fh, ensure_ascii=False, indent=2)
        logger.debug(f"[MANIFEST] Salvato: {self.manifest_path}")