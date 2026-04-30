Questa è una documentazione tecnica approfondita della codebase **rag_pipeline**, un ecosistema modulare per la trasformazione di siti web in agenti conversazionali basati su RAG (Retrieval-Augmented Generation).

---

# Documentazione Tecnica: rag_pipeline

## 1. Architettura di Sistema
Il sistema adotta un'architettura a pipeline sequenziale suddivisa in quattro fasi indipendenti, orchestrate da un entrypoint CLI (`main.py`) e supportate da un registro di stato persistente basato su SQLite.

### Componenti Core:
*   **Orchestratore (`main.py`):** Gestisce il flusso di esecuzione, il parsing degli argomenti CLI e l'inizializzazione dei singoli step.
*   **Registro della Pipeline (`pipeline_registry.py`):** Un database SQLite locale (`pipeline.db`) configurato in **WAL (Write-Ahead Logging) mode** per gestire la persistenza atomica dello stato di processamento di ogni file e ogni chunk.
*   **Gestore Configurazione (`config.py`):** Centralizza parametri LLM, soglie di retrieval, percorsi di sistema e variabili d'ambiente.

---

## 2. Analisi dei Moduli (Steps)

### Step 1: Crawl & Discovery (`steps/step1_crawl/`)
Il modulo è progettato per mappare e scaricare il contenuto testuale e i file allegati.

*   **Discovery Engine (`discovery.py`):**
    *   **Sitemap Parsing:** Supporta sitemap XML ricorsive, indici di sitemap e file compressi (.gz).
    *   **BFS Statico:** Crawling asincrono (aiohttp) con gestione dei limiti di profondità e rispetto del `robots.txt`.
    *   **BFS Dinamico:** Utilizza **Crawl4AI/Playwright** per navigare siti basati su JavaScript (SPA) dove i link non sono presenti nell'HTML statico.
*   **Extraction Strategy (`crawler.py` & `html_extractor.py`):**
    *   **Tier 1 (Trafilatura):** Estrazione veloce e leggera tramite libreria Trafilatura.
    *   **Tier 2 (Escalation):** Se l'output Tier 1 è insufficiente (pochi caratteri, tabelle/liste incomplete, segnali JS dinamici), il sistema scala automaticamente all'uso di un browser headless.
*   **JS Injection (`js_scripts.py`):** Script iniettati nel browser per:
    *   Espandere sezioni collassate (accordion, tab, "load more").
    *   Sanitizzare il DOM rimuovendo boilerplate (header, footer, cookie banner).
    *   Eseguire il rescue di testo in tag `<button>` e `<summary>` (spesso ignorati dai parser MD).
*   **Download Manager (`downloader.py`):** Gestore asincrono parallelo per il recupero di asset (`.pdf`, `.docx`, `.xlsx`, ecc.).

### Step 2: Extraction & Cleaning (`steps/step2_extract/`)
Trasforma i file grezzi in unità informative minime (chunk) arricchite.

*   **PDF Intelligence (`pdf_extractor.py`):**
    *   **Analisi Bi-livello:** Tenta prima l'estrazione testuale tramite `pdftotext`. In caso di fallimento (PDF scansionati), attiva un fallback **Vision-to-Text** utilizzando modelli multimodali tramite Ollama.
*   **Link Filtering (`link_filter.py`):** Algoritmo per scartare pagine "spazzatura" (es. pagine composte solo da link di navigazione o con ratio testo/link troppo basso).
*   **Semantic Chunker (`semantic_chunker.py`):**
    *   **Suddivisione Gerarchica:** Divide il testo seguendo la struttura Markdown (H1-H6), poi per paragrafi e infine per frasi.
    *   **Logica Q&A:** Mantiene unite le coppie domanda-risposta rilevate per preservare il contesto.
    *   **Merge Ottimizzato:** Unisce chunk adiacenti troppo piccoli per garantire che ogni unità superi una soglia minima di token (definito da `_MIN_CHUNK_RATIO`).
*   **LLM Cleaning (`cleaners.py`):** (Opzionale) Utilizza un LLM locale per riscrivere il testo rimuovendo rumore residuo e formattandolo in Markdown pulito.

### Step 3: Embedding & Indexing (`steps/step3_embed/`)
Responsabile della vettorizzazione e del caricamento nel Vector Store.

