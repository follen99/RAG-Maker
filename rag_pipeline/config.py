"""
config.py — Configurazione globale della pipeline RAG.

Le costanti qui definite possono essere sovrascritte tramite variabili
d'ambiente o un file .env nella root del progetto.
Installa python-dotenv per abilitare il supporto .env:
    pip install python-dotenv
"""

import os
import logging

# ── Carica .env se disponibile ─────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # python-dotenv non installato: si usano le costanti di default


# ══════════════════════════════════════════════════════════════════════════════
# PATHS
# ══════════════════════════════════════════════════════════════════════════════

BASE_DIR       = os.path.dirname(os.path.abspath(__file__))
DATA_DIR       = os.getenv("DATA_DIR",       os.path.join(BASE_DIR, "data"))
RAW_DIR        = os.getenv("RAW_DIR",        os.path.join(DATA_DIR, "raw"))
PROCESSED_DIR  = os.getenv("PROCESSED_DIR",  os.path.join(DATA_DIR, "processed"))
VECTOR_DB_DIR  = os.getenv("VECTOR_DB_DIR",  os.path.join(DATA_DIR, "vectorstore"))


# ══════════════════════════════════════════════════════════════════════════════
# LOGGING
# ══════════════════════════════════════════════════════════════════════════════

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    #level=logging.DEBUG,  # Per sviluppo: log dettagliato. Cambiare in INFO o WARNING per produzione.
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


# ══════════════════════════════════════════════════════════════════════════════
# LLM — LM Studio (o qualsiasi backend compatibile OpenAI)
# ══════════════════════════════════════════════════════════════════════════════

LM_STUDIO_URL     = os.getenv("LM_STUDIO_URL",     "http://127.0.0.1:1234/v1")
# LM_STUDIO_URL     = os.getenv("LM_STUDIO_URL",     "https://a8f4-34-124-151-68.ngrok-free.app/v1") # servizio 
LM_STUDIO_API_KEY = os.getenv("LM_STUDIO_API_KEY", "lm-studio")
MODEL_NAME        = os.getenv("MODEL_NAME",         "Qwn/qwen_qwen3.5-0.8b")  # Modello più leggero, adatto a CPU e contesti limitati
# MODEL_NAME        = os.getenv("MODEL_NAME",         "qwen_qwen3.5-2b")  # Modello più performante, ma richiede più risorse

# Limiti modello
# Budget 0.8B locale: CTX_WINDOW - RAG_MAX_TOKENS(512) - system(~200) - history 3 turni(~1050) = ~6430 disponibili per input
CTX_WINDOW       = int(os.getenv("CTX_WINDOW",       8192))  # Finestra pratica sicura per Qwen3.5-0.8B su hardware locale
MAX_INPUT_TOKENS = int(os.getenv("MAX_INPUT_TOKENS", 6000))  # Budget input effettivo (CTX_WINDOW meno output + overhead)
RETRY_DELAY      = int(os.getenv("RETRY_DELAY",      5))     # Secondi di attesa su crash


# ══════════════════════════════════════════════════════════════════════════════
# STEP 1 — Crawl
# ══════════════════════════════════════════════════════════════════════════════

# Estensioni file da scaricare
DOWNLOADABLE_EXTENSIONS = ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.csv')

# Parametri BFS
BFS_MAX_DEPTH        = int(os.getenv("BFS_MAX_DEPTH",        3))
BFS_MAX_PAGES        = int(os.getenv("BFS_MAX_PAGES",        100))
CONCURRENT_DOWNLOADS = int(os.getenv("CONCURRENT_DOWNLOADS", 5))

# Parametri Crawl4AI
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 10))  # URL per batch


