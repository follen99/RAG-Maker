# RAG Pipeline — Documentazione Completa

## 1. Panoramica Generale

La **rag_pipeline** è una pipeline ETL (Extract, Transform, Load) modulare per la costruzione di un sistema RAG (Retrieval-Augmented Generation) a partire da siti web. La pipeline esegue 4 step principali:

1. **Crawling** — Scoperta URL, download HTML/PDF e conversione in Markdown
2. **Extraction** — Pulizia testo, chunking semantico e salvataggio chunk
3. **Embedding** — Generazione embedding densi + sparse e indicizzazione su Qdrant
4. **Retrieval & Chat** — Ricerca ibrida + LLM per risposte conversazionali

L'architettura è completamente **offline-first** (nessuna dipendenza da API cloud proprietarie salvo configurazioni opzionali) e supporta **Ollama** come LLM locale di default.

---

## 2. Stack Tecnologico

| Categoria | Librerie / Strumenti | Ruolo |
|-----------|---------------------|-------|
| **Crawling** | `crawl4ai`, `aiohttp`, `playwright`, `trafilatura`, `beautifulsoup4` | Scraping statico/dinamico, estrazione testo |
| **Elaborazione PDF** | `PyMuPDF (fitz)`, `pdftotext` (poppler) | Estrazione testo da PDF searchable e scan |
| **Chunking** | `tiktoken` (cl100k_base) | Conteggio token per suddivisione semantica |
| **Embedding** | `langchain-openai`, `langchain-qdrant`, `fastembed`, `qdrant-client` | Dense (Ollama) + Sparse (BM25) |
| **Vector DB** | `Qdrant` (embedded locale) | Ricerca ibrida persistente |
| **LLM** | `httpx` + API native (Ollama / OpenAI / Google) | Generazione risposte |
| **Backend API** | `FastAPI`, `uvicorn` | Endpoint REST per chat |
| **Frontend Web** | `Flask`, `Jinja2`, `TailwindCSS` | UI chat + visualizzazione fonti |
| **Registro** | `sqlite3` (WAL mode) | Tracciamento stato estrazione/embedding |
| **Utility** | `python-dotenv`, `datasketch` (MinHash), `langdetect` | Configurazione, dedup, lingua |

---

## 3. Struttura delle Directory

```
rag_pipeline/
├── data/
│   ├── raw/<site>/               # Step 1: HTML convertito in .md + file scaricati
│   │   ├── downloads/            # PDF, DOCX, etc.
│   │   ├── site_map.xml          # Albero URL (per selezione interattiva)
│   │   └── bfs_state.json        # Checkpoint BFS (resumability)
│   ├── processed/<site>/         # Step 2: chunk semantici
│   │   ├── chunks/               # *.md con frontmatter YAML
│   │   ├── duplicates/           # Chunk duplicati (backup)
│   │   └── pipeline.db           # SQLite registry
│   └── vectorstore/<site>/       # Step 3: Qdrant (collection + vettori)
├── steps/                        # Moduli dei 4 step
│   ├── step1_crawl/              # Discovery + download
│   ├── step2_extract/            # Pulizia + chunking
│   ├── step3_embed/              # Embedding + Qdrant
│   └── step4_retrieve/           # FastAPI backend + CLI + frontend proxy
├── templates/                    # HTML per Flask
├── utils/                        # Helper (chunk_loader, dedup, etc.)
├── config.py                     # Configurazione globale (env var)
├── main.py                       # Entry point CLI della pipeline
├── app.py                        # Frontend Flask (proxy a step4)
└── pipeline_registry.py          # SQLite registry per tracciamento
```

---

## 4. Step 1 — Crawling (scoperta + download)

### 4.1 Scoperta URL

La classe `URLDiscoverer` implementa una strategia a cascata:

1. **Sitemap XML** — Parsing ricorsivo (supporta sitemap-index, gzip, news sitemap)
   - Legge `robots.txt` per direttiva `Sitemap:`
   - Percorsi standard (`/sitemap.xml`, `/wp-sitemap.xml`, ...)
2. **BFS statico (aiohttp)** — Esplorazione link HTML, rispetto robots.txt
   - Checkpoint periodici (`bfs_state.json`) per resumability
   - Max depth/pages configurabili
3. **BFS dinamico (crawl4ai)** — Attivato se BFS statico trova ≤1 URL (siti JS-heavy/SPA)
   - Usa Playwright headless per eseguire JS e catturare link reali

