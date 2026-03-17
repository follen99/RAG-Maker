"""
chunk_loader.py — Carica i chunk dal database SQLite della pipeline RAG
                  e li restituisce come oggetti Document di LangChain.

Il testo di ogni chunk viene letto dal file .md corrispondente in:
    data/processed/<site>/chunks/<source_file>__chunk_<XXXX>.md

Uso:
    from chunk_loader import ChunkLoader

    loader = ChunkLoader()
    docs = loader.get_documents("cagliariportaaporta.it")
    docs = loader.get_documents("cagliariportaaporta.it", language="it")
    docs = loader.get_documents("cagliariportaaporta.it", only_unembedded=True)
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from langchain_core.documents import Document


# ─── Costanti ────────────────────────────────────────────────────────────────

DEFAULT_DATA_DIR = Path("data/processed")
DB_FILENAME      = "pipeline.db"
CHUNKS_SUBDIR    = "chunks"

CHUNK_FIELDS = (
    "chunk_id",
    "site",
    "source_file",
    "source_url",
    "title",
    "language",
    "doc_type",
    "date",
    "chunk_index",
    "total_chunks",
    "token_count",
    "embedded",
    "created_at",
)


# ─── Classe principale ────────────────────────────────────────────────────────

class ChunkLoader:
    """
    Legge i chunk prodotti dallo Step 2 della pipeline RAG e li espone
    come ``langchain_core.documents.Document``.

    - Metadati   -> tabella ``chunks`` del DB SQLite (``pipeline.db``)
    - Testo      -> file ``<chunks_dir>/<source_file>__chunk_<XXXX>.md``

    Parameters
    ----------
    data_dir : str | Path, optional
        Directory radice (default: ``data/processed``).
        Struttura attesa:

            <data_dir>/<site>/pipeline.db
            <data_dir>/<site>/chunks/<source_file>__chunk_<XXXX>.md
    """

    def __init__(self, data_dir: str | Path = DEFAULT_DATA_DIR) -> None:
        self.data_dir = Path(data_dir)

    # ── Metodo pubblico principale ────────────────────────────────────────────

    def get_documents(
        self,
        site: str,
        *,
        language: Optional[str] = None,
        doc_type: Optional[str] = None,
        source_url: Optional[str] = None,
        only_unembedded: bool = False,
        limit: Optional[int] = None,
    ) -> list[Document]:
        """
        Restituisce i chunk del sito come lista di ``Document`` LangChain.

        Parameters
        ----------
        site : str
            Nome della cartella del sito (es. ``"cagliariportaaporta.it"``).
        language : str, optional
            Filtra per lingua (es. ``"it"``, ``"en"``).
        doc_type : str, optional
            Filtra per tipo documento (es. ``"web"``, ``"pdf"``).
        source_url : str, optional
            Filtra per URL sorgente (match esatto).
        only_unembedded : bool
            Se ``True``, restituisce solo i chunk con ``embedded = 0``.
        limit : int, optional
            Numero massimo di chunk da restituire.

        Returns
        -------
        list[Document]
            - ``page_content`` : testo del chunk letto dal file .md
            - ``metadata``     : tutti i campi del DB (chunk_id, source_url,
              title, language, doc_type, date, chunk_index, total_chunks,
              token_count, embedded, created_at, source_file, site)
        """
        db_path    = self._resolve_db(site)
        chunks_dir = self.data_dir / site / CHUNKS_SUBDIR
        rows       = self._query_chunks(
            db_path,
            language=language,
            doc_type=doc_type,
            source_url=source_url,
            only_unembedded=only_unembedded,
            limit=limit,
        )
        return [self._row_to_document(row, chunks_dir) for row in rows]

    # ── Metodi di utilità ─────────────────────────────────────────────────────

    def list_sites(self) -> list[str]:
        """Restituisce i nomi dei siti disponibili nella data_dir."""
        if not self.data_dir.exists():
            return []
        return [
            d.name
            for d in self.data_dir.iterdir()
            if d.is_dir() and (d / DB_FILENAME).exists()
        ]

    def count_chunks(self, site: str, *, only_unembedded: bool = False) -> int:
        """Conta i chunk disponibili per un sito senza caricarli in memoria."""
        db_path = self._resolve_db(site)
        clause  = "WHERE embedded = 0" if only_unembedded else ""
        with sqlite3.connect(db_path) as conn:
            row = conn.execute(f"SELECT COUNT(*) FROM chunks {clause}").fetchone()
        return row[0] if row else 0

    # ── Metodi interni ────────────────────────────────────────────────────────

    def _resolve_db(self, site: str) -> Path:
        db_path = self.data_dir / site / DB_FILENAME
        if not db_path.exists():
            raise FileNotFoundError(
                f"Database non trovato per il sito '{site}': {db_path}\n"
                f"Siti disponibili: {self.list_sites()}"
            )
        return db_path

    def _query_chunks(
        self,
        db_path: Path,
        *,
        language: Optional[str],
        doc_type: Optional[str],
        source_url: Optional[str],
        only_unembedded: bool,
        limit: Optional[int],
    ) -> list[sqlite3.Row]:
        conditions: list[str] = []
        params: list = []

        if language:
            conditions.append("language = ?")
            params.append(language)
        if doc_type:
            conditions.append("doc_type = ?")
            params.append(doc_type)
        if source_url:
            conditions.append("source_url = ?")
            params.append(source_url)
        if only_unembedded:
            conditions.append("embedded = 0")

        where        = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        limit_clause = f"LIMIT {int(limit)}" if limit else ""

        sql = f"""
            SELECT {', '.join(CHUNK_FIELDS)}
            FROM chunks
            {where}
            ORDER BY source_file, chunk_index
            {limit_clause}
        """

        with sqlite3.connect(db_path) as conn:
            conn.row_factory = sqlite3.Row
            return conn.execute(sql, params).fetchall()

    @staticmethod
    def _row_to_document(row: sqlite3.Row, chunks_dir: Path) -> Document:
        data        = dict(row)
        source_file = data["source_file"]
        chunk_index = data["chunk_index"]

        # Percorso: <chunks_dir>/<source_file>__chunk_<XXXX>.md
        md_path = chunks_dir / f"{source_file}__chunk_{chunk_index:04d}.md"

        content = md_path.read_text(encoding="utf-8") if md_path.exists() else ""

        return Document(page_content=content, metadata=data)