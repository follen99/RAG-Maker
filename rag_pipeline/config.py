import os
import logging



try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# --- PATHS ---
BASE_DIR       = os.path.dirname(os.path.abspath(__file__))
DATA_DIR       = os.getenv("DATA_DIR",       os.path.join(BASE_DIR, "data"))
RAW_DIR        = os.getenv("RAW_DIR",        os.path.join(DATA_DIR, "raw"))
PROCESSED_DIR  = os.getenv("PROCESSED_DIR",  os.path.join(DATA_DIR, "processed"))
VECTOR_DB_DIR  = os.getenv("VECTOR_DB_DIR",  os.path.join(DATA_DIR, "vectorstore"))

# --- LOGGING ---
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

# --- GLOBALI ---
OVERWRITE_EXISTING = os.getenv("OVERWRITE_EXISTING", "false").lower() == "true"

# ==============================================================================
# STEP 1 — CRAWL
# ==============================================================================
DOWNLOADABLE_EXTENSIONS = ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.csv')
BFS_MAX_DEPTH        = int(os.getenv("BFS_MAX_DEPTH",        3))
BFS_MAX_PAGES        = int(os.getenv("BFS_MAX_PAGES",        100))
CONCURRENT_DOWNLOADS = int(os.getenv("CONCURRENT_DOWNLOADS", 5))
CHUNK_SIZE           = int(os.getenv("CHUNK_SIZE", 10))
CHECKPOINT_INTERVAL  = int(os.getenv("CHECKPOINT_INTERVAL", 30))    # ogni quanti URL visitati salvare lo stato del crawl (file .bfs_state)

# ==============================================================================
# STEP 2 — EXTRACTION (LA NUOVA VERSIONE SEMPLIFICATA)
# ==============================================================================
STEP2_ENABLE_LLM_CLEAN = False

# Abilita il fallback Ollama Vision per PDF non-searchable (scan/immagini).
# Se False, i PDF senza testo estraibile vengono saltati con un warning.
STEP2_ENABLE_AI_PDF = os.getenv("STEP2_ENABLE_AI_PDF", "false").lower() == "true"

# Soglia minima di caratteri per considerare un PDF searchable via pdftotext.
STEP2_PDF_MIN_CHARS = int(os.getenv("STEP2_PDF_MIN_CHARS", "50"))

LINK_FILTER_MAX_LINK_RATIO = 0.5
LINK_FILTER_MIN_USEFUL_CHARS = 150

STEP2_MIN_FILES_DEDUP = 3
STEP2_CHUNK_SIZE_TOKENS = 1500
STEP2_CHUNK_OVERLAP = 150

# Soglia Jaccard per la deduplicazione inter-chunk (utility run_chunk_dedup_only.py).
CHUNK_DEDUP_THRESHOLD = float(os.getenv("CHUNK_DEDUP_THRESHOLD", "0.72"))

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3.5:4b-q4_K_M")

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://openrouter.ai/api/v1")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "")
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
GOOGLE_MODEL = os.getenv("GOOGLE_MODEL", "")

def _split_env_list(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]

OPENAI_MODELS = _split_env_list(os.getenv("OPENAI_MODELS", ""))
GOOGLE_MODELS = _split_env_list(os.getenv("GOOGLE_MODELS", ""))

# Registro persistente modelli LLM + rate limiting (Step 4).
# Le variabili LLM_PROVIDER/OPENAI_*/GOOGLE_*/OPENAI_MODELS/GOOGLE_MODELS sopra
# servono ormai solo come SEED iniziale: al primo avvio del backend Step 4
# popolano data/llm_settings.db, poi il DB è la fonte di verità (vedi
# llm_registry.py) e queste variabili .env vengono ignorate.
LLM_SETTINGS_DB       = os.getenv("LLM_SETTINGS_DB", os.path.join(DATA_DIR, "llm_settings.db"))
LLM_RATE_LIMIT_ENABLED  = os.getenv("LLM_RATE_LIMIT_ENABLED", "true").lower() == "true"
LLM_RATE_LIMIT_MAX_WAIT = int(os.getenv("LLM_RATE_LIMIT_MAX_WAIT", 120))

# ==============================================================================
# STEP 3 — EMBEDDING
# ==============================================================================
EMBED_OVERWRITE      = os.getenv("EMBED_OVERWRITE", "false").lower() == "true"
EMBEDDING_MODEL      = os.getenv("EMBEDDING_MODEL", "qwen3-embedding:0.6b-q8_0")
EMBEDDING_DIM        = int(os.getenv("EMBEDDING_DIM", 1024))
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", 32))

# ==============================================================================
# STEP 4 — RETRIEVAL & CHATBOT
# ==============================================================================
RAG_TOP_K = 8
RAG_SCORE_THRESHOLD = 0.25
RAG_MAX_CTX_CHUNKS = 4
RAG_TEMPERATURE = 0.6
RAG_MAX_TOKENS = 4096
RAG_MAX_HISTORY_TURNS = 3
RAG_SYSTEM_PROMPT = (
    "Sei un assistente virtuale esperto e preciso. "
    "Rispondi sempre in modo chiaro e in italiano, a meno che l'utente non scriva in un'altra lingua. "
    "Usa ESCLUSIVAMENTE le informazioni presenti nel contesto fornito per rispondere. "
    "Se la risposta non è ricavabile dal contesto, rispondi esattamente: "
    "'Non ho informazioni su questo argomento nel materiale disponibile.' "
    "Risposte concise e dirette. Cita la fonte (titolo o URL) solo se disambigua."
)

# Step 4 — variabili mancanti
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
CTX_WINDOW      = int(os.getenv("CTX_WINDOW", 8192))

RAG_THINKING = os.getenv("RAG_THINKING", "false").lower() == "true"
RAG_LLM_TIMEOUT = int(os.getenv("RAG_LLM_TIMEOUT", 120))