**Filtro URL**: Può essere fornito un file JSON (`CRAWL_URL_FILTER_FILE`) con la lista degli URL da processare, saltando la discovery.

### 4.2 Estrazione testo (due livelli)

#### Livello 1 — Trafilatura (leggero, veloce)

- Fetch HTML via `aiohttp`
- Estrazione con `trafilatura.extract()`
- **Analisi strutturale** per decidere se serve escalation a crawl4ai:
  - Tabelle incomplete (ratio righe estratte < 0.6)
  - Liste incomplete (ratio < 0.5)
  - Segnali JS dinamici (`data-src`, `v-if`, `aria-expanded="false"`)
  - Output troppo corto (< 40 parole)
  - Presenza di link scaricabili (.pdf, .docx, etc.)

#### Livello 2 — Crawl4ai (pesante, con browser)

- Avvia browser headless, inietta JS (`CRAWLER_JS_CODE`) che:
  - Esegue infinite scroll (max 5 iterazioni)
  - Espande accordion, tab, menu a discesa
  - Carica "load more" (3 click max)
  - Gestisce paginazione tabelle (FooTable, DataTables, generica)
  - Rimuove elementi di rumore (cookie banner, chat, social share)
  - Sanitizza attributi `style`/`class` su tag decorativi (previene crash parser)
  - **Rescue FAQ**: converte `<button>`/`<summary>` con testo >15 char in `<div>` (evita perdita domande)
  - **Inietta link download** inline: per ogni `<a>`/`<button>` che punta a PDF, aggiunge `"Label: URL"` dopo il contesto

- Il markdown generato da crawl4ai viene confrontato con il testo di trafilatura (word count); vince il migliore (safety net)

### 4.3 Download file

- `AsyncDownloader` con worker concorrenti (`CONCURRENT_DOWNLOADS`)
- Intercetta download via Playwright (click su link/button con estensioni target)
- Supporta MIME types: `application/pdf`, `application/zip`, `application/vnd.openxml...`

### 4.4 Salvataggio

- Markdown → `data/raw/<site>/<url_hash>.md` con frontmatter:
  ```yaml
  ---
  url: https://...
  hash: md5(content)
  ---
  ```
- File scaricati → `data/raw/<site>/downloads/`
- Mappa del sito → `site_map.xml` (usata per selezione interattiva)

---

## 5. Step 2 — Extraction (pulizia + chunking)

### 5.1 Link Filtering

`LinkFilter.should_drop()` scarta pagine con:
- >50% righe composte esclusivamente da link markdown (`[testo](url)`)
- Testo utile (senza link) <150 caratteri

### 5.2 Pulizia statica (boilerplate removal)

1. **Blacklist globale**: righe di testo (es. "Home", "Chi siamo", menu) presenti in almeno `STEP2_MIN_FILES_DEDUP` (default 3) file vengono rimosse da tutti i documenti
2. **Dedup intra-file**: righe duplicate all'interno dello stesso documento vengono eliminate

### 5.3 Pulizia LLM (opzionale)

Se `STEP2_ENABLE_LLM_CLEAN = True`, invia il testo a Ollama con prompt:
> "Elimina header, footer, menu, banner, contatti, link social. Rispondi solo con il testo pulito in Markdown."

### 5.4 Chunking semantico

`chunk_document()` implementa una strategia a cascata:

1. **Split per heading Markdown** (`#`, `##`, ...)
   - Ogni heading + suo corpo diventa una sezione
2. **Validazione dimensione** (token count via `tiktoken`)
   - Se sezione ≤ `STEP2_CHUNK_SIZE_TOKENS` (1500) → chunk accettato
   - Altrimenti → scende a livello paragrafi
3. **Split per paragrafi** (righe vuote)
   - Raggruppa paragrafi mantenendo uniti Q&A (domande con `?` non vengono separate dalla risposta)
   - Paragrafi giganti (>max_tokens) → split per frasi
4. **Merge chunk corti**
   - Chunk adiacenti con token < `max(80, 0.25*max_tokens)` vengono uniti (soft limit 1.2× max_tokens)

Parametri di tuning:
```python
_MIN_CHUNK_RATIO = 0.25      # 25% del max_tokens
_MIN_CHUNK_ABS = 80          # almeno 80 token
_SOFT_OVERFLOW_RATIO = 1.2   # sforamento consentito
```