# ── Sub-step Step 2 ──────────────────────────────────────────────────────────
# Elenco dei sub-step da eseguire, in ordine, separati da virgola.
# Rimuovere un ID dalla lista per saltare quel sub-step.
# Stringa vuota ("") = salta l'intero Step 2.
#
# ID validi (in ordine di esecuzione):
#   normalize      — normalizzazione UTF-8/unicode/whitespace
#   deduplicate    — deduplicazione SHA-256 + MinHash/LSH
#   llm_clean      — pulizia boilerplate via LLM (richiede LM Studio)
#   lang_filter    — filtro lingua
#   chunk          — chunking semantico / token-based
#   enrich_save    — arricchimento metadati + salvataggio su disco e DB
#
# Per i PDF, "pdf_extract" viene aggiunto automaticamente al posto di
# "llm_clean" quando PDF_EXTRACTION_ENABLED=true.
#
# Esempi:
#   Solo chunking (testo già pulito):
#     STEP2_ENABLED_SUBSTEPS=normalize,chunk,enrich_save
#   Salta la pulizia LLM (più veloce, qualità minore):
#     STEP2_ENABLED_SUBSTEPS=normalize,deduplicate,lang_filter,chunk,enrich_save
#   Step 2 completo (default):
#     STEP2_ENABLED_SUBSTEPS=normalize,deduplicate,llm_clean,lang_filter,chunk,enrich_save
STEP2_ENABLED_SUBSTEPS: str = os.getenv(
    "STEP2_ENABLED_SUBSTEPS",
    "normalize,deduplicate,llm_clean,lang_filter,chunk,enrich_save",
    # "normalize,deduplicate,lang_filter,chunk,enrich_save",
)

# ── Parallelismo Step 2 ────────────────────────────────────────────────────────
# Numero massimo di file processati in parallelo verso LM Studio.
# Con Qwen 8B su GPU consumer (es. RTX 3090 / 4090):
#   - 2: sicuro, buona velocità, basso rischio OOM
#   - 3: ottimale su GPU con 16+ GB VRAM
#   - 1: equivale al comportamento precedente (seriale)
# Con CPU only: tenere a 1.
MAX_PARALLEL_FILES: int = int(os.getenv("MAX_PARALLEL_FILES", "5"))

# ── PDF Vision — dimensione immagine ─────────────────────────────────────────
# Lato lungo massimo (pixel) dopo il resize delle pagine PDF prima dell'encoding
# base64. Valori più bassi = meno token visivi = meno pressione sulla KV-cache.
#
# Linee guida per modelli locali:
#   512  — minimo, testo molto compresso, OK per documenti con font grande
#   768  — buon compromesso per la maggior parte dei documenti (default)
#   1024 — alta qualità, potrebbe ancora causare 400 su PDF lunghi con poco contesto
#
PDF_MAX_IMAGE_PX: int = int(os.getenv("PDF_MAX_IMAGE_PX", "768"))

# CHUNK_SIZE_TOKENS deve stare dentro MAX_INPUT_TOKENS lasciando spazio al system prompt (~200 token)
# 2048 è un buon compromesso: abbastanza capiente, molto sotto il limite pratico del modello
CHUNK_SIZE_TOKENS    = int(os.getenv("CHUNK_SIZE_TOKENS",    2048))  # Token per chunk (< MAX_INPUT_TOKENS - overhead)
CHUNK_OVERLAP_TOKENS = int(os.getenv("CHUNK_OVERLAP_TOKENS", 200))   # Overlap tra chunk (~10 % del chunk size)
SUMMARY_TOKENS       = int(os.getenv("SUMMARY_TOKENS",       150))   # Lunghezza carry-over (riassunto chunk precedente)
MIN_TOKENS           = int(os.getenv("MIN_TOKENS",           50))   # Soglia minima per processare (file più piccoli ignorati)

# ── 2.1 Normalizer ────────────────────────────────────────────────────────────
# (nessun parametro aggiuntivo: la normalizzazione è sempre attiva)

# ── 2.2 Deduplicator ─────────────────────────────────────────────────────────
DEDUP_EXACT_HASH        = os.getenv("DEDUP_EXACT_HASH", "true").lower() == "true"
DEDUP_MINHASH_ENABLED   = os.getenv("DEDUP_MINHASH_ENABLED", "true").lower() == "true"
DEDUP_MINHASH_THRESHOLD = float(os.getenv("DEDUP_MINHASH_THRESHOLD", "0.85"))
DEDUP_MINHASH_NUM_PERM  = int(os.getenv("DEDUP_MINHASH_NUM_PERM", "128"))

