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
[Step 3] Chunking & Embedding  →  data/vectorstore/<sito>/
    │
    ▼
[Step 4] Vector Store & Chatbot  →  implementato con ui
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
    └── step2_extract/             # Step 2: pulizia, dedup, chunking semantico
        ├── extractor.py           # Orchestratore (coordina i 6 sub-step)
        ├── normalizer.py          # 2.1 — Normalizzazione UTF-8/Unicode
        ├── deduplicator.py        # 2.2 — Deduplicazione SHA-256 + MinHash/LSH
        ├── llm_extractor.py       # 2.3 — Pulizia LLM + metadati deterministici
        ├── language_filter.py     # 2.4 — Rilevazione e filtro lingua
        ├── semantic_chunker.py    # 2.5 — Chunking semantico su heading/paragrafi
        ├── metadata_enricher.py   # 2.6 — Iniezione metadati + manifest.json
        ├── chunker.py             # Chunker token-based con overlap (usato come fallback)
        ├── llm_client.py          # Agent LLM singleton (pydantic-ai) + health check
        ├── token_utils.py         # Conteggio e troncatura token (tiktoken)
        ├── context_manager.py     # Cache rolling summary tra chunk LLM
        └── models.py              # Dataclass: ChunkResult, DocumentMetadata, SemanticChunk
    └── step3_embed/               # Step 3: embedding chunk e store vettoriale
        └── embedder.py            # Generazione embedding ed export su ChromaDB
    └── step4_retrieve/            # Step 4: chatbot
        └── chatbot.py             # Implementazione chatbot
        └── retriever.py           # Interazione con ChromaDB e generazione embedding query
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
| `EMBEDDING_MODEL` | `Qwen/Qwen3-Embedding-0.6B` | Modello di embedding locale da usare |
| `EMBEDDING_DIM` | `1024` | Dimensione degli embeddings vettoriali (max 1024 per Qwen3) |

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

Esecuzione del chatbot:
1. Carica modelli: LLM(8192) + Embedder(8192)
2. Lancia backend: `python3 main.py cagliari-porta-a-porta --steps 4`
3. Lancia Frontend: `python3 app.py cagliari-porta-a-porta`

---

## Valori modelli
**`config.py` — updated values:**

| Constant | Before | After | Reason |
|---|---|---|---|
| `CTX_WINDOW` | 10 000 | **8 192** | Practical safe window for 0.8B on local hardware |
| `MAX_INPUT_TOKENS` | 5 000 | **6 000** | CTX_WINDOW − output(512) − system(~200) − history(~1050) |
| `CHUNK_SIZE_TOKENS` | 3 000 | **2 048** | Must fit inside MAX_INPUT_TOKENS with system prompt headroom |
| `CHUNK_OVERLAP_TOKENS` | 200 | **200** | ~10 % of chunk size, unchanged |
| `SUMMARY_TOKENS` | 300 | **150** | Carry-over summary; shorter = less overhead for tiny 0.8B |
| `MIN_TOKENS` | 200 | **100** | Less aggressive skip threshold |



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
**Output:** `data/processed/<nome_sito>/chunks/*.md` + `manifest.json`

### Obiettivo

I file Markdown prodotti dallo step 1 contengono rumore residuo (navigazione, footer, banner, link isolati) e non sono ancora nella forma ottimale per l'embedding. Questo step trasforma ogni file grezzo in una serie di chunk semanticamente autonomi, arricchiti di metadati, pronti per essere vettorializzati nel passo successivo. L'LLM locale viene usato **una sola volta per documento**, esclusivamente per la pulizia testuale; tutte le altre operazioni sono deterministiche.

### Flusso di esecuzione

I sei sub-step vengono eseguiti in sequenza per ogni file. Un documento che non supera un controllo viene scartato senza procedere ai passi successivi.

**2.1 — Normalizzazione** (`normalizer.py`)  
Prima di qualsiasi elaborazione, il testo viene portato a uno stato canonico in modo puramente deterministico: normalizzazione Unicode NFC, conversione di virgolette tipografiche e trattini lunghi nei corrispondenti ASCII, rimozione di caratteri di controllo non stampabili, collasso di spazi multipli e righe vuote eccessive. L'header YAML inserito da step1 (che contiene l'URL sorgente) viene rimosso e il suo contenuto estratto per i metadati.

