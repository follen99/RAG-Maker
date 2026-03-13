"""
steps/step2_extract -- Step di pulizia, deduplicazione e chunking semantico.

Sub-step per file .md (da Crawl4AI):
  2.1  normalizer.py         -- Normalizzazione UTF-8 e whitespace
  2.1b link_filter.py        -- Filtro file a basso contenuto (menu, nav)
  2.2  deduplicator.py       -- Deduplicazione SHA-256 + MinHash/LSH (doc-level)
  2.3  llm_extractor.py      -- Pulizia LLM (senza rolling summary) + metadati
  2.4  language_filter.py    -- Rilevazione lingua + filtro paragrafi
  2.5  semantic_chunker.py   -- Chunking su confini Markdown, fallback token-based
  2.5b chunk_deduplicator.py -- Dedup intra-chunk (blocchi ripetuti) + inter-chunk
  2.6  metadata_enricher.py  -- Iniezione metadati + salvataggio in pipeline.db

Sub-step per file .pdf:
  2.3b pdf_extractor.py      -- Rendering PNG (PyMuPDF) + estrazione LLM vision
  2.4  language_filter.py    -- identico al path .md
  2.5  semantic_chunker.py   -- identico al path .md
  2.5b chunk_deduplicator.py -- identico al path .md
  2.6  metadata_enricher.py  -- identico al path .md (chunk_id con prefisso PDF__)

File rimossi/obsoleti:
  chunker.py         -- sostituito da semantic_chunker.py (solo llm_extractor lo usava)
  context_manager.py -- rolling summary rimosso (causa principale di allucinazioni)

Tracking incrementale:
  processing_registry.py     -- Shim: ri-esporta PipelineRegistry (SQLite, pipeline.db)

Unico punto d'ingresso pubblico: ExtractionStep
"""

from .extractor import ExtractionStep
from .pdf_extractor import PdfLLMExtractor
from .processing_registry import ProcessingRegistry

__all__ = ["ExtractionStep", "PdfLLMExtractor", "ProcessingRegistry"]