from dataclasses import dataclass

@dataclass
class DocumentMetadata:
    source_file: str
    source_url: str = ""
    source_type: str = "web"  # "web" o "pdf"

@dataclass
class SemanticChunk:
    chunk_id: str
    text: str
    metadata: DocumentMetadata
    chunk_index: int
    total_chunks: int