# ── 2.4 Language Filter ──────────────────────────────────────────────────────
LANG_FILTER_ENABLED        = os.getenv("LANG_FILTER_ENABLED", "true").lower() == "true"
LANG_FILTER_MIN_CONFIDENCE = float(os.getenv("LANG_FILTER_MIN_CONFIDENCE", "0.85"))
LANG_FILTER_MAX_SECONDARY  = float(os.getenv("LANG_FILTER_MAX_SECONDARY", "0.15"))

# ── 2.5 Semantic Chunker ─────────────────────────────────────────────────────
CHUNKING_STRATEGY         = os.getenv("CHUNKING_STRATEGY", "semantic")  # "semantic" | "token"
SEMANTIC_MIN_CHUNK_TOKENS = int(os.getenv("SEMANTIC_MIN_CHUNK_TOKENS", "100"))
SEMANTIC_MAX_CHUNK_TOKENS = int(os.getenv("SEMANTIC_MAX_CHUNK_TOKENS", "1500"))

# ── 2.6 Metadata Enricher ────────────────────────────────────────────────────
METADATA_INJECT_IN_CHUNK = os.getenv("METADATA_INJECT_IN_CHUNK", "true").lower() == "true"# MANIFEST_FILENAME è mantenuto per compatibilità con codice legacy e lettura
# da file esistenti, ma il manifest è ora gestito dal DB SQLite (pipeline.db).MANIFEST_FILENAME        = os.getenv("MANIFEST_FILENAME", "manifest.json")

# ── 2.7 PDF Extraction ───────────────────────────────────────────────────────
PDF_EXTRACTION_ENABLED = os.getenv("PDF_EXTRACTION_ENABLED", "true").lower() == "true"
PDF_PROVIDER           = os.getenv("PDF_PROVIDER",           "local")  # "local" o "gemini"
GEMINI_API_KEY         = os.getenv("GEMINI_API_KEY",         "")
GEMINI_MODEL_NAME      = os.getenv("GEMINI_MODEL_NAME",      "gemma-3-27b-it")
# DPI di rendering delle pagine PDF → PNG.
# 150 dpi: buon rapporto qualità/dimensione per modelli vision su hardware locale.
# Aumentare a 200-300 dpi solo se il modello fatica a leggere testi piccoli.
PDF_DPI            = int(os.getenv("PDF_DPI",            "150"))
# Limite pagine per PDF: evita OOM su documenti molto lunghi.
# Le pagine in eccesso vengono scartate con un warning nel log.
PDF_MAX_PAGES      = int(os.getenv("PDF_MAX_PAGES",      "20"))
# Token massimi di output per pagina nella chiamata vision.
# Con Qwen3.5 0.8B/2B e contesto 8K la risposta per singola pagina
# non dovrebbe superare ~1500 token netti; 2000 lascia margine.
PDF_VISION_MAX_TOKENS = int(os.getenv("PDF_VISION_MAX_TOKENS", "2000"))

# ── 2.8 Pipeline Registry (tracking incrementale condiviso Step 2 + Step 3) ──
# Il registro è ora un database SQLite (pipeline.db) per sito, nella directory
# data/processed/<site>/. Nessun file JSON separato per manifest o registry.
PIPELINE_DB_FILENAME = os.getenv("PIPELINE_DB_FILENAME", "pipeline.db")

# PROCESSING_REGISTRY_FILENAME mantenuto per compatibilità con eventuali
# riferimenti legacy, ma non viene più usato dalla pipeline.
PROCESSING_REGISTRY_FILENAME = os.getenv("PROCESSING_REGISTRY_FILENAME", "processing_registry.json")

# Se True, ogni run ri-processa tutti i file ignorando il registro.
# Corrisponde al flag --overwrite nella CLI.
OVERWRITE_EXISTING = os.getenv("OVERWRITE_EXISTING", "false").lower() == "true"

# Se True, forza il re-embedding di tutti i chunk anche se già embeddati.
# Utile dopo aver cambiato modello di embedding o ricreato il vectorstore.
EMBED_OVERWRITE = os.getenv("EMBED_OVERWRITE", "false").lower() == "true"


# ══════════════════════════════════════════════════════════════════════════════
# STEP 3 — Embedding
# ══════════════════════════════════════════════════════════════════════════════

