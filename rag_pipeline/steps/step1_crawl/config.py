"""
steps/step1_crawl/config.py

Re-esporta dal config root le costanti usate dallo step di crawl.
NON definire valori qui: modificare sempre config.py nella root del progetto.
"""

from config import (  # noqa: F401  (re-export)
    RAW_DIR,
    DOWNLOADABLE_EXTENSIONS,
    BFS_MAX_DEPTH,
    BFS_MAX_PAGES,
    CONCURRENT_DOWNLOADS,
    CHUNK_SIZE,
)