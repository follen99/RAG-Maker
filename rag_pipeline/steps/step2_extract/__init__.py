"""
steps/step2_extract — Step di pulizia, deduplicazione e chunking semantico.

Sub-step:
  2.1  normalizer.py       — Normalizzazione UTF-8 e whitespace
  2.2  deduplicator.py     — Deduplicazione esatta e fuzzy (MinHash/LSH)
  2.3  llm_extractor.py    — Pulizia LLM + estrazione metadati strutturati
  2.4  language_filter.py  — Rilevazione lingua sito + filtro paragrafi
  2.5  semantic_chunker.py — Chunking su confini Markdown, fallback token-based
  2.6  metadata_enricher.py — Iniezione metadati + manifest.json per retrieval

Unico punto d'ingresso pubblico: ExtractionStep (coerente con step1_crawl).
"""

from .extractor import ExtractionStep

__all__ = ["ExtractionStep"]