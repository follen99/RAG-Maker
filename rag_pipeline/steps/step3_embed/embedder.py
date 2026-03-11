"""
embedder.py — Step 3: Embedding & indicizzazione su ChromaDB.

Novità rispetto alla versione precedente
─────────────────────────────────────────
• Usa PipelineRegistry (SQLite) al posto del manifest.json.
• Embedding incrementale: vengono processati solo i chunk non ancora
  embeddati (embedded=0 nel DB). Un'interruzione imprevista non perde
  il lavoro già fatto (ogni batch viene marcato subito nel DB).
• Supporto --overwrite via EMBED_OVERWRITE: resetta embedded=0 per
  tutti i chunk del sito prima di ricominciare.
• Multi-progetto: ogni sito ha il suo DB separato in pipeline.db.
"""

import logging
import os
from collections import defaultdict
from typing import Dict, List

from openai import AsyncOpenAI
import chromadb

import config
from pipeline_registry import PipelineRegistry
from utils import get_site_name

logger = logging.getLogger(__name__)


class EmbeddingStep:
    def __init__(self, sitemap_url: str, overwrite: bool = config.EMBED_OVERWRITE):
        self.site_name    = get_site_name(sitemap_url)
        self.processed_dir = os.path.join(config.PROCESSED_DIR, self.site_name)
        self.vector_db_dir = os.path.join(config.VECTOR_DB_DIR, self.site_name)
        self.overwrite    = overwrite

        # Registro condiviso con Step 2
        self._registry = PipelineRegistry(self.site_name, self.processed_dir)

    async def run(self) -> None:
        logger.info("--- STEP 3: Embedding & Vector DB ---")

        # ── Overwrite: resetta stato embedding, riprocessa tutto ─────────────
        if self.overwrite:
            logger.info("[Embedding] Modalità overwrite — reset embedded=0 per tutti i chunk.")
            self._registry.reset_embed_status()

        # ── Recupera solo i chunk non ancora embeddati ────────────────────────
        pending = self._registry.get_chunks_to_embed()

        stats = self._registry.embed_stats()
        logger.info(
            f"Chunk nel DB: totali={stats['total']} "
            f"già embeddati={stats['embedded']} "
            f"da embeddare={stats['pending']}"
        )

        if not pending:
            logger.info("Nessun chunk da embeddare. Step 3 completato (nessuna variazione).")
            return

        # ── Client LM Studio ──────────────────────────────────────────────────
        logger.info(
            f"Connessione a LM Studio {config.LM_STUDIO_URL} "
            f"con modello {config.EMBEDDING_MODEL}…"
        )
        client = AsyncOpenAI(
            base_url=config.LM_STUDIO_URL,
            api_key=config.LM_STUDIO_API_KEY,
        )

        # ── ChromaDB ──────────────────────────────────────────────────────────
        logger.info(f"Inizializzazione database vettoriale in {self.vector_db_dir}…")
        os.makedirs(self.vector_db_dir, exist_ok=True)
        chroma_client = chromadb.PersistentClient(path=self.vector_db_dir)

        collection_name = self._make_collection_name(self.site_name)
        collection = chroma_client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

        # ── Leggi testi dai file .md on-disk ──────────────────────────────────
        chunks_dir = os.path.join(self.processed_dir, "chunks")
        texts:     List[str] = []
        ids:       List[str] = []
        metadatas: List[dict] = []
        valid_items: List[dict] = []

        for item in pending:
            chunk_id  = item["chunk_id"]
            safe_name = chunk_id.replace("/", "_").replace("\\", "_")
            chunk_file = os.path.join(chunks_dir, f"{safe_name}.md")

            if not os.path.exists(chunk_file):
                logger.warning(f"File mancante per il chunk {chunk_id}, ignorato.")
                continue

            with open(chunk_file, "r", encoding="utf-8") as cf:
                content = cf.read()

            clean_text = self._strip_yaml_header(content)
            texts.append(clean_text)
            ids.append(chunk_id)
            metadatas.append({
                "chunk_index": int(item.get("chunk_index", 0)),
                "total_chunks": int(item.get("total_chunks", 1)),
                "source_file": str(item.get("source_file", "")),
                "source_url": str(item.get("source_url", "")),
                "doc_type": str(item.get("doc_type", "unknown")),
                "language": str(item.get("language", "")),
                "date": str(item.get("date", "")),
                "title": str(item.get("title", "")),
            })
            valid_items.append(item)

        total = len(texts)
        logger.info(f"Embedding e salvataggio di {total} chunk (batch_size={config.EMBEDDING_BATCH_SIZE})…")

        # ── Dizionario per tracciare quali file hanno tutti i chunk embeddati ─
        # source_file → (embeddati_in_questo_run, totale_chunk_del_file)
        file_chunk_totals: Dict[str, int] = {}
        for item in valid_items:
            sf = item.get("source_file", "")
            if sf:
                file_chunk_totals[sf] = int(item.get("total_chunks", 1))

        file_embedded_counts: Dict[str, int] = defaultdict(int)

        batch_size = config.EMBEDDING_BATCH_SIZE
        n_batches  = (total + batch_size - 1) // batch_size

        for i in range(0, total, batch_size):
            batch_texts     = texts[i:i + batch_size]
            batch_ids       = ids[i:i + batch_size]
            batch_metadatas = metadatas[i:i + batch_size]
            batch_items     = valid_items[i:i + batch_size]

            try:
                response = await client.embeddings.create(
                    input=batch_texts,
                    model=config.EMBEDDING_MODEL,
                )
                embeddings_list = [e.embedding for e in response.data]

                collection.upsert(
                    ids=batch_ids,
                    documents=batch_texts,
                    embeddings=embeddings_list,
                    metadatas=batch_metadatas,
                )

                # ── Checkpoint: marca i chunk di questo batch come embeddati ─
                self._registry.mark_chunks_embedded(batch_ids)

                # Conta i chunk embeddati per file sorgente
                for item in batch_items:
                    sf = item.get("source_file", "")
                    if sf:
                        file_embedded_counts[sf] += 1

                batch_num = i // batch_size + 1
                logger.info(f"Batch {batch_num}/{n_batches} completato ({len(batch_ids)} chunk)")

            except Exception as exc:
                logger.error(
                    f"Errore nel batch {i // batch_size + 1}: {exc}",
                    exc_info=True,
                )

        # ── Aggiorna embed_status per i file con tutti i chunk embeddati ──────
        for source_file, n_done in file_embedded_counts.items():
            expected = file_chunk_totals.get(source_file, 0)
            if expected > 0 and n_done >= expected:
                # Risali al filename originale dal source_file (es. "PDF__stem" o "https___...")
                # Il campo source_file nei chunk è lo stesso filename usato in files.filename
                self._registry.mark_file_embedded(source_file)

        final_stats = self._registry.embed_stats()
        logger.info(
            f"Step 3 completato! "
            f"Embeddati={final_stats['embedded']}/{final_stats['total']} | "
            f"vectorstore: {self.vector_db_dir}"
        )

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _make_collection_name(site_name: str) -> str:
        """Normalizza il nome del sito a un nome valido per ChromaDB (3-63 char)."""
        name = site_name.replace(".", "-").replace("_", "-").strip("-")
        if len(name) < 3:
            name += "-col"
        elif len(name) > 63:
            name = name[:63].rstrip("-")
        return name

    @staticmethod
    def _strip_yaml_header(text: str) -> str:
        """Rimuove l'header YAML delimitato da '---'."""
        if text.startswith("---"):
            parts = text.split("---", 2)
            if len(parts) >= 3:
                return parts[2].strip()
        return text.strip()

