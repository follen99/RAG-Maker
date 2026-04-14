"""
chunk_loader.py — Carica i chunk direttamente dal filesystem (cartella chunks/)
leggendo i metadati dal Frontmatter YAML.
Addio database SQLite!
"""

import os
import re
import sqlite3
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

    def _get_pending_chunk_ids(self, site_name: str) -> set[str] | None:
        """
        Legge i chunk non embeddati (embedded=0) da pipeline.db.
        Ritorna None se il DB non esiste/non è leggibile: in tal caso
        il chiamante può decidere un fallback compatibile.
        """
        db_path = os.path.join(self.processed_dir, site_name, "pipeline.db")
        if not os.path.exists(db_path):
            return None

        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT chunk_id
                FROM chunks
                WHERE site = ? AND embedded = 0
                """,
                (site_name,),
            ).fetchall()
            conn.close()
            return {str(r["chunk_id"]) for r in rows if r["chunk_id"]}
        except Exception:
            return None

    def get_documents(self, site_name: str, only_unembedded: bool = False, **kwargs) -> List[Document]:
        """
        Legge tutti i file .md nella cartella chunks/ del sito e restituisce
        una lista di Documenti pronti per l'embedding.

        Se only_unembedded=True, filtra i documenti usando pipeline.db
        e include solo i chunk con embedded=0.
        """
        chunks_dir = os.path.join(self.processed_dir, site_name, "chunks")
        if not os.path.exists(chunks_dir):
            return []

        pending_chunk_ids = None
        if only_unembedded:
            pending_chunk_ids = self._get_pending_chunk_ids(site_name)
            # Se il DB esiste ma non ci sono pending, evita I/O sui file.
            if pending_chunk_ids == set():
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

                if only_unembedded and pending_chunk_ids is not None:
                    chunk_id = metadata.get("chunk_id", "")
                    if chunk_id not in pending_chunk_ids:
                        continue

                docs.append(Document(page_content=text_body, metadata=metadata))

        # Ordina i documenti per chunk_id così l'embedding e il caricamento sono deterministici
        docs.sort(key=lambda d: d.metadata.get("chunk_id", ""))
        return docs