import os

# Base directory per i dati
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

# Struttura cartelle pipeline
RAW_DIR = os.path.join(DATA_DIR, "01_raw_markdown")
PROCESSED_DIR = os.path.join(DATA_DIR, "02_structured_json")

# Configurazione LM Studio (Locale)
# Assicurati di caricare Qwen/Qwen2.5-... in LM Studio
LM_STUDIO_URL = "http://127.0.0.1:1234/v1"
LM_STUDIO_API_KEY = "lm-studio" # Placeholder
MODEL_NAME = "Qwen/Qwen3.5-0.8B" # ID del modello caricato in LM Studio