### 5.5 PDF extraction

Due strategie, in ordine:
1. **pdftotext** (poppler-utils) — veloce, per PDF searchable
   - Se testo estratto ≥ `STEP2_PDF_MIN_CHARS` (default 50), OK
2. **Ollama Vision** (se `STEP2_ENABLE_AI_PDF = True`)
   - Renderizza ogni pagina in PNG (DPI 150)
   - Invia a Ollama con prompt: "Scrivi tutto il testo visibile nell'immagine in Markdown"

### 5.6 Salvataggio chunk

Ogni chunk viene salvato come `data/processed/<site>/chunks/<chunk_id>.md` con frontmatter YAML:

```yaml
---
chunk_id: filename__chunk_0001
source_file: pagina.md
source_url: https://...
source_type: web  # o pdf
chunk_index: 1
total_chunks: 5
---
testo del chunk...
```

---

## 6. Step 3 — Embedding (Qdrant Hybrid Search)

### 6.1 Caricamento chunk

`ChunkLoader.get_documents()`:
- Scansiona `data/processed/<site>/chunks/*.md`
- Parsing YAML frontmatter
- Restituisce lista di oggetti `Document` (LangChain compatibili)

### 6.2 Modelli di embedding

- **Dense**: `OpenAIEmbeddings` (compatibile con Ollama) — modello `EMBEDDING_MODEL` (default `qwen3-embedding:0.6b-q8_0`)
- **Sparse**: `FastEmbedSparse(model_name="Qdrant/bm25")` — BM25 locale

### 6.3 Qdrant setup

- Directory: `data/vectorstore/<site>/`
- Collection name: `site_name` con `.` e `-` convertiti in `_`
- Vettori densi: `VectorParams(size=EMBEDDING_DIM, distance=COSINE)`
- Vettori sparsi: `SparseVectorParams` per `langchain-sparse`

### 6.4 Batch processing

- Batch size: `EMBEDDING_BATCH_SIZE` (default 32)
- ID stabili: `uuid5(NAMESPACE_URL, chunk_id)`
- Per modello **E5**: prefisso `"passage: "` al testo (best practice)
- Checkpoint dopo ogni batch: aggiorna `PipelineRegistry.mark_chunks_embedded()`

### 6.5 Registro incrementale

Il `PipelineRegistry` (SQLite) tiene traccia di:
- `files`: stato estrazione (`ok/pending/error`) ed embedding (`ok/pending/skipped`)
- `chunks`: chunk con flag `embedded` (0/1)

All'avvio, Step 3 recupera solo i chunk con `embedded=0` (embedding incrementale).

---

## 7. Step 4 — Retrieval & Chat

### 7.1 Architettura a tre componenti

```
[CLI] ──HTTP──→ [FastAPI Backend:5000] ──→ [RAGChatbot] ──→ [Retriever] ──→ [Qdrant]
                      ↑                              ↑
[Flask Frontend:8080] ──proxy──→                    (same process)
```

- **FastAPI backend** (`api.py`): gestisce sessioni chat, retrieval, chiamate LLM
- **CLI interattiva** (`cli.py`): loop testuale + comandi slash
- **Flask frontend** (`app.py`): UI web, proxy verso backend (CORS)

### 7.2 Retriever (ibrido Qdrant)

```python
vectorstore.similarity_search_with_score(query, k=top_k)
```

- **Hybrid search**: combina punteggio denso (cosine) e sparse (BM25)
- **Prefisso query per E5**: `f"query: {query}"`
- Soglia di score: `RAG_SCORE_THRESHOLD` (default 0.25)
- Max chunk in contesto: `RAG_MAX_CTX_CHUNKS` (default 4)

### 7.3 RAGChatbot

**Costruzione contesto**:
```
[Fonte 1] Titolo — URL
testo chunk...

[Fonte 2] ...
```

**System prompt** (italiano):
> "Usa ESCLUSIVAMENTE le informazioni nel contesto. Se non sai, rispondi: 'Non ho informazioni su questo argomento nel materiale disponibile.'"

**History management**: mantiene ultimi `RAG_MAX_HISTORY_TURNS` (default 3) turni (6 messaggi)

**LLM provider** (configurabile via env `LLM_PROVIDER`):
| Provider | Variabili richieste |
|----------|---------------------|
| `ollama` | `OLLAMA_URL`, `OLLAMA_MODEL` |
| `openai` | `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL` |
| `google` | `GOOGLE_API_KEY`, `GOOGLE_MODEL` |

