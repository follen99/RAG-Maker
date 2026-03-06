import os
import logging

# Configurazione Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

# Costanti di directory (Adattalo in base al tuo file utils/config originale)
RAW_DIR = os.getenv("RAW_DIR", "data/raw")

# Estensioni file da scaricare
DOWNLOADABLE_EXTENSIONS = ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.csv')

# Parametri BFS
BFS_MAX_DEPTH = 5        # Profondità massima per la ricerca BFS
BFS_MAX_PAGES = 1000     # Numero massimo di pagine da scoprire tramite BFS
CONCURRENT_DOWNLOADS = 5 # Numero di worker paralleli per i download

# Parametri Crawl4AI
CHUNK_SIZE = 10          # Numero di URL da processare in batch