"""
processing_registry.py — Shim di compatibilità.

Il tracking incrementale è ora gestito da ``pipeline_registry.PipelineRegistry``
(SQLite). Questo modulo ri-esporta ``PipelineRegistry`` con l'alias
``ProcessingRegistry`` per non rompere import esistenti.

La nuova classe va istanziata con (site_name, output_dir) anziché (output_dir).
L'aggiornamento degli import interni è già stato effettuato in extractor.py.
"""

from pipeline_registry import PipelineRegistry  # noqa: F401

# Alias di compatibilità per import del tipo:
#   from .processing_registry import ProcessingRegistry
ProcessingRegistry = PipelineRegistry

