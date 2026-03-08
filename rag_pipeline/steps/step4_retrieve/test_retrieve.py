"""
Script di test per il retrieve dal database vettoriale (Chroma).

Si connette a LM Studio per generare l'embedding della query.
"""

import os
import sys
import asyncio
import chromadb
from openai import OpenAI

# Aggiunge root al path per importare config e utils
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))

import config
from utils import get_site_name

# Configurazione
SITE_URL = "https://cagliariportaaporta.it/" 
SITE_NAME = get_site_name(SITE_URL)
CHROMA_PATH = os.path.join(config.VECTOR_DB_DIR, SITE_NAME)

print(f"Puntando al DB in: {CHROMA_PATH}")

def test_query():
    # Inizializza client Chroma moderno
    if not os.path.exists(CHROMA_PATH):
        print(f"[ERROR] Directory non trovata: {CHROMA_PATH}")
        return

    client = chromadb.PersistentClient(path=CHROMA_PATH)
    
    # Recupera la lista dei collection disponibili
    collections = client.list_collections()
    print("Collections disponibili:", [c.name for c in collections])
    
    if not collections:
        print("Nessuna collection trovata nel DB vettoriale.")
        return

    collection = client.get_collection(name=collections[0].name)
    
    ################## QUERY NEL DB ######################
    query_text = "raccolta differenziata cagliari corso vittorio emanuele"
    print(f"\nQuery: '{query_text}'")
    
    # Per interrogare, dobbiamo generare l'embedding della query tramite LM Studio
    print(f"Generazione embedding via LM Studio ({config.LM_STUDIO_URL})...")
    openai_client = OpenAI(base_url=config.LM_STUDIO_URL, api_key=config.LM_STUDIO_API_KEY)
    
    response = openai_client.embeddings.create(
        input=[query_text],
        model=config.EMBEDDING_MODEL
    )
    query_embedding = response.data[0].embedding

    # Esegui la query usando l'embedding generato
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=3,
        include=["documents", "metadatas", "distances"]
    )

    print("\nRisultati della query:")
    for i in range(len(results["ids"][0])):
        doc = results["documents"][0][i]
        meta = results["metadatas"][0][i]
        dist = results["distances"][0][i]
        print(f"\n[{i+1}] Score: {1-dist:.4f} (Dist: {dist:.4f})")
        print(f"ID: {results['ids'][0][i]}")
        print(f"URL: {meta.get('source_url')}")
        print(f"Titolo: {meta.get('title')}")
        print("-" * 20)
        print(f"Content: {doc[:2000]}...")

if __name__ == "__main__":
    test_query()
