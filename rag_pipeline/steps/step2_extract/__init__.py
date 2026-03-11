"""
steps/step2_extract -- Step di pulizia, deduplicazione e chunking semantico.

Sub-step per file .md (da Crawl4AI):
  2.1  normalizer.py         -- Normalizzazione UTF-8 e whitespace
  2.2  deduplicator.py       -- Deduplicazione esatta e fuzzy (MinHash/LSH)
  2.3  llm_extractor.py      -- Pulizia LLM + estrazione metadati strutturati
  2.4  language_filter.py    -- Rilevazione lingua sito + filtro paragrafi
  2.5  semantic_chunker.py   -- Chunking su confini Markdown, fallback token-based
  2.6  metadata_enricher.py  -- Iniezione metadati + salvataggio in pipeline.db

Sub-step per file .pdf (allegati scaricati da Crawl4AI):
  2.3b pdf_extractor.py      -- Rendering PNG (PyMuPDF) + estrazione LLM vision
  2.5  semantic_chunker.py   -- identico al path .md
  2.6  metadata_enricher.py  -- identico al path .md (chunk_id con prefisso PDF__)

Tracking incrementale:
  processing_registry.py     -- Shim: ri-esporta PipelineRegistry (SQLite, pipeline.db)

Unico punto d'ingresso pubblico: ExtractionStep (coerente con step1_crawl).
"""

from .extractor import ExtractionStep
from .pdf_extractor import PdfLLMExtractor
from .processing_registry import ProcessingRegistry

__all__ = ["ExtractionStep", "PdfLLMExtractor", "ProcessingRegistry"]
