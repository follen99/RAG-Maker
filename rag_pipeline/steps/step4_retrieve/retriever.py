"""
retriever.py — Step 4: Retrieval dal database vettoriale ChromaDB.

Genera l'embedding della query via LM Studio e recupera i chunk più
rilevanti dalla collection del sito specificato.
"""

from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass, field
from typing import Any

import chromadb
from openai import AsyncOpenAI

# Aggiunge la root della pipeline al path per importare config e utils
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from utils import get_site_name

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    """Un singolo risultato restituito dal retriever."""
    chunk_id: str
    text: str
    score: float          # similarità coseno [0, 1] — più alto = più rilevante
    distance: float       # distanza coseno (1 - score)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def source_url(self) -> str:
        return self.metadata.get("source_url", "")

    @property
    def title(self) -> str:
        return self.metadata.get("title", "")

    @property
    def doc_type(self) -> str:
        return self.metadata.get("doc_type", "")

    @property
    def language(self) -> str:
        return self.metadata.get("language", "")


class Retriever:
    """
    Gestisce la connessione a ChromaDB e il retrieval semantico dei chunk.

    Uso:
        retriever = Retriever(sitemap_url)
        chunks = await retriever.retrieve("Come funziona la raccolta differenziata?")
    """

    def __init__(self, sitemap_url: str) -> None:
        self.site_name      = get_site_name(sitemap_url)
        self.vector_db_path = os.path.join(config.VECTOR_DB_DIR, self.site_name)

        # Client LM Studio per la generazione degli embedding delle query
        self._openai = AsyncOpenAI(
            base_url=config.LM_STUDIO_URL,
            api_key=config.LM_STUDIO_API_KEY,
        )

        # Lazy-init: la collection viene aperta al primo retrieve
        self._collection: chromadb.Collection | None = None

    # ──────────────────────────────────────────────────────────────────────────
    # Private helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _get_collection(self) -> chromadb.Collection:
        """Apre (o restituisce dalla cache) la collection ChromaDB del sito."""
        if self._collection is not None:
            return self._collection

        if not os.path.exists(self.vector_db_path):
            raise FileNotFoundError(
                f"Vector store non trovato in: {self.vector_db_path}\n"
                "Esegui prima gli step 1-3 per indicizzare il sito."
            )

        chroma_client = chromadb.PersistentClient(path=self.vector_db_path)
        collections = chroma_client.list_collections()

        if not collections:
            raise ValueError(
                f"Nessuna collection trovata in: {self.vector_db_path}\n"
                "Esegui prima lo step 3 (embedding) per popolare il vector store."
            )

        # Usa la prima collection disponibile (coerente con come step3 la crea)
        self._collection = chroma_client.get_collection(name=collections[0].name)
        logger.info(
            "Collection '%s' aperta (%d documenti)",
            collections[0].name,
            self._collection.count(),
        )
        return self._collection

    async def _embed_query(self, query: str) -> list[float]:
        """Genera l'embedding della query tramite LM Studio."""
        response = await self._openai.embeddings.create(
            input=[query],
            model=config.EMBEDDING_MODEL,
        )
        return response.data[0].embedding

    # ──────────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────────

    async def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        score_threshold: float | None = None,
        where: dict[str, Any] | None = None,
    ) -> list[RetrievedChunk]:
        """
        Recupera i chunk più rilevanti per la query.

        Args:
            query:            Testo della domanda dell'utente.
            top_k:            Numero massimo di risultati (default: config.RAG_TOP_K).
            score_threshold:  Filtra risultati con score < threshold (default: config.RAG_SCORE_THRESHOLD).
            where:            Filtri opzionali sui metadati ChromaDB
                              (es. {"doc_type": "faq"} o {"language": "it"}).

        Returns:
            Lista di RetrievedChunk ordinata per score decrescente.
        """
        top_k            = top_k            if top_k            is not None else config.RAG_TOP_K
        score_threshold  = score_threshold  if score_threshold  is not None else config.RAG_SCORE_THRESHOLD

        logger.debug("Generazione embedding per la query: %r", query)
        query_embedding = await self._embed_query(query)

        collection = self._get_collection()

        query_kwargs: dict[str, Any] = {
            "query_embeddings": [query_embedding],
            "n_results":        min(top_k, collection.count()) if collection.count() > 0 else top_k,
            "include":          ["documents", "metadatas", "distances"],
        }
        if where:
            query_kwargs["where"] = where

        logger.debug("Esecuzione query ChromaDB (top_k=%d)...", top_k)
        results = collection.query(**query_kwargs)

        chunks: list[RetrievedChunk] = []
        ids       = results.get("ids",       [[]])[0]
        docs      = results.get("documents", [[]])[0]
        metas     = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]

        for chunk_id, doc, meta, dist in zip(ids, docs, metas, distances):
            score = 1.0 - float(dist)   # distanza coseno → similarità
            if score < score_threshold:
                continue
            chunks.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    text=doc,
                    score=score,
                    distance=float(dist),
                    metadata=meta or {},
                )
            )

        logger.info(
            "Retrieval completato: %d/%d chunk sopra la soglia (query=%r)",
            len(chunks), len(ids), query[:60],
        )
        return chunks

    def info(self) -> dict[str, Any]:
        """Restituisce informazioni diagnostiche sul vector store."""
        try:
            col = self._get_collection()
            return {
                "site_name":      self.site_name,
                "vector_db_path": self.vector_db_path,
                "collection":     col.name,
                "document_count": col.count(),
            }
        except (FileNotFoundError, ValueError) as exc:
            return {"error": str(exc)}
