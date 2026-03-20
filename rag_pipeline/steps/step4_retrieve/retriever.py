"""
retriever.py — Step 4: Retrieval dal database vettoriale Qdrant.

Utilizza Hybrid Search (BM25 + Dense Embeddings) per recuperare i chunk
più rilevanti. Restituisce oggetti RetrievedChunk per la massima
compatibilità con il chatbot esistente.
"""

from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass, field
from typing import Any

from qdrant_client import QdrantClient
from langchain_qdrant import QdrantVectorStore, RetrievalMode, FastEmbedSparse
from langchain_openai import OpenAIEmbeddings

# Aggiunge la root della pipeline al path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from utils import get_site_name

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    """Un singolo risultato restituito dal retriever. (Interfaccia immutata)"""
    chunk_id: str
    text: str
    score: float          # Similarità ibrida calcolata da Qdrant
    distance: float       # In Qdrant lo score è già normalizzato, mappiamo di conseguenza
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
    """Gestisce la connessione a Qdrant e il retrieval ibrido dei chunk."""

    def __init__(self, sitemap_url: str) -> None:
        self.site_name      = get_site_name(sitemap_url)
        self.vector_db_path = os.path.join(config.VECTOR_DB_DIR, self.site_name)
        
        self._vectorstore: QdrantVectorStore | None = None

    def _get_vectorstore(self) -> QdrantVectorStore:
        """Inizializza il vector store in modalità lazy."""
        if self._vectorstore is not None:
            return self._vectorstore

        if not os.path.exists(self.vector_db_path):
            raise FileNotFoundError(
                f"Vector store non trovato in: {self.vector_db_path}\n"
                "Esegui prima gli step 1-3 per indicizzare il sito."
            )

        collection_name = self.site_name.replace(".", "_").replace("-", "_")
        client = QdrantClient(path=self.vector_db_path)
        
        if not client.collection_exists(collection_name):
            raise ValueError(
                f"La collection '{collection_name}' non esiste nel database Qdrant.\n"
                "Esegui prima lo step 3 (Embedding) per crearla e popolarla."
            )

        # Inizializza gli embedding come in Step 3
        dense_embeddings = OpenAIEmbeddings(
            openai_api_base=config.OLLAMA_URL.replace("/api/chat", "/v1"),
            openai_api_key="ollama",
            model=config.EMBEDDING_MODEL,
            check_embedding_ctx_length=False
        )
        sparse_embeddings = FastEmbedSparse(model_name="Qdrant/bm25")
        
        self._vectorstore = QdrantVectorStore(
            client=client,
            collection_name=collection_name,
            embedding=dense_embeddings,
            sparse_embedding=sparse_embeddings,
            retrieval_mode=RetrievalMode.HYBRID
        )
        
        return self._vectorstore

    async def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        score_threshold: float | None = None,
        where: dict[str, Any] | None = None,
    ) -> list[RetrievedChunk]:
        """
        Recupera i chunk più rilevanti per la query usando LangChain+Qdrant,
        ma restituisce la lista di RetrievedChunk attesa dal tuo chatbot.
        """
        top_k           = top_k if top_k is not None else config.RAG_TOP_K
        score_threshold = score_threshold if score_threshold is not None else config.RAG_SCORE_THRESHOLD

        vectorstore = self._get_vectorstore()

        # Logica E5 del collega: prepende "query: " se il modello è un E5
        search_query = query
        if "e5" in config.EMBEDDING_MODEL.lower():
            search_query = f"query: {query}"

        # Esecuzione query ibrida
        logger.debug(f"Esecuzione query Qdrant (Hybrid, top_k={top_k})...")
        
        # In Qdrant il filtro `where` va passato al client tramite modelli specifici,
        # per semplicità di integrazione con la tua pipeline (se dove=None) usiamo base search.
        results = vectorstore.similarity_search_with_score(search_query, k=top_k)

        chunks: list[RetrievedChunk] = []
        for doc, score in results:
            # Rimuoviamo il tag "[---KEYWORDS---]" come faceva il collega nel suo codice
            text = doc.page_content
            if "[---KEYWORDS---]" in text:
                text = text.split("[---KEYWORDS---]")[0].strip()
                
            # Nota: i punteggi di Qdrant hybrid sono tipicamente > 0.
            if score < score_threshold:
                continue
                
            chunks.append(
                RetrievedChunk(
                    chunk_id=doc.metadata.get("chunk_id", "unknown"),
                    text=text,
                    score=float(score),
                    distance=1.0 - float(score), # Mapping simulato
                    metadata=doc.metadata,
                )
            )

        logger.info(
            "Retrieval completato: %d chunk sopra la soglia (query=%r)",
            len(chunks), query[:60],
        )
        return chunks

    def info(self) -> dict[str, Any]:
        """Restituisce informazioni diagnostiche sul vector store."""
        try:
            vs = self._get_vectorstore()
            client = vs.client
            collection_name = vs.collection_name
            # Recupera il numero di documenti dalla collection
            collection_info = client.get_collection(collection_name)
            
            return {
                "site_name":      self.site_name,
                "vector_db_path": self.vector_db_path,
                "collection":     collection_name,
                "document_count": collection_info.points_count,
            }
        except Exception as exc:
            return {"error": str(exc)}