### 7.4 API Endpoints (FastAPI)

| Endpoint | Metodo | Descrizione |
|----------|--------|-------------|
| `/api/chat` | POST | Messaggio utente → `{answer, sources: [{title, url, score, text}]}` |
| `/api/reset` | POST | Azzera history sessione |
| `/api/thinking` | POST | Attiva/disattiva modalità thinking (Ollama) |
| `/api/status` | GET | Info vector store + configurazione |
| `/api/system-info` | GET | Lista campi configurabili (provider, model, top-k, etc.) |
| `/api/system-update` | POST | Aggiorna configurazione a runtime |
| `/v1/chat/completions` | POST | Endpoint compatibile OpenAI (per integrazione esterna) |

### 7.5 CLI comandi slash

| Comando | Descrizione |
|---------|-------------|
| `/help` | Lista comandi |
| `/status` | Info vector store + LLM |
| `/reset`, `/clear` | Azzera history |
| `/thinking on\|off` | Attiva/disattiva reasoning |

(Estendibile tramite registro in `commands.py`)

### 7.6 Frontend Flask

- UI moderna con gradienti, glassmorphism, responsive
- Sidebar sinistra (sessioni recenti) — mockata
- Pannello destro "RAG Sources" con schede cliccabili
- Markdown rendering tramite `marked.js`
- Typing indicator animato
- Fonti visualizzate sia inline sotto la risposta che nel pannello laterale

---

## 8. PipelineRegistry (SQLite)

### 8.1 Schema

**Tabella `files`**:
```sql
filename TEXT, site TEXT, source_type TEXT,
extract_status TEXT, embed_status TEXT,
chunks_count INT, extracted_at TEXT, embedded_at TEXT,
PRIMARY KEY (filename, site)
```

**Tabella `chunks`**:
```sql
chunk_id TEXT, site TEXT, source_file TEXT, source_url TEXT,
title TEXT, language TEXT, doc_type TEXT, date TEXT,
chunk_index INT, total_chunks INT, token_count INT,
embedded INT, created_at TEXT,
PRIMARY KEY (chunk_id, site)
```

### 8.2 Vantaggi rispetto a JSON

- **WAL mode**: nessun lock persistente dopo crash
- **Transazioni atomiche**: interruzione imprevista non corrompe i dati
- **Concorrenza**: letture/scritture simultanee senza blocchi
- **Incrementale**: Step 3 legge solo `embedded=0`

### 8.3 Flusso tipico

**Step 2**:
```python
registry = PipelineRegistry(site_name, processed_dir)
if not registry.is_extracted(filename):
    # processa...
    registry.mark_extracted(filename, "ok", chunks=5, source_type="web")
    registry.save_chunks_batch(chunk_entries)
```

**Step 3**:
```python
pending = registry.get_chunks_to_embed()  # embedded=0
for batch in batches:
    # embedding...
    registry.mark_chunks_embedded([c["chunk_id"] for c in batch])
registry.mark_file_embedded(filename)
```

---

## 9. Utility e Algoritmi Chiave

### 9.1 Deduplicazione chunk

`utils/run_chunk_dedup_only.py` esegue due tipi di dedup:

**Inter-chunk** (cross-file):
- Usa `ChunkDeduplicator` (MinHash + Jaccard)
- Soglia default `CHUNK_DEDUP_THRESHOLD = 0.72`
- I chunk duplicati vengono spostati in `duplicates/` e rimossi dal DB

**Intra-chunk** (ripetizioni interne):
- Divide il testo in blocchi (paragrafi separati da riga vuota)
- Confronto Jaccard su shingle di 4 parole
- Soglia `_INTRA_BLOCK_SIMILARITY = 0.85`
- Originale salvato come `.original.md`

### 9.2 Canonicalizzazione URL

```python
def canonicalize_url(url: str) -> str:
    # Rimuove frammenti (#)
    # Normalizza scheme e netloc in lowercase
    # Rimuove tracking params (utm_*, fbclid, gclid, etc.)
    # Path: rimuove trailing slash
```

### 9.3 Token counting

Usa `tiktoken.get_encoding("cl100k_base")` (stesso tokenizer di GPT-4). Fallback: `len(text)//4`.

### 9.4 Site Map (selezione interattiva)

