"""
chunk_loader.py — Carica i chunk direttamente dal filesystem (cartella chunks/)
leggendo i metadati dal Frontmatter YAML.

Il testo dei chunk vive sui file .md; lo stato di embedding (incrementale) è
tracciato nel PipelineRegistry (SQLite). Con only_unembedded=True vengono
restituiti solo i chunk con embedded=0 secondo il registro.
"""

import os
import re
from glob import glob
from dataclasses import dataclass
from typing import List, Dict

from config import PROCESSED_DIR

@dataclass
class Document:
    """Struttura compatibile con LangChain e con lo Step 3/4"""
    page_content: str
    metadata: Dict[str, str]

class ChunkLoader:
    def __init__(self, processed_dir: str = PROCESSED_DIR):
        self.processed_dir = processed_dir
        # Regex per estrarre l'header YAML (tra i ---) e il corpo del testo
        self._yaml_pattern = re.compile(r"^---\n(.*?)\n---\n(.*)", re.DOTALL)

    def get_documents(self, site_name: str, only_unembedded: bool = False, **kwargs) -> List[Document]:
        """
        Legge tutti i file .md nella cartella chunks/ del sito e restituisce
        una lista di Documenti pronti per l'embedding.

        Se only_unembedded=True, consulta il PipelineRegistry e restituisce solo
        i chunk non ancora embeddati (embedded=0) — supporto all'embedding incrementale.
        """
        chunks_dir = os.path.join(self.processed_dir, site_name, "chunks")
        if not os.path.exists(chunks_dir):
            return []

        docs = []
        md_files = glob(os.path.join(chunks_dir, "*.md"))

        for filepath in md_files:
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()

            match = self._yaml_pattern.search(content)
            if match:
                yaml_text = match.group(1)
                text_body = match.group(2).strip()

                # Parsing manuale ultra-veloce dello YAML (chiave: valore)
                metadata = {}
                for line in yaml_text.splitlines():
                    if ":" in line:
                        k, v = line.split(":", 1)
                        # Rimuove apici eventuali lasciati dal salvataggio
                        metadata[k.strip()] = v.strip().strip("'\"")

                docs.append(Document(page_content=text_body, metadata=metadata))

        # Filtro incrementale: mantieni solo i chunk pending secondo il registro.
        if only_unembedded:
            from pipeline_registry import PipelineRegistry
            registry = PipelineRegistry(site_name, os.path.join(self.processed_dir, site_name))
            pending_ids = {c["chunk_id"] for c in registry.get_chunks_to_embed()}
            docs = [d for d in docs if d.metadata.get("chunk_id") in pending_ids]

        # Ordina i documenti per chunk_id così l'embedding e il caricamento sono deterministici
        docs.sort(key=lambda d: d.metadata.get("chunk_id", ""))
        return docs
