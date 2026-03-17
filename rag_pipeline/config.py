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
# LM_STUDIO_URL     = os.getenv("LM_STUDIO_URL",     "http://127.0.0.1:11434/v1") # per ollama
LM_STUDIO_API_KEY = os.getenv("LM_STUDIO_API_KEY", "lm-studio")
MODEL_NAME        = os.getenv("MODEL_NAME",         "qwen3.5:2b-q4_K_M")  # Modello più leggero, adatto a CPU e contesti limitati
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
BFS_MAX_DEPTH        = int(os.getenv("BFS_MAX_DEPTH",        0))
BFS_MAX_PAGES        = int(os.getenv("BFS_MAX_PAGES",        100))
CONCURRENT_DOWNLOADS = int(os.getenv("CONCURRENT_DOWNLOADS", 5))

# Parametri Crawl4AI
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 10))  # URL per batch


# ══════════════════════════════════════════════════════════════════════════════
# STEP 2 — Extract & Process
# ══════════════════════════════════════════════════════════════════════════════

# Elenco dei sub-step da abilitare, separati da virgola.
# L'ordine di esecuzione è hardcoded nelle pipeline (non dipende da questo valore).
#
# Pipeline .md (ordine fisso):
#   normalize → link_filter → deduplicate → chunk → llm_clean → lang_filter
#   → chunk_dedup → enrich_save
#
# Pipeline .pdf (ordine fisso):
#   pdf_extract → chunk → llm_clean → lang_filter → chunk_dedup → enrich_save
#   (pdf_extract viene eseguito solo sui file .pdf, ignorato per i .md)
#
# Stringa vuota ("") = salta l'intero Step 2.
# NOTA: "enrich_save" deve essere sempre presente per produrre output per Step 3.
#       Se "chunk" è assente ma "enrich_save" è presente, il testo viene salvato
#       come chunk singolo (qualità RAG ridotta ma compatibilità garantita).
#       "chunk_dedup" richiede "chunk" per avere effetto.
#       "llm_clean"   richiede "chunk" (opera sui chunk, non sul documento intero).
STEP2_ENABLED_SUBSTEPS: str = os.getenv(
    "STEP2_ENABLED_SUBSTEPS",
    # Pipeline completa .md + .pdf con LLM:
    # "normalize,link_filter,deduplicate,chunk,llm_clean,lang_filter,chunk_dedup,pdf_extract,enrich_save",
    # Pipeline senza LLM (più veloce, consigliata per siti già ben strutturati):
    # "normalize,link_filter,deduplicate,chunk,lang_filter,chunk_dedup,enrich_save",
    # Pipeline minima (sviluppo / debug):
    "normalize,link_filter,chunk,enrich_save",
)

# ── Parallelismo Step 2 ────────────────────────────────────────────────────────
MAX_PARALLEL_FILES: int = int(os.getenv("MAX_PARALLEL_FILES", "3"))

# ── 2.1b Link Filter ──────────────────────────────────────────────────────────
# Frazione massima di righe-link tollerata prima di scartare il file.
# Abbassare per un filtro più aggressivo (es. 0.4 = max 40% righe-link).
LINK_FILTER_MAX_LINK_RATIO    = float(os.getenv("LINK_FILTER_MAX_LINK_RATIO",    "0.5"))
# Token minimi di testo informativo residuo dopo la rimozione dei link.
# Alzare per un filtro più aggressivo (es. 60 = almeno 60 token non-link).
LINK_FILTER_MIN_USEFUL_TOKENS = int(os.getenv("LINK_FILTER_MIN_USEFUL_TOKENS",   "40"))


# ── Token budgets ─────────────────────────────────────────────────────────────
# CHUNK_SIZE_TOKENS deve stare dentro MAX_INPUT_TOKENS lasciando spazio
# al system prompt (~200 token). 2048 è un buon compromesso.
CHUNK_SIZE_TOKENS    = int(os.getenv("CHUNK_SIZE_TOKENS",    2048))
CHUNK_OVERLAP_TOKENS = int(os.getenv("CHUNK_OVERLAP_TOKENS", 200))
SUMMARY_TOKENS       = int(os.getenv("SUMMARY_TOKENS",       150))
MIN_TOKENS           = int(os.getenv("MIN_TOKENS",           550))

