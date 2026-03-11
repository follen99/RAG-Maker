"""
models.py — Dataclass e tipi condivisi per lo step di estrazione.
"""

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class ChunkResult:
    """Risultato del processing LLM di un singolo chunk di testo grezzo."""
    chunk_index: int
    processed_text: str
    summary: str          # Riassunto carry-over per il chunk successivo
    metadata: Dict = field(default_factory=dict)


@dataclass
class DocumentMetadata:
    """
    Metadati estratti dall'LLM per un intero documento.
    Vengono iniettati in ogni chunk prodotto dal documento
    e indicizzati nel manifest.json per il retrieval con filtri.
    """
    source_file: str
    source_url: str = ""

    # Estratti dall'LLM (sub-step 2.3)
    title: str = ""
    language: str = ""          # Codice ISO 639-1 (es. "it", "en")
    summary: str = ""           # Riassunto breve (2-3 frasi)
    topics: List[str] = field(default_factory=list)
    doc_type: str = ""          # "article" | "faq" | "guide" | "reference" | "other"
    date: str = ""              # Data pubblicazione/aggiornamento se rilevabile

    # Origine del documento
    source_type: str = "web"    # "web" | "pdf"

    # Prodotti deterministicamente (sub-step 2.1 / 2.2)
    content_hash: str = ""      # SHA-256 del testo pulito (dedup cross-run)
    char_count: int = 0
    token_count: int = 0

    def to_dict(self) -> Dict:
        return {
            "source_file":  self.source_file,
            "source_url":   self.source_url,
            "source_type":  self.source_type,
            "title":        self.title,
            "language":     self.language,
            "summary":      self.summary,
            "topics":       self.topics,
            "doc_type":     self.doc_type,
            "date":         self.date,
            "content_hash": self.content_hash,
            "char_count":   self.char_count,
            "token_count":  self.token_count,
        }


@dataclass
class SemanticChunk:
    """
    Chunk semantico: unità minima destinata all'embedding.
    Contiene il testo arricchito con i metadati iniettati.
    """
    chunk_id: str                       # "<source_file>__chunk_<N>"
    text: str                           # Testo puro del chunk
    enriched_text: str                  # Testo + prefisso metadati (input per l'embedder)
    metadata: DocumentMetadata = field(default_factory=lambda: DocumentMetadata(source_file=""))
    chunk_index: int = 0
    total_chunks: int = 0
    token_count: int = 0
    heading: str = ""                   # Titolo della sezione di appartenenza

    def to_manifest_entry(self) -> Dict:
        """Serializzazione piatta per manifest.json."""
        return {
            "chunk_id":     self.chunk_id,
            "chunk_index":  self.chunk_index,
            "total_chunks": self.total_chunks,
            "heading":      self.heading,
            "token_count":  self.token_count,
            **self.metadata.to_dict(),
        }