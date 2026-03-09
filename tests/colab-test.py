import os
import requests
import base64
from openai import OpenAI
import requests

# 1. Configura le variabili proprio come nella tua app
# Metti qui l'URL generato da Ngrok in Colab!
LM_STUDIO_URL = "https://9290-34-7-27-186.ngrok-free.app/v1" 
LM_STUDIO_API_KEY = "colab-key" # La key non è verificata dal nostro server FastAPI, può essere qualsiasi cosa
LLM_MODEL = "Qwen/Qwen2.5-0.5B-Instruct"
EMBEDDING_MODEL = "Qwen/Qwen2-math-1.5B"

# Inizializza il client OpenAI standard
client = OpenAI(
    base_url=LM_STUDIO_URL,
    api_key=LM_STUDIO_API_KEY
)

def test_chat():
    print("--- Test 1: Generazione Testo (LLM) ---")
    try:
        response = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": "Sei un assistente AI utile e conciso che parla in italiano."},
                {"role": "user", "content": "Cos'è la Retrieval-Augmented Generation (RAG) in due frasi?"}
            ],
            temperature=0.3,
            max_tokens=200
        )
        print("🤖 Risposta AI:", response.choices[0].message.content)
        print("✅ Generazione testo completata con successo!\n")
    except Exception as e:
        print("❌ Errore Generazione:", e)


def test_embeddings():
    print("--- Test 2: Generazione Embeddings ---")
    try:
        test_text = "Questo è un testo di prova per il RAG."
        emb_response = client.embeddings.create(
            input=test_text,
            model=EMBEDDING_MODEL
        )
        embedding_vector = emb_response.data[0].embedding
        print(f"📊 Dimensione vettore embedding: {len(embedding_vector)}")
        print(f"Valori iniziali del vettore: {embedding_vector[:5]}...")
        print("✅ Generazione embeddings completata con successo!\n")
    except Exception as e:
        print("❌ Errore Embeddings:", e)


def test_image():
    print("--- Test 3: Riconoscimento Immagine nel Messaggio Chat ---")
    try:
        image_url = "https://huggingface.co/datasets/huggingface/documentation-images/resolve/main/p-blog/candy.JPG"
        response_img = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": "Sei un assistente AI che descrive le immagini in italiano."},
                {"role": "user", "content": "Descrivi l'immagine seguente.", "image_url": image_url}
            ],
            temperature=0.3,
            max_tokens=200
        )
        print("🖼️ Descrizione immagine:", response_img.choices[0].message.content)
        print("✅ Test riconoscimento immagine completato con successo!\n")
    except Exception as e:
        print("❌ Errore Riconoscimento Immagine:", e)


def test_server(tests=None):
    print(f"Connessione a: {LM_STUDIO_URL}...\n")
    if tests is None or "chat" in tests:
        test_chat()
    if tests is None or "embeddings" in tests:
        test_embeddings()
    if tests is None or "image" in tests:
        test_image()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Esegui i test del server LLM custom")
    parser.add_argument(
        "--tests",
        nargs="*",
        choices=["chat", "embeddings", "image"],
        help="Quali test eseguire (chat, embeddings, image). Lascia vuoto per tutti.",
    )
    args = parser.parse_args()

    selected = set(args.tests) if args.tests else None
    test_server(tests=selected)
