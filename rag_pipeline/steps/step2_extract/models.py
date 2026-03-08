"""
models.py — Dataclass e tipi condivisi per lo step di estrazione.
"""

from dataclasses import dataclass, field
from typing import Dict


@dataclass
class ChunkResult:
    """Risultato del processing di un singolo chunk."""
    chunk_index: int
    processed_text: str
    summary: str          # Riassunto carry-over per il chunk successivo
    metadata: Dict = field(default_factory=dict)