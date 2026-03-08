# rag_pipeline

Pipeline modulare per la costruzione automatica di un sistema **Retrieval-Augmented Generation (RAG)** a partire da un sito web. L'obiettivo finale è trasformare qualsiasi sito in input in un chatbot interrogabile, il tutto containerizzato in Docker.

---

## Architettura generale

La pipeline è composta da step sequenziali e indipendenti, ognuno responsabile di una fase della trasformazione. L'entry point è `main.py`, che accetta come argomento l'URL di una sitemap (o un nome breve configurato) e un elenco di step da eseguire.

```
URL sito web
    │
    ▼
[Step 1] Crawl & Scraping  →  data/raw/<sito>/
    │
    ▼
[Step 2] Extraction & Cleaning  →  data/processed/<sito>/
    │
    ▼
[Step 3] Chunking & Embedding  →  (da implementare)
    │
    ▼
[Step 4] Vector Store & Chatbot  →  (da implementare)
```

Ogni step legge dalla directory prodotta dallo step precedente e scrive nella propria, rendendo la pipeline riprendibile e ogni step eseguibile in isolamento.

---

## Struttura del progetto

```
rag_pipeline/
├── main.py                        # Entry point CLI
├── config.py                      # Configurazione centralizzata (override via .env)
├── utils.py                       # Utility condivise (URL parsing, normalizzazione)
├── requirements.txt
├── .env.example                   # Template variabili d'ambiente
└── steps/
    ├── step1_crawl/               # Step 1: crawling e scraping
    │   ├── crawler.py             # Orchestratore principale
    │   ├── discovery.py           # Scoperta URL (sitemap + BFS)
    │   ├── downloader.py          # Download asincrono file allegati
    │   ├── storage.py             # Persistenza su disco e stato BFS
    │   ├── js_scripts.py          # Script JS iniettati nel browser
    │   └── utils.py               # Utility locali (URL canonicalization)
    └── step2_extract/             # Step 2: pulizia e riscrittura LLM
        ├── extractor.py           # Orchestratore principale
        ├── chunker.py             # Suddivisione testo e costruzione prompt
        ├── context_manager.py     # Cache e rolling summary tra chunk
        ├── llm_client.py          # Agent LLM singleton + health check
        ├── token_utils.py         # Conteggio e troncatura token
        └── models.py              # Dataclass condivisi
```

---

## Configurazione

Tutte le costanti sono definite in `config.py` nella root. I valori di default possono essere sovrascritti creando un file `.env` (vedere `.env.example`):

```bash
cp .env.example .env
# modificare i valori nel .env
```

Variabili principali:

| Variabile | Default | Descrizione |
|---|---|---|
| `LM_STUDIO_URL` | `http://127.0.0.1:1234/v1` | Endpoint LLM locale |
| `MODEL_NAME` | `Qwn/qwen_qwen3.5-0.8b` | Modello da usare |
| `MAX_INPUT_TOKENS` | `9000` | Token massimi per richiesta LLM |
| `BFS_MAX_DEPTH` | `3` | Profondità massima crawl BFS |
| `CHUNK_SIZE_TOKENS` | `3000` | Dimensione chunk per file lunghi |

---

## Utilizzo

```bash
# Esegui entrambi gli step su un sito noto
python main.py pydantic-ai --steps 1,2

# Esegui solo lo step 2 su un sito arbitrario
python main.py https://example.com/sitemap.xml --steps 2

# Modalità test: crawla un solo URL
python main.py https://example.com/sitemap.xml --test-url https://example.com/docs/intro

# Forza il re-crawl di pagine già scaricate
python main.py pydantic-ai --steps 1 --force

# Senza scaricare file allegati (PDF, DOCX, ...)
python main.py pydantic-ai --no-files
```

---

## Step 1 — Crawl & Scraping

**Moduli:** `steps/step1_crawl/`  
**Output:** `data/raw/<nome_sito>/*.md`

### Obiettivo

Scaricare l'intero contenuto testuale di un sito web e salvarlo in formato Markdown, uno file per pagina. Viene gestita sia la navigazione tramite sitemap XML sia la scoperta autonoma dei link via BFS.

### Flusso di esecuzione

1. **Scoperta URL** (`discovery.py`): il sistema tenta prima di scaricare e parsare la sitemap XML del sito. Se la sitemap è assente o contiene meno di 50 URL (caso frequente su siti WordPress con sitemap incomplete), viene avviata automaticamente una scansione BFS (Breadth-First Search) a partire dalla homepage, fino a `BFS_MAX_DEPTH` livelli di profondità e `BFS_MAX_PAGES` pagine totali. I due metodi si combinano e i duplicati vengono deduplicati tramite canonicalizzazione degli URL (rimozione di fragment, parametri di tracking come `utm_*`, normalizzazione del path).

