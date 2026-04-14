"""
pipeline_registry.py — Registro condiviso SQLite per tutta la pipeline RAG.

Sostituisce i file JSON (processing_registry.json e manifest.json) con un
database SQLite locale, uno per sito, posizionato in:
    data/processed/<site>/pipeline.db

Vantaggi rispetto ai file JSON:
  • WAL mode: nessun lock persistente dopo un crash; letture/scritture
    concorrenti senza blocchi; ripresa automatica senza corruzione.
  • Checkpoint atomici: ogni INSERT/UPDATE è una transazione; un'interruzione
    imprevista lascia il DB in uno stato consistente (nessun ".tmp" trick).
  • Multi-stage: unica sorgente di verità per Step 2 (estrazione) e
    Step 3 (embedding) — lo step 3 legge solo i chunk non ancora embeddati.
  • Multi-progetto: ogni sito ha il suo DB separato nella propria directory.

Schema
──────
files
    filename        TEXT  — nome file sorgente (.md o .pdf)
    site            TEXT  — nome sito (es. cagliariportaaporta.it)
    source_type     TEXT  — "web" | "pdf"
    extract_status  TEXT  — "pending" | "ok" | "filtered" | "error"
    embed_status    TEXT  — "pending" | "ok" | "error" | "skipped"
    chunks_count    INT   — n° chunk prodotti (0 se filtered/error)
    extracted_at    TEXT  — ISO-8601 UTC
    embedded_at     TEXT  — ISO-8601 UTC
    PRIMARY KEY (filename, site)

chunks
    chunk_id        TEXT  — identificatore univoco chunk
    site            TEXT  — nome sito
    source_file     TEXT  — filename sorgente
    source_url      TEXT
    title           TEXT
    language        TEXT
    doc_type        TEXT
    date            TEXT
    chunk_index     INT
    total_chunks    INT
    token_count     INT
    embedded        INT   — 0 = da embeddare, 1 = già embeddato
    created_at      TEXT  — ISO-8601 UTC
    PRIMARY KEY (chunk_id, site)
"""

from __future__ import annotations

import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Dict, Generator, List, Literal, Optional

logger = logging.getLogger(__name__)

StatusType = Literal["pending", "ok", "filtered", "error"]
EmbedStatusType = Literal["pending", "ok", "error", "skipped"]

_SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous  = NORMAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS files (
    filename        TEXT NOT NULL,
    site            TEXT NOT NULL,
    source_type     TEXT NOT NULL DEFAULT 'web',
    extract_status  TEXT NOT NULL DEFAULT 'pending',
    embed_status    TEXT NOT NULL DEFAULT 'pending',
    chunks_count    INTEGER NOT NULL DEFAULT 0,
    extracted_at    TEXT,
    embedded_at     TEXT,
    PRIMARY KEY (filename, site)
);

CREATE TABLE IF NOT EXISTS chunks (
    chunk_id        TEXT NOT NULL,
    site            TEXT NOT NULL,
    source_file     TEXT NOT NULL DEFAULT '',
    source_url      TEXT NOT NULL DEFAULT '',
    title           TEXT NOT NULL DEFAULT '',
    language        TEXT NOT NULL DEFAULT '',
    doc_type        TEXT NOT NULL DEFAULT 'unknown',
    date            TEXT NOT NULL DEFAULT '',
    chunk_index     INTEGER NOT NULL DEFAULT 0,
    total_chunks    INTEGER NOT NULL DEFAULT 1,
    token_count     INTEGER NOT NULL DEFAULT 0,
    embedded        INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    PRIMARY KEY (chunk_id, site)
);

CREATE INDEX IF NOT EXISTS idx_chunks_site_embedded
    ON chunks (site, embedded);

CREATE INDEX IF NOT EXISTS idx_files_site_extract
    ON files (site, extract_status);
