"""
embedder.py — Step 3: Embedding & indicizzazione su Qdrant (Hybrid Search).

Usa il ChunkLoader per caricare i Documenti LangChain.
Mantiene il tracciamento incrementale su SQLite (PipelineRegistry).
Effettua ricerca ibrida tramite FastEmbed (BM25) + Embeddings locali.
"""

import logging
import os
import uuid
from collections import defaultdict
from typing import Dict, List, Set

from qdrant_client import QdrantClient
from qdrant_client.http import models as qdrant_models
from langchain_qdrant import QdrantVectorStore, RetrievalMode, FastEmbedSparse
from langchain_openai import OpenAIEmbeddings

import config
from pipeline_registry import PipelineRegistry
from utils.chunk_loader import ChunkLoader
from utils import get_site_name

logger = logging.getLogger(__name__)


class EmbeddingStep:
    def __init__(self, sitemap_url: str, overwrite: bool = config.EMBED_OVERWRITE):
        self.site_name     = get_site_name(sitemap_url)
        self.processed_dir = os.path.join(config.PROCESSED_DIR, self.site_name)
        self.vector_db_dir = os.path.join(config.VECTOR_DB_DIR, self.site_name)
        self.overwrite     = overwrite

        # Registro condiviso con Step 2
        self._registry = PipelineRegistry(self.site_name, self.processed_dir)
        self._chunk_loader = ChunkLoader()

    @staticmethod
    def _vector_id_from_chunk_id(chunk_id: str) -> str:
        """Deriva un UUID stabile dal chunk_id, coerente con add_documents."""
        return str(uuid.uuid5(uuid.NAMESPACE_URL, str(chunk_id)))

    def _collection_point_ids(self, client: QdrantClient, collection_name: str) -> Set[str]:
        """Legge tutti i point id presenti nella collection locale."""
        ids: Set[str] = set()
        offset = None
        while True:
            points, next_offset = client.scroll(
                collection_name=collection_name,
                limit=1000,
                with_payload=False,
                with_vectors=False,
                offset=offset,
            )
            if not points:
                break

            for p in points:
                if p.id is not None:
                    ids.add(str(p.id))

            if next_offset is None:
                break
            offset = next_offset

        return ids

    def _prune_qdrant_collection(self, client: QdrantClient, collection_name: str) -> None:
        """
        Rimuove dalla collection i vettori non più presenti nel registry.
        Necessario quando un file viene deselezionato (spostato in ignored).
        """
        active_chunks = self._registry.get_all_chunks()
        active_vector_ids = {
            self._vector_id_from_chunk_id(c["chunk_id"])
            for c in active_chunks
            if c.get("chunk_id")
        }

        existing_vector_ids = self._collection_point_ids(client, collection_name)
        stale_ids = list(existing_vector_ids - active_vector_ids)

        if not stale_ids:
            return

        logger.info(f"Rimozione di {len(stale_ids)} vettori obsoleti da Qdrant...")
        client.delete(
            collection_name=collection_name,
            points_selector=qdrant_models.PointIdsList(points=stale_ids),
            wait=True,
        )

    async def run(self) -> None:
        logger.info("--- STEP 3: Embedding & Vector DB (Qdrant Hybrid) ---")

        if self.overwrite:
            logger.info("[Embedding] Modalità overwrite — reset embedded=0 per tutti i chunk e pulizia DB vettoriale.")
            self._registry.reset_embed_status()
            import shutil
            if os.path.exists(self.vector_db_dir):
                shutil.rmtree(self.vector_db_dir)

        # ── Recupera i chunk non ancora embeddati tramite ChunkLoader ─────────
        pending_docs = self._chunk_loader.get_documents(
            self.site_name, 
            only_unembedded=True
        )

        stats = self._registry.embed_stats()
        logger.info(
            f"Chunk nel DB: totali={stats['total']} "
            f"già embeddati={stats['embedded']} "
            f"da embeddare={stats['pending']}"
        )

        if not pending_docs:
            logger.info("Nessun chunk da embeddare. Step 3 completato.")
            return

        # ── Configurazione Modelli (Dense + Sparse) ───────────────────────────
        logger.info(
            f"Inizializzazione embeddings (Dense: {config.EMBEDDING_MODEL}, Sparse: BM25)..."
        )
        
        # Dense Embedding (Punta al tuo Ollama / LM Studio)
        dense_embeddings = OpenAIEmbeddings(
            openai_api_base=config.OLLAMA_BASE_URL,
            openai_api_key="ollama",          # Ollama non richiede chiave reale
            model=config.EMBEDDING_MODEL,
            check_embedding_ctx_length=False
        )
        
        # Sparse Embedding (BM25 locale per Hybrid Search)
        sparse_embeddings = FastEmbedSparse(model_name="Qdrant/bm25")

        # ── Qdrant Vector Store ───────────────────────────────────────────────
        os.makedirs(self.vector_db_dir, exist_ok=True)
        client = QdrantClient(path=self.vector_db_dir)
        collection_name = self._make_collection_name(self.site_name)

        # Se il modello è E5, aggiungiamo il prefisso "passage: " al testo (Logica del collega)
        is_e5 = "e5" in config.EMBEDDING_MODEL.lower()
        if is_e5:
            for doc in pending_docs:
                if not doc.page_content.startswith("passage: "):
                    doc.page_content = "passage: " + doc.page_content

        total = len(pending_docs)
        logger.info(f"Salvataggio di {total} chunk su Qdrant (batch_size={config.EMBEDDING_BATCH_SIZE})…")

        # ── Elaborazione a Batch (per mantenere il salvataggio incrementale) ──
        file_chunk_totals: Dict[str, int] = {}
        for doc in pending_docs:
            sf = doc.metadata.get("source_file", "")
            if sf:
                file_chunk_totals[sf] = int(doc.metadata.get("total_chunks", 1))

        file_embedded_counts: Dict[str, int] = defaultdict(int)
        batch_size = config.EMBEDDING_BATCH_SIZE

        # Verifica se la collection esiste già
        collection_exists = client.collection_exists(collection_name)
        vectorstore = None
        if collection_exists:
            # Sincronizza la collection con la selezione corrente dei file.
            self._prune_qdrant_collection(client, collection_name)
            vectorstore = QdrantVectorStore(
                client=client,
                collection_name=collection_name,
                embedding=dense_embeddings,
                sparse_embedding=sparse_embeddings,
                retrieval_mode=RetrievalMode.HYBRID,
            )

        for i in range(0, total, batch_size):
            batch_docs = pending_docs[i:i + batch_size]
            batch_ids = [doc.metadata.get("chunk_id") for doc in batch_docs]
            # Qdrant locale richiede point IDs UUID/int: deriviamo UUID5 stabili dai chunk_id.
            vector_ids = [
                self._vector_id_from_chunk_id(str(chunk_id))
                if chunk_id is not None
                else str(uuid.uuid4())
                for chunk_id in batch_ids
            ]

            try:
                if vectorstore is None:
                    # Al primo batch: crea la collection con lo stesso client già aperto
                    logger.info(f"Creazione nuova collection '{collection_name}' su Qdrant...")
                    vector_size = len(dense_embeddings.embed_query(batch_docs[0].page_content))
                    client.create_collection(
                        collection_name=collection_name,
                        vectors_config=qdrant_models.VectorParams(
                            size=vector_size,
                            distance=qdrant_models.Distance.COSINE,
                        ),
                        sparse_vectors_config={
                            "langchain-sparse": qdrant_models.SparseVectorParams(),
                        },
                    )
                    vectorstore = QdrantVectorStore(
                        client=client,
                        collection_name=collection_name,
                        embedding=dense_embeddings,
                        sparse_embedding=sparse_embeddings,
                        retrieval_mode=RetrievalMode.HYBRID,
                    )

                # Batch: aggiunge i documenti a una collection esistente
                vectorstore.add_documents(documents=batch_docs, ids=vector_ids)

                # ── Checkpoint su SQLite ──────────────────────────────────────
                self._registry.mark_chunks_embedded(batch_ids)

                for doc in batch_docs:
                    sf = doc.metadata.get("source_file", "")
                    if sf:
                        file_embedded_counts[sf] += 1

                logger.info(f"Batch {i//batch_size + 1} completato ({len(batch_docs)} chunk)")

            except Exception as exc:
                logger.error(f"Errore nel batch {i // batch_size + 1}: {exc}", exc_info=True)

        # ── Aggiorna lo stato dei file completati ─────────────────────────────
        for source_file, n_done in file_embedded_counts.items():
            expected = file_chunk_totals.get(source_file, 0)
            if expected > 0 and n_done >= expected:
                self._registry.mark_file_embedded(source_file)

        final_stats = self._registry.embed_stats()
        logger.info(
            f"Step 3 completato! Embeddati={final_stats['embedded']}/{final_stats['total']} | DB: {self.vector_db_dir}"
        )

    @staticmethod
    def _make_collection_name(site_name: str) -> str:
        """Qdrant accetta nomi alfanumerici e underscore."""
        name = site_name.replace(".", "_").replace("-", "_")
        return name