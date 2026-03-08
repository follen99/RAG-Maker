import os
import json
import logging
from typing import List, Dict, Any

from openai import AsyncOpenAI
import chromadb

import config
from utils import get_site_name

logger = logging.getLogger(__name__)

class EmbeddingStep:
    def __init__(self, sitemap_url: str):
        self.site_name = get_site_name(sitemap_url)
        self.processed_dir = os.path.join(config.PROCESSED_DIR, self.site_name)
        self.chunks_dir = os.path.join(self.processed_dir, "chunks")
        self.manifest_path = os.path.join(self.processed_dir, config.MANIFEST_FILENAME)
        self.vector_db_dir = os.path.join(config.VECTOR_DB_DIR, self.site_name)

    async def run(self) -> None:
        logger.info("--- STEP 3: Embedding & Vector DB ---")
        if not os.path.exists(self.manifest_path):
            logger.error(f"Manifest not found: {self.manifest_path}. Eseguire prima lo Step 2.")
            return

        logger.info("Caricamento del manifest in corso...")
        with open(self.manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)

        if not manifest:
            logger.warning("Manifest vuoto. Nessun chunk da processare.")
            return
            
        logger.info(f"Connessione a LM Studio {config.LM_STUDIO_URL} per embedding con modello {config.EMBEDDING_MODEL}...")
        
        # Inizializza il client OpenAI per LM Studio
        client = AsyncOpenAI(
            base_url=config.LM_STUDIO_URL,
            api_key=config.LM_STUDIO_API_KEY
        )

        logger.info(f"Inizializzazione database vettoriale in {self.vector_db_dir}...")
        os.makedirs(self.vector_db_dir, exist_ok=True)
        chroma_client = chromadb.PersistentClient(path=self.vector_db_dir)
        
        # Collection name for chroma must be valid (3-63 chars, alphanumeric, starts/ends config pattern)
        collection_name = self.site_name.replace(".", "-").replace("_", "-")
        if len(collection_name) < 3:
            collection_name += "-col"
        elif len(collection_name) > 63:
            collection_name = collection_name[:63]
            
        # Ensure it doesn't end with hyphen
        collection_name = collection_name.strip("-")

        collection = chroma_client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"}
        )

        texts: List[str] = []
        metadatas: List[Dict[str, Any]] = []
        ids: List[str] = []

        logger.info(f"Lettura testi da {len(manifest)} chunk...")
        for item in manifest:
            chunk_id = item["chunk_id"]
            chunk_file = os.path.join(self.chunks_dir, f"{chunk_id}.md")
            if not os.path.exists(chunk_file):
                logger.warning(f"File mancante per il chunk {chunk_id}, ignorato.")
                continue
                
            with open(chunk_file, "r", encoding="utf-8") as cf:
                content = cf.read()
                
            clean_text = self._strip_yaml_header(content)
            
            texts.append(clean_text)
            
            # ChromaDB accepts metadatas as str, int, float, bool
            meta = {
                "chunk_index": int(item.get("chunk_index", 0)),
                "total_chunks": int(item.get("total_chunks", 1)),
                "source_file": str(item.get("source_file", "")),
                "source_url": str(item.get("source_url", "")),
                "doc_type": str(item.get("doc_type", "unknown")),
                "language": str(item.get("language", "unknown")),
                "date": str(item.get("date", "")),
                "title": str(item.get("title", "")),
            }
            metadatas.append(meta)
            ids.append(chunk_id)

        batch_size = config.EMBEDDING_BATCH_SIZE
        total = len(texts)
        logger.info(f"Embedding e salvataggio di {total} documenti (batch_size={batch_size})...")
        
        # Process and ingest in batches
        for i in range(0, total, batch_size):
            batch_texts = texts[i:i + batch_size]
            batch_ids = ids[i:i + batch_size]
            batch_metadatas = metadatas[i:i + batch_size]

            # Generate embeddings via LM Studio
            try:
                response = await client.embeddings.create(
                    input=batch_texts,
                    model=config.EMBEDDING_MODEL
                )
                
                # Extract embeddings from response
                embeddings_list = [item.embedding for item in response.data]

                # Upsert into Chroma database
                collection.upsert(
                    ids=batch_ids,
                    documents=batch_texts,
                    embeddings=embeddings_list,
                    metadatas=batch_metadatas
                )
                
                logger.info(f"Processato batch {i // batch_size + 1}/{(total + batch_size - 1) // batch_size}")
                
            except Exception as e:
                logger.error(f"Errore durante la generazione dell'embedding per il batch {i // batch_size + 1}: {e}")

        logger.info(f"Step 3 completato! {total} vettori salvati in: {self.vector_db_dir}")

    def _strip_yaml_header(self, text: str) -> str:
        """Rimuove l'header YAML che inizia e finisce con '---'."""
        if text.startswith("---"):
            parts = text.split("---", 2)
            if len(parts) >= 3:
                return parts[2].strip()
        return text.strip()