2. **Rendering e scraping** (`crawler.py`): le pagine vengono visitate tramite **Crawl4AI**, un browser headless basato su Playwright. Prima del rendering viene iniettato un blocco di JavaScript (`js_scripts.py`) che esegue: scroll per caricare contenuti lazy, espansione di sezioni collassate (accordion, `<details>`), paginazione di tabelle dinamiche, e rimozione degli elementi di rumore (navbar, footer, cookie banner, widget di chat). Il contenuto risultante viene convertito in Markdown dal `DefaultMarkdownGenerator` di Crawl4AI.

3. **Salvataggio** (`storage.py`): ogni pagina viene salvata come file `.md` con un header YAML che include l'URL sorgente e un hash MD5 del contenuto. Il nome del file è derivato dall'URL sanitizzato. La persistenza dello stato BFS su disco (`bfs_state.json`) permette di riprendere un crawl interrotto.

4. **Download allegati** (`downloader.py`): i link a file scaricabili (`.pdf`, `.docx`, `.xlsx`, `.csv`, ecc.) rilevati durante il crawl vengono accodati e scaricati in parallelo tramite `aiohttp` con un pool di worker asincroni (`CONCURRENT_DOWNLOADS`).

5. **Batching**: le URL vengono processate in batch di dimensione `CHUNK_SIZE` per limitare il consumo di memoria del browser e rispettare eventuali rate limit del sito.

---

## Step 2 — Extraction & Cleaning

**Moduli:** `steps/step2_extract/`  
**Input:** `data/raw/<nome_sito>/*.md`  
**Output:** `data/processed/<nome_sito>/*_cleaned.md`

### Obiettivo

I file Markdown prodotti dallo step 1 contengono ancora rumore residuo: testo di navigazione non rimosso dal JS, link interni, riferimenti a immagini, contenuti ridondanti. Questo step usa un **LLM locale** (tramite LM Studio con interfaccia compatibile OpenAI) per riscrivere ogni file in un formato strutturato e pulito, pronto per la fase di embedding.

### Flusso di esecuzione

1. **Health check** (`llm_client.py`): prima di processare ogni file viene verificata la raggiungibilità di LM Studio e la presenza di un modello caricato. In caso di errore il file viene saltato e il sistema attende `RETRY_DELAY` secondi.

2. **Conteggio token e routing** (`token_utils.py`): il contenuto del file viene tokenizzato con **tiktoken** (encoding `cl100k_base`). I file con meno di `MIN_TOKENS` token vengono scartati. In base alla lunghezza viene scelto uno dei due percorsi:
   - **Single-shot**: file entro `CHUNK_SIZE_TOKENS` token — il contenuto viene inviato direttamente al modello in un'unica chiamata, eventualmente troncato a `MAX_INPUT_TOKENS`.
   - **Chunked**: file più lunghi — il testo viene suddiviso in chunk sovrapposti.

3. **Chunking intelligente** (`chunker.py`): la classe `SmartChunker` divide il testo in segmenti di `CHUNK_SIZE_TOKENS` token con un overlap di `CHUNK_OVERLAP_TOKENS` token tra chunk consecutivi. Il punto di taglio viene cercato preferibilmente a un confine di paragrafo (`\n\n`) nella finestra successiva, per evitare di spezzare concetti a metà.

4. **Rolling summary e continuità del contesto** (`context_manager.py`, `chunker.py`): ogni prompt inviato al modello include, oltre al testo del chunk corrente, un riassunto carry-over del chunk precedente (`[SUMMARY_FOR_NEXT: ...]`). Questo meccanismo permette al modello di risolvere riferimenti anaphorici ("come descritto sopra") anche quando il testo sorgente è stato spezzato. Il riassunto viene estratto dal tag strutturato nell'output del modello e passato al chunk successivo.

5. **Agent LLM** (`llm_client.py`): il modello è invocato tramite **pydantic-ai** con un system prompt che istruisce l'LLM a estrarre solo le informazioni semanticamente rilevanti, formattarle con intestazioni `### [Titolo]` e keyword esplicite, ed eliminare tutto il rumore residuo. L'agente è istanziato come singleton a livello di modulo.

6. **Assemblaggio e output** (`extractor.py`): i risultati dei chunk vengono ricombinati rimuovendo intestazioni duplicate nelle sovrapposizioni. Il file finale include un header YAML con metadati (modalità di processing, numero di chunk, mappa delle posizioni token) seguito dal testo pulito.

---

## Dipendenze principali

| Libreria | Ruolo |
|---|---|
| `crawl4ai` | Browser headless per scraping con JS rendering |
| `pydantic-ai` | Framework per agenti LLM strutturati |
| `tiktoken` | Conteggio token compatibile con modelli OpenAI/LM Studio |
| `aiohttp` | Download asincrono file allegati |
| `python-dotenv` | Caricamento configurazione da `.env` |
| `requests` | Health check sincrono verso LM Studio |

---

## Installazione

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Il sistema richiede un'istanza di **LM Studio** in esecuzione localmente con un modello caricato, raggiungibile all'URL configurato in `LM_STUDIO_URL`.