# ── 2.2 Deduplicator ─────────────────────────────────────────────────────────
DEDUP_MINHASH_THRESHOLD = float(os.getenv("DEDUP_MINHASH_THRESHOLD", "0.85"))
DEDUP_MINHASH_NUM_PERM  = int(os.getenv("DEDUP_MINHASH_NUM_PERM", "128"))

# ── 2.4 Language Filter ───────────────────────────────────────────────────────
LANG_FILTER_MIN_CONFIDENCE = float(os.getenv("LANG_FILTER_MIN_CONFIDENCE", "0.85"))

# ── 2.5 Semantic Chunker ──────────────────────────────────────────────────────
CHUNKING_STRATEGY         = os.getenv("CHUNKING_STRATEGY", "semantic")  # "semantic" | "token"
SEMANTIC_MIN_CHUNK_TOKENS = int(os.getenv("SEMANTIC_MIN_CHUNK_TOKENS", "100"))
SEMANTIC_MAX_CHUNK_TOKENS = int(os.getenv("SEMANTIC_MAX_CHUNK_TOKENS", "1500"))

# ── 2.5b Chunk Deduplicator ───────────────────────────────────────────────────
# Soglia Jaccard sopra cui due chunk dello stesso documento sono considerati
# near-duplicate e il secondo viene scartato.
# Più bassa della soglia documento (DEDUP_MINHASH_THRESHOLD=0.85) perché
# i chunk sono unità più piccole e coerenti: 0.72 cattura boilerplate
# e allucinazioni LLM senza rimuovere chunk legittimamente simili.
# Range consigliato: 0.65 (aggressivo) – 0.80 (conservativo).
CHUNK_DEDUP_THRESHOLD = float(os.getenv("CHUNK_DEDUP_THRESHOLD", "0.72"))

# ── 2.6 Metadata Enricher ─────────────────────────────────────────────────────
METADATA_INJECT_IN_CHUNK = os.getenv("METADATA_INJECT_IN_CHUNK", "true").lower() == "true"

# ── 2.7 PDF Extraction ────────────────────────────────────────────────────────
PDF_PROVIDER      = os.getenv("PDF_PROVIDER", "local")  # "local" | "gemini"
GEMINI_API_KEY    = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL_NAME = os.getenv("GEMINI_MODEL_NAME", "gemma-3-27b-it")
# 150 dpi: buon rapporto qualità/dimensione per modelli vision su hardware locale.
PDF_DPI               = int(os.getenv("PDF_DPI",               "150"))
PDF_MAX_PAGES         = int(os.getenv("PDF_MAX_PAGES",         "20"))
PDF_MAX_IMAGE_PX      = int(os.getenv("PDF_MAX_IMAGE_PX",      "768"))
PDF_VISION_MAX_TOKENS = int(os.getenv("PDF_VISION_MAX_TOKENS", "2000"))

# ── Pipeline Registry (tracking incrementale condiviso Step 2 + Step 3) ───────
PIPELINE_DB_FILENAME = os.getenv("PIPELINE_DB_FILENAME", "pipeline.db")

# Se True, ogni run ri-processa tutti i file ignorando il registro (--overwrite).
OVERWRITE_EXISTING = os.getenv("OVERWRITE_EXISTING", "false").lower() == "true"

# Se True, forza il re-embedding di tutti i chunk (utile dopo cambio modello).
EMBED_OVERWRITE = os.getenv("EMBED_OVERWRITE", "false").lower() == "true"

# ══════════════════════════════════════════════════════════════════════════════
# STEP 3 — Embedding
# ══════════════════════════════════════════════════════════════════════════════

EMBEDDING_MODEL      = os.getenv("EMBEDDING_MODEL", "qwen3-embedding:0.6b-q8_0")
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

RAG_MAX_TOKENS = 4096
# ALTO per modelli reasoning.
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