- Costruisce albero gerarchico dagli URL scoperti
- Serializzazione in XML (`site_map.xml`)
- Supporta selezione/deselezione URL prima del crawl
- Integrato con `--interactive-crawl` flag

---

## 10. Configurazione (config.py + .env)

| Variabile | Default | Descrizione |
|-----------|---------|-------------|
| **Crawling** |||
| `BFS_MAX_DEPTH` | 3 | Profondità massima BFS |
| `BFS_MAX_PAGES` | 100 | Max pagine da visitare |
| `CONCURRENT_DOWNLOADS` | 5 | Download paralleli |
| `CHECKPOINT_INTERVAL` | 30 | Salvataggio stato ogni N URL |
| **Extraction** |||
| `STEP2_CHUNK_SIZE_TOKENS` | 1500 | Token per chunk |
| `STEP2_CHUNK_OVERLAP` | 150 | Overlap tra chunk (non usato attualmente) |
| `STEP2_ENABLE_LLM_CLEAN` | False | Pulizia via Ollama |
| `STEP2_ENABLE_AI_PDF` | False | OCR PDF via Ollama Vision |
| **Embedding** |||
| `EMBEDDING_MODEL` | qwen3-embedding:0.6b-q8_0 | Modello dense |
| `EMBEDDING_DIM` | 1024 | Dimensione vettori |
| `EMBEDDING_BATCH_SIZE` | 32 | Batch size |
| **Retrieval** |||
| `RAG_TOP_K` | 8 | Chunk recuperati |
| `RAG_SCORE_THRESHOLD` | 0.25 | Soglia minima score |
| `RAG_MAX_CTX_CHUNKS` | 4 | Chunk passati al LLM |
| `RAG_TEMPERATURE` | 0.6 | Creatività risposte |
| `RAG_MAX_TOKENS` | 4096 | Max token output |
| `RAG_MAX_HISTORY_TURNS` | 3 | Turni di history |
| **LLM** |||
| `LLM_PROVIDER` | ollama | ollama/openai/google |
| `OLLAMA_URL` | http://localhost:11434/api/chat | Endpoint chat |
| `OLLAMA_BASE_URL` | http://localhost:11434/v1 | Endpoint embeddings |
| `OLLAMA_MODEL` | qwen3.5:4b-q4_K_M | Modello chat |
| `OPENAI_API_KEY` | "" | Per OpenAI/OpenRouter |
| `OPENAI_BASE_URL` | https://openrouter.ai/api/v1 | Base URL |
| `GOOGLE_API_KEY` | "" | Per Gemini |

---

## 11. Esecuzione della Pipeline

### 11.1 Comandi base

```bash
# Crawl + Extraction + Embedding (default)
python main.py pydantic-ai

# Solo crawl di un sito con sitemap
python main.py https://example.com/sitemap.xml --steps 1

# Solo extraction (se già crawllato)
python main.py pydantic-ai --steps 2

# Solo embedding incrementale
python main.py pydantic-ai --steps 3

# Chatbot RAG (avvia backend + CLI)
python main.py pydantic-ai --steps 4

# Singola pagina (senza discovery)
python main.py https://example.com/pagina --single-page --steps 1

# Forza ricrawling e reprocessing
python main.py pydantic-ai --overwrite

# Modalità interattiva (mostra mappa sito prima del crawl)
python main.py https://example.com --interactive-crawl --steps 1
```

### 11.2 Avvio frontend web

```bash
# Avvia Flask (dopo aver avviato step 4 con backend)
python app.py pydantic-ai --port 8080

# Frontend su http://localhost:8080
# Backend FastAPI su http://localhost:5000 (automatico con --steps 4)
```

### 11.3 Utility

```bash
# Deduplicazione chunk
python utils/run_chunk_dedup_only.py --site cagliariportaaporta.it --dry-run

# Test caricamento chunk (step 5 temporaneo)
python main.py pydantic-ai --steps 5
```

---

## 12. Flussi Dati Dettagliati

### 12.1 Pipeline completa (steps 1-3)