"""


class PipelineRegistry:
    """
    Registro condiviso SQLite per Step 2 (estrazione) e Step 3 (embedding).

    Ogni istanza gestisce un singolo sito. Il file DB viene creato
    automaticamente se non esiste.

    Uso tipico Step 2:
        registry = PipelineRegistry(site_name, output_dir)
        if not registry.is_extracted("file.md"):
            # ... processa ...
            registry.mark_extracted("file.md", "ok", chunks=5, source_type="web")

    Uso tipico Step 3:
        registry = PipelineRegistry(site_name, output_dir)
        chunks = registry.get_chunks_to_embed()
        for batch in batches:
            # ... embedding ...
            registry.mark_chunks_embedded([c["chunk_id"] for c in batch])
    """

    def __init__(self, site_name: str, db_dir: str) -> None:
        """
        Args:
            site_name: Nome del sito (es. ``cagliariportaaporta.it``).
                       Usato come discriminante nelle query multi-progetto.
            db_dir:    Directory dove risiede/verrà creato pipeline.db.
                       Di norma ``data/processed/<site>/``.
        """
        self.site_name = site_name
        os.makedirs(db_dir, exist_ok=True)
        self._db_path = os.path.join(db_dir, "pipeline.db")
        self._init_db()

    # ── Connessione ───────────────────────────────────────────────────────────

    @contextmanager
    def _conn(self) -> Generator[sqlite3.Connection, None, None]:
        """
        Context manager che apre una connessione SQLite e la chiude al termine.

        WAL mode + timeout 10s evitano dead-lock tra processi concorrenti
        senza lasciare lock persistenti dopo un crash.
        """
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            # WAL già impostato nello schema; riapplicare per eventuali nuove
            # connessioni aperte dopo la creazione del DB.
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous  = NORMAL;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.executescript(_SCHEMA)
        logger.debug(f"[Registry] DB inizializzato: {self._db_path}")

    # ══════════════════════════════════════════════════════════════════════════
    # API Step 2 — Estrazione
    # ══════════════════════════════════════════════════════════════════════════

    def is_extracted(self, filename: str) -> bool:
        """
        True se il file è già stato estratto con successo (extract_status='ok').

        File con status 'filtered' o 'error' NON sono considerati estratti
        e verranno ritentati alla run successiva.
        """
        with self._conn() as conn:
            row = conn.execute(
                "SELECT extract_status FROM files WHERE filename = ? AND site = ?",
                (filename, self.site_name),
            ).fetchone()
        return row is not None and row["extract_status"] == "ok"

    # Alias per compatibilità con il vecchio ProcessingRegistry
    def is_processed(self, filename: str) -> bool:
        return self.is_extracted(filename)

    def get_file_entry(self, filename: str) -> Optional[dict]:
        """Restituisce l'entry del file, o None se non presente."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM files WHERE filename = ? AND site = ?",
                (filename, self.site_name),
            ).fetchone()
        return dict(row) if row else None

    def mark_extracted(
        self,
        filename: str,
        status: StatusType,
        *,
        chunks: int = 0,
        source_type: str = "web",
    ) -> None:
        """
        Registra il risultato dell'estrazione per un file.

        Ogni chiamata è una transazione atomica: sicuro in caso di
        interruzione imprevista.

        Args:
            filename:    Nome file sorgente.
            status:      "ok" | "filtered" | "error".
            chunks:      Numero di chunk prodotti.
            source_type: "web" | "pdf".
        """
        now = _now_iso()
        # Se lo status è "ok" imposta anche embed_status="pending" (pronto per step 3).
        # Se è filtered/error, embed_status="skipped" (non va embeddato).
        embed_status = "pending" if status == "ok" else "skipped"

        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO files
                    (filename, site, source_type, extract_status, embed_status,
                     chunks_count, extracted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (filename, site) DO UPDATE SET
                    source_type    = excluded.source_type,
                    extract_status = excluded.extract_status,
                    embed_status   = CASE
                                        WHEN excluded.extract_status = 'ok'
                                        THEN 'pending'
                                        ELSE 'skipped'
                                     END,
                    chunks_count   = excluded.chunks_count,
                    extracted_at   = excluded.extracted_at
                """,
                (filename, self.site_name, source_type, status, embed_status, chunks, now),
            )
        logger.debug(f"[Registry] mark_extracted: {filename} → {status}")

    # Alias per compatibilità con il vecchio ProcessingRegistry.mark()
    def mark(
        self,
        filename: str,
        status: StatusType,
        *,
        chunks: int = 0,
        source_type: str = "web",
    ) -> None:
        self.mark_extracted(filename, status, chunks=chunks, source_type=source_type)

    def extract_stats(self) -> Dict[str, int]:
        """Conteggio per extract_status nel sito corrente."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT extract_status, COUNT(*) AS cnt
                FROM files WHERE site = ?
                GROUP BY extract_status
                """,
                (self.site_name,),
            ).fetchall()
        counts = {"ok": 0, "filtered": 0, "error": 0, "pending": 0}
        for row in rows:
            counts[row["extract_status"]] = row["cnt"]
        return counts

    # Alias per compatibilità con il vecchio ProcessingRegistry.stats()
    def stats(self) -> Dict[str, int]:
        return self.extract_stats()

    def clear_extraction(self) -> None:
        """
        Azzera estrazione E embedding per il sito corrente.
        Usato dalla modalità --overwrite.
        """
        with self._conn() as conn:
            conn.execute("DELETE FROM files  WHERE site = ?", (self.site_name,))
            conn.execute("DELETE FROM chunks WHERE site = ?", (self.site_name,))
        logger.info(f"[Registry] Registro azzerato per sito: {self.site_name}")

    # Alias per compatibilità con il vecchio ProcessingRegistry.clear()
    def clear(self) -> None:
        self.clear_extraction()

    # ══════════════════════════════════════════════════════════════════════════
    # API Chunk — sostituisce manifest.json
    # ══════════════════════════════════════════════════════════════════════════

    def save_chunk(self, entry: dict) -> None:
        """
        Inserisce o aggiorna un chunk nel DB (upsert).

        ``entry`` è il dizionario prodotto da ``SemanticChunk.to_manifest_entry()``.
        Se il chunk è già presente (stesso chunk_id), i metadati vengono
        aggiornati e ``embedded`` viene resettato a 0 (va re-embeddato).
        """
        now = _now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO chunks
                    (chunk_id, site, source_file, source_url, title, language,
                     doc_type, date, chunk_index, total_chunks, token_count,
                     embedded, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                ON CONFLICT (chunk_id, site) DO UPDATE SET
                    source_file  = excluded.source_file,
                    source_url   = excluded.source_url,
                    title        = excluded.title,
                    language     = excluded.language,
                    doc_type     = excluded.doc_type,
                    date         = excluded.date,
                    chunk_index  = excluded.chunk_index,
                    total_chunks = excluded.total_chunks,
                    token_count  = excluded.token_count,
                    embedded     = 0,
                    created_at   = excluded.created_at
                """,
                (
                    entry["chunk_id"],
                    self.site_name,
                    entry.get("source_file", ""),
                    entry.get("source_url", ""),
                    entry.get("title", ""),
                    entry.get("language", ""),
                    entry.get("doc_type", "unknown"),
                    entry.get("date", ""),
                    int(entry.get("chunk_index", 0)),
                    int(entry.get("total_chunks", 1)),
                    int(entry.get("token_count", 0)),
                    now,
                ),
            )

    def save_chunks_batch(self, entries: List[dict]) -> None:
        """Inserisce/aggiorna un batch di chunk in un'unica transazione."""
        now = _now_iso()
        with self._conn() as conn:
            conn.executemany(
                """
                INSERT INTO chunks
                    (chunk_id, site, source_file, source_url, title, language,
                     doc_type, date, chunk_index, total_chunks, token_count,
                     embedded, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                ON CONFLICT (chunk_id, site) DO UPDATE SET
                    source_file  = excluded.source_file,
                    source_url   = excluded.source_url,
                    title        = excluded.title,
                    language     = excluded.language,
                    doc_type     = excluded.doc_type,
                    date         = excluded.date,
                    chunk_index  = excluded.chunk_index,
                    total_chunks = excluded.total_chunks,
                    token_count  = excluded.token_count,
                    embedded     = 0,
                    created_at   = excluded.created_at
                """,
                [
                    (
                        e["chunk_id"],
                        self.site_name,
                        e.get("source_file", ""),
                        e.get("source_url", ""),
                        e.get("title", ""),
                        e.get("language", ""),
                        e.get("doc_type", "unknown"),
                        e.get("date", ""),
                        int(e.get("chunk_index", 0)),
                        int(e.get("total_chunks", 1)),
                        int(e.get("token_count", 0)),
                        now,
                    )
                    for e in entries
                ],
            )
        logger.debug(f"[Registry] {len(entries)} chunk salvati nel DB")

    def remove_chunks_for_file(self, source_file: str) -> None:
        """Rimuove tutti i chunk associati a un file sorgente (usato da overwrite)."""
        with self._conn() as conn:
            conn.execute(
                "DELETE FROM chunks WHERE source_file = ? AND site = ?",
                (source_file, self.site_name),
            )

    def prune_to_active_files(self, active_filenames: List[str]) -> None:
        """
        Mantiene nel registro solo i file attualmente attivi nel dominio.
        Rimuove sia righe in ``files`` sia chunk associati a file non presenti.
        """
        with self._conn() as conn:
            if not active_filenames:
                conn.execute("DELETE FROM chunks WHERE site = ?", (self.site_name,))
                conn.execute("DELETE FROM files WHERE site = ?", (self.site_name,))
                return

            placeholders = ",".join("?" for _ in active_filenames)
            params = [self.site_name, *active_filenames]

            conn.execute(
                f"""
                DELETE FROM chunks
                WHERE site = ? AND source_file NOT IN ({placeholders})
                """,
                params,
            )
            conn.execute(
                f"""
                DELETE FROM files
                WHERE site = ? AND filename NOT IN ({placeholders})
                """,
                params,
            )

    def get_all_chunks(self) -> List[dict]:
        """
        Restituisce tutti i chunk del sito come lista di dizionari.
        Equivalente al vecchio manifest.json; usato per compatibilità.
        """
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM chunks WHERE site = ? ORDER BY source_file, chunk_index",
                (self.site_name,),
            ).fetchall()
        return [dict(r) for r in rows]

    def chunk_count(self) -> int:
        """Numero totale di chunk nel sito."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM chunks WHERE site = ?",
                (self.site_name,),
            ).fetchone()
        return row["cnt"] if row else 0

    # ══════════════════════════════════════════════════════════════════════════
    # API Step 3 — Embedding
    # ══════════════════════════════════════════════════════════════════════════

    def get_chunks_to_embed(self) -> List[dict]:
        """
        Restituisce i chunk non ancora embeddati (embedded=0) per il sito.

        Lo step 3 chiama questo metodo per ottenere solo il delta rispetto
        ad eventuali run precedenti (embedding incrementale).
        """
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM chunks
                WHERE site = ? AND embedded = 0
                ORDER BY source_file, chunk_index
                """,
                (self.site_name,),
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_chunk_embedded(self, chunk_id: str) -> None:
        """Segna un singolo chunk come embeddato."""
        with self._conn() as conn:
            conn.execute(
                "UPDATE chunks SET embedded = 1 WHERE chunk_id = ? AND site = ?",
                (chunk_id, self.site_name),
            )

    def mark_chunks_embedded(self, chunk_ids: List[str]) -> None:
        """
        Segna una lista di chunk come embeddati in un'unica transazione.
        Chiamare dopo ogni batch per garantire checkpoint granulare.
        """
        with self._conn() as conn:
            conn.executemany(
                "UPDATE chunks SET embedded = 1 WHERE chunk_id = ? AND site = ?",
                [(cid, self.site_name) for cid in chunk_ids],
            )

    def mark_file_embedded(self, filename: str) -> None:
        """
        Aggiorna embed_status='ok' per un file sorgente e salva timestamp.
        Chiamare quando tutti i chunk del file sono stati embeddati.
        """
        now = _now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE files
                SET embed_status = 'ok', embedded_at = ?
                WHERE filename = ? AND site = ?
                """,
                (now, filename, self.site_name),
            )

    def reset_embed_status(self) -> None:
        """
        Resetta embedded=0 per tutti i chunk del sito e embed_status='pending'
        per tutti i file. Usato da --overwrite per forzare il re-embedding.
        """
        with self._conn() as conn:
            conn.execute(
                "UPDATE chunks SET embedded = 0 WHERE site = ?",
                (self.site_name,),
            )
            conn.execute(
                """
                UPDATE files SET embed_status = 'pending', embedded_at = NULL
                WHERE site = ? AND extract_status = 'ok'
                """,
                (self.site_name,),
            )
        logger.info(f"[Registry] Embedding resettato per sito: {self.site_name}")

    def embed_stats(self) -> Dict[str, int]:
        """Conteggio chunk embeddati vs pending per il sito corrente."""
        with self._conn() as conn:
            total = conn.execute(
                "SELECT COUNT(*) AS cnt FROM chunks WHERE site = ?",
                (self.site_name,),
            ).fetchone()["cnt"]
            done = conn.execute(
                "SELECT COUNT(*) AS cnt FROM chunks WHERE site = ? AND embedded = 1",
                (self.site_name,),
            ).fetchone()["cnt"]
        return {"total": total, "embedded": done, "pending": total - done}

    # ══════════════════════════════════════════════════════════════════════════
    # Utilità generali
    # ══════════════════════════════════════════════════════════════════════════

    @property
    def db_path(self) -> str:
        return self._db_path

    def summary(self) -> str:
        """Stringa di riepilogo utile per il logging."""
        ext = self.extract_stats()
        emb = self.embed_stats()
        return (
            f"sito={self.site_name} | "
            f"estratti={ext['ok']} filtrati={ext['filtered']} err={ext['error']} | "
            f"chunk totali={emb['total']} embeddati={emb['embedded']} pending={emb['pending']}"
        )


# ── Helpers ───────────────────────────────────────────────────────────────────

def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()