**2.2 — Deduplicazione** (`deduplicator.py`)  
Prima che il documento raggiunga l'LLM, viene verificato se il suo contenuto è già stato visto nel run corrente. Si usano due strategie complementari: un hash SHA-256 sul testo normalizzato per individuare duplicati esatti (es. la stessa pagina raggiungibile da più URL), e MinHash/LSH con similarità di Jaccard su shingle di 5 parole per individuare near-duplicates (es. la stessa notizia ripubblicata in categorie diverse con leggere variazioni). Lo stato è in-memory e dura per il singolo run, senza persistenza su disco.

**2.3 — Pulizia LLM** (`llm_extractor.py`) ← *unico punto in cui viene usato l'LLM*  
Il testo normalizzato viene inviato al modello locale (LM Studio, via interfaccia compatibile OpenAI) con un system prompt che istruisce a rimuovere il rumore residuo — menu, footer, cookie banner, link isolati, disclaimer ripetitivi — conservando intatto il contenuto informativo e ristrutturandolo con intestazioni Markdown. L'LLM **non viene usato per estrarre metadati**: quello è compito del passo successivo. Per documenti lunghi oltre la finestra di contesto, viene applicato un chunking temporaneo con rolling summary (tag `[SUMMARY_FOR_NEXT: ...]`) che garantisce coerenza tra segmenti, dopodiché i risultati vengono riassemblati in un unico testo. I metadati del documento (titolo, data, tipo) vengono invece estratti deterministicamente dal testo pulito tramite regex: il primo heading H1/H2 come titolo, pattern di date in formato ISO e italiano, e keyword matching per classificare il tipo (`article`, `faq`, `guide`, `reference`).

**2.4 — Filtro lingua** (`language_filter.py`)  
Viene rilevata la lingua dominante del documento tramite `langdetect`. La lingua attesa del sito può essere pre-impostata via `LANG_SITE_LANGUAGE` nel `.env` (es. `it`), oppure viene auto-rilevata osservando i primi cinque documenti. I documenti in una lingua del tutto inattesa vengono scartati. Le lingue secondarie esplicitamente accettate (configurabili via `LANG_ACCEPTED_SECONDARY`, default `en`) vengono invece sempre conservate sia a livello di documento sia a livello di singolo paragrafo: un sito italiano con documentazione tecnica in inglese non perde quel contenuto.

**2.5 — Chunking semantico** (`semantic_chunker.py`)  
Il testo pulito viene suddiviso in chunk rispettando la struttura logica del documento. La strategia primaria individua i confini di sezione Markdown (H1, H2, H3) e divide il corpo di ogni sezione per paragrafo se supera il limite massimo di token (`SEMANTIC_MAX_CHUNK_TOKENS`); i chunk troppo piccoli vengono fusi con il successivo. Se la struttura del documento non è sufficiente per produrre chunk validi (ad esempio un testo continuo privo di heading), si attiva automaticamente il fallback token-based con overlap, che garantisce sempre un risultato. Ogni chunk eredita il titolo della sezione di appartenenza.

**2.6 — Arricchimento metadati e salvataggio** (`metadata_enricher.py`)  
Ogni chunk riceve un prefisso strutturato con i metadati del documento padre (titolo, URL sorgente, lingua, tipo, topic, posizione nel documento). Questo testo arricchito (`enriched_text`) è quello che verrà passato all'embedder nel passo successivo, in modo che il vettore risultante catturi anche il contesto del documento e non solo il contenuto locale del chunk. Ogni chunk viene salvato come file `.md` individuale nella directory `chunks/` con un header YAML completo. Parallelamente viene aggiornato il file `manifest.json` del sito: un indice piatto di tutti i chunk con i loro metadati (lingua, tipo, data, topic, URL sorgente, posizione), pensato per supportare il retrieval con filtri negli step successivi senza dover aprire i singoli file.

### Output per documento

```
data/processed/<sito>/
  chunks/
    pagina_xyz__chunk_0000.md   ← testo arricchito + YAML header
    pagina_xyz__chunk_0001.md
    ...
  manifest.json                 ← indice filtrabile di tutti i chunk del sito
```

---

## Step 3 — Embedding & Vector Store

**Moduli:** `steps/step3_embed/`  
**Input:** `data/processed/<nome_sito>/manifest.json` e `chunks/*.md`  
**Output:** `data/vectorstore/<nome_sito>/`

### Obiettivo

Prendere i file di chunk elaborati nel passo precedente e tradurli in vettori densi semantici tramite il modello esposto dall'API di **LM Studio** (es. `Qwen/Qwen3-Embedding-0.6B`). I vettori vengono quindi salvati in un database **ChromaDB** persistente su disco, pronti per le query via rete, sbarazzandosi del bisogno di scaricare e far girare localmente modelli pesanti tramite `sentence-transformers`.