EMBEDDING_MODEL      = os.getenv("EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-0.6B")
EMBEDDING_DIM        = int(os.getenv("EMBEDDING_DIM", 1024))
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", 32))


# ══════════════════════════════════════════════════════════════════════════════
# STEP 4 — Retrieval & Chatbot RAG
# ══════════════════════════════════════════════════════════════════════════════

# ── Retrieval ─────────────────────────────────────────────────────────────────

RAG_TOP_K = 8
# Da 5 → 8. Con chunk semantici piccoli (100-1500 token) e un modello da 0.8B
# che ha una finestra di contesto limitata in pratica, è meglio recuperare più
# candidati e poi filtrare. Il modello di embedding è abbastanza preciso da
# rendere i falsi positivi in posizione 6-8 rari.

RAG_SCORE_THRESHOLD = 0.25
# Da 0.0 → 0.25. Con Qwen3-Embedding il range utile di similarità coseno è
# circa 0.2–0.9 (vedi i valori di esempio nella doc: 0.76 per match forte,
# 0.14 per non-match). Tenere 0.0 significa passare all'LLM chunk irrilevanti.
# 0.25 taglia il rumore senza essere troppo aggressivo.

RAG_MAX_CTX_CHUNKS = 4
# Da 5 → 4. Con chunk da ~1500 token max + prefisso metadati (~100 token) +
# system prompt (~150 token) + history (vedi sotto) + risposta (512 token),
# il budget totale si riempie velocemente su un modello da 0.8B caricato su
# LM Studio con contesto pratico ~8K. 4 chunk × ~400 token medi = ~1600 token
# di contesto RAG, lasciando ampio spazio al resto.

# ── Generazione ───────────────────────────────────────────────────────────────

RAG_TEMPERATURE = 0.6
# Da 0.3 → 0.6. Qwen3.5 in non-thinking mode raccomanda esplicitamente 0.6.
# Con 0.3 il modello tende a ripetere frasi dal contesto quasi verbatim
# (comportamento "copy-paste") invece di riformulare in modo naturale.
# Per un chatbot su sito istituzionale italiano, 0.6 bilancia correttezza
# e naturalezza della risposta.

RAG_MAX_TOKENS = 512
# Da 1024 → 512. Il modello da 0.8B degrada visibilmente oltre i 400-600
# token di output: inizia a ripetere o a divagare. Risposte più brevi e
# precise sono preferibili. Se serve una risposta lunga, l'utente può chiedere
# di espandere. Riduce anche la latenza in modo significativo.

# ── Memoria conversazionale ───────────────────────────────────────────────────

RAG_MAX_HISTORY_TURNS = 3
# Da 6 → 3. 6 turni × (domanda ~50 token + risposta ~300 token) = ~2100 token
# di history. Sommati al contesto RAG e al system prompt, su un modello da
# 0.8B si rischia di sforare la finestra pratica. 3 turni (~1050 token) sono
# sufficienti per mantenere la coerenza conversazionale su un chatbot FAQ.

# ── System prompt ────────────────────────────────────────────────────────────

_DEFAULT_SYSTEM_PROMPT = (
    "Sei un assistente virtuale esperto e preciso. "
    "Rispondi sempre in modo chiaro e in italiano, a meno che l'utente non scriva in un'altra lingua. "
    "Usa ESCLUSIVAMENTE le informazioni presenti nel contesto fornito per rispondere. "
    "Se la risposta non è ricavabile dal contesto, rispondi esattamente: "
    "'Non ho informazioni su questo argomento nel materiale disponibile.' "
    "Risposte concise e dirette. Cita la fonte (titolo o URL) solo se disambigua."
)
# Modifiche rispetto all'originale:
# - Rimosso "completo": con 512 token max e modello piccolo, chiedere risposte
#   "complete" genera output troncati o ripetitivi.
# - Aggiunta frase esatta per il caso "non so": evita risposte evasive vaghe
#   che confondono l'utente e spreca token.
# - "Cita le fonti quando è utile" → "solo se disambigua": il modello da 0.8B
#   tende a citare sempre le fonti anche quando non aggiunge valore, appesantendo
#   risposte brevi.
RAG_SYSTEM_PROMPT = os.getenv("RAG_SYSTEM_PROMPT", _DEFAULT_SYSTEM_PROMPT)