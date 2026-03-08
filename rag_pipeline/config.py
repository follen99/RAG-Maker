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
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


# ══════════════════════════════════════════════════════════════════════════════
# LLM — LM Studio (o qualsiasi backend compatibile OpenAI)
# ══════════════════════════════════════════════════════════════════════════════

LM_STUDIO_URL     = os.getenv("LM_STUDIO_URL",     "http://127.0.0.1:1234/v1")
LM_STUDIO_API_KEY = os.getenv("LM_STUDIO_API_KEY", "lm-studio")
MODEL_NAME        = os.getenv("MODEL_NAME",         "Qwn/qwen_qwen3.5-0.8b")  # Modello più leggero, adatto a CPU e contesti limitati
# MODEL_NAME        = os.getenv("MODEL_NAME",         "qwen_qwen3.5-2b")  # Modello più performante, ma richiede più risorse

# Limiti modello
CTX_WINDOW      = int(os.getenv("CTX_WINDOW",      15000))   # Contesto fisico del modello
MAX_INPUT_TOKENS = int(os.getenv("MAX_INPUT_TOKENS", 9000))  # Token massimi in input
RETRY_DELAY     = int(os.getenv("RETRY_DELAY",      5))      # Secondi di attesa su crash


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


# ══════════════════════════════════════════════════════════════════════════════
# STEP 2 — Extraction / Chunking
# ══════════════════════════════════════════════════════════════════════════════

CHUNK_SIZE_TOKENS    = int(os.getenv("CHUNK_SIZE_TOKENS",    3000))  # Token per chunk
CHUNK_OVERLAP_TOKENS = int(os.getenv("CHUNK_OVERLAP_TOKENS", 200))   # Overlap tra chunk
SUMMARY_TOKENS       = int(os.getenv("SUMMARY_TOKENS",       300))   # Lunghezza carry-over
MIN_TOKENS           = int(os.getenv("MIN_TOKENS",           50))    # Soglia minima per processare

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
METADATA_INJECT_IN_CHUNK = os.getenv("METADATA_INJECT_IN_CHUNK", "true").lower() == "true"
MANIFEST_FILENAME        = os.getenv("MANIFEST_FILENAME", "manifest.json")


# ══════════════════════════════════════════════════════════════════════════════
# STEP 3 — Embedding
# ══════════════════════════════════════════════════════════════════════════════

EMBEDDING_MODEL      = os.getenv("EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-0.6B")
EMBEDDING_DIM        = int(os.getenv("EMBEDDING_DIM", 1024))
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", 32))


# ══════════════════════════════════════════════════════════════════════════════
# STEP 4 — Retrieval & Chatbot RAG
# ══════════════════════════════════════════════════════════════════════════════

# Retrieval
RAG_TOP_K           = int(os.getenv("RAG_TOP_K",           5))     # Chunk recuperati per query
RAG_SCORE_THRESHOLD = float(os.getenv("RAG_SCORE_THRESHOLD", 0.0)) # Soglia minima di similarità [0,1]
RAG_MAX_CTX_CHUNKS  = int(os.getenv("RAG_MAX_CTX_CHUNKS",   5))    # Chunk max passati all'LLM

# Generazione
RAG_TEMPERATURE     = float(os.getenv("RAG_TEMPERATURE",    0.3))  # Creatività LLM (0 = deterministico)
RAG_MAX_TOKENS      = int(os.getenv("RAG_MAX_TOKENS",       1024)) # Token massimi nella risposta

# Memoria conversazionale
RAG_MAX_HISTORY_TURNS = int(os.getenv("RAG_MAX_HISTORY_TURNS", 6)) # Turni di history da conservare

# System prompt predefinito (override via RAG_SYSTEM_PROMPT nel .env)
_DEFAULT_SYSTEM_PROMPT = (
    "Sei un assistente virtuale esperto e preciso. "
    "Rispondi sempre in modo chiaro, completo e in italiano, a meno che l'utente non scriva in un'altra lingua. "
    "Usa ESCLUSIVAMENTE le informazioni presenti nel contesto fornito per rispondere. "
    "Se la risposta non è ricavabile dal contesto, dillo esplicitamente senza inventare. "
    "Cita le fonti quando è utile (titolo o URL del documento)."
)
RAG_SYSTEM_PROMPT = os.getenv("RAG_SYSTEM_PROMPT", _DEFAULT_SYSTEM_PROMPT)