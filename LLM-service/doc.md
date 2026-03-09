# Documentazione Server LLM Custom (Compatibile OpenAI)

Questo documento fornisce le specifiche per integrare il server LLM ospitato su Google Colab all'interno di un'architettura RAG (Retrieval-Augmented Generation). Il server espone un'interfaccia API al 100% compatibile con lo standard OpenAI.

## 1. Configurazione Globale (.env)
Poiché il server è esposto tramite Ngrok, l'URL di base cambierà ad ogni avvio del notebook Colab. L'agente dovrà configurare l'applicazione per leggere l'URL dalle variabili d'ambiente.

**Variabili d'ambiente richieste:**
```env
# Sostituire con l'URL fornito dall'output della Cella 4 di Colab
CUSTOM_LLM_BASE_URL="https://<tuo-ngrok-id>.ngrok-free.app/v1"
CUSTOM_LLM_API_KEY="non-richiesta" # Inserire una stringa fittizia se il client lo richiede
```

## 2. Modelli Disponibili
Il server carica in VRAM i seguenti modelli. Devono essere passati come parametro `model` nelle rispettive chiamate API:
- **LLM / Generazione Testo:** `Qwen/Qwen3.5-0.8B`
- **Embedding / Vettorializzazione:** `Qwen/Qwen3-Embedding-0.6B`

## 3. Endpoints Esposti

### A. Generazione Testo (Chat)
Endpoint dedicato alla generazione delle risposte nel sistema RAG.
- **URL:** `POST /v1/chat/completions`
- **Payload supportato:** Standard OpenAI (`messages`, `temperature`, `max_tokens`, `model`).
- **Nota sulle Immagini:** L'endpoint supporta anche messaggi multimodali (testo + `image_url`) convertendoli automaticamente nel formato richiesto da Hugging Face.

**Esempio di inizializzazione client (Python):**
```python
from openai import AsyncOpenAI
import os

client = AsyncOpenAI(
    base_url=os.getenv("CUSTOM_LLM_BASE_URL"),
    api_key="sk-fake-key" # Qualsiasi stringa
)

# Chiamata di esempio nel RAG
response = await client.chat.completions.create(
    model="Qwen/Qwen3.5-0.8B",
    messages=[
        {"role": "system", "content": "Sei un assistente utile."},
        {"role": "user", "content": "Usa il contesto RAG per rispondere..."}
    ],
    temperature=0.7,
    max_tokens=512
)
```

### B. Generazione Embeddings
Endpoint dedicato alla creazione dei vettori per la knowledge base del RAG. Utilizza `SentenceTransformer` sotto il cofano, ma restituisce la risposta nel formato OpenAI.
- **URL:** `POST /v1/embeddings`
- **Payload supportato:** Standard OpenAI (`input`, `model`).

**Esempio di inizializzazione client (Python):**
```python
# Creazione embedding per il Vector Database
response = await client.embeddings.create(
    model="Qwen/Qwen3-Embedding-0.6B",
    input="Testo del documento da indicizzare nel RAG"
)
vector = response.data[0].embedding
```

### C. Lista Modelli
- **URL:** `GET /v1/models`
Restituisce la lista formattata dei due modelli caricati per compatibilità con i frontend standard (es. LM Studio, Chatbot UI).

## 4. Direttive per l'AI Agent
1. **Sostituire OpenAI standard:** Ovunque nel codice del RAG venga utilizzato il client standard per contattare i server di OpenAI, inizializza un nuovo client passando `base_url=CUSTOM_LLM_BASE_URL`.
2. **Modelli hardcoded:** Assicurati che le funzioni di embedding richiamino specificamente `"Qwen/Qwen3-Embedding-0.6B"` e quelle di inferenza `"Qwen/Qwen3.5-0.8B"`. Non usare nomi come `gpt-3.5-turbo` o `text-embedding-3-small`.
3. **Gestione Errori:** Poiché è un server Colab, imposta dei timeout adeguati sulle chiamate API HTTP (ad esempio 60-120 secondi per la generazione) per evitare crash in caso di generazione lenta.