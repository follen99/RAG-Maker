"""
steps/step2_extract — Step di pulizia, deduplicazione e chunking semantico.

Pipeline per file .md (da Crawl4AI):
  normalize → link_filter → deduplicate → chunk → llm_clean → lang_filter
  → chunk_dedup → enrich_save

Pipeline per file .pdf:
  pdf_extract → chunk → llm_clean → lang_filter → chunk_dedup → enrich_save

Sub-step:
  normalize        normalizer.py          Normalizzazione UTF-8, unicode NFC, whitespace
  link_filter      link_filter.py         Scarta file quasi interamente composti da link
  deduplicate      deduplicator.py        Dedup SHA-256 + MinHash/LSH (livello documento)
  chunk            semantic_chunker.py    Chunking su heading Markdown, fallback token
  llm_clean        llm_extractor.py       Pulizia boilerplate per chunk via LLM
  lang_filter      language_filter.py     Rilevazione lingua + filtro paragrafi
  chunk_dedup      deduplicator.py        Dedup intra-chunk + inter-chunk
  enrich_save      metadata_enricher.py   Iniezione metadati + salvataggio in pipeline.db
  pdf_extract      pdf_extractor.py       Rendering PNG (PyMuPDF) + estrazione LLM vision

Tracking incrementale:
  PipelineRegistry (pipeline_registry.py) — SQLite, pipeline.db, condiviso con Step 3.

Unico punto d'ingresso pubblico: ExtractionStep
"""

from .extractor import ExtractionStep
from .pdf_extractor import PdfLLMExtractor
from pipeline_registry import PipelineRegistry

__all__ = ["ExtractionStep", "PdfLLMExtractor", "PipelineRegistry"]