```
URL sitemap
    ↓
[Step 1] URLDiscoverer (sitemap → BFS statico → BFS dinamico)
    ↓
Lista URL → CrawlerStep (trafilatura → crawl4ai)
    ↓
Markdown + PDF → data/raw/<site>/
    ↓
[Step 2] ExtractionStep
    ├── LinkFilter (scarta pagine spam)
    ├── build_line_blacklist (boilerplate globale)
    ├── apply_static_clean (rimuove blacklist + dedup intra-file)
    ├── (opzionale) call_ollama_cleaner
    ├── chunk_document (heading → paragrafi → frasi → token)
    └── salva chunk → data/processed/<site>/chunks/
    ↓
[Step 3] EmbeddingStep
    ├── ChunkLoader.get_documents()
    ├── PipelineRegistry.get_chunks_to_embed() (embedded=0)
    ├── OpenAIEmbeddings (dense) + FastEmbedSparse (BM25)
    ├── Qdrant.add_documents() (batch)
    └── PipelineRegistry.mark_chunks_embedded()
```

### 12.2 Retrieval & Chat (step 4)

```
User query (CLI/HTTP)
    ↓
FastAPI /api/chat → RAGChatbot.answer_for_ui()
    ↓
Retriever.retrieve()
    ├── Qdrant hybrid search (top_k=8)
    ├── score_threshold=0.25
    └── RetrievedChunk[] (max 4 per contesto)
    ↓
_build_context() → stringa con [Fonte X] Titolo — URL \n testo
    ↓
_build_messages() → system + history + user (con contesto)
    ↓
_call_llm() (provider: ollama/openai/google)
    ↓
answer_text + sources (url, title, score)
    ↓
Response JSON → CLI print / Flask frontend render
```

---

## 13. Estensibilità e Design Pattern

### 13.1 Aggiungere un nuovo step

1. Creare cartella `steps/step5_xxx/`
2. Implementare classe con metodo `async run()`
3. Registrare in `main.py` sotto `steps_to_run`

### 13.2 Aggiungere un comando slash alla CLI

```python
# steps/step4_retrieve/commands.py
@register("/mio_comando", "Descrizione")
async def handle_mio_comando(retriever, args: list[str]) -> str:
    return "Risultato del comando"
```

### 13.3 Aggiungere un nuovo provider LLM

1. Modificare `RAGChatbot._provider()` per riconoscere il nuovo provider
2. Implementare metodo `_call_<provider>(messages)`
3. Aggiungere variabili di configurazione in `config.py`
4. Aggiorvare `/api/system-info` e `/api/system-update`

### 13.4 Personalizzare il chunking

Modificare i parametri in `steps/step2_extract/semantic_chunker.py`:
- `_MIN_CHUNK_RATIO`, `_MIN_CHUNK_ABS`, `_SOFT_OVERFLOW_RATIO`
- O override via config (da implementare)

---

## 14. Risoluzione Problemi Comuni

| Problema | Possibile causa | Soluzione |
|----------|----------------|------------|
| `crawl4ai` fallisce con JS | Playwright non installato | `playwright install chromium` |
| PDF non estratti | `pdftotext` mancante | `apt install poppler-utils` (Linux) o `brew install poppler` (Mac) |
| Embedding fallisce | Ollama non ha il modello | `ollama pull qwen3-embedding:0.6b-q8_0` |
| Qdrant collection not found | Step 3 non eseguito | `python main.py sito --steps 3` |
| Frontend non vede backend | Backend non avviato | Eseguire prima `python main.py sito --steps 4` in un terminale separato |
| Chunk duplicati nel DB | Dedup non eseguito | `python utils/run_chunk_dedup_only.py --site nome_sito` |

---

## 15. Dipendenze di Sistema

- **Python 3.10+**
- **Playwright browsers**: `playwright install chromium`
- **poppler-utils** (opzionale, per pdftotext)
- **Ollama** (per LLM e embedding locali) — [ollama.com](https://ollama.com)

---

## 16. Limitazioni e Roadmap

**Limitazioni attuali**:
- Nessun supporto a crawling autenticato (login)
- Nessun sistema di caching per embedding (riprocessa tutti i chunk se `--overwrite`)
- `only_unembedded` in `ChunkLoader` è ignorato (sempre tutti i chunk)

**Possibili estensioni future**:
- Supporto a ChromaDB/Pinecone come alternative a Qdrant
- Streaming delle risposte (SSE/WebSocket)
- Persistenza delle sessioni chat (salvataggio history)
- Reranking dei chunk recuperati (Cross-encoder)
- Modalità "agentica" con tool calling

---

*Documentazione generata il 2026-05-17 a partire dal codice sorgente della pipeline.*