*   **Tecnologia Database:** **Qdrant** (esecuzione locale su filesystem).
*   **Hybrid Indexing:**
    *   **Dense Embeddings:** Utilizza `langchain-openai` interfacciato con l'API compatibile di Ollama/LM Studio.
    *   **Sparse Embeddings:** Implementa **BM25** tramite `FastEmbedSparse` per migliorare la ricerca su parole chiave esatte.
*   **Processamento Incrementale:** Grazie al `PipelineRegistry`, lo step identifica solo i nuovi chunk non ancora indicizzati (`embedded = 0`), evitando ricalcoli costosi.

### Step 4: Retrieval & Chat (`steps/step4_retrieve/`)
Interfaccia di interrogazione e logica del chatbot.

*   **API Layer (`api.py`):** Backend **FastAPI** che espone endpoint per chat, reset history e diagnostica dello stato.
*   **Retriever ibrido (`retriever.py`):**
    *   Esegue ricerche **Hybrid (Dense + Sparse)** su Qdrant.
    *   Applica filtri di soglia (`RAG_SCORE_THRESHOLD`) per garantire la pertinenza.
*   **RAG Engine (`chatbot.py`):**
    *   **Context Building:** Assembla i top-K chunk recuperati in un prompt strutturato.
    *   **Ollama Native Support:** Usa l'API nativa di Ollama per supportare la modalità **"thinking"** (fondamentale per modelli come DeepSeek-R1).
    *   **History Management:** Gestione della memoria a turni limitati (`RAG_MAX_HISTORY_TURNS`) per prevenire la saturazione del contesto.

---

## 3. Stack Tecnologico e Dipendenze

| Categoria | Tecnologie Adottate |
| :--- | :--- |
| **Orchestration** | Python 3.11+, Asyncio |
| **Crawling** | Crawl4AI, Playwright, Trafilatura, BeautifulSoup4 |
| **LLM Inference** | Ollama (API Nativa), OpenAI-compatible API |
| **Vector DB** | Qdrant (Local Path Mode) |
| **Embedding** | FastEmbed (BM25), LangChain-Qdrant |
| **Backend** | FastAPI, Uvicorn |
| **Frontend** | Flask, Jinja2, Tailwind CSS, Marked.js (Markdown render) |
| **Persistenza** | SQLite (WAL Mode) |
| **PDF Processing** | PyMuPDF (fitz), Poppler (`pdftotext`) |

---

## 4. Specifiche del Data Flow

1.  **Ingestion:** URL -> `RAW_DIR` (Markdown con frontmatter YAML).
2.  **Processing:** `RAW_DIR` -> Estrazione PDF/MD -> `PROCESSED_DIR/chunks/` (File MD individuali).
3.  **Metadata:** Ogni chunk contiene metadati nel frontmatter: `chunk_id`, `source_url`, `source_type`, `chunk_index`, `total_chunks`.
4.  **Indexing:** Chunk -> Embedding -> Qdrant Collection (nominata basandosi sul dominio del sito).
5.  **Retrieval:** Query -> Hybrid Search -> Context Injection -> LLM Response.

---

## 5. Caratteristiche Avanzate di Sviluppo

*   **Resumability:** Ogni fase (Crawl, Extraction, Embedding) può essere interrotta e ripresa. Il Crawler salva uno stato `.bfs_state`, mentre le fasi successive usano il registro SQLite.
*   **Multi-Site Isolation:** Il sistema isola i dati per dominio (`data/processed/sito_com/`). Il `PipelineRegistry` garantisce che le operazioni su un sito non influenzino gli altri, pur mantenendo lo stesso schema DB.
*   **Safety Net:** Durante il crawling, se il rendering dinamico (Crawl4AI) produce meno testo della versione statica (Trafilatura), il sistema adotta automaticamente la versione più ricca.
*   **Token Optimization:** Integrazione di `tiktoken` per il conteggio preciso dei token basato sul modello `cl100k_base` (GPT-4/Qwen).

---

## 6. Configurazione e Tuning (Parametri Critici)

*   `RAG_SCORE_THRESHOLD` (Default: 0.25): Filtra i chunk irrilevanti recuperati dal vector store.
*   `STEP2_CHUNK_SIZE_TOKENS` (Default: 1500): Dimensione target per la segmentazione semantica.
*   `BFS_MAX_PAGES` (Default: 100): Limite massimo di discovery per evitare loop infiniti su siti dinamici.
*   `RAG_MAX_CTX_CHUNKS` (Default: 4): Numero massimo di chunk inviati al prompt finale dell'LLM.