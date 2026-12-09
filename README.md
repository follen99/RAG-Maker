# RAG Pipeline — Documentazione Tecnica

---

## Abstract

Questa pipeline permette di costruire un **chatbot basato su RAG (Retrieval-Augmented Generation)** a partire da qualsiasi sito web, senza alcuna configurazione manuale dei dati. Basta fornire l'URL del sito (o di una sua sitemap): il sistema si occupa autonomamente di raccogliere il contenuto, pulirlo, indicizzarlo e renderlo interrogabile tramite una chat intelligente.

L'utente finale può fare domande in linguaggio naturale e ricevere risposte precise, basate esclusivamente sul contenuto del sito scelto, con indicazione delle fonti. Il sistema gira interamente in locale, sfruttando modelli LLM locali tramite Ollama — senza inviare dati a cloud esterni.

---

## Indice

1. [Panoramica dell'architettura](#1-panoramica-dellarchitettura)
2. [Struttura del progetto](#2-struttura-del-progetto)
3. [Step 1 — Crawl](#3-step-1--crawl)
4. [Step 2 — Extraction](#4-step-2--extraction)
5. [Step 3 — Embedding](#5-step-3--embedding)
6. [Step 4 — Retrieval & Chatbot](#6-step-4--retrieval--chatbot)
7. [Registro condiviso (PipelineRegistry)](#7-registro-condiviso-pipelineregistry)
8. [Configurazione](#8-configurazione)
9. [Interfacce utente](#9-interfacce-utente)
10. [Esempi d'uso](#10-esempi-duso)
11. [Flusso dati end-to-end](#11-flusso-dati-end-to-end)

---

## 1. Panoramica dell'architettura

La pipeline è suddivisa in **4 step sequenziali e indipendenti**, orchestrati da `main.py`. Ogni step può essere eseguito separatamente, ed è possibile riprendere l'elaborazione da qualsiasi punto senza riprocessare ciò che è già stato fatto.

![pipeline_representation](assets/pipeline_representation.png)

**Stack tecnologico:**

| Componente | Tecnologia |
|---|---|
| Web scraping statico | `trafilatura` + `aiohttp` |
| Web scraping dinamico | `crawl4ai` (Playwright headless) |
| Estrazione PDF | `PyMuPDF` + Ollama Vision |
| Chunking | semantico su heading Markdown + paragrafi |
| Embedding denso | Ollama (`qwen3-embedding`) via OpenAI-compat API |
| Embedding sparso | `FastEmbed` BM25 (Qdrant) |
| Vector store | Qdrant (locale, on-disk) |
| LLM | Ollama (`qwen3.5`) via API nativa |
| Backend API | FastAPI + Uvicorn |
| Frontend | Flask (proxy) + HTML/JS/TailwindCSS |
| Registry | SQLite (WAL mode) per tracking incrementale |

---

## 2. Struttura del progetto

```
rag_pipeline/
├── main.py                  ← Entry point CLI della pipeline
├── app.py                   ← Frontend Flask (proxy verso il backend)
├── config.py                ← Configurazione centralizzata (env + defaults)
├── pipeline_registry.py     ← Registro SQLite condiviso tra Step 2 e Step 3
├── requirements.txt
│
├── steps/
│   ├── step1_crawl/
│   │   ├── crawler.py       ← Orchestrazione crawl (trafilatura + crawl4ai)
│   │   ├── discovery.py     ← Scoperta URL via sitemap XML e BFS
│   │   ├── html_extractor.py← Estrazione testo + decisione escalation
│   │   ├── downloader.py    ← Download asincrono file allegati (PDF, DOCX…)
│   │   ├── storage.py       ← Salvataggio .md e stato BFS
│   │   └── js_scripts.py    ← JS iniettato da crawl4ai per espandere contenuti
│   │
│   ├── step2_extract/
│   │   ├── extractor.py     ← Orchestrazione estrazione
│   │   ├── cleaners.py      ← Dedup boilerplate + pulizia opzionale LLM
│   │   ├── link_filter.py   ← Scarta pagine composte solo da link
│   │   ├── semantic_chunker.py ← Chunking a cascata (heading→paragrafo→frase→token)
│   │   ├── pdf_extractor.py ← OCR PDF via Ollama Vision
│   │   └── models.py        ← Dataclass DocumentMetadata, SemanticChunk
│   │
│   ├── step3_embed/
│   │   └── embedder.py      ← Embedding incrementale su Qdrant (hybrid search)
│   │
│   └── step4_retrieve/
│       ├── api.py           ← Backend FastAPI (POST /chat, /reset, GET /status)
│       ├── chatbot.py       ← Logica RAG: retrieval + LLM + history
│       ├── retriever.py     ← Retrieval ibrido BM25+dense su Qdrant
│       ├── cli.py           ← Loop CLI interattivo con comandi /slash
│       └── commands.py      ← Registry comandi /slash estendibile
│
├── templates/
│   └── index.html           ← UI web chat (glassmorphism, TailwindCSS)
│
└── utils/
    ├── chunk_loader.py      ← Carica chunk da filesystem (YAML frontmatter)
    └── run_chunk_dedup_only.py ← Utility deduplicazione chunk inter/intra
```

**Directory dati generate (non versionate):**

```
data/
├── raw/<sito>/              ← HTML scaricato (file .md con frontmatter URL)
│   └── downloads/           ← File allegati (PDF, DOCX, XLSX…)
├── processed/<sito>/
│   ├── chunks/              ← Chunk testuali con frontmatter YAML
│   └── pipeline.db          ← SQLite: tracking estrazione + embedding
└── vectorstore/<sito>/      ← Qdrant on-disk (vettori dense + sparse BM25)
```

---

## 3. Step 1 — Crawl

**Modulo:** `steps/step1_crawl/`  
**Classe principale:** `CrawlerStep`

### Obiettivo

Scaricare il contenuto testuale di tutte le pagine del sito target e i file allegati scaricabili (PDF, DOCX, XLSX…), salvandoli come file Markdown con un frontmatter `url:` che traccia la sorgente.

### Strategia a due livelli

Il crawler adotta una strategia **fail-fast con escalation**, progettata per bilanciare velocità e completezza:

**Livello 1 — Trafilatura (leggero)**

Per ogni URL della lista, il sistema effettua un fetch HTTP statico via `aiohttp` e tenta l'estrazione con `trafilatura`. Il modulo `html_extractor.py` analizza l'output e decide se è sufficiente confrontando:

- Il conteggio delle righe `<tr>` nell'HTML (esclusi nav/header/footer) vs le righe di tabella nel testo estratto.
- Il conteggio degli `<li>` vs i bullet nel testo.
- La presenza di segnali JS dinamici (attributi `data-src`, `alpine.js`, `aria-expanded`, ecc.).
- Il numero minimo di parole estratte (`MIN_WORDS = 40`).

Se il ratio supera la soglia (es. `TABLE_ROW_RATIO_THRESHOLD = 0.6`), il testo trafilatura è accettato direttamente e salvato. Altrimenti l'URL viene accodato per l'escalation.

**Livello 2 — Crawl4AI (pesante, browser headless)**

Per gli URL che richiedono JavaScript, viene avviato un browser headless tramite `crawl4ai`. Prima della cattura, viene iniettato uno script JS (`js_scripts.py`) che:

- Esegue infinite scroll (max 5 iterazioni).
- Espande accordion, tab, sezioni collassate via `aria-expanded`, `details/summary`, Bootstrap ecc.
- Gestisce la paginazione di tabelle FooTable, DataTables e paginatori generici.
- Rimuove elementi rumorosi (cookie banner, chat widget, social share).
- Sanitizza attributi `style` e `class` inline per prevenire errori di parsing HTML nei CMS (TYPO3, Joomla).

Il risultato di crawl4ai viene confrontato per word count con il testo trafilatura già disponibile: vince il testo con più parole (**safety net**). Se crawl4ai fallisce completamente, si usa il testo trafilatura come fallback.

### Scoperta URL (`discovery.py`)

La scoperta degli URL avviene in ordine di priorità:

1. **Sitemap XML** — parsing ricorsivo di `sitemap_index.xml`, support gzip, robots.txt.
2. **BFS asincrono** — se la sitemap è povera (<50 URL) o assente, parte un BFS da `base_url` con profondità e limite pagine configurabili.
3. **Singola pagina** — flag `--single-page` per crawlare solo un URL specifico.

Il BFS è **resumable**: lo stato (coda + visitati) viene salvato ogni 50 URL in `bfs_state.json` e ripreso automaticamente in caso di interruzione.

### Download file allegati (`downloader.py`)

Un pool di worker asincroni (`CONCURRENT_DOWNLOADS = 5`) scarica in parallelo i file con estensioni `.pdf`, `.doc`, `.docx`, `.xls`, `.xlsx`, `.csv` trovati durante il crawl, salvandoli in `data/raw/<sito>/downloads/`.

### Output

Ogni pagina viene salvata come file `.md` in `data/raw/<sito>/` con frontmatter:

```markdown
---
url: https://example.com/pagina
hash: <md5 del contenuto>
---

[Contenuto testuale della pagina in Markdown]
```

---

## 4. Step 2 — Extraction

**Modulo:** `steps/step2_extract/`  
**Classe principale:** `ExtractionStep`

### Obiettivo

Trasformare i file `.md` grezzi in chunk semantici puliti, pronti per l'embedding. Ogni chunk mantiene i metadati della sorgente.

### Pipeline di estrazione

**Fase 1 — Link Filter**

Il modulo `link_filter.py` scarta le pagine che non contengono testo informativo reale:

- Ratio righe-link / righe-totali ≥ `LINK_FILTER_MAX_LINK_RATIO` (default 0.5).
- Caratteri utili (dopo rimozione markup link) < `LINK_FILTER_MIN_USEFUL_CHARS` (default 150).

**Fase 2 — Deduplicazione boilerplate (cross-file)**

Prima di processare i singoli file, viene costruita una **blacklist globale** delle righe che compaiono in almeno `STEP2_MIN_FILES_DEDUP` (default 3) documenti diversi. Queste righe (menu, header, footer, breadcrumb ripetuti) vengono rimosse da tutti i file. Viene applicata anche una deduplicazione intra-file (righe identiche nello stesso documento).

**Fase 3 — Pulizia opzionale LLM**

Se `STEP2_ENABLE_LLM_CLEAN = True`, il testo viene inviato a Ollama per una pulizia semantica via LLM (rimozione boilerplate residuo, estrazione contenuto utile). Disabilitato di default per velocità.

**Fase 4 — Chunking semantico (`semantic_chunker.py`)**

Il chunker utilizza una **strategia a cascata** per rispettare il contesto semantico:

1. **Divisione primaria per heading Markdown** (H1–H6): ogni sezione con il suo titolo diventa un'unità.
2. **Se la sezione eccede `STEP2_CHUNK_SIZE_TOKENS` (default 1500 token):** divisione per paragrafi, con **overlap naturale** (l'ultimo paragrafo del chunk precedente viene incluso come contesto nel successivo) e **logica Q&A** (un paragrafo che termina con `?` non viene separato dalla sua risposta).
3. **Se un paragrafo è ancora troppo grande:** divisione per frasi (punto + spazio).
4. **Fallback estremo:** suddivisione bruta per token tramite `tiktoken` (cl100k_base).

**Fase 5 — Estrazione PDF**

I PDF in `downloads/` vengono processati via `PyMuPDF` (rasterizzazione a 150 DPI) + Ollama Vision (modello multimodale). Il testo estratto pagina per pagina viene poi chunizzato con la stessa pipeline sopra.

### Output

Ogni chunk viene salvato come file `.md` in `data/processed/<sito>/chunks/` con frontmatter YAML completo:

```markdown
---
chunk_id: nome_file.md__chunk_0001
source_file: nome_file.md
source_url: https://example.com/pagina
source_type: web
chunk_index: 1
total_chunks: 5
---

[Testo del chunk]
```

Il progresso viene tracciato in `pipeline.db` tramite `PipelineRegistry`.

---

## 5. Step 3 — Embedding

**Modulo:** `steps/step3_embed/embedder.py`  
**Classe principale:** `EmbeddingStep`

### Obiettivo

Generare vettori numerici per ogni chunk e indicizzarli in Qdrant per la ricerca ibrida (dense + sparse).

### Processo

**1. Caricamento chunk da filesystem**

Il `ChunkLoader` legge tutti i file `.md` in `chunks/`, parsando il frontmatter YAML e restituendo oggetti `Document` compatibili con LangChain. Tramite `PipelineRegistry` vengono caricati solo i chunk non ancora embeddati (`embedded = 0`), rendendo il processo **incrementale** per default.

**2. Inizializzazione modelli**

- **Dense embedding:** `OpenAIEmbeddings` puntato su Ollama (modello `qwen3-embedding:0.6b-q8_0`, dimensione 1024). Per i modelli E5, viene aggiunto il prefisso `"passage: "` al testo (requisito del modello).
- **Sparse embedding:** `FastEmbedSparse` con `Qdrant/BM25` — calcolo locale senza chiamate esterne.

**3. Creazione collection Qdrant**

Al primo batch, il sistema crea la collection con la configurazione corretta:

- Vettori densi: distanza Cosine, dimensione rilevata automaticamente dalla prima query.
- Vettori sparsi: `langchain-sparse` per BM25.

Le run successive usano la collection esistente (upsert per chunk_id stabile derivato come UUID5).

**4. Elaborazione a batch**

I chunk vengono processati in batch da `EMBEDDING_BATCH_SIZE` (default 32). Dopo ogni batch, lo stato viene aggiornato in SQLite (`mark_chunks_embedded`). Quando tutti i chunk di un file sorgente sono stati embeddati, il file viene marcato `embed_status = 'ok'`.

### Output

Vector store Qdrant persistito su disco in `data/vectorstore/<sito>/`, interrogabile con ricerca ibrida BM25 + cosine similarity.

---

## 6. Step 4 — Retrieval & Chatbot

**Modulo:** `steps/step4_retrieve/`  
**Classe principale:** `RetrievalStep`

### Architettura del backend

Lo Step 4 avvia due processi distinti e comunicanti via HTTP:

```
RetrievalStep (main.py)
    │
    ├── Subprocess: api.py (FastAPI/Uvicorn, porta 5000)
    │       │
    │       ├── POST /api/chat    → RAGChatbot.answer_for_ui()
    │       ├── POST /api/reset   → RAGChatbot.reset_history()
    │       ├── POST /api/thinking → toggle modalità ragionamento
    │       └── GET  /api/status  → info vector store + config
    │
    └── run_cli() — Loop CLI interattivo (httpx verso localhost:5000)
```

Il processo principale attende che il backend sia pronto tramite polling su `/api/status` (timeout 60s).

### Retrieval ibrido (`retriever.py`)

Il `Retriever` utilizza `QdrantVectorStore` in modalità `RetrievalMode.HYBRID`, che combina:

- **Dense retrieval:** similarity cosine sull'embedding semantico della query.
- **Sparse retrieval (BM25):** match lessicale preciso.

La ricerca Qdrant restituisce `top_k = 8` chunk (configurabile), filtrati per `score_threshold = 0.25`. Per i modelli E5, la query viene prefissata con `"query: "`.

### Logica RAG (`chatbot.py`)

**Costruzione del contesto:**

I primi `RAG_MAX_CTX_CHUNKS = 4` chunk vengono concatenati con intestazioni che includono titolo e URL sorgente:

```
[Fonte 1] Titolo della pagina — https://example.com/pagina
Testo del chunk...

[Fonte 2] ...
```

**Gestione della history:**

Il chatbot mantiene le ultime `RAG_MAX_HISTORY_TURNS = 3` coppie domanda/risposta nel contesto (sliding window). La history viene inclusa nel payload Ollama prima del messaggio utente con il contesto RAG.

**System prompt:**

Il modello è istruito a rispondere esclusivamente in base al contesto fornito e a dichiarare esplicitamente quando la risposta non è ricavabile dai documenti disponibili.

**Modalità thinking:**

Se `RAG_THINKING = True`, Ollama viene invocato con `"think": true`, attivando il ragionamento interno del modello (per modelli che lo supportano, es. qwen3). Il testo di thinking viene escluso dalla risposta finale.

### CLI interattiva (`cli.py`)

La CLI offre un'interfaccia REPL con comandi `/slash`:

| Comando | Descrizione |
|---|---|
| `/help` | Lista comandi disponibili |
| `/status` | Info vector store, modello, parametri retrieval |
| `/reset` | Azzera la history della conversazione |
| `/thinking on\|off` | Toggle modalità ragionamento |

---

## 7. Registro condiviso (PipelineRegistry)

**File:** `pipeline_registry.py`

Il `PipelineRegistry` è un database SQLite locale (uno per sito) che funge da **unica fonte di verità** per lo stato dell'intera pipeline. Sostituisce i vecchi file JSON (`processing_registry.json`, `manifest.json`).

**Schema:**

```sql
-- Tabella files: tracking estrazione
files (
    filename        TEXT,   -- nome file .md o .pdf
    site            TEXT,   -- nome sito (es. ai.pydantic.dev)
    source_type     TEXT,   -- "web" | "pdf"
    extract_status  TEXT,   -- "pending" | "ok" | "filtered" | "error"
    embed_status    TEXT,   -- "pending" | "ok" | "error" | "skipped"
    chunks_count    INT,
    extracted_at    TEXT,   -- ISO-8601 UTC
    embedded_at     TEXT,
    PRIMARY KEY (filename, site)
)

-- Tabella chunks: tracking embedding
chunks (
    chunk_id        TEXT,   -- es. "pagina.md__chunk_0001"
    site            TEXT,
    source_file     TEXT,
    source_url      TEXT,
    title           TEXT,
    language        TEXT,
    doc_type        TEXT,   -- "unknown" | "web" | "pdf"
    chunk_index     INT,
    total_chunks    INT,
    token_count     INT,
    embedded        INT,    -- 0 = da embeddare, 1 = già embeddato
    created_at      TEXT,
    PRIMARY KEY (chunk_id, site)
)
```

**Caratteristiche tecniche:**

- **WAL mode** (`PRAGMA journal_mode = WAL`): nessun lock persistente, letture/scritture concorrenti senza blocchi, ripresa automatica dopo crash senza corruzione.
- **Checkpoint atomici**: ogni `INSERT/UPDATE` è una transazione; un'interruzione imprevista lascia il DB in stato consistente.
- **Multi-progetto**: ogni sito ha il proprio file `pipeline.db` nella directory `data/processed/<sito>/`.
- **Embedding incrementale**: `get_chunks_to_embed()` restituisce solo i chunk con `embedded = 0`, permettendo run successive senza re-embeddare tutto.

---

## 8. Configurazione

Tutta la configurazione è centralizzata in `config.py` e può essere sovrascritta tramite variabili d'ambiente o file `.env`.

**Parametri principali:**

```python
# Percorsi
DATA_DIR       = "data/"
RAW_DIR        = "data/raw/"
PROCESSED_DIR  = "data/processed/"
VECTOR_DB_DIR  = "data/vectorstore/"

# Step 1 — Crawl
BFS_MAX_DEPTH        = 3      # Profondità massima BFS
BFS_MAX_PAGES        = 100    # Pagine massime BFS
CONCURRENT_DOWNLOADS = 5      # Worker download paralleli

# Step 2 — Extraction
STEP2_CHUNK_SIZE_TOKENS = 1500  # Dimensione massima chunk in token
STEP2_CHUNK_OVERLAP     = 150   # Overlap naturale (token)
STEP2_MIN_FILES_DEDUP   = 3     # Min. file per la blacklist boilerplate
STEP2_ENABLE_LLM_CLEAN  = False # Pulizia LLM (lento, usa Ollama)

# Step 3 — Embedding
EMBEDDING_MODEL      = "qwen3-embedding:0.6b-q8_0"
EMBEDDING_DIM        = 1024
EMBEDDING_BATCH_SIZE = 32

# Step 4 — Retrieval
RAG_TOP_K            = 8      # Chunk recuperati da Qdrant
RAG_SCORE_THRESHOLD  = 0.25   # Score minimo per includere un chunk
RAG_MAX_CTX_CHUNKS   = 4      # Chunk massimi nel contesto LLM
RAG_MAX_HISTORY_TURNS= 3      # Turni di conversazione mantenuti
RAG_TEMPERATURE      = 0.6
RAG_MAX_TOKENS       = 4096
RAG_THINKING         = False  # Modalità ragionamento Ollama

# LLM
OLLAMA_MODEL    = "qwen3.5:4b-q4_K_M"
OLLAMA_URL      = "http://localhost:11434/api/chat"
OLLAMA_BASE_URL = "http://localhost:11434/v1"
CTX_WINDOW      = 8192
```

---

## 9. Interfacce utente

### CLI (`main.py`)

```
python main.py <sito> [--steps 1,2,3,4] [opzioni]
```

**Argomenti:**

| Argomento | Descrizione |
|---|---|
| `<sito>` | Nome breve (es. `pydantic-ai`), URL sitemap, URL pagina |
| `--steps 1,2,3` | Step da eseguire (default: 1,2,3) |
| `--no-files` | Non scaricare file allegati |
| `--force` | Re-crawl anche delle pagine già scaricate |
| `--overwrite` | Sovrascrittura completa in tutti gli step |
| `--single-page` | Crawla solo l'URL specificato, nessuna discovery |
| `--max-depth N` | Profondità BFS (default: 3) |
| `--test-url URL` | Crawla solo un URL specifico (debug) |

**Siti preconfigurati in `KNOWN_SITES`:**

```python
{
    "pydantic-ai":  "https://ai.pydantic.dev/sitemap.xml",
    "fastapi":      "https://fastapi.tiangolo.com/sitemap.xml",
    "arera":        "https://www.arera.it/sitemap.xml",
    ...
}
```

### Web UI (`app.py` + `index.html`)

Il frontend Flask (porta 8080) funge da **proxy** verso il backend FastAPI (porta 5000). Serve una single-page application con:

- **Pannello chat centrale** con bubble utente/AI, rendering Markdown, animazione typing.
- **Pannello sorgenti destro** che mostra le fonti RAG usate per ogni risposta (titolo, URL, score).
- **Sidebar sinistra** con lista sessioni (decorativa, non persistita).
- **Design glassmorphism** scuro con gradienti radiali.
- **Responsive:** su mobile, il pannello sorgenti è accessibile tramite toggle.

```bash
# Avvio separato frontend + backend
python main.py pydantic-ai --steps 4     # avvia backend sulla porta 5000
python app.py pydantic-ai --port 8080    # avvia frontend sulla porta 8080
```

### Backend API (`api.py`)

| Endpoint | Metodo | Descrizione |
|---|---|---|
| `/api/chat` | POST | `{"message": "..."}` → `{"answer": "...", "sources": [...]}` |
| `/api/reset` | POST | Azzera la history della conversazione |
| `/api/status` | GET | Info vector store + configurazione corrente |
| `/api/thinking` | POST | `{"enabled": true/false}` — toggle thinking |

---

## 10. Esempi d'uso

### Comandi rapidi:
```bash
# Scansione faq cagliari - pipeline completa - senza files
python3 main.py "https://cagliariportaaporta.it/faq/" --single-page --no-files --steps 1,2,3,4
```

### Esempio 1 — Indicizzare la documentazione di Pydantic-AI

```bash
# Step 1+2+3: crawl, extraction, embedding (run unica)
python main.py pydantic-ai --steps 1,2,3

# Output atteso:
# Site       : https://ai.pydantic.dev/sitemap.xml
# Modalità   : normale (sitemap + BFS)
# Steps      : ['1', '2', '3']
# [CRAWL] 87 URL totali | 87 da scansionare
# [CRAWL] ✓ trafilatura  https://ai.pydantic.dev/agents/
# ...
# [STEP 2] Fase 2: Processamento di 85 file Markdown...
# [STEP 3] Salvataggio di 312 chunk su Qdrant...
# Step 3 completato! Embeddati=312/312
```

```bash
# Step 4: avvia il chatbot
python main.py pydantic-ai --steps 4

# ────────────────────────────────────────────────────────────
# 🤖  RAG CLI  —  digita /help per i comandi, 'quit' per uscire
# ────────────────────────────────────────────────────────────
# 
# 🧑  Tu: Come si definisce un agent con pydantic-ai?
# 
# ────────────────────────────────────────────────────────────
# Turno 1 — elaborazione in corso…
# 
# 🤖  Risposta:
# Per definire un agent con pydantic-ai si usa la classe `Agent`...
# 
# 📚  Fonti (3):
#   [89.2%] Agents
#          https://ai.pydantic.dev/agents/
```

### Esempio 2 — Crawlare una sotto-sezione di un sito

```bash
# BFS a partire da una sotto-pagina specifica
python main.py https://www.arera.it/area-operatori/rifiuti --steps 1,2,3

# La pipeline usa come base_url il dominio radice (arera.it)
# e inizia il BFS dalla sotto-pagina specificata
```

### Esempio 3 — Indicizzare una singola pagina

```bash
python main.py https://follen99.github.io/ranauro.giuliano/ --single-page --steps 1,2,3
```

### Esempio 4 — Aggiornamento incrementale

```bash
# Nuovo crawl solo delle pagine non ancora scaricate, poi re-embedding dei nuovi chunk
python main.py pydantic-ai --steps 1,2,3

# La pipeline skippa automaticamente:
# - Pagine già presenti in data/raw/ (Step 1)
# - File già estratti con status 'ok' in pipeline.db (Step 2)
# - Chunk già embeddati in pipeline.db (Step 3)
```

### Esempio 5 — Re-indicizzazione completa

```bash
python main.py pydantic-ai --steps 1,2,3 --overwrite
# Forza re-crawl, re-estrazione e re-embedding di tutto
```

### Esempio 6 — Web UI

```bash
# Terminale 1: avvia tutto (backend + CLI, poi chiudi la CLI)
python main.py fastapi --steps 4
# oppure solo il backend:
python steps/step4_retrieve/api.py https://fastapi.tiangolo.com/sitemap.xml

# Terminale 2: avvia il frontend
python app.py fastapi --port 8080

# Apri il browser su http://localhost:8080
```

### Esempio 7 — Deduplicazione chunk post-processo

```bash
# Rimuove chunk near-duplicate (Jaccard >= 0.72) e blocchi ripetuti internamente
python utils/run_chunk_dedup_only.py --site ai.pydantic.dev

# Dry run per vedere cosa verrebbe rimosso
python utils/run_chunk_dedup_only.py --site ai.pydantic.dev --dry-run --verbose
```

---

## 11. Flusso dati end-to-end

Di seguito una descrizione tracciata dell'intero ciclo di vita di un documento, dal sito sorgente alla risposta del chatbot.

**1. Discovery URL (Step 1)**

`URLDiscoverer` legge `robots.txt`, poi `sitemap.xml`, raccogliendo tutti gli URL delle pagine. Se la sitemap è insufficiente, parte un BFS dall'homepage.

**2. Crawl pagina (Step 1)**

Per ogni URL, `CrawlerStep` tenta l'estrazione con `trafilatura` via fetch aiohttp. `HtmlExtractor` analizza strutturalmente l'HTML: se la pagina contiene tabelle paginate o contenuti lazy-load, viene eseguito crawl4ai con browser headless e script JS.

Il testo finale viene salvato in `data/raw/<sito>/pagina.md` con il frontmatter `url:`.

**3. Estrazione e chunking (Step 2)**

`ExtractionStep` legge tutti i `.md` in `data/raw/`, applica il link filter, costruisce la blacklist boilerplate globale e pulisce ogni file. Il `SemanticChunker` divide il testo in chunk da ~1500 token rispettando i confini semantici.

Ogni chunk viene salvato in `data/processed/<sito>/chunks/pagina.md__chunk_0001.md` con frontmatter YAML completo. Il `PipelineRegistry` traccia lo stato nel database SQLite.

**4. Embedding (Step 3)**

`EmbeddingStep` carica i chunk non ancora embeddati, genera i vettori densi (Ollama) e sparsi (BM25 locale), e li indicizza in Qdrant in batch da 32. Dopo ogni batch, il checkpoint su SQLite rende il processo sicuro da interruzioni.

**5. Query utente (Step 4)**

L'utente invia una domanda via CLI o web UI. `Retriever.retrieve()` esegue una ricerca ibrida su Qdrant, combinando score dense e BM25. I top-8 chunk vengono filtrati per score threshold (≥0.25).

I primi 4 chunk vengono inclusi nel contesto LLM. `RAGChatbot._build_messages()` assembla il payload con system prompt, history degli ultimi 3 turni e il contesto RAG. Ollama genera la risposta, che viene restituita con l'elenco delle fonti.

## Licenza

Copyright (C) 2026 Giuliano Ranauro. Distribuito con licenza [GNU AGPL v3.0](LICENSE): chi
modifica il codice e lo distribuisce, o lo offre come servizio in rete, deve rilasciare il codice
modificato con la stessa licenza.
