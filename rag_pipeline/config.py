import os

# Base directory per i dati
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

# Struttura cartelle pipeline
RAW_DIR = os.path.join(DATA_DIR, "01_raw_markdown")
PROCESSED_DIR = os.path.join(DATA_DIR, "02_structured_md")

# Configurazione LM Studio (Locale)
LM_STUDIO_URL = "http://127.0.0.1:1234/v1"
LM_STUDIO_API_KEY = "lm-studio"
MODEL_NAME = "Qwen/Qwen3.5-0.8B" 

# Configurazione Limiti LLM
CTX_WINDOW = 4096          # Limite fisico del modello caricato
MAX_INPUT_TOKENS = 3000    # Lasciamo ~1000 token per la risposta e il system prompt
RETRY_DELAY = 5            # Secondi di attesa se il server crasha