### Flusso di esecuzione

1. **Lettura del manifest**: Il manifest generato dallo step 2 guida le operazioni, fornendo un elenco di tutti i chunk e i rispettivi metadati (topic, lingua, URL sorgente, date, document type).
2. **Generazione Embeddings** (`embedder.py`): Si caricano i testi di ciascun file rimuovendo il preambolo YAML, processandoli poi in blocchi (`EMBEDDING_BATCH_SIZE`) interfacciandosi all'API locale di LM Studio (porta 1234 di default) sfruttando il client OpenAI compatibile.
3. **Database ChromaDB**: I vettori elaborati, accompagnati dai metadati standardizzati estratti, vengono inseriti all'interno di una collection dedicata per il sito analizzato. I metadati potranno poi essere utilizzati dal retriever (Step 4) per applicare filtri alle query o invocazioni da function calling nell'LLM.

---

## Dipendenze principali

| Libreria | Ruolo |
|---|---|
| `crawl4ai` | Browser headless per scraping con JS rendering |
| `pydantic-ai` | Framework per agenti LLM strutturati |
| `tiktoken` | Conteggio token compatibile con modelli OpenAI/LM Studio |
| `aiohttp` | Download asincrono file allegati |
| `datasketch` | MinHash e LSH per deduplicazione near-duplicate |
| `langdetect` | Rilevazione automatica della lingua del testo |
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


Ecco il riepilogo dello Step 4 basato sul codice che mi hai condiviso.

---

## Step 4 — Retrieval & Chatbot RAG

**Moduli:** `steps/step4_retrieve/`
**Input:** ChromaDB (vector store popolato dallo step 3)
**Output:** risposte in linguaggio naturale, con sorgenti citate

### Architettura

Lo step è composto da due classi principali con responsabilità separate:

**`Retriever`** (`retriever.py`) gestisce esclusivamente l'interazione con il database vettoriale. Per ogni domanda dell'utente genera l'embedding della query tramite **Qwen3-Embedding-0.6B** (via LM Studio), poi interroga **ChromaDB** recuperando i chunk più rilevanti per similarità coseno. Il metodo `retrieve()` supporta anche filtri opzionali sul campo `where` — lingua, tipo documento, data — che sfruttano il `manifest.json` costruito nello step 2. Ogni risultato è incapsulato in un `RetrievedChunk` che espone titolo, URL sorgente, tipo e lingua come proprietà.

**`RAGChatbot`** (`chatbot.py`) orchestra il ciclo conversazionale. Per ogni turno: recupera i chunk via `Retriever`, assembla il blocco di contesto (`_build_context`), costruisce la lista di messaggi con system prompt + history + contesto + domanda corrente (`_build_messages`), chiama **Qwen3.5-0.8B** su LM Studio per la generazione, e stampa le sorgenti usate. Mantiene la cronologia della sessione e la espone anche in formato `answer_for_ui()` per un eventuale frontend web.

### Parametri in uso

Questi i valori ottimizzati sulla base dei vincoli reali dei due modelli:

| Parametro | Valore | Ragionamento |
|---|---|---|
| `RAG_TOP_K` | **8** | Più candidati recuperati; l'embedder è preciso, i falsi positivi vengono tagliati dalla soglia |
| `RAG_SCORE_THRESHOLD` | **0.25** | Range utile di Qwen3-Embedding è ~0.2–0.9; elimina chunk irrilevanti prima che raggiungano l'LLM |
| `RAG_MAX_CTX_CHUNKS` | **4** | Budget token: 4 chunk × ~400 token medi + system prompt + history + risposta stano comodamente in ~8K |
| `RAG_TEMPERATURE` | **0.6** | Valore raccomandato da Qwen per la modalità non-thinking; 0.3 produceva risposte troppo "copy-paste" dal contesto |
| `RAG_MAX_TOKENS` | **512** | Il modello da 0.8B degrada oltre ~600 token di output; risposte concise e corrette sono preferibili |
| `RAG_MAX_HISTORY_TURNS` | **3** | 6 turni occupavano ~2100 token di history, troppi per la finestra pratica; 3 turni bilanciano coerenza e budget |

Il flusso per ogni domanda è quindi: query → embedding (0.6B) → ChromaDB top-8 → filtro soglia 0.25 → top-4 chunk al contesto → LLM 0.8B con history 3 turni → risposta + sorgenti.