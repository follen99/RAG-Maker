"""
steps/step2_extract — Step di pulizia e riscrittura del testo grezzo.

Esporta ExtractionStep come unico punto d'ingresso pubblico,
coerentemente con l'interfaccia di step1_crawl.
"""

from .step2_extract.extractor import ExtractionStep

__all__ = ["ExtractionStep"]