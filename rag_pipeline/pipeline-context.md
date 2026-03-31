# Project Context: rag_pipeline

================================================================================
### PROJECT STRUCTURE ###
================================================================================

> Total Size: 250.52 KB | Est. Tokens: ~64,132
📁 rag_pipeline/
├── 📄 app.py (1.2% | ~792t)
├── 📄 config.py (1.4% | ~910t)
├── 📄 main.py (3.7% | ~2.3k t)
├── 📄 pipeline_registry.py (8.5% | ~5.5k t)
├── 📄 requirements.txt (0.3% | ~181t)
├── 📁 steps/ (64.3% | ~41.2k t)
│   ├── 📄 __init__.py (0.1% | ~53t)
│   ├── 📁 step1_crawl/ (41.0% | ~26.3k t)
│   │   ├── 📄 __init__.py (0.0% | ~15t)
│   │   ├── 📄 config.py (0.1% | ~89t)
│   │   ├── 📄 crawler.py (8.0% | ~5.1k t)
│   │   ├── 📄 discovery.py (7.2% | ~4.6k t)
│   │   ├── 📄 downloader.py (0.9% | ~572t)
│   │   ├── 📄 html_extractor.py (5.4% | ~3.5k t)
│   │   ├── 📄 js_scripts.py (9.4% | ~6.0k t)
│   │   ├── 📄 storage.py (0.8% | ~516t)
│   │   ├── 📄 test.js (8.7% | ~5.5k t)
│   │   └── 📄 utils.py (0.5% | ~300t)
│   ├── 📁 step2_extract/ (7.6% | ~4.9k t)
│   │   ├── 📄 __init__.py (0.0% | ~17t)
│   │   ├── 📄 cleaners.py (1.1% | ~723t)
│   │   ├── 📄 extractor.py (2.3% | ~1.4k t)
│   │   ├── 📄 link_filter.py (0.5% | ~344t)
│   │   ├── 📄 models.py (0.1% | ~75t)
│   │   ├── 📄 pdf_extractor.py (0.8% | ~516t)
│   │   ├── 📄 semantic_chunker.py (2.6% | ~1.7k t)
│   │   └── 📄 token_utils.py (0.1% | ~80t)
│   ├── 📁 step3_embed/ (3.2% | ~2.0k t)
│   │   ├── 📄 __init__.py
│   │   └── 📄 embedder.py (3.2% | ~2.0k t)
│   └── 📁 step4_retrieve/ (12.4% | ~8.0k t)
│       ├── 📄 __init__.py (1.6% | ~1.0k t)
│       ├── 📄 api.py (1.7% | ~1.1k t)
│       ├── 📄 chatbot.py (2.3% | ~1.5k t)
│       ├── 📄 cli.py (2.9% | ~1.9k t)
│       ├── 📄 commands.py (2.1% | ~1.4k t)
│       └── 📄 retriever.py (1.8% | ~1.2k t)
├── 📁 templates/ (11.8% | ~7.5k t)
│   └── 📄 index.html (11.8% | ~7.5k t)
└── 📁 utils/ (8.9% | ~5.7k t)
    ├── 📄 __init__.py (0.3% | ~224t)
    ├── 📄 chunk_loader.py (0.9% | ~597t)
    └── 📄 run_chunk_dedup_only.py (7.6% | ~4.9k t)


================================================================================
### FILE CONTENTS ###
================================================================================

--- START OF FILE: app.py ---

"""
app.py — Frontend Flask.

Serve la UI web e fa da proxy verso il backend FastAPI (api.py).
Non contiene logica RAG — tutto passa per HTTP al backend.

Avvio standalone (separato dal backend):
    python app.py pydantic-ai --port 8080

Il backend deve girare su RAG_BACKEND_PORT (default 5000).
"""

import argparse
import os
import sys

import httpx
from flask import Flask, render_template, request, jsonify, Response

from main import KNOWN_SITES

app = Flask(__name__)

BACKEND_HOST = os.getenv("RAG_BACKEND_HOST", "127.0.0.1")
BACKEND_PORT = int(os.getenv("RAG_BACKEND_PORT", 5000))
BACKEND_URL  = f"http://{BACKEND_HOST}:{BACKEND_PORT}"

site_name_display = "Sconosciuto"
site_key_display  = "sconosciuto"


# ── Pagina principale ─────────────────────────────────────────────────────────

@app.route("/")
def index() -> str:
    return render_template("index.html", site_name=site_name_display, site_key=site_key_display)


# ── Proxy verso il backend ────────────────────────────────────────────────────

@app.route("/api/chat", methods=["POST"])
def chat() -> Response:
    data = request.get_json(force=True)
    try:
        resp = httpx.post(f"{BACKEND_URL}/api/chat", json=data, timeout=180.0)
        return jsonify(resp.json()), resp.status_code
    except httpx.ConnectError:
        return jsonify({"error": "Backend non raggiungibile. Avvia prima lo step 4."}), 503
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/reset", methods=["POST"])
def reset() -> Response:
    try:
        resp = httpx.post(f"{BACKEND_URL}/api/reset", timeout=10.0)
        return jsonify(resp.json()), resp.status_code
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/status", methods=["GET"])
def status() -> Response:
    try:
        resp = httpx.get(f"{BACKEND_URL}/api/status", timeout=10.0)
        return jsonify(resp.json()), resp.status_code
    except httpx.ConnectError:
        return jsonify({"error": "Backend non raggiungibile"}), 503
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


# ── Entrypoint ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Avvia il frontend RAG")
    parser.add_argument("site",   help="Nome del sito o URL sitemap")
    parser.add_argument("--port", type=int, default=8080, help="Porta Flask (default: 8080)")
    args = parser.parse_args()

    sitemap_url       = KNOWN_SITES.get(args.site, args.site)
    site_name_display = sitemap_url
    site_key_display  = args.site

    print(f"Frontend RAG avviato su http://0.0.0.0:{args.port}")
    print(f"Backend atteso su {BACKEND_URL}")
    app.run(host="0.0.0.0", port=args.port, debug=False)

--- END OF FILE: app.py ---
----------------------------------------

--- START OF FILE: config.py ---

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

LINK_FILTER_MAX_LINK_RATIO = 0.5
LINK_FILTER_MIN_USEFUL_CHARS = 150

STEP2_MIN_FILES_DEDUP = 3
STEP2_CHUNK_SIZE_TOKENS = 1500
STEP2_CHUNK_OVERLAP = 150

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3.5:4b-q4_K_M")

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

--- END OF FILE: config.py ---
----------------------------------------

--- START OF FILE: main.py ---

"""
main.py — Entry point della pipeline RAG.

Uso:
    python main.py pydantic-ai --steps 1,2
    python main.py https://example.com/sitemap.xml --steps 2 --no-files
    python main.py https://www.arera.it/area-operatori/rifiuti --steps 1
    python main.py https://www.arera.it/area-operatori/rifiuti --single-page
"""

import argparse
import asyncio
import sys
from urllib.parse import urlparse

from steps.step1_crawl import CrawlerStep
from steps.step2_extract import ExtractionStep
from steps.step3_embed.embedder import EmbeddingStep
from steps.step4_retrieve import RetrievalStep
from utils.chunk_loader import ChunkLoader

# Mappa dei siti conosciuti (nome breve → URL sitemap)
KNOWN_SITES: dict[str, str] = {
    "pydantic-ai":            "https://ai.pydantic.dev/sitemap.xml",
    "fastapi":                "https://fastapi.tiangolo.com/sitemap.xml",
    "cagliari-porta-a-porta": "https://cagliariportaaporta.it/wp-sitemap.xml",
    "arera":                  "https://www.arera.it/sitemap.xml",
    "localhost":                "http://localhost:8001",
    "personal-website":"https://follen99.github.io/ranauro.giuliano/",
}


def _is_subpage_url(url: str) -> bool:
    """
    Restituisce True se l'URL punta a una sotto-pagina del sito
    (path non vuoto e non è una sitemap XML).
    Es: https://www.arera.it/area-operatori/rifiuti → True
        https://www.arera.it/                       → False
        https://www.arera.it/sitemap.xml            → False
    """
    parsed = urlparse(url)
    path = parsed.path.rstrip("/")
    return bool(path) and not path.lower().endswith(".xml")


def _get_domain_root(url: str) -> str:
    """Ritorna la root del dominio (schema + netloc) dato un qualsiasi URL."""
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Pipeline RAG modulare",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "site",
        help="Nome del sito (es. pydantic-ai), URL della sitemap/homepage, o URL di una sotto-pagina",
    )
    parser.add_argument(
        "--steps",
        default="1,2,3",
        help=(
            "Step da eseguire, separati da virgola (default: '1,2,3')\n"
            "  1 = crawl\n"
            "  2 = extraction\n"
            "  3 = embedding\n"
            "  4 = chatbot RAG interattivo"
        ),
    )
    parser.add_argument(
        "--no-files",
        action="store_true",
        default=False,
        help="Non scaricare i file allegati (PDF, DOCX, XLSX, …)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        default=False,
        help="Forza il re-crawl anche delle pagine già scaricate (step 1)",
    )
    parser.add_argument(
        "--overwrite",
        "--embed-overwrite",
        action="store_true",
        default=False,
        help=(
            "Forza la sovrascrittura in tutti gli step.\n"
            "- Step 1: implica --force (re-crawl delle pagine)\n"
            "- Step 2: ri-processa tutti i file già estratti\n"
            "- Step 3: re-embeda tutti i chunk già embeddati\n"
            "Nota: '--embed-overwrite' è un alias di '--overwrite' (deprecato)."
        ),
    )
    parser.add_argument(
        "--test-url",
        default=None,
        metavar="URL",
        help="Modalità test: scansiona solo questo URL (ignora la sitemap)",
    )
    parser.add_argument(
        "--single-page",
        action="store_true",
        default=False,
        help=(
            "Scrapa solo la pagina passata come argomento 'site', "
            "senza alcuna discovery (né sitemap né BFS).\n"
            "Compatibile con URL di sotto-pagine e con la modalità normale."
        ),
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=3,
        help="Profondità massima BFS (default: 3)",
    )

    args = parser.parse_args()

    # ── Risoluzione URL ────────────────────────────────────────────────────────
    raw_url = KNOWN_SITES.get(args.site, args.site)
    if not raw_url.startswith("http"):
        print(f"[ERROR] URL non valido: {raw_url}")
        sys.exit(1)

    # ── Determinazione modalità crawl ─────────────────────────────────────────
    #
    #  A) --single-page          → scrapa solo raw_url, zero discovery
    #  B) sotto-pagina (no flag) → BFS da raw_url, limitato al dominio radice
    #  C) root / sitemap         → comportamento normale (sitemap + BFS eventuale)
    #
    subpage_mode = _is_subpage_url(raw_url)
    single_page  = args.single_page

    if single_page:
        # Per naming/storage usiamo la root del dominio anche con sotto-pagine
        sitemap_url = _get_domain_root(raw_url) if subpage_mode else raw_url
        bfs_start   = None
        single_url  = raw_url   # passeremo questo come test_url al crawler
    elif subpage_mode:
        sitemap_url = _get_domain_root(raw_url)
        bfs_start   = raw_url
        single_url  = None
    else:
        sitemap_url = raw_url
        bfs_start   = None
        single_url  = None

    steps_to_run   = [s.strip() for s in args.steps.split(",")]
    download_files = not args.no_files

    # Etichetta modalità per il log
    if single_page:
        mode_label = "singola pagina (nessuna discovery)"
    elif subpage_mode:
        mode_label = "BFS da sotto-pagina (nessuna sitemap)"
    else:
        mode_label = "normale (sitemap + BFS)"

    print(f"Site       : {raw_url}")
    print(f"Modalità   : {mode_label}")
    if subpage_mode or single_page:
        print(f"Dominio    : {sitemap_url}")
    print(f"Steps      : {steps_to_run}")
    print(f"Downloads  : {'disabilitato (--no-files)' if not download_files else 'abilitato'}")
    print(f"Force      : {args.force or args.overwrite} (via --force o --overwrite)")
    print(f"Overwrite  : {args.overwrite}")
    if args.test_url:
        print(f"Test URL   : {args.test_url}")
    print()

    # ── Step 1: Crawl ─────────────────────────────────────────────────────────
    if "1" in steps_to_run:
        crawler = CrawlerStep(
            sitemap_url,
            download_files=download_files,
            bfs_start_url=bfs_start,
        )
        # --single-page imposta effective_test_url = raw_url (crawl di un solo URL).
        # --test-url resta disponibile per debug indipendente da --single-page.
        effective_test_url = single_url or args.test_url
        await crawler.run(
            test_url=effective_test_url,
            force_recrawl=args.force or args.overwrite,
            max_depth=args.max_depth,
        )

    # ── Step 2: Extraction ────────────────────────────────────────────────────
    if "2" in steps_to_run:
        extractor = ExtractionStep(sitemap_url, overwrite=args.overwrite, process_pdfs=not args.no_files)
        await extractor.run()

    # -------------- NOTA: da qui in poi verranno integrati gli step di Lorenzo

    # ── Step 3: Embedding ─────────────────────────────────────────────────────
    if "3" in steps_to_run:
        embedder = EmbeddingStep(sitemap_url, overwrite=args.overwrite)
        await embedder.run()

    # ── Step 4: Chatbot RAG ───────────────────────────────────────────────────
    if "4" in steps_to_run:
        chatbot = RetrievalStep(sitemap_url)
        await chatbot.run()

    # ---------- TEMP: test rapido chunk loader (da rimuovere) ----------------
    if "5" in steps_to_run:
        site_name = urlparse(sitemap_url).netloc.replace(":", "_")

        print(f"\n[STEP 5] ChunkLoader test — sito: '{site_name}'")
        loader = ChunkLoader()
        docs   = loader.get_documents(site_name)
        total  = len(docs)
        print(f"  Chunk totali caricati : {total}")

        preview_count = min(3, total)
        for i, doc in enumerate(docs[:preview_count], 1):
            m = doc.metadata
            print(f"\n  ── Document {i}/{total} ──────────────────────────────")
            print(f"  chunk_id   : {m.get('chunk_id')}")
            print(f"  source_url : {m.get('source_url')}")
            print(f"  title      : {m.get('title')}")
            print(f"  language   : {m.get('language')}  |  doc_type: {m.get('doc_type')}")
            print(f"  tokens     : {m.get('token_count')}  |  chunk {m.get('chunk_index')}/{m.get('total_chunks')}")
            snippet = doc.page_content[:200].replace("\n", " ")
            print(f"  content    : {snippet}{'…' if len(doc.page_content) > 200 else ''}")
        print()
    # -------------------------------------------------------------------------


if __name__ == "__main__":
    asyncio.run(main())

--- END OF FILE: main.py ---
----------------------------------------

--- START OF FILE: pipeline_registry.py ---

"""
pipeline_registry.py — Registro condiviso SQLite per tutta la pipeline RAG.

Sostituisce i file JSON (processing_registry.json e manifest.json) con un
database SQLite locale, uno per sito, posizionato in:
    data/processed/<site>/pipeline.db

Vantaggi rispetto ai file JSON:
  • WAL mode: nessun lock persistente dopo un crash; letture/scritture
    concorrenti senza blocchi; ripresa automatica senza corruzione.
  • Checkpoint atomici: ogni INSERT/UPDATE è una transazione; un'interruzione
    imprevista lascia il DB in uno stato consistente (nessun ".tmp" trick).
  • Multi-stage: unica sorgente di verità per Step 2 (estrazione) e
    Step 3 (embedding) — lo step 3 legge solo i chunk non ancora embeddati.
  • Multi-progetto: ogni sito ha il suo DB separato nella propria directory.

Schema
──────
files
    filename        TEXT  — nome file sorgente (.md o .pdf)
    site            TEXT  — nome sito (es. cagliariportaaporta.it)
    source_type     TEXT  — "web" | "pdf"
    extract_status  TEXT  — "pending" | "ok" | "filtered" | "error"
    embed_status    TEXT  — "pending" | "ok" | "error" | "skipped"
    chunks_count    INT   — n° chunk prodotti (0 se filtered/error)
    extracted_at    TEXT  — ISO-8601 UTC
    embedded_at     TEXT  — ISO-8601 UTC
    PRIMARY KEY (filename, site)

chunks
    chunk_id        TEXT  — identificatore univoco chunk
    site            TEXT  — nome sito
    source_file     TEXT  — filename sorgente
    source_url      TEXT
    title           TEXT
    language        TEXT
    doc_type        TEXT
    date            TEXT
    chunk_index     INT
    total_chunks    INT
    token_count     INT
    embedded        INT   — 0 = da embeddare, 1 = già embeddato
    created_at      TEXT  — ISO-8601 UTC
    PRIMARY KEY (chunk_id, site)
"""

from __future__ import annotations

import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Dict, Generator, List, Literal, Optional

logger = logging.getLogger(__name__)

StatusType = Literal["pending", "ok", "filtered", "error"]
EmbedStatusType = Literal["pending", "ok", "error", "skipped"]

_SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous  = NORMAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS files (
    filename        TEXT NOT NULL,
    site            TEXT NOT NULL,
    source_type     TEXT NOT NULL DEFAULT 'web',
    extract_status  TEXT NOT NULL DEFAULT 'pending',
    embed_status    TEXT NOT NULL DEFAULT 'pending',
    chunks_count    INTEGER NOT NULL DEFAULT 0,
    extracted_at    TEXT,
    embedded_at     TEXT,
    PRIMARY KEY (filename, site)
);

CREATE TABLE IF NOT EXISTS chunks (
    chunk_id        TEXT NOT NULL,
    site            TEXT NOT NULL,
    source_file     TEXT NOT NULL DEFAULT '',
    source_url      TEXT NOT NULL DEFAULT '',
    title           TEXT NOT NULL DEFAULT '',
    language        TEXT NOT NULL DEFAULT '',
    doc_type        TEXT NOT NULL DEFAULT 'unknown',
    date            TEXT NOT NULL DEFAULT '',
    chunk_index     INTEGER NOT NULL DEFAULT 0,
    total_chunks    INTEGER NOT NULL DEFAULT 1,
    token_count     INTEGER NOT NULL DEFAULT 0,
    embedded        INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    PRIMARY KEY (chunk_id, site)
);

CREATE INDEX IF NOT EXISTS idx_chunks_site_embedded
    ON chunks (site, embedded);

CREATE INDEX IF NOT EXISTS idx_files_site_extract
    ON files (site, extract_status);
"""


class PipelineRegistry:
    """
    Registro condiviso SQLite per Step 2 (estrazione) e Step 3 (embedding).

    Ogni istanza gestisce un singolo sito. Il file DB viene creato
    automaticamente se non esiste.

    Uso tipico Step 2:
        registry = PipelineRegistry(site_name, output_dir)
        if not registry.is_extracted("file.md"):
            # ... processa ...
            registry.mark_extracted("file.md", "ok", chunks=5, source_type="web")

    Uso tipico Step 3:
        registry = PipelineRegistry(site_name, output_dir)
        chunks = registry.get_chunks_to_embed()
        for batch in batches:
            # ... embedding ...
            registry.mark_chunks_embedded([c["chunk_id"] for c in batch])
    """

    def __init__(self, site_name: str, db_dir: str) -> None:
        """
        Args:
            site_name: Nome del sito (es. ``cagliariportaaporta.it``).
                       Usato come discriminante nelle query multi-progetto.
            db_dir:    Directory dove risiede/verrà creato pipeline.db.
                       Di norma ``data/processed/<site>/``.
        """
        self.site_name = site_name
        os.makedirs(db_dir, exist_ok=True)
        self._db_path = os.path.join(db_dir, "pipeline.db")
        self._init_db()

    # ── Connessione ───────────────────────────────────────────────────────────

    @contextmanager
    def _conn(self) -> Generator[sqlite3.Connection, None, None]:
        """
        Context manager che apre una connessione SQLite e la chiude al termine.

        WAL mode + timeout 10s evitano dead-lock tra processi concorrenti
        senza lasciare lock persistenti dopo un crash.
        """
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            # WAL già impostato nello schema; riapplicare per eventuali nuove
            # connessioni aperte dopo la creazione del DB.
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous  = NORMAL;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.executescript(_SCHEMA)
        logger.debug(f"[Registry] DB inizializzato: {self._db_path}")

    # ══════════════════════════════════════════════════════════════════════════
    # API Step 2 — Estrazione
    # ══════════════════════════════════════════════════════════════════════════

    def is_extracted(self, filename: str) -> bool:
        """
        True se il file è già stato estratto con successo (extract_status='ok').

        File con status 'filtered' o 'error' NON sono considerati estratti
        e verranno ritentati alla run successiva.
        """
        with self._conn() as conn:
            row = conn.execute(
                "SELECT extract_status FROM files WHERE filename = ? AND site = ?",
                (filename, self.site_name),
            ).fetchone()
        return row is not None and row["extract_status"] == "ok"

    # Alias per compatibilità con il vecchio ProcessingRegistry
    def is_processed(self, filename: str) -> bool:
        return self.is_extracted(filename)

    def get_file_entry(self, filename: str) -> Optional[dict]:
        """Restituisce l'entry del file, o None se non presente."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM files WHERE filename = ? AND site = ?",
                (filename, self.site_name),
            ).fetchone()
        return dict(row) if row else None

    def mark_extracted(
        self,
        filename: str,
        status: StatusType,
        *,
        chunks: int = 0,
        source_type: str = "web",
    ) -> None:
        """
        Registra il risultato dell'estrazione per un file.

        Ogni chiamata è una transazione atomica: sicuro in caso di
        interruzione imprevista.

        Args:
            filename:    Nome file sorgente.
            status:      "ok" | "filtered" | "error".
            chunks:      Numero di chunk prodotti.
            source_type: "web" | "pdf".
        """
        now = _now_iso()
        # Se lo status è "ok" imposta anche embed_status="pending" (pronto per step 3).
        # Se è filtered/error, embed_status="skipped" (non va embeddato).
        embed_status = "pending" if status == "ok" else "skipped"

        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO files
                    (filename, site, source_type, extract_status, embed_status,
                     chunks_count, extracted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (filename, site) DO UPDATE SET
                    source_type    = excluded.source_type,
                    extract_status = excluded.extract_status,
                    embed_status   = CASE
                                        WHEN excluded.extract_status = 'ok'
                                        THEN 'pending'
                                        ELSE 'skipped'
                                     END,
                    chunks_count   = excluded.chunks_count,
                    extracted_at   = excluded.extracted_at
                """,
                (filename, self.site_name, source_type, status, embed_status, chunks, now),
            )
        logger.debug(f"[Registry] mark_extracted: {filename} → {status}")

    # Alias per compatibilità con il vecchio ProcessingRegistry.mark()
    def mark(
        self,
        filename: str,
        status: StatusType,
        *,
        chunks: int = 0,
        source_type: str = "web",
    ) -> None:
        self.mark_extracted(filename, status, chunks=chunks, source_type=source_type)

    def extract_stats(self) -> Dict[str, int]:
        """Conteggio per extract_status nel sito corrente."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT extract_status, COUNT(*) AS cnt
                FROM files WHERE site = ?
                GROUP BY extract_status
                """,
                (self.site_name,),
            ).fetchall()
        counts = {"ok": 0, "filtered": 0, "error": 0, "pending": 0}
        for row in rows:
            counts[row["extract_status"]] = row["cnt"]
        return counts

    # Alias per compatibilità con il vecchio ProcessingRegistry.stats()
    def stats(self) -> Dict[str, int]:
        return self.extract_stats()

    def clear_extraction(self) -> None:
        """
        Azzera estrazione E embedding per il sito corrente.
        Usato dalla modalità --overwrite.
        """
        with self._conn() as conn:
            conn.execute("DELETE FROM files  WHERE site = ?", (self.site_name,))
            conn.execute("DELETE FROM chunks WHERE site = ?", (self.site_name,))
        logger.info(f"[Registry] Registro azzerato per sito: {self.site_name}")

    # Alias per compatibilità con il vecchio ProcessingRegistry.clear()
    def clear(self) -> None:
        self.clear_extraction()

    # ══════════════════════════════════════════════════════════════════════════
    # API Chunk — sostituisce manifest.json
    # ══════════════════════════════════════════════════════════════════════════

    def save_chunk(self, entry: dict) -> None:
        """
        Inserisce o aggiorna un chunk nel DB (upsert).

        ``entry`` è il dizionario prodotto da ``SemanticChunk.to_manifest_entry()``.
        Se il chunk è già presente (stesso chunk_id), i metadati vengono
        aggiornati e ``embedded`` viene resettato a 0 (va re-embeddato).
        """
        now = _now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO chunks
                    (chunk_id, site, source_file, source_url, title, language,
                     doc_type, date, chunk_index, total_chunks, token_count,
                     embedded, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                ON CONFLICT (chunk_id, site) DO UPDATE SET
                    source_file  = excluded.source_file,
                    source_url   = excluded.source_url,
                    title        = excluded.title,
                    language     = excluded.language,
                    doc_type     = excluded.doc_type,
                    date         = excluded.date,
                    chunk_index  = excluded.chunk_index,
                    total_chunks = excluded.total_chunks,
                    token_count  = excluded.token_count,
                    embedded     = 0,
                    created_at   = excluded.created_at
                """,
                (
                    entry["chunk_id"],
                    self.site_name,
                    entry.get("source_file", ""),
                    entry.get("source_url", ""),
                    entry.get("title", ""),
                    entry.get("language", ""),
                    entry.get("doc_type", "unknown"),
                    entry.get("date", ""),
                    int(entry.get("chunk_index", 0)),
                    int(entry.get("total_chunks", 1)),
                    int(entry.get("token_count", 0)),
                    now,
                ),
            )

    def save_chunks_batch(self, entries: List[dict]) -> None:
        """Inserisce/aggiorna un batch di chunk in un'unica transazione."""
        now = _now_iso()
        with self._conn() as conn:
            conn.executemany(
                """
                INSERT INTO chunks
                    (chunk_id, site, source_file, source_url, title, language,
                     doc_type, date, chunk_index, total_chunks, token_count,
                     embedded, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                ON CONFLICT (chunk_id, site) DO UPDATE SET
                    source_file  = excluded.source_file,
                    source_url   = excluded.source_url,
                    title        = excluded.title,
                    language     = excluded.language,
                    doc_type     = excluded.doc_type,
                    date         = excluded.date,
                    chunk_index  = excluded.chunk_index,
                    total_chunks = excluded.total_chunks,
                    token_count  = excluded.token_count,
                    embedded     = 0,
                    created_at   = excluded.created_at
                """,
                [
                    (
                        e["chunk_id"],
                        self.site_name,
                        e.get("source_file", ""),
                        e.get("source_url", ""),
                        e.get("title", ""),
                        e.get("language", ""),
                        e.get("doc_type", "unknown"),
                        e.get("date", ""),
                        int(e.get("chunk_index", 0)),
                        int(e.get("total_chunks", 1)),
                        int(e.get("token_count", 0)),
                        now,
                    )
                    for e in entries
                ],
            )
        logger.debug(f"[Registry] {len(entries)} chunk salvati nel DB")

    def remove_chunks_for_file(self, source_file: str) -> None:
        """Rimuove tutti i chunk associati a un file sorgente (usato da overwrite)."""
        with self._conn() as conn:
            conn.execute(
                "DELETE FROM chunks WHERE source_file = ? AND site = ?",
                (source_file, self.site_name),
            )

    def get_all_chunks(self) -> List[dict]:
        """
        Restituisce tutti i chunk del sito come lista di dizionari.
        Equivalente al vecchio manifest.json; usato per compatibilità.
        """
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM chunks WHERE site = ? ORDER BY source_file, chunk_index",
                (self.site_name,),
            ).fetchall()
        return [dict(r) for r in rows]

    def chunk_count(self) -> int:
        """Numero totale di chunk nel sito."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM chunks WHERE site = ?",
                (self.site_name,),
            ).fetchone()
        return row["cnt"] if row else 0

    # ══════════════════════════════════════════════════════════════════════════
    # API Step 3 — Embedding
    # ══════════════════════════════════════════════════════════════════════════

    def get_chunks_to_embed(self) -> List[dict]:
        """
        Restituisce i chunk non ancora embeddati (embedded=0) per il sito.

        Lo step 3 chiama questo metodo per ottenere solo il delta rispetto
        ad eventuali run precedenti (embedding incrementale).
        """
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM chunks
                WHERE site = ? AND embedded = 0
                ORDER BY source_file, chunk_index
                """,
                (self.site_name,),
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_chunk_embedded(self, chunk_id: str) -> None:
        """Segna un singolo chunk come embeddato."""
        with self._conn() as conn:
            conn.execute(
                "UPDATE chunks SET embedded = 1 WHERE chunk_id = ? AND site = ?",
                (chunk_id, self.site_name),
            )

    def mark_chunks_embedded(self, chunk_ids: List[str]) -> None:
        """
        Segna una lista di chunk come embeddati in un'unica transazione.
        Chiamare dopo ogni batch per garantire checkpoint granulare.
        """
        with self._conn() as conn:
            conn.executemany(
                "UPDATE chunks SET embedded = 1 WHERE chunk_id = ? AND site = ?",
                [(cid, self.site_name) for cid in chunk_ids],
            )

    def mark_file_embedded(self, filename: str) -> None:
        """
        Aggiorna embed_status='ok' per un file sorgente e salva timestamp.
        Chiamare quando tutti i chunk del file sono stati embeddati.
        """
        now = _now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE files
                SET embed_status = 'ok', embedded_at = ?
                WHERE filename = ? AND site = ?
                """,
                (now, filename, self.site_name),
            )

    def reset_embed_status(self) -> None:
        """
        Resetta embedded=0 per tutti i chunk del sito e embed_status='pending'
        per tutti i file. Usato da --overwrite per forzare il re-embedding.
        """
        with self._conn() as conn:
            conn.execute(
                "UPDATE chunks SET embedded = 0 WHERE site = ?",
                (self.site_name,),
            )
            conn.execute(
                """
                UPDATE files SET embed_status = 'pending', embedded_at = NULL
                WHERE site = ? AND extract_status = 'ok'
                """,
                (self.site_name,),
            )
        logger.info(f"[Registry] Embedding resettato per sito: {self.site_name}")

    def embed_stats(self) -> Dict[str, int]:
        """Conteggio chunk embeddati vs pending per il sito corrente."""
        with self._conn() as conn:
            total = conn.execute(
                "SELECT COUNT(*) AS cnt FROM chunks WHERE site = ?",
                (self.site_name,),
            ).fetchone()["cnt"]
            done = conn.execute(
                "SELECT COUNT(*) AS cnt FROM chunks WHERE site = ? AND embedded = 1",
                (self.site_name,),
            ).fetchone()["cnt"]
        return {"total": total, "embedded": done, "pending": total - done}

    # ══════════════════════════════════════════════════════════════════════════
    # Utilità generali
    # ══════════════════════════════════════════════════════════════════════════

    @property
    def db_path(self) -> str:
        return self._db_path

    def summary(self) -> str:
        """Stringa di riepilogo utile per il logging."""
        ext = self.extract_stats()
        emb = self.embed_stats()
        return (
            f"sito={self.site_name} | "
            f"estratti={ext['ok']} filtrati={ext['filtered']} err={ext['error']} | "
            f"chunk totali={emb['total']} embeddati={emb['embedded']} pending={emb['pending']}"
        )


# ── Helpers ───────────────────────────────────────────────────────────────────

def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


--- END OF FILE: pipeline_registry.py ---
----------------------------------------

--- START OF FILE: requirements.txt ---

# Web crawling
crawl4ai

# LLM
openai
pydantic-ai

# Data validation
pydantic

# HTTP
requests
aiohttp

# Token counting
tiktoken

# Deduplication (MinHash/LSH)
datasketch

# Language detection
langdetect

# Utils
fake-useragent
python-dotenv

# Vector DB & Embeddings
########## DA RIMUOVERE SE SI USA qdrant ##########
chromadb

# Per il frontend
# flask[async]  # Migrazione a FastAPI, quindi non più necessario
fastapi
asgiref

# PDF
PyMuPDF
httpx

# Per i Documents
langchain_core
qdrant-client
langchain-qdrant
fastembed
langchain-openai

# per scraping 2.0
trafilatura
readability-lxml
beautifulsoup4

# --------- PER LA GUI ---------
fastapi>=0.111.0
uvicorn[standard]>=0.29.0
jinja2>=3.1.4
python-multipart>=0.0.9

--- END OF FILE: requirements.txt ---
----------------------------------------

--- START OF FILE: templates/index.html ---

<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Assistente {{ site_key }}</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link href="https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=DM+Sans:wght@300;400;500&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-deep: #080c1a;
            --bg-mid: #0d1226;
            --glass-1: rgba(255,255,255,0.04);
            --glass-2: rgba(255,255,255,0.07);
            --glass-border: rgba(255,255,255,0.10);
            --accent-pink: #e040fb;
            --accent-blue: #448aff;
            --accent-cyan: #00e5ff;
            --text-primary: #edf0f8;
            --text-muted: #7a84a8;
            --user-bubble: linear-gradient(135deg, #448aff 0%, #7c4dff 100%);
        }

        * { box-sizing: border-box; }

        body {
            margin: 0;
            font-family: 'DM Sans', sans-serif;
            background: var(--bg-deep);
            color: var(--text-primary);
            height: 100dvh;
            overflow: hidden;
            display: flex;
            flex-direction: column;
        }

        /* Mesh gradient background */
        body::before {
            content: '';
            position: fixed;
            inset: 0;
            background:
                radial-gradient(ellipse 60% 50% at 10% 20%, rgba(68,138,255,0.18) 0%, transparent 70%),
                radial-gradient(ellipse 50% 40% at 90% 80%, rgba(224,64,251,0.16) 0%, transparent 70%),
                radial-gradient(ellipse 40% 50% at 50% 50%, rgba(0,229,255,0.06) 0%, transparent 70%);
            pointer-events: none;
            z-index: 0;
        }

        /* Scrollbar */
        ::-webkit-scrollbar { width: 4px; }
        ::-webkit-scrollbar-track { background: transparent; }
        ::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.12); border-radius: 10px; }

        /* Glass panel */
        .glass {
            background: var(--glass-1);
            border: 1px solid var(--glass-border);
            backdrop-filter: blur(20px) saturate(160%);
            -webkit-backdrop-filter: blur(20px) saturate(160%);
        }

        /* ─── LAYOUT ─────────────────────────────── */
        #app {
            position: relative;
            z-index: 1;
            display: flex;
            flex-direction: column;
            height: 100dvh;
            max-width: 1440px;
            margin: 0 auto;
            width: 100%;
        }

        /* Header */
        #header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0 1.5rem;
            height: 60px;
            border-bottom: 1px solid var(--glass-border);
            background: rgba(8,12,26,0.7);
            backdrop-filter: blur(24px);
            flex-shrink: 0;
        }

        .header-logo {
            display: flex;
            align-items: center;
            gap: 0.75rem;
        }

        .logo-icon {
            width: 36px; height: 36px;
            background: linear-gradient(135deg, var(--accent-blue), var(--accent-pink));
            border-radius: 10px;
            display: flex; align-items: center; justify-content: center;
            font-size: 1.1rem;
        }

        .logo-title {
            font-family: 'Syne', sans-serif;
            font-weight: 800;
            font-size: 1.1rem;
            letter-spacing: -0.02em;
            background: linear-gradient(90deg, #fff 0%, var(--accent-cyan) 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }

        .header-site {
            font-size: 0.7rem;
            color: var(--text-muted);
            font-family: monospace;
            max-width: 220px;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }

        .header-actions {
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }

        .btn-ghost {
            background: var(--glass-1);
            border: 1px solid var(--glass-border);
            color: var(--text-muted);
            border-radius: 8px;
            padding: 0.4rem 0.85rem;
            font-size: 0.78rem;
            font-family: 'DM Sans', sans-serif;
            cursor: pointer;
            display: flex; align-items: center; gap: 0.4rem;
            transition: all 0.2s;
        }
        .btn-ghost:hover { background: var(--glass-2); color: var(--text-primary); border-color: rgba(255,255,255,0.2); }

        /* Sources toggle button - mobile only */
        #sources-toggle {
            display: none;
        }

        /* Body: sidebar + chat + sources */
        #body {
            display: flex;
            flex: 1;
            overflow: hidden;
            gap: 0;
        }

        /* ─── SIDEBAR (left) ─── */
        #sidebar {
            width: 220px;
            flex-shrink: 0;
            border-right: 1px solid var(--glass-border);
            display: flex;
            flex-direction: column;
            padding: 1rem 0.75rem;
            gap: 0.25rem;
            overflow-y: auto;
        }

        .sidebar-label {
            font-size: 0.65rem;
            letter-spacing: 0.1em;
            text-transform: uppercase;
            color: var(--text-muted);
            padding: 0.5rem 0.5rem 0.25rem;
            font-family: 'Syne', sans-serif;
            font-weight: 600;
        }

        .chat-session {
            display: flex; align-items: center; gap: 0.6rem;
            padding: 0.5rem 0.65rem;
            border-radius: 8px;
            font-size: 0.82rem;
            color: var(--text-muted);
            cursor: pointer;
            transition: all 0.15s;
            border: 1px solid transparent;
        }
        .chat-session.active {
            background: var(--glass-2);
            border-color: var(--glass-border);
            color: var(--text-primary);
        }
        .chat-session:hover { background: var(--glass-1); color: var(--text-primary); }

        .session-dot {
            width: 6px; height: 6px; border-radius: 50%;
            background: var(--accent-blue); flex-shrink: 0;
        }
        .session-dot.pink { background: var(--accent-pink); }
        .session-dot.cyan { background: var(--accent-cyan); }
        .session-dot.muted { background: var(--text-muted); }

        /* ─── CHAT (center) ─── */
        #chat-panel {
            flex: 1;
            display: flex;
            flex-direction: column;
            overflow: hidden;
            min-width: 0;
        }

        #chat-container {
            flex: 1;
            overflow-y: auto;
            padding: 1.5rem 1.75rem;
            display: flex;
            flex-direction: column;
            gap: 1.5rem;
        }

        /* Bubbles */
        .msg-row {
            display: flex;
            gap: 0.75rem;
            max-width: 88%;
            animation: fadeUp 0.3s ease;
        }
        .msg-row.user { align-self: flex-end; flex-direction: row-reverse; }

        @keyframes fadeUp {
            from { opacity: 0; transform: translateY(10px); }
            to   { opacity: 1; transform: translateY(0); }
        }

        .avatar {
            width: 32px; height: 32px; border-radius: 50%;
            display: flex; align-items: center; justify-content: center;
            font-size: 0.65rem; font-family: 'Syne', sans-serif; font-weight: 700;
            flex-shrink: 0; margin-top: 2px;
        }
        .avatar.ai {
            background: linear-gradient(135deg, var(--accent-blue), var(--accent-pink));
        }
        .avatar.user-av {
            background: linear-gradient(135deg, #4a5568, #2d3748);
        }

        .bubble {
            border-radius: 18px;
            padding: 0.9rem 1.1rem;
            font-size: 0.9rem;
            line-height: 1.65;
        }
        .bubble.ai-bubble {
            background: var(--glass-2);
            border: 1px solid var(--glass-border);
        }
        .bubble.user-bubble {
            background: var(--user-bubble);
            color: white;
        }

        /* Markdown */
        .markdown-body p { margin-bottom: 0.65rem; }
        .markdown-body p:last-child { margin-bottom: 0; }
        .markdown-body a { color: var(--accent-cyan); text-decoration: underline; }
        .markdown-body ul, .markdown-body ol { margin-left: 1.25rem; margin-bottom: 0.65rem; }
        .markdown-body li { margin-bottom: 0.2rem; }
        .markdown-body pre {
            background: rgba(0,0,0,0.5);
            border: 1px solid var(--glass-border);
            color: var(--accent-cyan);
            padding: 0.85rem 1rem;
            border-radius: 10px;
            margin-bottom: 0.65rem;
            overflow-x: auto;
            font-size: 0.82rem;
        }
        .markdown-body code {
            background: rgba(0,229,255,0.08);
            color: var(--accent-cyan);
            padding: 0.15rem 0.4rem;
            border-radius: 5px;
            font-size: 0.82em;
        }
        .markdown-body pre code { background: transparent; color: inherit; padding: 0; }
        .markdown-body strong { color: white; }

        /* Sources inline (below bubble) */
        .sources-inline {
            margin-top: 0.85rem;
            padding-top: 0.75rem;
            border-top: 1px solid var(--glass-border);
        }
        .sources-inline-label {
            font-size: 0.62rem;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            color: var(--text-muted);
            margin-bottom: 0.4rem;
            font-family: 'Syne', sans-serif;
        }
        .source-chip {
            display: inline-flex; align-items: center; gap: 0.35rem;
            padding: 0.3rem 0.65rem;
            background: rgba(68,138,255,0.1);
            border: 1px solid rgba(68,138,255,0.25);
            border-radius: 20px;
            font-size: 0.73rem;
            color: var(--accent-blue);
            text-decoration: none;
            margin: 0 0.3rem 0.3rem 0;
            transition: all 0.2s;
        }
        .source-chip:hover {
            background: rgba(68,138,255,0.2);
            border-color: rgba(68,138,255,0.5);
            color: #7eb8ff;
        }

        /* Typing indicator */
        .typing-dot {
            width: 7px; height: 7px; background: var(--accent-blue);
            border-radius: 50%; display: inline-block;
            animation: blink 1.2s infinite;
        }
        .typing-dot:nth-child(2) { animation-delay: 0.2s; background: var(--accent-pink); }
        .typing-dot:nth-child(3) { animation-delay: 0.4s; background: var(--accent-cyan); }
        @keyframes blink {
            0%, 80%, 100% { opacity: 0.2; transform: scale(0.85); }
            40% { opacity: 1; transform: scale(1); }
        }

        /* Input area */
        #input-bar {
            padding: 1rem 1.75rem 1.25rem;
            border-top: 1px solid var(--glass-border);
            background: rgba(8,12,26,0.6);
            backdrop-filter: blur(20px);
        }
        #input-wrap {
            display: flex;
            align-items: flex-end;
            gap: 0.65rem;
            background: var(--glass-2);
            border: 1px solid var(--glass-border);
            border-radius: 16px;
            padding: 0.6rem 0.6rem 0.6rem 1rem;
            transition: border-color 0.2s;
        }
        #input-wrap:focus-within {
            border-color: rgba(68,138,255,0.5);
            box-shadow: 0 0 0 3px rgba(68,138,255,0.08);
        }
        #message-input {
            flex: 1; background: transparent; border: none; outline: none;
            color: var(--text-primary); font-family: 'DM Sans', sans-serif;
            font-size: 0.9rem; resize: none; line-height: 1.5;
            max-height: 120px; overflow-y: auto;
        }
        #message-input::placeholder { color: var(--text-muted); }
        #send-btn {
            background: linear-gradient(135deg, var(--accent-blue), var(--accent-pink));
            border: none; cursor: pointer;
            width: 38px; height: 38px; border-radius: 11px;
            display: flex; align-items: center; justify-content: center;
            flex-shrink: 0;
            transition: opacity 0.2s, transform 0.15s;
        }
        #send-btn:hover { opacity: 0.9; transform: scale(1.05); }
        #send-btn:disabled { opacity: 0.4; transform: none; cursor: not-allowed; }

        /* ─── SOURCES PANEL (right) ─── */
        #sources-panel {
            width: 270px;
            flex-shrink: 0;
            border-left: 1px solid var(--glass-border);
            display: flex;
            flex-direction: column;
            overflow: hidden;
        }

        #sources-header {
            display: flex; align-items: center; gap: 0.5rem;
            padding: 1rem 1rem 0.75rem;
            border-bottom: 1px solid var(--glass-border);
            flex-shrink: 0;
        }
        .sources-header-dot {
            width: 8px; height: 8px; border-radius: 50%;
            background: var(--accent-pink);
            box-shadow: 0 0 8px var(--accent-pink);
            animation: pulse-dot 2s infinite;
        }
        @keyframes pulse-dot {
            0%,100% { box-shadow: 0 0 6px var(--accent-pink); }
            50%      { box-shadow: 0 0 14px var(--accent-pink); }
        }
        .sources-header-title {
            font-family: 'Syne', sans-serif;
            font-size: 0.75rem;
            font-weight: 700;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            color: var(--text-primary);
        }

        #sources-list {
            flex: 1;
            overflow-y: auto;
            padding: 0.75rem;
            display: flex;
            flex-direction: column;
            gap: 0.65rem;
        }

        .source-card {
            background: var(--glass-1);
            border: 1px solid var(--glass-border);
            border-radius: 12px;
            padding: 0.75rem 0.85rem;
            transition: all 0.2s;
            animation: fadeUp 0.3s ease;
        }
        .source-card:hover {
            background: var(--glass-2);
            border-color: rgba(255,255,255,0.15);
        }
        .source-card-icon {
            width: 28px; height: 28px; border-radius: 8px;
            display: flex; align-items: center; justify-content: center;
            font-size: 0.75rem; margin-bottom: 0.5rem;
        }
        .source-card-title {
            font-family: 'Syne', sans-serif;
            font-weight: 600;
            font-size: 0.8rem;
            color: var(--text-primary);
            margin-bottom: 0.25rem;
            line-height: 1.3;
        }
        .source-card-desc {
            font-size: 0.72rem;
            color: var(--text-muted);
            line-height: 1.4;
            margin-bottom: 0.5rem;
        }
        .source-card-link {
            font-size: 0.7rem;
            color: var(--accent-blue);
            text-decoration: none;
            display: inline-flex; align-items: center; gap: 0.25rem;
            transition: color 0.2s;
        }
        .source-card-link:hover { color: var(--accent-cyan); }

        .sources-empty {
            text-align: center;
            color: var(--text-muted);
            font-size: 0.78rem;
            padding: 2rem 1rem;
            line-height: 1.6;
        }
        .sources-empty svg { margin: 0 auto 0.75rem; display: block; opacity: 0.3; }

        /* Stats bar at bottom of sources */
        #stats-bar {
            border-top: 1px solid var(--glass-border);
            padding: 0.6rem 0.85rem;
            display: flex; align-items: center; gap: 0.5rem;
            flex-shrink: 0;
        }
        .stats-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--accent-cyan); flex-shrink: 0; }
        .stats-text { font-size: 0.68rem; color: var(--text-muted); font-family: monospace; }

        /* ─── MOBILE ────────────────────────────────── */
        @media (max-width: 900px) {
            #sidebar { display: none; }
        }

        @media (max-width: 640px) {
            #sources-panel { display: none; }
            #sources-panel.mobile-open {
                display: flex;
                position: fixed;
                inset: 0;
                z-index: 100;
                width: 100%;
                background: rgba(8,12,26,0.97);
                backdrop-filter: blur(24px);
            }
            #sources-toggle { display: flex; }

            #chat-container { padding: 1rem; gap: 1rem; }
            #input-bar { padding: 0.75rem 1rem 1rem; }
            .msg-row { max-width: 96%; }

            /* close button */
            #sources-close {
                display: flex;
            }
        }

        @media (min-width: 641px) {
            #sources-close { display: none !important; }
        }

        #sources-close {
            display: none;
            margin-left: auto;
            background: none;
            border: none;
            color: var(--text-muted);
            cursor: pointer;
            padding: 0.25rem;
        }
    </style>
</head>
<body>
<div id="app">

    <!-- ── HEADER ── -->
    <header id="header">
        <div class="header-logo">
            <div class="logo-icon">⚡</div>
            <div>
                <div class="logo-title">Assistente {{ site_key }}</div>
                <div class="header-site">{{ site_name }}</div>
            </div>
        </div>
        <div class="header-actions">
            <!-- sources toggle on mobile -->
            <button id="sources-toggle" class="btn-ghost" onclick="toggleSources()">
                <svg width="14" height="14" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>
                Fonti
            </button>
            <button class="btn-ghost" onclick="resetChat()">
                <svg width="13" height="13" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/></svg>
                Reset
            </button>
        </div>
    </header>

    <!-- ── BODY ── -->
    <div id="body">

        <!-- LEFT SIDEBAR -->
        <aside id="sidebar">
            <div class="sidebar-label">Recent Chats</div>
            <div class="chat-session active">
                <div class="session-dot"></div>
                <span>Sessione corrente</span>
            </div>
            <div class="chat-session">
                <div class="session-dot pink"></div>
                <span>Chat precedente</span>
            </div>
            <div class="chat-session">
                <div class="session-dot cyan"></div>
                <span>Altra sessione</span>
            </div>
            <div class="chat-session">
                <div class="session-dot muted"></div>
                <span>Archivio</span>
            </div>
        </aside>

        <!-- CENTER CHAT -->
        <div id="chat-panel">
            <div id="chat-container">
                <!-- Welcome message -->
                <div class="msg-row">
                    <div class="avatar ai">AI</div>
                    <div class="bubble ai-bubble">
                        <div class="markdown-body">
                            Ciao! Sono l'assistente virtuale addestrato sui dati di questo sito.<br>Come posso aiutarti oggi?
                        </div>
                    </div>
                </div>
            </div>

            <!-- Input bar -->
            <div id="input-bar">
                <form id="chat-form">
                    <div id="input-wrap">
                        <textarea
                            id="message-input"
                            rows="1"
                            placeholder="Fai una domanda... (Invio per inviare)"
                        ></textarea>
                        <button type="submit" id="send-btn">
                            <svg width="18" height="18" fill="none" stroke="white" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M12 19l9 2-9-18-9 18 9-2zm0 0v-8"/></svg>
                        </button>
                    </div>
                </form>
            </div>
        </div>

        <!-- RIGHT SOURCES PANEL -->
        <aside id="sources-panel">
            <div id="sources-header">
                <div class="sources-header-dot"></div>
                <div class="sources-header-title">RAG Sources</div>
                <button id="sources-close" onclick="toggleSources()">
                    <svg width="16" height="16" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/></svg>
                </button>
            </div>
            <div id="sources-list">
                <div class="sources-empty">
                    <svg width="40" height="40" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>
                    Fai una domanda per vedere<br>le fonti utilizzate
                </div>
            </div>
            <div id="stats-bar">
                <div class="stats-dot"></div>
                <span class="stats-text" id="stats-text">In attesa di query...</span>
            </div>
        </aside>

    </div><!-- /body -->
</div><!-- /app -->

<script>
    const chatForm       = document.getElementById('chat-form');
    const messageInput   = document.getElementById('message-input');
    const chatContainer  = document.getElementById('chat-container');
    const sendBtn        = document.getElementById('send-btn');
    const sourcesList    = document.getElementById('sources-list');
    const statsText      = document.getElementById('stats-text');

    let queryCount = 0;

    // ── Textarea auto-resize ──
    messageInput.addEventListener('input', function () {
        this.style.height = 'auto';
        this.style.height = Math.min(this.scrollHeight, 120) + 'px';
    });

    messageInput.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendBtn.click();
        }
    });

    // ── Mobile sources toggle ──
    function toggleSources() {
        const panel = document.getElementById('sources-panel');
        panel.classList.toggle('mobile-open');
    }

    // ── Append messages ──
    function appendUserMessage(text) {
        const el = document.createElement('div');
        el.className = 'msg-row user';
        el.innerHTML = `
            <div class="avatar user-av">TU</div>
            <div class="bubble user-bubble">
                <p style="margin:0;white-space:pre-wrap;">${escapeHtml(text)}</p>
            </div>`;
        chatContainer.appendChild(el);
        scrollToBottom();
    }

    function appendBotMessage(text, sources) {
        const parsedText = marked.parse(text);
        let sourcesHtml = '';
        if (sources && sources.length > 0) {
            sourcesHtml = `<div class="sources-inline">
                <div class="sources-inline-label">Fonti</div>
                <div>`;
            sources.forEach(src => {
                sourcesHtml += `<a href="${src.url}" target="_blank" class="source-chip">
                    <svg width="10" height="10" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1"/></svg>
                    ${escapeHtml(src.title)}
                </a>`;
            });
            sourcesHtml += `</div></div>`;
        }
        const el = document.createElement('div');
        el.className = 'msg-row';
        el.innerHTML = `
            <div class="avatar ai">AI</div>
            <div class="bubble ai-bubble" style="flex:1;min-width:0;">
                <div class="markdown-body" style="font-size:0.88rem;">${parsedText}</div>
                ${sourcesHtml}
            </div>`;
        chatContainer.appendChild(el);
        scrollToBottom();

        // Update sidebar sources panel
        if (sources && sources.length > 0) {
            updateSourcesPanel(sources);
        }
    }

    function appendTypingIndicator() {
        const id = 'typing-' + Date.now();
        const el = document.createElement('div');
        el.className = 'msg-row';
        el.id = id;
        el.innerHTML = `
            <div class="avatar ai">AI</div>
            <div class="bubble ai-bubble" style="display:flex;align-items:center;gap:5px;padding:0.75rem 1.1rem;">
                <div class="typing-dot"></div>
                <div class="typing-dot"></div>
                <div class="typing-dot"></div>
            </div>`;
        chatContainer.appendChild(el);
        scrollToBottom();
        return id;
    }

    function updateSourcesPanel(sources) {
        queryCount++;
        sourcesList.innerHTML = '';
        const iconColors = [
            'background:rgba(68,138,255,0.15);color:#448aff',
            'background:rgba(224,64,251,0.15);color:#e040fb',
            'background:rgba(0,229,255,0.15);color:#00e5ff',
            'background:rgba(255,171,64,0.15);color:#ffab40',
        ];
        const icons = ['📄','🔗','📋','⚙️'];
        sources.forEach((src, i) => {
            const card = document.createElement('div');
            card.className = 'source-card';
            card.innerHTML = `
                <div class="source-card-icon" style="${iconColors[i % iconColors.length]}">${icons[i % icons.length]}</div>
                <div class="source-card-title">${escapeHtml(src.title)}</div>
                <div class="source-card-desc">${escapeHtml(src.url)}</div>
                <a href="${src.url}" target="_blank" class="source-card-link">
                    <svg width="10" height="10" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"/></svg>
                    Vedi Sorgente
                </a>`;
            sourcesList.appendChild(card);
        });
        statsText.textContent = `Retrieved ${sources.length} source${sources.length !== 1 ? 's' : ''} · Query #${queryCount}`;
    }

    function scrollToBottom() {
        chatContainer.scrollTop = chatContainer.scrollHeight;
    }

    function escapeHtml(str) {
        return String(str)
            .replace(/&/g,'&amp;')
            .replace(/</g,'&lt;')
            .replace(/>/g,'&gt;')
            .replace(/"/g,'&quot;');
    }

    // ── Reset ──
    async function resetChat() {
        await fetch('/api/reset', { method: 'POST' });
        chatContainer.innerHTML = '';
        sourcesList.innerHTML = `<div class="sources-empty">
            <svg width="40" height="40" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>
            Fai una domanda per vedere<br>le fonti utilizzate
        </div>`;
        statsText.textContent = 'In attesa di query...';
        queryCount = 0;
        appendBotMessage('Memoria azzerata. Come posso aiutarti ora?', []);
    }

    // ── Submit ──
    chatForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const text = messageInput.value.trim();
        if (!text) return;

        appendUserMessage(text);
        messageInput.value = '';
        messageInput.style.height = 'auto';
        messageInput.disabled = true;
        sendBtn.disabled = true;

        const typingId = appendTypingIndicator();

        try {
            const response = await fetch('/api/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ message: text })
            });

            const textData = await response.text();
            const typingEl = document.getElementById(typingId);
            if (typingEl) typingEl.remove();

            let data;
            try { data = JSON.parse(textData); }
            catch {
                appendBotMessage(`*Errore di sistema.* Controlla i log nel terminale.\n\n\`${textData.substring(0, 150)}...\``, []);
                return;
            }

            if (response.ok) {
                appendBotMessage(data.answer, data.sources);
            } else {
                appendBotMessage(`*Errore LLM:* ${data.error}`, []);
            }
        } catch (err) {
            const typingEl = document.getElementById(typingId);
            if (typingEl) typingEl.remove();
            appendBotMessage(`*Nessuna risposta dal server. Flask è acceso?* (${err.message})`, []);
        } finally {
            messageInput.disabled = false;
            sendBtn.disabled = false;
            messageInput.focus();
        }
    });
</script>
</body>
</html>

--- END OF FILE: templates/index.html ---
----------------------------------------

--- START OF FILE: steps/__init__.py ---

"""
steps — Esporta tutti gli step pubblici della pipeline RAG.
"""

from .step2_extract.extractor import ExtractionStep
from .step4_retrieve import RetrievalStep

__all__ = ["ExtractionStep", "RetrievalStep"]

--- END OF FILE: steps/__init__.py ---
----------------------------------------

--- START OF FILE: steps/step4_retrieve/__init__.py ---

"""
steps/step4_retrieve/__init__.py

RetrievalStep avvia il backend FastAPI (subprocess uvicorn) e poi
entra nel loop CLI interattivo. I due processi sono disaccoppiati:
la CLI comunica col backend esclusivamente via HTTP.

Struttura:
    api.py       — FastAPI backend (chat, reset, status)
    chatbot.py   — RAGChatbot (logica LLM + retrieval)
    cli.py       — Loop CLI interattivo + comandi slash
    commands.py  — Registry comandi /slash (estendibile)
    retriever.py — Retrieval ibrido su Qdrant
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import subprocess

from .cli import run_cli
from .retriever import Retriever, RetrievedChunk

logger = logging.getLogger(__name__)

# Porta di default del backend — modificabile via env
BACKEND_PORT = int(os.getenv("RAG_BACKEND_PORT", 5000))
BACKEND_HOST = os.getenv("RAG_BACKEND_HOST", "127.0.0.1")



class RetrievalStep:
    """
    Punto d'ingresso per lo step 4 della pipeline RAG.

    Avvia il backend FastAPI in un subprocess e poi entra nel loop CLI.
    Alla fine (uscita dalla CLI o errore) termina il subprocess.

    Uso (da main.py):
        step = RetrievalStep(sitemap_url)
        await step.run()
    """

    def __init__(self, sitemap_url: str) -> None:
        self.sitemap_url  = sitemap_url
        self.backend_url  = f"http://{BACKEND_HOST}:{BACKEND_PORT}"
        self._server_proc: subprocess.Popen | None = None

    async def run(self) -> None:
        self._start_backend()
        try:
            await run_cli(base_url=self.backend_url)
        finally:
            self._stop_backend()

    # ── Backend lifecycle ─────────────────────────────────────────────────────

    def _start_backend(self) -> None:
        """Avvia api.py come subprocess e attende che risponda (health check attivo)."""
        api_module = os.path.join(os.path.dirname(os.path.abspath(__file__)), "api.py")
        cmd = [
            sys.executable, api_module,
            self.sitemap_url,
            "--host", BACKEND_HOST,
            "--port", str(BACKEND_PORT),
        ]
        logger.info(f"Avvio backend RAG su {self.backend_url} …")
        self._server_proc = subprocess.Popen(cmd)
        self._wait_for_backend()

    def _wait_for_backend(self, timeout: float = 60.0, interval: float = 1.0) -> None:
        """Polling su /api/status finché il backend non risponde o scade il timeout."""
        import time
        import urllib.request
        import urllib.error

        status_url = f"{self.backend_url}/api/status"
        deadline   = time.monotonic() + timeout
        attempt    = 0

        print("⏳ Attesa avvio backend", end="", flush=True)

        while time.monotonic() < deadline:
            # Controlla che il processo non sia crashato
            if self._server_proc.poll() is not None:
                print()
                raise RuntimeError(
                    f"Il processo backend è terminato inaspettatamente "
                    f"(exit code {self._server_proc.returncode})."
                )

            try:
                with urllib.request.urlopen(status_url, timeout=2) as resp:
                    if resp.status == 200:
                        print(f" pronto! ({attempt + 1}s)")
                        return
            except Exception:
                pass  # Non ancora pronto

            attempt += 1
            print(".", end="", flush=True)
            time.sleep(interval)

        print()
        raise TimeoutError(f"Backend non risponde dopo {timeout}s. Controlla i log.")

    def _stop_backend(self) -> None:
        if self._server_proc and self._server_proc.poll() is None:
            logger.info("Chiusura backend RAG…")
            self._server_proc.terminate()
            try:
                self._server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._server_proc.kill()


__all__ = ["RetrievalStep", "Retriever", "RetrievedChunk"]

--- END OF FILE: steps/step4_retrieve/__init__.py ---
----------------------------------------

--- START OF FILE: steps/step4_retrieve/api.py ---

"""
api.py — Backend FastAPI per il chatbot RAG.

Espone:
    POST /api/chat      — invia un messaggio, riceve risposta + sorgenti
    POST /api/reset     — azzera la history della sessione
    GET  /api/status    — info diagnostiche sul vector store

Avviato come processo separato da __init__.py (via uvicorn).
Il frontend (app.py / Flask) e la CLI fanno chiamate HTTP a questo server.
"""

from __future__ import annotations

import argparse
import sys
import os
import logging

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# Aggiunge la root della pipeline al path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from steps.step4_retrieve.chatbot import RAGChatbot
from steps.step4_retrieve.commands import get as get_command

logger = logging.getLogger(__name__)

# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(title="RAG Chatbot API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Istanza globale del chatbot (inizializzata all'avvio tramite lifespan o CLI)
_chatbot: RAGChatbot | None = None


def init_chatbot(sitemap_url: str) -> None:
    """Inizializza il chatbot globale. Chiamata all'avvio del server."""
    global _chatbot
    logger.info(f"Inizializzazione RAGChatbot per: {sitemap_url}")
    _chatbot = RAGChatbot(sitemap_url)


def get_chatbot() -> RAGChatbot:
    if _chatbot is None:
        raise RuntimeError("Chatbot non inizializzato. Chiama init_chatbot() prima di avviare il server.")
    return _chatbot


# ── Schemi ────────────────────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    message: str

class ChatResponse(BaseModel):
    answer: str
    sources: list[dict]

class StatusResponse(BaseModel):
    status: str
    info: dict
    thinking: bool

class ThinkingRequest(BaseModel):
    enabled: bool


# ── Endpoint ──────────────────────────────────────────────────────────────────

@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    if not req.message.strip():
        raise HTTPException(status_code=400, detail="Messaggio vuoto")
    try:
        result = await get_chatbot().answer_for_ui(req.message)
        return ChatResponse(**result)
    except Exception as exc:
        logger.exception("Errore durante answer_for_ui")
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/reset")
async def reset() -> dict:
    get_chatbot().reset_history()
    return {"status": "ok"}


@app.post("/api/thinking")
async def set_thinking(req: ThinkingRequest) -> dict:
    get_chatbot().set_thinking(req.enabled)
    return {"thinking": req.enabled}


@app.get("/api/status", response_model=StatusResponse)
async def status() -> StatusResponse:
    chatbot = get_chatbot()
    info    = chatbot.retriever.info()
    return StatusResponse(status="ok", info=info, thinking=chatbot.thinking)


# ── Entrypoint standalone ──────────────────────────────────────────────────────

def run_server(sitemap_url: str, host: str = "0.0.0.0", port: int = 5000) -> None:
    """Avvia il server uvicorn (bloccante). Usato dal subprocess in __init__.py."""
    init_chatbot(sitemap_url)
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Avvia il backend RAG")
    parser.add_argument("site_url", help="URL sitemap del sito indicizzato")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    run_server(args.site_url, args.host, args.port)

--- END OF FILE: steps/step4_retrieve/api.py ---
----------------------------------------

--- START OF FILE: steps/step4_retrieve/chatbot.py ---

"""
chatbot.py — Step 4: Chatbot RAG.

Logica pura: retrieval + chiamata LLM + gestione history.
Usa l'API nativa Ollama (/api/chat) invece dell'endpoint OpenAI-compatible
per supportare correttamente "think": true/false.
"""

from __future__ import annotations

import logging
import re
import sys
import os

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from .retriever import Retriever, RetrievedChunk

logger = logging.getLogger(__name__)

Message = dict[str, str]


class RAGChatbot:
    def __init__(self, sitemap_url: str) -> None:
        self.retriever = Retriever(sitemap_url)
        self.thinking  = config.RAG_THINKING
        self._history: list[Message] = []

    def set_thinking(self, enabled: bool) -> None:
        self.thinking = enabled
        logger.info(f"Modalità thinking: {'ON' if enabled else 'OFF'}")

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _build_context(self, chunks: list[RetrievedChunk]) -> str:
        if not chunks:
            return ""
        parts = []
        for i, chunk in enumerate(chunks, 1):
            header = f"[Fonte {i}]"
            if chunk.title:
                header += f" {chunk.title}"
            if chunk.source_url:
                header += f" — {chunk.source_url}"
            parts.append(f"{header}\n{chunk.text.strip()}")
        return "\n\n".join(parts)

    def _build_messages(self, user_query: str, context: str) -> list[Message]:
        messages: list[Message] = [
            {"role": "system", "content": config.RAG_SYSTEM_PROMPT},
        ]
        messages.extend(self._history)

        user_content = (
            f"Usa il seguente contesto per rispondere alla domanda.\n\n"
            f"=== CONTESTO ===\n{context}\n=== FINE CONTESTO ===\n\n"
            f"Domanda: {user_query}"
        ) if context else user_query

        messages.append({"role": "user", "content": user_content})
        return messages

    def _build_payload(self, messages: list[Message]) -> dict:
        """Costruisce il payload per l'API nativa Ollama /api/chat."""
        return {
            "model":    config.OLLAMA_MODEL,
            "stream":   False,
            "think":    self.thinking,
            "messages": messages,
            "options": {
                "num_ctx":     config.CTX_WINDOW,
                "num_predict": config.RAG_MAX_TOKENS,
                "temperature": config.RAG_TEMPERATURE,
            },
        }

    def _parse_response(self, data: dict) -> str:
        """Estrae il testo dalla risposta Ollama."""
        content = data.get("message", {}).get("content", "").strip()
        if not content:
            return "⚠️ [Il modello ha restituito una risposta vuota]"
        return content

    def _update_history(self, user_query: str, answer: str) -> None:
        self._history.append({"role": "user",      "content": user_query})
        self._history.append({"role": "assistant", "content": answer})
        max_turns = config.RAG_MAX_HISTORY_TURNS * 2
        if len(self._history) > max_turns:
            self._history = self._history[-max_turns:]

    async def _call_ollama(self, messages: list[Message]) -> str:
        """Chiamata async all'API nativa Ollama. Restituisce il testo della risposta."""
        payload = self._build_payload(messages)
        logger.info(
            f"LLM call — model={config.OLLAMA_MODEL} "
            f"thinking={self.thinking} num_ctx={config.CTX_WINDOW}"
        )
        async with httpx.AsyncClient(timeout=config.RAG_LLM_TIMEOUT) as client:
            resp = await client.post(config.OLLAMA_URL, json=payload)
            resp.raise_for_status()
            return self._parse_response(resp.json())

    # ── API pubblica ──────────────────────────────────────────────────────────

    async def answer(self, user_query: str) -> str:
        """Risposta testuale pura."""
        chunks      = await self.retriever.retrieve(
            query=user_query,
            top_k=config.RAG_TOP_K,
            score_threshold=config.RAG_SCORE_THRESHOLD,
        )
        ctx_chunks  = chunks[: config.RAG_MAX_CTX_CHUNKS]
        messages    = self._build_messages(user_query, self._build_context(ctx_chunks))
        answer_text = await self._call_ollama(messages)
        self._update_history(user_query, answer_text)
        return answer_text

    async def answer_for_ui(self, user_query: str) -> dict:
        """Risposta strutturata per il backend HTTP (api.py)."""
        chunks      = await self.retriever.retrieve(
            query=user_query,
            top_k=config.RAG_TOP_K,
            score_threshold=config.RAG_SCORE_THRESHOLD,
        )
        ctx_chunks  = chunks[: config.RAG_MAX_CTX_CHUNKS]
        messages    = self._build_messages(user_query, self._build_context(ctx_chunks))
        answer_text = await self._call_ollama(messages)
        self._update_history(user_query, answer_text)

        seen_urls: set[str] = set()
        sources = []
        for c in ctx_chunks:
            if c.source_url and c.source_url not in seen_urls:
                seen_urls.add(c.source_url)
                sources.append({
                    "title": c.title or "Documento",
                    "url":   c.source_url,
                    "score": round(c.score * 100, 1),
                })

        return {"answer": answer_text, "sources": sources}

    def reset_history(self) -> None:
        self._history.clear()
        logger.info("History azzerata.")

--- END OF FILE: steps/step4_retrieve/chatbot.py ---
----------------------------------------

--- START OF FILE: steps/step4_retrieve/cli.py ---

"""
cli.py — Loop CLI interattivo per il chatbot RAG.

Comunica col backend FastAPI via HTTP (httpx).
Supporta comandi slash (vedi commands.py) e domande libere al RAG.

Comandi built-in:
    /help      — lista comandi disponibili
    /status    — info vector store e modello
    /reset     — azzera la history della conversazione
"""

from __future__ import annotations

import asyncio
import logging

import httpx

from .commands import get as get_command, all_commands

logger = logging.getLogger(__name__)

SEPARATOR = "─" * 60
EXIT_COMMANDS = frozenset({"quit", "exit", "q", ":q", "esci"})


async def run_cli(base_url: str = "http://localhost:5000") -> None:
    """
    Loop CLI principale. Si connette al backend FastAPI su base_url.
    Presuppone che il server sia già avviato.
    """
    print()
    print(SEPARATOR)
    print("🤖  RAG CLI  —  digita /help per i comandi, 'quit' per uscire")
    print(SEPARATOR)

    turn = 0

    async with httpx.AsyncClient(timeout=180.0, base_url=base_url) as client:
        while True:
            print()
            try:
                user_input = input("🧑  Tu: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n\n👋  CLI terminata.")
                break

            if not user_input:
                continue

            # ── Uscita ────────────────────────────────────────────────────────
            if user_input.lower() in EXIT_COMMANDS:
                print("👋  Arrivederci.")
                break

            # ── Comandi slash ─────────────────────────────────────────────────
            if user_input.startswith("/"):
                parts = user_input.split()
                cmd_name = parts[0].lower()
                cmd_args = parts[1:]

                cmd = get_command(cmd_name)
                if cmd is None:
                    print(f"❓  Comando sconosciuto: '{cmd_name}'. Digita /help per la lista.")
                    continue

                # /reset e /clear: chiamata HTTP al backend
                if cmd_name in {"/reset", "/clear"}:
                    try:
                        await client.post("/api/reset")
                        print("🔄  History azzerata.")
                    except Exception as exc:
                        print(f"❌  Errore reset: {exc}")
                    continue

                # /thinking on|off
                if cmd_name == "/thinking":
                    if not cmd_args or cmd_args[0].lower() not in {"on", "off"}:
                        print("Uso: /thinking on  oppure  /thinking off")
                        continue
                    enabled = cmd_args[0].lower() == "on"
                    try:
                        await client.post("/api/thinking", json={"enabled": enabled})
                        stato = "✅ ON" if enabled else "⭕ OFF"
                        print(f"🧠  Thinking: {stato}")
                    except Exception as exc:
                        print(f"❌  Errore: {exc}")
                    continue

                # /status: chiamata HTTP al backend
                if cmd_name == "/status":
                    try:
                        resp = await client.get("/api/status")
                        resp.raise_for_status()
                        data = resp.json()
                        info     = data.get("info", {})
                        thinking = data.get("thinking", False)
                        if "error" in info:
                            print(f"⚠  {info['error']}")
                        else:
                            import config
                            thinking_label = "✅ ON" if thinking else "⭕ OFF"
                            print(
                                f"\n── Vector Store ─────────────────────────────\n"
                                f"  Sito          : {info.get('site_name', '—')}\n"
                                f"  Percorso DB   : {info.get('vector_db_path', '—')}\n"
                                f"  Collection    : {info.get('collection', '—')}\n"
                                f"  Chunk indiciz.: {info.get('document_count', '—')}\n\n"
                                f"── Modello LLM ──────────────────────────────\n"
                                f"  Modello       : {config.OLLAMA_MODEL}\n"
                                f"  URL           : {config.OLLAMA_BASE_URL}\n"
                                f"  Thinking      : {thinking_label}\n"
                                f"  Temperatura   : {config.RAG_TEMPERATURE}\n"
                                f"  Max tokens    : {config.RAG_MAX_TOKENS}\n"
                                f"  Context window: {config.CTX_WINDOW}\n\n"
                                f"── Retrieval ────────────────────────────────\n"
                                f"  Top-K         : {config.RAG_TOP_K}\n"
                                f"  Score soglia  : {config.RAG_SCORE_THRESHOLD}\n"
                                f"  Max chunk ctx : {config.RAG_MAX_CTX_CHUNKS}"
                            )
                    except Exception as exc:
                        print(f"❌  Errore status: {exc}")
                    continue

                # /help e altri comandi puramente locali (nessuna HTTP call)
                try:
                    result = await cmd.handler(None, cmd_args)
                    print(result)
                except Exception as exc:
                    print(f"❌  Errore nel comando {cmd_name}: {exc}")
                continue

            # ── Domanda al RAG ────────────────────────────────────────────────
            turn += 1
            print(f"\n{SEPARATOR}")
            print(f"Turno {turn} — elaborazione in corso…")

            try:
                resp = await client.post("/api/chat", json={"message": user_input})
                resp.raise_for_status()
                data = resp.json()

                answer = data.get("answer", "(Nessuna risposta)")
                sources = data.get("sources", [])

                print(f"\n🤖  Risposta:\n")
                print(answer)

                if sources:
                    print(f"\n📚  Fonti ({len(sources)}):")
                    for s in sources:
                        score = s.get("score", "—")
                        title = s.get("title", "—")
                        url   = s.get("url", "—")
                        print(f"  [{score}%] {title}")
                        print(f"         {url}")

                print(f"\n{SEPARATOR}")

            except httpx.HTTPStatusError as exc:
                logger.error("Errore HTTP dal backend: %s", exc)
                print(f"\n❌  Errore dal server: {exc.response.status_code}")
            except Exception as exc:
                logger.exception("Errore inatteso nella CLI")
                print(f"\n❌  Errore: {exc}")

--- END OF FILE: steps/step4_retrieve/cli.py ---
----------------------------------------

--- START OF FILE: steps/step4_retrieve/commands.py ---

"""
commands.py — Registry dei comandi slash per la CLI RAG.

Ogni comando è una funzione async che riceve il Retriever (per info sul DB)
e una lista di argomenti (tutto ciò che segue il nome del comando).

Per aggiungere un nuovo comando:
    1. Definisci una funzione async handle_*(retriever, args) -> str
    2. Registrala con @register("/nome", "descrizione breve")

Il comando /help è generato automaticamente dal registry.
"""


from __future__ import annotations

from typing import Callable, Awaitable
from dataclasses import dataclass

"""
TODO: implementare nuovi comandi slash utili per la CLI RAG

/model <nome>
  - cambia modello LLM a runtime senza riavviare.
  - utile per confrontare risposte tra modelli diversi.
  - architettura: potrebbe inviare richiesta HTTP al backend per aggiornare config runtime.

 /top-k <n>
  - regola quanti chunk recuperare (RAG_TOP_K).
  - utile per debug qualità retrieval.
  - logica locale: imposta valore in retriever/sessione.

 /threshold <0.0-1.0>
  - regola soglia di score per i chunk (RAG_SCORE_THRESHOLD).
  - abbassa se zero chunk, alza se troppi irrilevanti.
  - logica locale / HTTP backend.

 /history
  - mostra cronologia messaggi della sessione corrente.
  - preso da session state / conversation history.

 /sources last
  - mostra fonti dell'ultima risposta (senza nuova query).
  - richiede stato ultimo retrieval + metadata chunk.

 /debug
  - toggle verbose logging:
      retrieval time, LLM time, chunk scores, payload inviato.
  - utile per indagare i problemi di oggi.

 /chunk <n>
  - mostra testo grezzo dell'n-esimo chunk dell'ultima risposta.
  - aiuta a capire cosa sta leggendo il modello.

Comandi avanzati (fase successiva):

 /reindex
  - triggera step 3 embed in background (aggiorna vector store).
  - senza uscire dalla CLI.

 /sites
  - lista siti indicizzati disponibili.
  - permette switch site runtime senza riavviare.

Note:
  - implementare handler con @register("/nome", "descrizione").
  - /help è generato automaticamente.
"""

# ── Tipi ──────────────────────────────────────────────────────────────────────

Handler = Callable[..., Awaitable[str]]


@dataclass
class Command:
    name: str
    description: str
    handler: Handler


_REGISTRY: dict[str, Command] = {}


def register(name: str, description: str) -> Callable[[Handler], Handler]:
    """Decorator per registrare un comando slash."""
    def decorator(fn: Handler) -> Handler:
        _REGISTRY[name.lower()] = Command(name=name, description=description, handler=fn)
        return fn
    return decorator


def get(name: str) -> Command | None:
    return _REGISTRY.get(name.lower())


def all_commands() -> list[Command]:
    return sorted(_REGISTRY.values(), key=lambda c: c.name)


# ── Comandi built-in ──────────────────────────────────────────────────────────

@register("/help", "Mostra questo messaggio")
async def handle_help(retriever, args: list[str]) -> str:
    lines = ["Comandi disponibili:\n"]
    for cmd in all_commands():
        lines.append(f"  {cmd.name:<16} {cmd.description}")
    return "\n".join(lines)


@register("/status", "Info sul vector store e sul modello LLM")
async def handle_status(retriever, args: list[str]) -> str:
    import config
    info = retriever.info()

    if "error" in info:
        db_section = f"  ⚠  Errore vector store: {info['error']}"
    else:
        db_section = (
            f"  Sito          : {info.get('site_name', '—')}\n"
            f"  Percorso DB   : {info.get('vector_db_path', '—')}\n"
            f"  Collection    : {info.get('collection', '—')}\n"
            f"  Chunk indiciz.: {info.get('document_count', '—')}"
        )

    return (
        "── Vector Store ─────────────────────────────\n"
        f"{db_section}\n\n"
        "── Modello LLM ──────────────────────────────\n"
        f"  Modello       : {config.OLLAMA_MODEL}\n"
        f"  URL           : {config.OLLAMA_BASE_URL}\n"
        f"  Temperatura   : {config.RAG_TEMPERATURE}\n"
        f"  Max tokens    : {config.RAG_MAX_TOKENS}\n"
        f"  Context window: {config.CTX_WINDOW}\n\n"
        "── Retrieval ────────────────────────────────\n"
        f"  Top-K         : {config.RAG_TOP_K}\n"
        f"  Score soglia  : {config.RAG_SCORE_THRESHOLD}\n"
        f"  Max chunk ctx : {config.RAG_MAX_CTX_CHUNKS}"
    )


@register("/reset", "Azzera la cronologia della conversazione")
async def handle_reset(retriever, args: list[str]) -> str:
    # Il chatbot viene passato come retriever quando serve resettare la history.
    # La CLI gestisce questo caso speciale (vedi cli.py).
    return "__RESET__"


@register("/clear", "Alias di /reset")
async def handle_clear(retriever, args: list[str]) -> str:
    return "__RESET__"


@register("/thinking", "Attiva o disattiva il ragionamento del modello  [on|off]")
async def handle_thinking(retriever, args: list[str]) -> str:
    # Gestito direttamente in cli.py (richiede chiamata HTTP).
    return "__THINKING__"

--- END OF FILE: steps/step4_retrieve/commands.py ---
----------------------------------------

--- START OF FILE: steps/step4_retrieve/retriever.py ---

"""
retriever.py — Step 4: Retrieval ibrido su Qdrant (BM25 + Dense).
"""

from __future__ import annotations

import logging
import time
import os
import sys
from dataclasses import dataclass, field
from typing import Any

from qdrant_client import QdrantClient
from langchain_qdrant import QdrantVectorStore, RetrievalMode, FastEmbedSparse
from langchain_openai import OpenAIEmbeddings

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from utils import get_site_name

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    chunk_id: str
    text: str
    score: float
    distance: float
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def source_url(self) -> str:
        return self.metadata.get("source_url", "")

    @property
    def title(self) -> str:
        return self.metadata.get("title", "")

    @property
    def doc_type(self) -> str:
        return self.metadata.get("doc_type", "")

    @property
    def language(self) -> str:
        return self.metadata.get("language", "")


class Retriever:
    def __init__(self, sitemap_url: str) -> None:
        self.site_name      = get_site_name(sitemap_url)
        self.vector_db_path = os.path.join(config.VECTOR_DB_DIR, self.site_name)
        self._vectorstore: QdrantVectorStore | None = None

    def _get_vectorstore(self) -> QdrantVectorStore:
        if self._vectorstore is not None:
            return self._vectorstore

        if not os.path.exists(self.vector_db_path):
            raise FileNotFoundError(
                f"Vector store non trovato in: {self.vector_db_path}\n"
                "Esegui prima gli step 1-3 per indicizzare il sito."
            )

        collection_name = self.site_name.replace(".", "_").replace("-", "_")
        client = QdrantClient(path=self.vector_db_path)

        if not client.collection_exists(collection_name):
            raise ValueError(
                f"Collection '{collection_name}' non trovata.\n"
                "Esegui prima lo step 3 (Embedding)."
            )

        dense_embeddings = OpenAIEmbeddings(
            openai_api_base=config.OLLAMA_BASE_URL,
            openai_api_key="ollama",
            model=config.EMBEDDING_MODEL,
            check_embedding_ctx_length=False,
        )
        sparse_embeddings = FastEmbedSparse(model_name="Qdrant/bm25")

        self._vectorstore = QdrantVectorStore(
            client=client,
            collection_name=collection_name,
            embedding=dense_embeddings,
            sparse_embedding=sparse_embeddings,
            retrieval_mode=RetrievalMode.HYBRID,
        )
        return self._vectorstore

    async def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        score_threshold: float | None = None,
        where: dict[str, Any] | None = None,
    ) -> list[RetrievedChunk]:
        top_k           = top_k           if top_k           is not None else config.RAG_TOP_K
        score_threshold = score_threshold if score_threshold is not None else config.RAG_SCORE_THRESHOLD

        vectorstore  = self._get_vectorstore()
        search_query = f"query: {query}" if "e5" in config.EMBEDDING_MODEL.lower() else query

        logger.debug(f"Query Qdrant (Hybrid, top_k={top_k})…")

        t0 = time.monotonic() # Timing per debug
        results = vectorstore.similarity_search_with_score(search_query, k=top_k)
        logger.info(f"Qdrant ha risposto in {time.monotonic() - t0:.2f} secondi.")

        chunks: list[RetrievedChunk] = []
        for doc, score in results:
            text = doc.page_content
            if "[---KEYWORDS---]" in text:
                text = text.split("[---KEYWORDS---]")[0].strip()

            if score < score_threshold:
                continue

            chunks.append(RetrievedChunk(
                chunk_id=doc.metadata.get("chunk_id", "unknown"),
                text=text,
                score=float(score),
                distance=1.0 - float(score),
                metadata=doc.metadata,
            ))

        logger.info("Retrieval: %d chunk sopra soglia (query=%r)", len(chunks), query[:60])
        return chunks

    def info(self) -> dict[str, Any]:
        try:
            vs   = self._get_vectorstore()
            info = vs.client.get_collection(vs.collection_name)
            return {
                "site_name":      self.site_name,
                "vector_db_path": self.vector_db_path,
                "collection":     vs.collection_name,
                "document_count": info.points_count,
            }
        except Exception as exc:
            return {"error": str(exc)}

--- END OF FILE: steps/step4_retrieve/retriever.py ---
----------------------------------------

--- START OF FILE: steps/step2_extract/__init__.py ---

from .extractor import ExtractionStep

__all__ = ["ExtractionStep"]

--- END OF FILE: steps/step2_extract/__init__.py ---
----------------------------------------

--- START OF FILE: steps/step2_extract/cleaners.py ---

import logging
from collections import Counter
from typing import List, Set, Dict

import httpx
from config import OLLAMA_URL, OLLAMA_MODEL

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "Sei un assistente specializzato nell'estrazione di contenuto utile da pagine web. "
    "Il tuo compito è ripulire il testo grezzo estraendo solo le informazioni utili. "
    "Prediligi domande-risposte e testo informativo. "
    "Elimina header, footer, menu, banner, contatti, link social e testo rumoroso. "
    "Non inventare nulla. Rispondi SOLO con il testo pulito in formato Markdown, senza commenti."
)

# --- 1. PULIZIA STATICA (Deduplicazione Globale + Intra-file) ---

def build_line_blacklist(files_content: Dict[str, str], min_files: int) -> Set[str]:
    """Crea un set di righe di testo (es. menu) presenti in almeno `min_files` documenti."""
    counter: Counter = Counter()
    for content in files_content.values():
        # Aggiungiamo solo righe uniche per singolo file al conteggio globale
        unique_lines = {line.strip() for line in content.splitlines() if line.strip()}
        counter.update(unique_lines)
    
    blacklist = {line for line, count in counter.items() if count >= min_files}
    if blacklist:
        logger.info(f"[STATIC CLEAN] Trovate {len(blacklist)} righe boilerplate (presenti in >={min_files} file).")
    return blacklist

def apply_static_clean(text: str, blacklist: Set[str]) -> str:
    """Rimuove le righe nella blacklist E rimuove righe duplicate nello stesso file."""
    result = []
    seen_in_file = set()
    
    for line in text.splitlines():
        clean_line = line.strip()
        if not clean_line:
            continue
        
        # 1. Salta se è boilerplate globale
        if clean_line in blacklist:
            continue
            
        # 2. Salta se è un duplicato esatto interno al file (Intra-file dedup)
        if clean_line in seen_in_file:
            continue
            
        seen_in_file.add(clean_line)
        result.append(line) # Mantieni la formattazione originale (indentazioni)
        
    return "\n".join(result)


# --- 2. PULIZIA LLM (Ollama) ---

def call_ollama_cleaner(text: str) -> str:
    """Invia l'intero documento a Ollama per estrarre il testo utile."""
    payload = {
        "model": OLLAMA_MODEL,
        "stream": False,
        "think": False,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user",   "content": f"Pulisci questo testo:\n\n{text}"},
        ],
    }
    
    try:
        r = httpx.post(OLLAMA_URL, json=payload, timeout=300)
        r.raise_for_status()
        return r.json()["message"]["content"].strip()
    except Exception as e:
        logger.error(f"[OLLAMA] Errore durante la pulizia LLM: {e}")
        return text # Fallback: restituisce il testo originale in caso di errore

--- END OF FILE: steps/step2_extract/cleaners.py ---
----------------------------------------

--- START OF FILE: steps/step2_extract/extractor.py ---

import logging
import os
import re

from config import (
    RAW_DIR, PROCESSED_DIR, 
    STEP2_ENABLE_LLM_CLEAN, STEP2_MIN_FILES_DEDUP
)
from utils import get_site_name

from .link_filter import LinkFilter
from .cleaners import build_line_blacklist, apply_static_clean, call_ollama_cleaner
from .semantic_chunker import chunk_document
from .models import DocumentMetadata, SemanticChunk
from .pdf_extractor import process_pdf

logger = logging.getLogger(__name__)

class ExtractionStep:
    def __init__(self, sitemap_url: str, process_pdfs: bool = True, **kwargs):
        self.site_name = get_site_name(sitemap_url)
        
        self.input_dir = os.path.join(RAW_DIR, self.site_name)
        self.downloads_dir = os.path.join(self.input_dir, "downloads")
        self.output_dir = os.path.join(PROCESSED_DIR, self.site_name, "chunks")
        self.overwrite = kwargs.get("overwrite", False)
        
        os.makedirs(self.output_dir, exist_ok=True)
        self.link_filter = LinkFilter()
        self.process_pdfs = process_pdfs

    def _extract_url(self, raw_text: str) -> tuple[str, str]:
        """Estrae l'URL sorgente inserito dallo Step 1 (se presente)."""
        match = re.search(r"^---\nurl:\s*(.+)\n---\n(.*)", raw_text, re.DOTALL)
        if match:
            return match.group(1).strip(), match.group(2).strip()
        return "", raw_text

    async def run(self):
        # Aggiunto "async" per compatibilità con il main.py
        logger.info(f"=== STEP 2: EXTRACTION [{self.site_name}] ===")

        if self.overwrite:
            import shutil
            if os.path.exists(self.output_dir):
                logger.info(f"[Extraction] Modalità overwrite — svuoto la cartella chunk: {self.output_dir}")
                shutil.rmtree(self.output_dir)
            os.makedirs(self.output_dir, exist_ok=True)
        
        md_files = [f for f in os.listdir(self.input_dir) if f.endswith(".md")]
        
        valid_contents = {}
        urls = {}
        
        # --- FASE 1: Lettura Markdown e Filtro Link ---
        logger.info("Fase 1: Analisi statica e Link Filtering...")
        for filename in md_files:
            filepath = os.path.join(self.input_dir, filename)
            with open(filepath, "r", encoding="utf-8") as f:
                raw_text = f.read()
                
            url, text = self._extract_url(raw_text)
            
            if self.link_filter.should_drop(text):
                logger.debug(f"[LINK FILTER] Scartato {filename}")
                continue
                
            valid_contents[filename] = text
            urls[filename] = url

        # Costruisce la blacklist boilerplate
        blacklist = build_line_blacklist(valid_contents, STEP2_MIN_FILES_DEDUP)

        # --- FASE 2: Streaming MD ---
        logger.info(f"Fase 2: Processamento di {len(valid_contents)} file Markdown...")
        for filename, text in valid_contents.items():
            logger.info(f"Processando: {filename}")
            
            clean_text = apply_static_clean(text, blacklist)
            
            if STEP2_ENABLE_LLM_CLEAN:
                clean_text = call_ollama_cleaner(clean_text)
                
            if not clean_text:
                continue

            self._process_and_save_chunks(clean_text, filename, urls[filename], "web")

        # --- FASE 3: Elaborazione PDF (Opzionale) ---
        if self.process_pdfs and os.path.isdir(self.downloads_dir):
            pdf_files = [f for f in os.listdir(self.downloads_dir) if f.endswith(".pdf")]
            if pdf_files:
                logger.info(f"Fase 3: Elaborazione di {len(pdf_files)} PDF (tramite Ollama Vision)...")
                for pdf_file in pdf_files:
                    logger.info(f"Processando PDF: {pdf_file}")
                    pdf_path = os.path.join(self.downloads_dir, pdf_file)
                    
                    pdf_text = process_pdf(pdf_path)
                    
                    # Usa il cleaner testuale LLM anche sul testo estratto dai PDF se attivo
                    if STEP2_ENABLE_LLM_CLEAN and pdf_text:
                        pdf_text = call_ollama_cleaner(pdf_text)
                        
                    if pdf_text:
                        self._process_and_save_chunks(pdf_text, pdf_file, "", "pdf")

        logger.info("=== STEP 2 COMPLETATO ===")

    def _process_and_save_chunks(self, text: str, filename: str, url: str, source_type: str):
        import os
        from .semantic_chunker import chunk_document
        from .models import DocumentMetadata, SemanticChunk
        
        raw_chunks = chunk_document(text)
        meta = DocumentMetadata(source_file=filename, source_url=url, source_type=source_type)
        
        for i, chunk_text in enumerate(raw_chunks):
            chunk = SemanticChunk(
                chunk_id=f"{filename}__chunk_{i:04d}",
                text=chunk_text,
                metadata=meta,
                chunk_index=i,
                total_chunks=len(raw_chunks)
            )
            
            filepath = os.path.join(self.output_dir, f"{chunk.chunk_id}.md")
            
            # YAML Frontmatter standard: compatibile al 100% con lo Step 3
            content = (
                f"---\n"
                f"chunk_id: {chunk.chunk_id}\n"
                f"source_file: {meta.source_file}\n"
                f"source_url: {meta.source_url}\n"
                f"source_type: {meta.source_type}\n"
                f"chunk_index: {chunk.chunk_index}\n"
                f"total_chunks: {chunk.total_chunks}\n"
                f"---\n\n"
                f"{chunk.text}\n"
            )
            
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(content)

--- END OF FILE: steps/step2_extract/extractor.py ---
----------------------------------------

--- START OF FILE: steps/step2_extract/link_filter.py ---

import re
import logging
from config import LINK_FILTER_MAX_LINK_RATIO, LINK_FILTER_MIN_USEFUL_CHARS

logger = logging.getLogger(__name__)

class LinkFilter:
    def __init__(self):
        self.max_link_ratio = LINK_FILTER_MAX_LINK_RATIO
        self.min_chars = LINK_FILTER_MIN_USEFUL_CHARS
        
        # Regex per riga composta unicamente da link markdown (es. [testo](url))
        self._all_links = re.compile(r"^(?:\[(?:[^\]]*)\]\([^)]+\)\s*)+$")
        # Regex per rimuovere solo la formattazione link e tenere il testo
        self._strip_links = re.compile(r"\[([^\]]*)\]\([^)]+\)")

    def should_drop(self, text: str) -> bool:
        """Ritorna True se il testo è spazzatura (troppi link, poco testo utile)."""
        lines = [l for l in text.splitlines() if l.strip()]
        if not lines:
            return True

        # Conta quante righe sono ESCLUSIVAMENTE link
        link_lines = sum(1 for l in lines if self._all_links.match(l.strip()))
        ratio = link_lines / len(lines)

        if ratio >= self.max_link_ratio:
            return True

        # Rimuove l'ingombro dei link e conta se rimane testo utile reale
        text_no_links = self._strip_links.sub(r"\1", text)
        useful_chars = len(text_no_links.replace(" ", "").replace("\n", ""))

        if useful_chars < self.min_chars:
            return True

        return False

--- END OF FILE: steps/step2_extract/link_filter.py ---
----------------------------------------

--- START OF FILE: steps/step2_extract/models.py ---

from dataclasses import dataclass

@dataclass
class DocumentMetadata:
    source_file: str
    source_url: str = ""
    source_type: str = "web"  # "web" o "pdf"

@dataclass
class SemanticChunk:
    chunk_id: str
    text: str
    metadata: DocumentMetadata
    chunk_index: int
    total_chunks: int

--- END OF FILE: steps/step2_extract/models.py ---
----------------------------------------

--- START OF FILE: steps/step2_extract/pdf_extractor.py ---

import base64
import logging
from typing import Optional

import httpx
from config import OLLAMA_URL, OLLAMA_MODEL

logger = logging.getLogger(__name__)

try:
    import fitz  # PyMuPDF
    _PYMUPDF_OK = True
except ImportError:
    _PYMUPDF_OK = False

_PDF_PROMPT = (
    "Sei un estrattore di testo da documenti. "
    "Scrivi tutto il testo visibile nell'immagine in formato Markdown. "
    "Ignora watermark e numeri di pagina. Non inventare nulla."
)

def process_pdf(pdf_path: str) -> str:
    """Renderizza il PDF a immagini e chiede a Ollama di estrarne il testo."""
    if not _PYMUPDF_OK:
        logger.error("PyMuPDF non installato (pip install pymupdf). Skip PDF.")
        return ""
        
    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        logger.error(f"Impossibile aprire il PDF {pdf_path}: {e}")
        return ""

    extracted_pages = []
    
    for page_num in range(len(doc)):
        logger.info(f"    -> Estrazione pagina {page_num + 1}/{len(doc)}")
        page = doc.load_page(page_num)
        
        # Rendering pagina (DPI 150 per limitare il peso dell'immagine per Ollama)
        pix = page.get_pixmap(dpi=150)
        img_bytes = pix.tobytes("png")
        img_b64 = base64.b64encode(img_bytes).decode("utf-8")
        
        payload = {
            "model": OLLAMA_MODEL,
            "stream": False,
            "messages": [
                {"role": "system", "content": _PDF_PROMPT},
                {
                    "role": "user",
                    "content": f"Estrai il testo da questa pagina.",
                    "images": [img_b64]
                }
            ]
        }
        
        try:
            r = httpx.post(OLLAMA_URL, json=payload, timeout=120)
            r.raise_for_status()
            text = r.json()["message"]["content"].strip()
            if text:
                extracted_pages.append(text)
        except Exception as e:
            logger.error(f"Errore su pagina {page_num + 1}: {e}")
            
    return "\n\n---\n\n".join(extracted_pages)

--- END OF FILE: steps/step2_extract/pdf_extractor.py ---
----------------------------------------

--- START OF FILE: steps/step2_extract/semantic_chunker.py ---

import logging
import re
from typing import List

from config import STEP2_CHUNK_SIZE_TOKENS
from .token_utils import count_tokens

logger = logging.getLogger(__name__)

# Regex per intercettare i titoli Markdown (da H1 a H6)
_HEADING_RE = re.compile(r"^(#{1,6}\s+.+)$", re.MULTILINE)

# Evita chunk troppo piccoli e consente un leggero sforamento controllato
# TODO: questi parametri possono essere modificati dalla GUI.
# Tuning rapido:
# - _MIN_CHUNK_RATIO: aumenta per forzare chunk medi/piu lunghi; diminuisci per chunk piu corti.
# - _MIN_CHUNK_ABS: soglia minima assoluta in token; utile su testi brevi/spezzati.
# - _SOFT_OVERFLOW_RATIO: aumenta per accettare piu sforamento (meno split, chunk piu ricchi),
#   diminuisci verso 1.0 per split piu rigidi (piu chunk, meno contesto per chunk).
_MIN_CHUNK_RATIO = 0.25
_MIN_CHUNK_ABS = 80
_SOFT_OVERFLOW_RATIO = 1.2

def chunk_document(text: str) -> List[str]:
    """
    Divide il documento in chunk semantici.
    Strategia a cascata: Titoli -> Paragrafi (con logica Q&A) -> Frasi -> Token.
    """
    # 1. Divisione primaria per Titoli Markdown
    parts = _HEADING_RE.split(text)
    
    sections = []
    # Testo iniziale prima del primo titolo (se presente)
    if parts[0].strip():
        sections.append(parts[0].strip())
        
    # Ricompone i titoli con il loro corpo testuale
    for i in range(1, len(parts), 2):
        heading = parts[i].strip()
        body = parts[i+1].strip() if i+1 < len(parts) else ""
        sections.append(f"{heading}\n\n{body}".strip())
        
    final_chunks = []
    
    # 2. Validazione dimensione sezioni
    for section in sections:
        if count_tokens(section) <= STEP2_CHUNK_SIZE_TOKENS:
            final_chunks.append(section)
        else:
            # Se la sezione è troppo grande, scende al livello dei paragrafi
            final_chunks.extend(_split_by_paragraphs(section, STEP2_CHUNK_SIZE_TOKENS))

    # Merge finale per ridurre frammentazione e chunk troppo corti
    return _merge_short_chunks(final_chunks, STEP2_CHUNK_SIZE_TOKENS)


def _min_chunk_tokens(max_tokens: int) -> int:
    return max(_MIN_CHUNK_ABS, int(max_tokens * _MIN_CHUNK_RATIO))


def _merge_short_chunks(chunks: List[str], max_tokens: int) -> List[str]:
    """Unisce chunk adiacenti troppo corti, mantenendo un limite soft."""
    if not chunks:
        return chunks

    min_tokens = _min_chunk_tokens(max_tokens)
    soft_limit = int(max_tokens * _SOFT_OVERFLOW_RATIO)

    merged: List[str] = []
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk:
            continue

        if not merged:
            merged.append(chunk)
            continue

        prev = merged[-1]
        prev_tokens = count_tokens(prev)
        cur_tokens = count_tokens(chunk)
        candidate = f"{prev}\n\n{chunk}"
        candidate_tokens = count_tokens(candidate)

        # Se uno dei due chunk è troppo corto, prova a unirli.
        if (prev_tokens < min_tokens or cur_tokens < min_tokens) and candidate_tokens <= soft_limit:
            merged[-1] = candidate
        else:
            merged.append(chunk)

    return merged


def _split_by_paragraphs(text: str, max_tokens: int) -> List[str]:
    """Divide per paragrafi, raggruppandoli e mantenendo unite le Q&A."""
    paragraphs = re.split(r'\n{2,}', text)
    chunks = []
    current_chunk = []
    current_tokens = 0
    
    min_tokens = _min_chunk_tokens(max_tokens)
    soft_limit = int(max_tokens * _SOFT_OVERFLOW_RATIO)

    # Flag per forzare l'unione del paragrafo successivo (Logica Q&A)
    is_question_pending = False

    for p in paragraphs:
        p = p.strip()
        if not p:
            continue
            
        p_tokens = count_tokens(p)

        # Fallback 1: Un singolo paragrafo è gigantesco
        if p_tokens > max_tokens:
            if current_chunk:
                chunks.append("\n\n".join(current_chunk))
                current_chunk = []
                current_tokens = 0
                is_question_pending = False
            # Scende al livello delle frasi
            chunks.extend(_split_by_sentences(p, max_tokens))
            continue

        # Se aggiungendo questo paragrafo superiamo il limite
        # E NON stiamo aspettando la risposta a una domanda
        if not is_question_pending and (current_tokens + p_tokens > max_tokens) and current_chunk:
            # Se il chunk corrente è ancora troppo corto, consenti un piccolo sforamento
            # per evitare frammentazione e perdita di contesto.
            if current_tokens < min_tokens and (current_tokens + p_tokens) <= soft_limit:
                current_chunk.append(p)
                current_tokens += p_tokens
            else:
                chunks.append("\n\n".join(current_chunk))
                current_chunk = [p]
                current_tokens = p_tokens
        else:
            current_chunk.append(p)
            current_tokens += p_tokens

        # Rileva se questo paragrafo è una domanda.
        # Se sì, imposta il flag per impedire lo split prima della risposta.
        lower_p = p.lower()
        is_question_pending = p.endswith('?') or lower_p.startswith(('q:', 'domanda:', 'faq:'))

    if current_chunk:
        chunks.append("\n\n".join(current_chunk))

    return chunks


def _split_by_sentences(paragraph: str, max_tokens: int) -> List[str]:
    """Divide per frasi (punto seguito da spazio)."""
    sentences = re.split(r'(?<=[\.!?])\s+', paragraph)
    chunks = []
    current_chunk = []
    current_tokens = 0

    for s in sentences:
        s = s.strip()
        if not s:
            continue
            
        s_tokens = count_tokens(s)

        # Fallback estremo: una singola frase (senza punti) è enorme
        if s_tokens > max_tokens:
            if current_chunk:
                chunks.append(" ".join(current_chunk))
                current_chunk = []
                current_tokens = 0
            chunks.extend(_blind_token_split(s, max_tokens))
            continue

        if (current_tokens + s_tokens > max_tokens) and current_chunk:
            chunks.append(" ".join(current_chunk))
            current_chunk = [s]
            current_tokens = s_tokens
        else:
            current_chunk.append(s)
            current_tokens += s_tokens

    if current_chunk:
        chunks.append(" ".join(current_chunk))

    return chunks


def _blind_token_split(text: str, max_tokens: int) -> List[str]:
    """Ultima spiaggia: divide brutalmente contando i token (senza overlap)."""
    import tiktoken
    enc = tiktoken.get_encoding("cl100k_base")
    tokens = enc.encode(text)
    chunks = []
    for i in range(0, len(tokens), max_tokens):
        chunks.append(enc.decode(tokens[i:i + max_tokens]))
    return chunks

--- END OF FILE: steps/step2_extract/semantic_chunker.py ---
----------------------------------------

--- START OF FILE: steps/step2_extract/token_utils.py ---

import logging
import tiktoken

logger = logging.getLogger(__name__)
_ENCODING = tiktoken.get_encoding("cl100k_base")

def count_tokens(text: str) -> int:
    try:
        return len(_ENCODING.encode(text))
    except Exception:
        logger.warning("Tiktoken errore, fallback su len/4")
        return len(text) // 4

--- END OF FILE: steps/step2_extract/token_utils.py ---
----------------------------------------

--- START OF FILE: steps/step3_embed/__init__.py ---



--- END OF FILE: steps/step3_embed/__init__.py ---
----------------------------------------

--- START OF FILE: steps/step3_embed/embedder.py ---

"""
embedder.py — Step 3: Embedding & indicizzazione su Qdrant (Hybrid Search).

Usa il ChunkLoader per caricare i Documenti LangChain.
Mantiene il tracciamento incrementale su SQLite (PipelineRegistry).
Effettua ricerca ibrida tramite FastEmbed (BM25) + Embeddings locali.
"""

import logging
import os
import uuid
from collections import defaultdict
from typing import Dict, List

from qdrant_client import QdrantClient
from qdrant_client.http import models as qdrant_models
from langchain_qdrant import QdrantVectorStore, RetrievalMode, FastEmbedSparse
from langchain_openai import OpenAIEmbeddings

import config
from pipeline_registry import PipelineRegistry
from utils.chunk_loader import ChunkLoader
from utils import get_site_name

logger = logging.getLogger(__name__)


class EmbeddingStep:
    def __init__(self, sitemap_url: str, overwrite: bool = config.EMBED_OVERWRITE):
        self.site_name     = get_site_name(sitemap_url)
        self.processed_dir = os.path.join(config.PROCESSED_DIR, self.site_name)
        self.vector_db_dir = os.path.join(config.VECTOR_DB_DIR, self.site_name)
        self.overwrite     = overwrite

        # Registro condiviso con Step 2
        self._registry = PipelineRegistry(self.site_name, self.processed_dir)
        self._chunk_loader = ChunkLoader()

    async def run(self) -> None:
        logger.info("--- STEP 3: Embedding & Vector DB (Qdrant Hybrid) ---")

        if self.overwrite:
            logger.info("[Embedding] Modalità overwrite — reset embedded=0 per tutti i chunk e pulizia DB vettoriale.")
            self._registry.reset_embed_status()
            import shutil
            if os.path.exists(self.vector_db_dir):
                shutil.rmtree(self.vector_db_dir)

        # ── Recupera i chunk non ancora embeddati tramite ChunkLoader ─────────
        pending_docs = self._chunk_loader.get_documents(
            self.site_name, 
            only_unembedded=True
        )

        stats = self._registry.embed_stats()
        logger.info(
            f"Chunk nel DB: totali={stats['total']} "
            f"già embeddati={stats['embedded']} "
            f"da embeddare={stats['pending']}"
        )

        if not pending_docs:
            logger.info("Nessun chunk da embeddare. Step 3 completato.")
            return

        # ── Configurazione Modelli (Dense + Sparse) ───────────────────────────
        logger.info(
            f"Inizializzazione embeddings (Dense: {config.EMBEDDING_MODEL}, Sparse: BM25)..."
        )
        
        # Dense Embedding (Punta al tuo Ollama / LM Studio)
        dense_embeddings = OpenAIEmbeddings(
            openai_api_base=config.OLLAMA_BASE_URL,
            openai_api_key="ollama",          # Ollama non richiede chiave reale
            model=config.EMBEDDING_MODEL,
            check_embedding_ctx_length=False
        )
        
        # Sparse Embedding (BM25 locale per Hybrid Search)
        sparse_embeddings = FastEmbedSparse(model_name="Qdrant/bm25")

        # ── Qdrant Vector Store ───────────────────────────────────────────────
        os.makedirs(self.vector_db_dir, exist_ok=True)
        client = QdrantClient(path=self.vector_db_dir)
        collection_name = self._make_collection_name(self.site_name)

        # Se il modello è E5, aggiungiamo il prefisso "passage: " al testo (Logica del collega)
        is_e5 = "e5" in config.EMBEDDING_MODEL.lower()
        if is_e5:
            for doc in pending_docs:
                if not doc.page_content.startswith("passage: "):
                    doc.page_content = "passage: " + doc.page_content

        total = len(pending_docs)
        logger.info(f"Salvataggio di {total} chunk su Qdrant (batch_size={config.EMBEDDING_BATCH_SIZE})…")

        # ── Elaborazione a Batch (per mantenere il salvataggio incrementale) ──
        file_chunk_totals: Dict[str, int] = {}
        for doc in pending_docs:
            sf = doc.metadata.get("source_file", "")
            if sf:
                file_chunk_totals[sf] = int(doc.metadata.get("total_chunks", 1))

        file_embedded_counts: Dict[str, int] = defaultdict(int)
        batch_size = config.EMBEDDING_BATCH_SIZE

        # Verifica se la collection esiste già
        collection_exists = client.collection_exists(collection_name)
        vectorstore = None
        if collection_exists:
            vectorstore = QdrantVectorStore(
                client=client,
                collection_name=collection_name,
                embedding=dense_embeddings,
                sparse_embedding=sparse_embeddings,
                retrieval_mode=RetrievalMode.HYBRID,
            )

        for i in range(0, total, batch_size):
            batch_docs = pending_docs[i:i + batch_size]
            batch_ids = [doc.metadata.get("chunk_id") for doc in batch_docs]
            # Qdrant locale richiede point IDs UUID/int: deriviamo UUID5 stabili dai chunk_id.
            vector_ids = [
                str(uuid.uuid5(uuid.NAMESPACE_URL, str(chunk_id)))
                if chunk_id is not None
                else str(uuid.uuid4())
                for chunk_id in batch_ids
            ]

            try:
                if vectorstore is None:
                    # Al primo batch: crea la collection con lo stesso client già aperto
                    logger.info(f"Creazione nuova collection '{collection_name}' su Qdrant...")
                    vector_size = len(dense_embeddings.embed_query(batch_docs[0].page_content))
                    client.create_collection(
                        collection_name=collection_name,
                        vectors_config=qdrant_models.VectorParams(
                            size=vector_size,
                            distance=qdrant_models.Distance.COSINE,
                        ),
                        sparse_vectors_config={
                            "langchain-sparse": qdrant_models.SparseVectorParams(),
                        },
                    )
                    vectorstore = QdrantVectorStore(
                        client=client,
                        collection_name=collection_name,
                        embedding=dense_embeddings,
                        sparse_embedding=sparse_embeddings,
                        retrieval_mode=RetrievalMode.HYBRID,
                    )

                # Batch: aggiunge i documenti a una collection esistente
                vectorstore.add_documents(documents=batch_docs, ids=vector_ids)

                # ── Checkpoint su SQLite ──────────────────────────────────────
                self._registry.mark_chunks_embedded(batch_ids)

                for doc in batch_docs:
                    sf = doc.metadata.get("source_file", "")
                    if sf:
                        file_embedded_counts[sf] += 1

                logger.info(f"Batch {i//batch_size + 1} completato ({len(batch_docs)} chunk)")

            except Exception as exc:
                logger.error(f"Errore nel batch {i // batch_size + 1}: {exc}", exc_info=True)

        # ── Aggiorna lo stato dei file completati ─────────────────────────────
        for source_file, n_done in file_embedded_counts.items():
            expected = file_chunk_totals.get(source_file, 0)
            if expected > 0 and n_done >= expected:
                self._registry.mark_file_embedded(source_file)

        final_stats = self._registry.embed_stats()
        logger.info(
            f"Step 3 completato! Embeddati={final_stats['embedded']}/{final_stats['total']} | DB: {self.vector_db_dir}"
        )

    @staticmethod
    def _make_collection_name(site_name: str) -> str:
        """Qdrant accetta nomi alfanumerici e underscore."""
        name = site_name.replace(".", "_").replace("-", "_")
        return name

--- END OF FILE: steps/step3_embed/embedder.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/__init__.py ---

from .crawler import CrawlerStep
__all__ = ["CrawlerStep"]

--- END OF FILE: steps/step1_crawl/__init__.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/config.py ---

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

--- END OF FILE: steps/step1_crawl/config.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/crawler.py ---

"""
steps/step1_crawl/crawler.py

Strategia di estrazione a due livelli:

  1. TRAFILATURA (leggero, veloce)
     Fetch statico via aiohttp + estrazione con trafilatura.
     Confronto strutturale HTML vs output per verificare completezza.
     → Se sufficiente: salva direttamente, nessun browser avviato.

  2. CRAWL4AI (pesante, con browser)
     Attivato solo se trafilatura segnala contenuto incompleto:
     tabelle paginate, accordion, lazy load, output troppo corto.
     → Se crawl4ai produce un risultato peggiore o vuoto,
       viene usato il testo di trafilatura come safety net.

Discovery URL (step 1 — prima del crawl):

  - Sitemap XML → BFS statico (aiohttp) → BFS dinamico (crawl4ai)
  - Il BFS dinamico viene attivato automaticamente se il BFS statico
    restituisce 0 o 1 URL (es. SPA/siti JS-heavy senza sitemap).
"""

import logging
import os
import asyncio
import aiohttp
from typing import Optional, List
from urllib.parse import urlparse

from playwright.async_api import async_playwright

from crawl4ai import (
    AsyncWebCrawler,
    BrowserConfig,
    CrawlerRunConfig,
    CacheMode,
    MemoryAdaptiveDispatcher,
    RateLimiter,
)

from .config import CHUNK_SIZE, DOWNLOADABLE_EXTENSIONS
from .utils import get_site_name, canonicalize_url
from .js_scripts import CRAWLER_JS_CODE
from .storage import StorageManager
from .downloader import AsyncDownloader
from .discovery import URLDiscoverer
from .html_extractor import extract_or_escalate

logger = logging.getLogger(__name__)

_MIN_CONTENT_CHARS = 50
_SITEMAP_MIN_URLS  = 50

# Se il BFS statico trova <= questo numero di URL, si attiva il BFS dinamico.
# Soglia 1 perché il BFS statico restituisce almeno l'URL di partenza stesso.
_BFS_STATIC_MIN_URLS = 1

# Content-Type che identificano file scaricabili (oltre alle estensioni)
_DOWNLOADABLE_MIME_TYPES = {
    "application/pdf",
    "application/zip",
    "application/x-zip-compressed",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/msword",
    "application/vnd.ms-excel",
    "application/vnd.ms-powerpoint",
    "application/octet-stream",  # fallback generico, filtrato per estensione
}

_HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "it-IT,it;q=0.9,en-US;q=0.8,en;q=0.7",
}


class CrawlerStep:
    def __init__(
        self,
        sitemap_url: str,
        download_files: bool = True,
        bfs_start_url: Optional[str] = None,
    ):
        self.sitemap_url    = sitemap_url
        self.bfs_start_url  = bfs_start_url
        self.download_files = download_files
        self.site_name      = get_site_name(sitemap_url)

        parsed = urlparse(sitemap_url)
        self.base_url = f"{parsed.scheme or 'https'}://{parsed.netloc}"

        self.storage    = StorageManager(self.site_name, download_files)
        self.discoverer = URLDiscoverer(self.base_url, self.sitemap_url, self.storage)
        self.downloader = (
            AsyncDownloader(self.base_url, self.storage.downloads_dir)
            if download_files else None
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Config crawl4ai
    # ──────────────────────────────────────────────────────────────────────────

    def _browser_config(self) -> BrowserConfig:
        return BrowserConfig(headless=True, verbose=False)

    def _run_config(self) -> CrawlerRunConfig:
        return CrawlerRunConfig(
            word_count_threshold=0,
            excluded_tags=["nav", "header", "footer", "aside"],  # ← aggiungi questo
            remove_overlay_elements=False,
            page_timeout=30000,
            wait_for_timeout=5000,
            only_text=False,
            js_code=CRAWLER_JS_CODE,
            cache_mode=CacheMode.BYPASS,
        )

    def _dispatcher(self) -> MemoryAdaptiveDispatcher:
        return MemoryAdaptiveDispatcher(
            memory_threshold_percent=85.0,
            max_session_permit=6,
            rate_limiter=RateLimiter(base_delay=(0.5, 1.5), max_retries=2),
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Entry point
    # ──────────────────────────────────────────────────────────────────────────

    async def run(
        self,
        test_url: Optional[str] = None,
        force_recrawl: bool = False,
        max_depth: Optional[int] = None,
    ):
        if max_depth is not None:
            import steps.step1_crawl.config as cfg
            cfg.BFS_MAX_DEPTH = max_depth

        # ── Scoperta URL ──────────────────────────────────────────────────────
        urls: List[str] = []

        if test_url:
            logger.info(f"[CRAWL] Singolo URL: {test_url}")
            urls = [canonicalize_url(test_url)]

        elif self.bfs_start_url:
            logger.info(f"[CRAWL] BFS da: {self.bfs_start_url}")
            urls = await self.discoverer.crawl_links_bfs(self.bfs_start_url)

            # Se il BFS statico non ha trovato nulla di utile (SPA/JS-heavy),
            # ri-tenta con il BFS dinamico (crawl4ai).
            if len(urls) <= _BFS_STATIC_MIN_URLS:
                logger.info(
                    f"[CRAWL] BFS statico ha trovato solo {len(urls)} URL — "
                    f"attivo BFS dinamico (crawl4ai) per siti JS-heavy."
                )
                urls = await self.discoverer.crawl_links_bfs_dynamic(self.bfs_start_url)

        else:
            urls = await self.discoverer.get_urls_from_sitemap()
            if len(urls) < _SITEMAP_MIN_URLS:
                logger.info(f"[CRAWL] Sitemap povera ({len(urls)} URL) → BFS statico...")
                bfs_urls = await self.discoverer.crawl_links_bfs(self.base_url)

                # Se anche il BFS statico è deludente, prova quello dinamico
                if len(bfs_urls) <= _BFS_STATIC_MIN_URLS:
                    logger.info(
                        f"[CRAWL] BFS statico ha trovato solo {len(bfs_urls)} URL — "
                        f"attivo BFS dinamico (crawl4ai)."
                    )
                    bfs_urls = await self.discoverer.crawl_links_bfs_dynamic(self.base_url)

                urls += bfs_urls

        if not urls:
            logger.error("[CRAWL] Nessun URL trovato. Abort.")
            return

        urls = sorted(
            dict.fromkeys(canonicalize_url(u) for u in urls),
            key=lambda u: u.count("/"),
        )
        pending = urls if force_recrawl else [
            u for u in urls if not self.storage.is_page_saved(u)
        ]

        logger.info(f"[CRAWL] {len(urls)} URL totali | {len(pending)} da scansionare")
        if not pending:
            logger.info("[CRAWL] Tutto già scansionato.")
            return

        if self.download_files:
            await self.downloader.start()

        # ── Fase 1: trafilatura su tutti gli URL (aiohttp, leggero) ───────────
        trafilatura_cache: dict[str, Optional[str]] = {}
        dynamic_urls: List[str] = []

        async with aiohttp.ClientSession(headers=_HTTP_HEADERS) as session:
            tasks = [self._try_trafilatura(session, url) for url in pending]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        for url, result in zip(pending, results):
            if isinstance(result, Exception):
                logger.warning(f"[CRAWL] aiohttp error per {url}: {result} → escalation")
                trafilatura_cache[url] = None
                dynamic_urls.append(url)
                continue

            text, needs_dynamic = result
            trafilatura_cache[url] = text

            if needs_dynamic:
                dynamic_urls.append(url)
            elif text and len(text) >= _MIN_CONTENT_CHARS:
                self.storage.save_markdown(url, text)
                logger.info(f"[CRAWL] ✓ trafilatura  {url}")
                if self.download_files:
                    dl_urls = await self._intercept_downloads_playwright(url)
                    for dl_url in dl_urls:
                        self.downloader.enqueue(dl_url)
            else:
                logger.warning(f"[CRAWL] trafilatura insufficiente, escalation → {url}")
                dynamic_urls.append(url)

        logger.info(
            f"[CRAWL] Fase 1 completata — "
            f"{len(pending) - len(dynamic_urls)} pagine da trafilatura, "
            f"{len(dynamic_urls)} escalation a crawl4ai"
        )

        # ── Fase 2: crawl4ai solo per gli URL che lo richiedono ───────────────
        if dynamic_urls:
            await self._run_crawl4ai(dynamic_urls, trafilatura_cache)

        if self.download_files:
            await self.downloader.stop()

        logger.info("[CRAWL] Completato.")

    # ──────────────────────────────────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────────────────────────────────

    async def _fetch_html(self, session: aiohttp.ClientSession, url: str) -> Optional[str]:
        """Fetch leggero HTML statico via aiohttp."""
        try:
            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=20),
                ssl=False,
                allow_redirects=True,
            ) as resp:
                if resp.status >= 400:
                    logger.debug(f"[CRAWL] HTTP {resp.status} → {url}")
                    return None
                return await resp.text(errors="replace")
        except Exception as e:
            logger.debug(f"[CRAWL] fetch error → {url}: {e}")
            return None

    async def _try_trafilatura(
        self, session: aiohttp.ClientSession, url: str
    ) -> tuple[Optional[str], bool]:
        """
        Fetcha l'HTML statico e tenta l'estrazione con trafilatura.
        Ritorna (testo, needs_dynamic).
        """
        html = await self._fetch_html(session, url)
        if not html:
            return None, True

        result = extract_or_escalate(html, url=url)
        return result.text, result.needs_dynamic

    def _word_count(self, text: Optional[str]) -> int:
        return len(text.split()) if text else 0

    async def _run_crawl4ai(
        self,
        urls: List[str],
        trafilatura_cache: dict[str, Optional[str]],
    ):
        """
        Esegue crawl4ai sugli URL che richiedono rendering dinamico.
        Se crawl4ai produce un risultato peggiore del testo già trovato
        da trafilatura, usa quest'ultimo come safety net.
        """
        logger.info(f"[CRAWL] crawl4ai su {len(urls)} URL dinamici")

        run_cfg = self._run_config()
        disp    = self._dispatcher()

        async with AsyncWebCrawler(config=self._browser_config()) as crawler:
            for i in range(0, len(urls), CHUNK_SIZE):
                batch = urls[i : i + CHUNK_SIZE]
                n     = i // CHUNK_SIZE + 1
                tot   = (len(urls) - 1) // CHUNK_SIZE + 1
                logger.info(f"[CRAWL] crawl4ai batch {n}/{tot} ({len(batch)} URL)")

                try:
                    results = await crawler.arun_many(
                        urls=batch, config=run_cfg, dispatcher=disp
                    )
                except Exception as e:
                    logger.error(f"[CRAWL] Errore batch crawl4ai {n}: {e}")
                    for url in batch:
                        self._save_best(url, None, trafilatura_cache.get(url))
                    continue

                for result in results:
                    url = result.url
                    trafilatura_text = trafilatura_cache.get(url)

                    if not result.success:
                        logger.warning(
                            f"[CRAWL] crawl4ai fallito: {url} — "
                            f"{getattr(result, 'error_message', 'N/A')}"
                        )
                        self._save_best(url, None, trafilatura_text)
                        continue

                    md = str(result.markdown or "").strip()
                    logger.info(
                        f"[CRAWL] crawl4ai html={len(result.html or ''):>7}c  "
                        f"md={len(md):>6}c  {url}"
                    )

                    saved = self._save_best(url, md, trafilatura_text, result=result)
                    logger.info(f"[CRAWL] ✓ crawl4ai ({saved})  {url}")

                    # ── Intercettazione download Playwright ───────────────────
                    if self.download_files:
                        dl_urls = await self._intercept_downloads_playwright(url)
                        for dl_url in dl_urls:
                            self.downloader.enqueue(dl_url)

                    if os.environ.get("DEBUG_CRAWL") == "1":
                        self._dump_debug(result, md)

    def _save_best(
        self,
        url: str,
        crawl4ai_md: Optional[str],
        trafilatura_text: Optional[str],
        result=None,
    ) -> str:
        """
        Salva il testo migliore tra crawl4ai e trafilatura.
        Criterio: word count. Ritorna una stringa descrittiva per il log.
        """
        wc_crawl = self._word_count(crawl4ai_md)
        wc_traf  = self._word_count(trafilatura_text)

        if crawl4ai_md and len(crawl4ai_md) >= _MIN_CONTENT_CHARS and wc_crawl >= wc_traf:
            self.storage.save_markdown(url, crawl4ai_md)
            if result and self.download_files and isinstance(getattr(result, "links", None), dict):
                for link in result.links.get("internal", []) + result.links.get("external", []):
                    href = link.get("href", "")
                    if href.lower().endswith(DOWNLOADABLE_EXTENSIONS):
                        self.downloader.enqueue(href)
            return f"crawl4ai {wc_crawl}w"

        if trafilatura_text and len(trafilatura_text) >= _MIN_CONTENT_CHARS:
            self.storage.save_markdown(url, trafilatura_text)
            logger.info(
                f"[CRAWL] safety net trafilatura ({wc_traf}w > crawl4ai {wc_crawl}w) — {url}"
            )
            return f"trafilatura safety net {wc_traf}w"

        logger.warning(f"[CRAWL] Nessun contenuto valido per: {url}")
        return "nessun contenuto"

    def _dump_debug(self, result, markdown: str):
        debug_dir = os.path.join(self.storage.output_dir, "_debug")
        os.makedirs(debug_dir, exist_ok=True)
        slug = result.url.split("//", 1)[-1].replace("/", "_")[:120]
        for ext, content in (("html", result.html or ""), ("md", markdown)):
            with open(os.path.join(debug_dir, f"{slug}.{ext}"), "w", encoding="utf-8") as f:
                f.write(content)

    async def _intercept_downloads_playwright(self, url: str) -> list[str]:
        """
        Apre la pagina con Playwright puro, esegue il JS di espansione,
        intercetta tutte le response HTTP e ritorna gli URL dei file scaricabili
        trovati (stesso dominio base o estensione scaricabile).
        """
        found: list[str] = []
        base_netloc = urlparse(self.base_url).netloc

        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True)
                context = await browser.new_context(
                    ignore_https_errors=True,
                    user_agent=_HTTP_HEADERS["User-Agent"],
                )
                page = await context.new_page()

                def on_response(response):
                    try:
                        resp_url = response.url
                        parsed = urlparse(resp_url)

                        # Stesso dominio base
                        same_domain = parsed.netloc == base_netloc

                        # Controlla estensione
                        has_ext = resp_url.lower().split("?")[0].endswith(
                            tuple(DOWNLOADABLE_EXTENSIONS)
                        )

                        # Controlla Content-Type
                        ct = response.headers.get("content-type", "").split(";")[0].strip()
                        has_mime = ct in _DOWNLOADABLE_MIME_TYPES

                        # Esclude octet-stream senza estensione scaricabile (troppo generico)
                        if ct == "application/octet-stream" and not has_ext:
                            return

                        if (same_domain or has_ext) and (has_ext or has_mime):
                            # Esclude la pagina stessa
                            if canonicalize_url(resp_url) != canonicalize_url(url):
                                found.append(resp_url)
                                logger.info(f"[INTERCEPT] file rilevato: {resp_url}")
                    except Exception:
                        pass

                page.on("response", on_response)

                # Naviga e attendi il caricamento completo
                await page.goto(url, wait_until="networkidle", timeout=30000)

                # Inietta il JS di espansione (stesso usato da crawl4ai)
                from .js_scripts import CRAWLER_JS_CODE
                # CRAWLER_JS_CODE è una IIFE async — lo wrappa in una chiamata diretta
                try:
                    await page.add_script_tag(content=CRAWLER_JS_CODE.strip())
                    await page.wait_for_timeout(1000)
                except Exception as e:
                    logger.debug(f"[INTERCEPT] JS injection warning: {e}")

                # Attendi che eventuali richieste tardive si completino
                await page.wait_for_timeout(2000)

                # Clicca tutti i link/button che puntano a file scaricabili
                # (intercetta anche quelli che non generano navigazione ma solo download)
                elements = await page.query_selector_all("a, button")
                for el in elements:
                    try:
                        href = await el.get_attribute("href") or ""
                        text = (await el.inner_text()).strip()

                        # Clicca se: href con estensione scaricabile, o nessun href
                        # ma il button potrebbe triggerare un download JS
                        should_click = href.lower().split("?")[0].endswith(
                            tuple(DOWNLOADABLE_EXTENSIONS)
                        ) or (not href and len(text) > 0)

                        if should_click:
                            try:
                                async with context.expect_event(
                                    "response", timeout=3000
                                ):
                                    await el.click(timeout=2000)
                            except Exception:
                                pass  # timeout o navigazione: già intercettato da on_response
                    except Exception:
                        pass

                await browser.close()

        except Exception as e:
            logger.warning(f"[INTERCEPT] Playwright error per {url}: {e}")

        return list(dict.fromkeys(found))  # deduplica mantenendo ordine

--- END OF FILE: steps/step1_crawl/crawler.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/discovery.py ---

"""
steps/step1_crawl/discovery.py

Scoperta URL tramite:
  1. Sitemap XML (con supporto sitemap-index, gzip, news/video sitemap)
  2. BFS asincrono su link HTML statici (fallback o integrazione)
  3. BFS dinamico via crawl4ai (per SPA e siti JS-heavy, senza sitemap)
  4. Heuristica: se nessuna sitemap trovata, parte direttamente dal BFS
"""

import asyncio
import gzip
import aiohttp
import logging
import re
from io import BytesIO
from typing import List, Set
from urllib.parse import urljoin, urlparse
from collections import deque

from .utils import canonicalize_url
from .config import BFS_MAX_DEPTH, BFS_MAX_PAGES
from .storage import StorageManager
from config import CHECKPOINT_INTERVAL

logger = logging.getLogger(__name__)

# Estensioni da escludere dalla coda BFS (non sono pagine HTML)
_MEDIA_EXT = (
    '.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg', '.ico',
    '.pdf', '.zip', '.gz', '.tar', '.rar',
    '.mp4', '.mp3', '.avi', '.mov', '.wmv', '.flv', '.webm',
    '.woff', '.woff2', '.ttf', '.eot',
    '.css', '.js', '.map',
    '.json', '.xml',
)

# Percorsi di sitemap standard da provare (in ordine di priorità)
_SITEMAP_CANDIDATES = [
    "/sitemap.xml",
    "/sitemap_index.xml",
    "/wp-sitemap.xml",          # WordPress 5.5+
    "/sitemap-index.xml",
    "/sitemaps/sitemap.xml",
    "/sitemap/sitemap.xml",
    "/news-sitemap.xml",
    "/product-sitemap.xml",
    "/page-sitemap.xml",
    "/post-sitemap.xml",
]


class URLDiscoverer:
    def __init__(self, base_url: str, sitemap_url: str, storage: StorageManager):
        self.base_url = base_url.rstrip("/")
        self.sitemap_url = sitemap_url
        self.storage = storage

    # ──────────────────────────────────────────────────────────────────────────
    # HTTP helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _get_headers(self) -> dict:
        return {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;"
                "q=0.9,image/avif,image/webp,*/*;q=0.8"
            ),
            "Accept-Language": "it-IT,it;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
        }

    async def _fetch(self, session: aiohttp.ClientSession, url: str, timeout: int = 20) -> str:
        """Fetch robusto. aiohttp gestisce gzip/deflate automaticamente.
        Per URL .gz (sitemap compresse) decomprime manualmente i byte grezzi."""
        try:
            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=timeout),
                ssl=False,
                allow_redirects=True,
                max_redirects=5,
            ) as resp:
                if resp.status >= 400:
                    logger.debug(f"[FETCH] {resp.status} -> {url}")
                    return ""
                # Sitemap compressa: leggi bytes e decomprimi manualmente
                if url.endswith(".gz"):
                    raw = await resp.read()
                    try:
                        raw = gzip.decompress(raw)
                    except Exception:
                        pass
                    for enc in ("utf-8", "latin-1"):
                        try:
                            return raw.decode(enc)
                        except UnicodeDecodeError:
                            continue
                    return raw.decode("utf-8", errors="replace")
                # Caso normale: aiohttp decodifica automaticamente (gzip, deflate, br)
                return await resp.text(errors="replace")
        except asyncio.TimeoutError:
            logger.debug(f"[FETCH] Timeout -> {url}")
        except Exception as e:
            logger.debug(f"[FETCH] Errore -> {url}: {e}")
        return ""

    async def _head_exists(self, session: aiohttp.ClientSession, url: str) -> bool:
        """Verifica rapida se un URL esiste (HEAD request)."""
        try:
            async with session.head(
                url,
                timeout=aiohttp.ClientTimeout(total=8),
                ssl=False,
                allow_redirects=True,
            ) as resp:
                return resp.status < 400
        except Exception:
            return False

    # ──────────────────────────────────────────────────────────────────────────
    # Sitemap discovery
    # ──────────────────────────────────────────────────────────────────────────

    async def get_urls_from_sitemap(self) -> List[str]:
        """
        Prova a raccogliere URL da sitemap XML.
        Ordine:
          1. robots.txt (Sitemap: direttiva)
          2. URL di sitemap passato esplicitamente
          3. Percorsi standard (_SITEMAP_CANDIDATES)
        Ritorna lista vuota se nessuna sitemap trovata/valida.
        """
        collected: Set[str] = set()
        tried: Set[str] = set()

        connector = aiohttp.TCPConnector(limit=10, ssl=False)
        async with aiohttp.ClientSession(
            headers=self._get_headers(), connector=connector
        ) as session:

            sitemap_seeds: List[str] = []

            # 1. robots.txt
            robots_txt = await self._fetch(session, f"{self.base_url}/robots.txt")
            if robots_txt:
                for line in robots_txt.splitlines():
                    if line.strip().lower().startswith("sitemap:"):
                        sm = line.split(":", 1)[1].strip()
                        if sm:
                            sitemap_seeds.append(sm)

            # 2. URL esplicito
            if self.sitemap_url not in sitemap_seeds:
                sitemap_seeds.append(self.sitemap_url)

            # 3. Candidati standard (solo quelli non già inclusi)
            for path in _SITEMAP_CANDIDATES:
                candidate = self.base_url + path
                if candidate not in sitemap_seeds:
                    sitemap_seeds.append(candidate)

            seen_seeds: Set[str] = set()  # solo per deduplicare i seeds
            for sm in sitemap_seeds:
                if sm in seen_seeds:
                    continue
                seen_seeds.add(sm)
                logger.debug(f"[SITEMAP] Provo: {sm}")
                before = len(collected)
                visited: Set[str] = set()  # anti-loop per questa sitemap
                await self._parse_sitemap_recursive(session, sm, collected, visited)
                after = len(collected)
                if after > before:
                    logger.info(f"[SITEMAP] +{after-before} URL da {sm}")

        logger.info(f"[SITEMAP] Totale URL raccolti: {len(collected)}")
        return list(collected)

    async def _parse_sitemap_recursive(
        self,
        session: aiohttp.ClientSession,
        url: str,
        collected: Set[str],
        tried: Set[str],
        depth: int = 0,
    ):
        if depth > 5 or url in tried:
            return
        tried.add(url)

        content = await self._fetch(session, url)
        if not content:
            logger.debug(f"[SITEMAP] Fetch vuoto o fallito per: {url}")
            return
        logger.debug(f"[SITEMAP] Fetch OK per {url} ({len(content)} chars)")

        # Regex tollerante ai namespace (xmlns, xsi, ecc.) - stessa dell'originale
        locs = re.findall(r'<loc>\s*(.*?)\s*</loc>', content, re.IGNORECASE)

        if locs:
            logger.info(f'Sitemap {url} letta. Trovati {len(locs)} nodi.')
        else:
            # Potrebbe essere una sitemap HTML (rara, ma esiste)
            locs = re.findall(r'href=["\'](https?://[^"\']+)["\']', content)
            if locs:
                logger.info(f'Sitemap HTML {url} letta. Trovati {len(locs)} link.')
            else:
                logger.debug(f'Nessun URL trovato in: {url} (primi 200 char: {content[:200]!r})')

        for loc in locs:
            loc = loc.strip()
            if not loc:
                continue
            # Sitemap index o sub-sitemap
            if loc.lower().endswith(('.xml', '.xml.gz')):
                await self._parse_sitemap_recursive(session, loc, collected, tried, depth + 1)
            else:
                if not loc.lower().endswith(_MEDIA_EXT):
                    collected.add(canonicalize_url(loc))

    # ──────────────────────────────────────────────────────────────────────────
    # BFS statico (aiohttp) — per siti con HTML server-side rendering
    # ──────────────────────────────────────────────────────────────────────────

    async def crawl_links_bfs(self, start_url: str) -> List[str]:
        """
        BFS asincrono con:
        - Rispetto robots.txt (Disallow)
        - Ripresa da stato precedente (resumability)
        - Concorrenza controllata (semaforo)
        - Deduplicazione robusta
        """
        logger.info(f"[BFS] Avvio da {start_url} (Max depth: {BFS_MAX_DEPTH}, Max pages: {BFS_MAX_PAGES})")
        base_netloc = urlparse(start_url).netloc

        # Carica stato precedente se disponibile
        state = self.storage.load_bfs_state()
        if state:
            logger.info("[BFS] Ripresa dallo stato precedente.")
            bfs_queue: deque = deque(tuple(item) for item in state["queue"])
            visited: Set[str] = set(state["visited"])
        else:
            bfs_queue = deque([(canonicalize_url(start_url), 0)])
            visited: Set[str] = set()

        connector = aiohttp.TCPConnector(limit=15, ssl=False)
        async with aiohttp.ClientSession(
            headers=self._get_headers(), connector=connector
        ) as session:

            # Leggi robots.txt per i path disallowed
            disallowed: Set[str] = set()
            robots = await self._fetch(session, f"{self.base_url}/robots.txt")
            if robots:
                for line in robots.splitlines():
                    line = line.strip()
                    if line.lower().startswith("disallow:"):
                        path = line.split(":", 1)[1].strip()
                        if path and path != "/":
                            disallowed.add(path)

            sem = asyncio.Semaphore(8)  # Max 8 fetch HTML paralleli

            async def fetch_links(url: str) -> List[str]:
                async with sem:
                    html = await self._fetch(session, url, timeout=15)
                if not html:
                    return []
                links = []
                # Cattura href e src (per es. lazy-loaded)
                for href in re.findall(r'(?:href|src)=["\']((?:https?://|/)[^"\'#\s]+)["\']', html):
                    href = href.split('#')[0].strip()
                    if not href or href.startswith(('mailto:', 'tel:', 'javascript:', 'data:')):
                        continue
                    absolute = urljoin(url, href)
                    parsed = urlparse(absolute)
                    if parsed.netloc != base_netloc:
                        continue
                    if parsed.scheme not in ('http', 'https'):
                        continue
                    if absolute.lower().endswith(_MEDIA_EXT):
                        continue
                    links.append(canonicalize_url(absolute))
                return links

            while bfs_queue and len(visited) < BFS_MAX_PAGES:
                # Processa un batch di URL alla volta (concorrenza)
                batch_size = min(8, len(bfs_queue))
                batch = []
                for _ in range(batch_size):
                    if not bfs_queue:
                        break
                    url, depth = bfs_queue.popleft()
                    if url in visited:
                        continue
                    if any(url.startswith(self.base_url + d) for d in disallowed):
                        continue
                    visited.add(url)
                    if depth < BFS_MAX_DEPTH:
                        batch.append((url, depth))

                if not batch:
                    continue

                # Fetch parallelo
                results = await asyncio.gather(*[fetch_links(u) for u, _ in batch])

                for (url, depth), new_links in zip(batch, results):
                    for link in new_links:
                        if link not in visited:
                            bfs_queue.append((link, depth + 1))

                # Salva stato ogni _BFS_CHECKPOINT_INTERVAL URL visitati
                if len(visited) % CHECKPOINT_INTERVAL == 0:
                    self.storage.save_bfs_state(list(bfs_queue), visited)

                # Piccola pausa per non martellare il server
                await asyncio.sleep(0.2)

        self.storage.clear_bfs_state()
        logger.info(f"[BFS] Completato. URL unici trovati: {len(visited)}")
        return list(visited)

    # ──────────────────────────────────────────────────────────────────────────
    # BFS dinamico (crawl4ai) — per SPA e siti JS-heavy senza sitemap
    # ──────────────────────────────────────────────────────────────────────────

    async def crawl_links_bfs_dynamic(self, start_url: str) -> List[str]:
        """
        BFS tramite crawl4ai per siti che usano JavaScript per la navigazione
        (SPA, React, Vue, Next.js, ecc.) e non hanno sitemap.

        Usa crawl4ai per eseguire il JS e raccogliere i link interni reali
        da ogni pagina, poi esplora ricorsivamente fino a BFS_MAX_DEPTH /
        BFS_MAX_PAGES. Il testo estratto NON viene salvato qui: è compito
        del CrawlerStep nel passaggio successivo.

        Compatibile con la resumability: usa lo stesso storage BFS statico.
        """
        from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode

        logger.info(
            f"[BFS-DYN] Avvio BFS dinamico da {start_url} "
            f"(Max depth: {BFS_MAX_DEPTH}, Max pages: {BFS_MAX_PAGES})"
        )

        base_netloc = urlparse(start_url).netloc

        # Riprende stato precedente se disponibile (stesso meccanismo del BFS statico)
        state = self.storage.load_bfs_state()
        if state:
            logger.info("[BFS-DYN] Ripresa dallo stato precedente.")
            bfs_queue: deque = deque(tuple(item) for item in state["queue"])
            visited: Set[str] = set(state["visited"])
        else:
            bfs_queue = deque([(canonicalize_url(start_url), 0)])
            visited: Set[str] = set()

        browser_cfg = BrowserConfig(headless=True, verbose=False)
        # Configurazione leggera: vogliamo solo i link, non il testo completo
        run_cfg = CrawlerRunConfig(
            word_count_threshold=0,
            excluded_tags=[],
            only_text=False,
            cache_mode=CacheMode.BYPASS,
            page_timeout=20000,
            wait_for_timeout=2000,
        )

        collected: Set[str] = set(visited)  # tutti gli URL incontrati

        async with AsyncWebCrawler(config=browser_cfg) as crawler:
            while bfs_queue and len(visited) < BFS_MAX_PAGES:
                url, depth = bfs_queue.popleft()

                if url in visited:
                    continue
                visited.add(url)
                collected.add(url)

                logger.info(f"[BFS-DYN] ({len(visited)}/{BFS_MAX_PAGES}) depth={depth} {url}")

                if depth >= BFS_MAX_DEPTH:
                    continue

                try:
                    result = await crawler.arun(url, config=run_cfg)
                except Exception as exc:
                    logger.warning(f"[BFS-DYN] Errore crawl4ai su {url}: {exc}")
                    continue

                if not result.success:
                    logger.warning(f"[BFS-DYN] Fallito: {url}")
                    continue

                # Raccoglie i link interni trovati da crawl4ai dopo esecuzione JS
                raw_links: List[str] = []
                if isinstance(getattr(result, "links", None), dict):
                    for link in result.links.get("internal", []):
                        href = link.get("href", "")
                        if href:
                            raw_links.append(href)

                for href in raw_links:
                    href = href.split('#')[0].strip()
                    if not href:
                        continue
                    absolute = urljoin(url, href)
                    parsed = urlparse(absolute)
                    if parsed.netloc != base_netloc:
                        continue
                    if parsed.scheme not in ('http', 'https'):
                        continue
                    if absolute.lower().endswith(_MEDIA_EXT):
                        continue
                    canon = canonicalize_url(absolute)
                    if canon not in visited:
                        bfs_queue.append((canon, depth + 1))

                # Checkpoint ogni _BFS_CHECKPOINT_INTERVAL URL visitati
                if len(visited) % CHECKPOINT_INTERVAL== 0:
                    self.storage.save_bfs_state(list(bfs_queue), visited)

                # Pausa cortese
                await asyncio.sleep(0.3)

        self.storage.clear_bfs_state()
        logger.info(f"[BFS-DYN] Completato. URL unici trovati: {len(collected)}")
        return list(collected)

--- END OF FILE: steps/step1_crawl/discovery.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/downloader.py ---

import os
import asyncio
import aiohttp
import logging
from urllib.parse import urljoin, urlparse
from .config import CONCURRENT_DOWNLOADS

logger = logging.getLogger(__name__)

class AsyncDownloader:
    def __init__(self, base_url: str, downloads_dir: str):
        self.base_url = base_url
        self.downloads_dir = downloads_dir
        self.queue = asyncio.Queue()
        self.workers = []
        self._session = None

    async def start(self):
        self._session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False))
        # Spawna N worker paralleli per scaricare file
        for _ in range(CONCURRENT_DOWNLOADS):
            task = asyncio.create_task(self._worker())
            self.workers.append(task)

    async def _worker(self):
        while True:
            file_url = await self.queue.get()
            try:
                await self._download_file(file_url)
            except Exception as e:
                logger.error(f"Errore download {file_url}: {e}")
            finally:
                self.queue.task_done()

    async def _download_file(self, file_url: str):
        full_url = urljoin(self.base_url, file_url)
        filename = os.path.basename(urlparse(full_url).path)
        if not filename:
            return

        filepath = os.path.join(self.downloads_dir, filename)
        if os.path.exists(filepath):
            logger.debug(f"File già presente, skip: {filename}")
            return

        logger.info(f"[DOWNLOAD] ↓ {filename}")
        async with self._session.get(full_url, timeout=60) as response:
            if response.status == 200:
                with open(filepath, 'wb') as f:
                    async for chunk in response.content.iter_chunked(8192):
                        f.write(chunk)
                logger.info(f"[DOWNLOAD] ✓ Completato: {filename}")
            else:
                logger.warning(f"[DOWNLOAD] ✗ Errore {response.status} per {filename}")

    def enqueue(self, file_url: str):
        self.queue.put_nowait(file_url)

    async def stop(self):
        # Attende che la coda sia vuota
        await self.queue.join()
        # Cancella i worker
        for w in self.workers:
            w.cancel()
        if self._session:
            await self._session.close()

--- END OF FILE: steps/step1_crawl/downloader.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/html_extractor.py ---

"""
steps/step1_crawl/html_extractor.py

Estrazione testo da HTML statico + logica per decidere se serve crawl4ai.

Flusso:
  1. HTML grezzo ricevuto (già fetchato da aiohttp)
  2. Rescue accordion/FAQ: estrae manualmente coppie domanda→risposta da
     button/summary con testo significativo, rimuovendo i container dal DOM
     per evitare duplicati nel passaggio successivo.
  3. Estrazione con trafilatura sul DOM residuo (contenuto non-accordion)
  4. Composizione: testo trafilatura + blocchi FAQ in ordine (D→R)
  5. Confronto strutturale sull'HTML originale per decidere se serve crawl4ai
"""

import logging
import re
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

try:
    import trafilatura as _trafilatura
    _HAS_TRAFILATURA = True
except ImportError:
    _HAS_TRAFILATURA = False
    logger.warning("[HtmlExtractor] trafilatura non installato")

try:
    from bs4 import BeautifulSoup as _BS
    _HAS_BS4 = True
except ImportError:
    _HAS_BS4 = False
    logger.warning("[HtmlExtractor] beautifulsoup4 non installato")


# ── Soglie ────────────────────────────────────────────────────────────────────

TABLE_ROW_RATIO_THRESHOLD = 0.6
LIST_ITEM_RATIO_THRESHOLD = 0.5
MIN_WORDS = 40
_INTERACTIVE_MIN_CHARS = 15

_BOILERPLATE_TAGS = ["nav", "header", "footer", "aside", "menu"]

_NOISE_CONTEXTS = re.compile(
    r"cookie|gdpr|chat|popup|modal|newsletter|subscribe|login|signin|search",
    re.IGNORECASE,
)


# ── Output ────────────────────────────────────────────────────────────────────

@dataclass
class ExtractionResult:
    text: Optional[str]
    needs_dynamic: bool
    reason: Optional[str]


# ── Rescue accordion/FAQ ──────────────────────────────────────────────────────

def _is_noise_context(el) -> bool:
    """
    True se l'elemento è in un contesto UI da ignorare (cookie, chat, form, ecc.)
    """
    for ancestor in [el] + list(el.parents):
        for attr in ("id", "class"):
            val = ancestor.get(attr, "")
            if isinstance(val, list):
                val = " ".join(val)
            if val and _NOISE_CONTEXTS.search(val):
                return True
        if ancestor.name == "form":
            if ancestor.find(["input", "select", "textarea"]):
                return True
    return False


def _is_real_ui_button(el) -> bool:
    """
    True se il <button> è un elemento UI senza testo informativo:
    submit/reset, testo troppo corto, o in contesto noise.
    """
    if (el.get("type") or "").lower() in ("submit", "reset"):
        return True
    if len(el.get_text(separator=" ", strip=True)) < _INTERACTIVE_MIN_CHARS:
        return True
    if _is_noise_context(el):
        return True
    return False


def _rescue_accordion_blocks(soup) -> list[tuple[str, str]]:
    """
    Estrae coppie (domanda, risposta) da accordion/FAQ basati su
    button/summary, rimuovendo i container dal soup per evitare
    che trafilatura li duplichi nel passaggio successivo.

    Logica:
    - Trova ogni button/summary con testo >= _INTERACTIVE_MIN_CHARS
    - La "domanda" è il testo del button/summary
    - La "risposta" è il testo dei siblings successivi dentro lo stesso
      container padre (pattern comune: button + div.content dentro div.accordion-item)
    - Rimuove l'intero container padre dal DOM dopo l'estrazione

    Ritorna lista di (domanda, risposta) nell'ordine DOM originale.
    """
    rescued: list[tuple[str, str]] = []

    for tag_name in ("button", "summary"):
        for el in soup.find_all(tag_name):
            try:
                if tag_name == "button" and _is_real_ui_button(el):
                    continue
                if tag_name == "summary" and _is_noise_context(el):
                    continue

                domanda = el.get_text(separator=" ", strip=True)
                if len(domanda) < _INTERACTIVE_MIN_CHARS:
                    continue

                # Cerca la risposta nei siblings successivi dello stesso container
                risposta_parts = []
                for sib in el.find_next_siblings():
                    sib_text = sib.get_text(separator="\n", strip=True)
                    if sib_text and len(sib_text) > 10:
                        risposta_parts.append(sib_text)

                risposta = "\n".join(risposta_parts).strip()
                rescued.append((domanda, risposta))

                # Rimuovi il container padre per evitare duplicati in trafilatura
                parent = el.parent
                if parent and parent.name in ("div", "section", "li", "article"):
                    parent.decompose()
                else:
                    el.decompose()

            except Exception:
                continue

    return rescued


# ── Analisi strutturale HTML ──────────────────────────────────────────────────

def _remove_boilerplate(soup) -> None:
    for tag in soup(_BOILERPLATE_TAGS):
        tag.decompose()


def _count_table_rows(html: str) -> int:
    if not _HAS_BS4:
        return 0
    soup = _BS(html, "html.parser")
    _remove_boilerplate(soup)
    return len(soup.find_all("tr"))


def _count_list_items(html: str) -> int:
    if not _HAS_BS4:
        return 0
    soup = _BS(html, "html.parser")
    _remove_boilerplate(soup)
    return len(soup.find_all("li"))


def _count_table_rows_in_text(text: str) -> int:
    if not text:
        return 0
    return sum(1 for line in text.splitlines() if "|" in line and line.strip().startswith("|"))


def _count_list_items_in_text(text: str) -> int:
    if not text:
        return 0
    return sum(1 for line in text.splitlines() if re.match(r"^\s*[-*•]\s+\S", line))


def _has_dynamic_signals(html: str) -> bool:
    if not html:
        return False
    signals = [
        r'class=["\'][^\"\']*(datatable|footable|ninja_footable|dataTable)[^\"\'"]*["\']',
        r'\bdata-src\b',
        r'\bdata-lazy\b',
        r'(?:load.more|carica.altri|next.page)',
        r'aria-expanded=["\']false["\']',
        r'(?:alpine\.js|x-show|x-if|v-if|v-show|ng-if)',
    ]
    html_lower = html.lower()
    return any(re.search(sig, html_lower) for sig in signals)


# ── Estrazione trafilatura ────────────────────────────────────────────────────

def _extract_trafilatura(html: str) -> Optional[str]:
    if not _HAS_TRAFILATURA:
        return None
    try:
        return _trafilatura.extract(
            html,
            include_comments=False,
            include_tables=True,
            no_fallback=False,
            output_format="txt",
        )
    except Exception as e:
        logger.debug(f"[HtmlExtractor] trafilatura error: {e}")
        return None


# ── API pubblica ──────────────────────────────────────────────────────────────

def extract_or_escalate(html: str, url: str = "") -> ExtractionResult:
    """
    Estrazione da HTML statico con rescue accordion/FAQ.

    Perché non convertiamo semplicemente button→<p> e basta:
    Trafilatura usa euristiche di "main content detection" che ignorano
    i <p> fuori da blocchi semantici riconosciuti (article, main, ecc.).
    Convertire button→<p> preserva i figli annidati (div interni) che
    trafilatura ignora, oppure produce ordine errato (risposta prima della
    domanda) perché trafilatura processa i nodi in base al peso del blocco.

    Approccio corretto:
    1. BS4 individua i container accordion (button/summary + siblings-risposta)
    2. Estrae manualmente la coppia (domanda, risposta) nell'ordine DOM
    3. Rimuove il container dal DOM (evita duplicati)
    4. Trafilatura processa il DOM residuo (contenuto non-accordion)
    5. Il risultato finale è: testo_trafilatura + blocchi_faq in coda
       — ma le FAQ erano già state rimosse dal DOM, quindi non ci sono
       duplicati e l'ordine D→R è garantito per ogni blocco FAQ.

    Il confronto strutturale (tabelle, liste) usa sempre l'HTML originale.
    """
    if not html:
        return ExtractionResult(text=None, needs_dynamic=True, reason="html vuoto")

    if _HAS_BS4:
        try:
            soup = _BS(html, "html.parser")

            # 1. Estrai i blocchi accordion/FAQ e rimuovili dal DOM
            accordion_blocks = _rescue_accordion_blocks(soup)
            if accordion_blocks:
                logger.debug(
                    f"[HtmlExtractor] rescued {len(accordion_blocks)} blocchi accordion — {url}"
                )

            # 2. Trafilatura sul DOM residuo (senza i container accordion)
            base_text = _extract_trafilatura(str(soup)) or ""

            # 3. Componi: testo base + blocchi FAQ (domanda\nrisposta)
            faq_parts = []
            for domanda, risposta in accordion_blocks:
                if risposta:
                    faq_parts.append(f"{domanda}\n{risposta}")
                else:
                    faq_parts.append(domanda)

            text = "\n\n".join(filter(None, [base_text] + faq_parts)).strip() or None

        except Exception as e:
            logger.debug(f"[HtmlExtractor] BS4 rescue failed: {e}, fallback a trafilatura pura")
            text = _extract_trafilatura(html)
    else:
        text = _extract_trafilatura(html)

    word_count = len(text.split()) if text else 0

    # ── Caso 1: output insufficiente ─────────────────────────────────────────
    if not text or word_count < MIN_WORDS:
        reason = f"trafilatura output insufficiente ({word_count} words)"
        logger.info(f"[HtmlExtractor] needs_dynamic=True — {reason} — {url}")
        return ExtractionResult(text=text, needs_dynamic=True, reason=reason)

    # ── Caso 2: tabelle incomplete ────────────────────────────────────────────
    html_rows = _count_table_rows(html)
    text_rows = _count_table_rows_in_text(text)
    if html_rows > 3:
        ratio = text_rows / html_rows
        if ratio < TABLE_ROW_RATIO_THRESHOLD:
            reason = (
                f"tabella incompleta: {text_rows}/{html_rows} righe estratte "
                f"(ratio={ratio:.2f} < {TABLE_ROW_RATIO_THRESHOLD})"
            )
            logger.info(f"[HtmlExtractor] needs_dynamic=True — {reason} — {url}")
            return ExtractionResult(text=text, needs_dynamic=True, reason=reason)

    # ── Caso 3: liste incomplete ──────────────────────────────────────────────
    html_items = _count_list_items(html)
    text_items = _count_list_items_in_text(text)
    if html_items > 5:
        ratio = text_items / html_items
        if ratio < LIST_ITEM_RATIO_THRESHOLD:
            reason = (
                f"lista incompleta: {text_items}/{html_items} item estratti "
                f"(ratio={ratio:.2f} < {LIST_ITEM_RATIO_THRESHOLD})"
            )
            logger.info(f"[HtmlExtractor] needs_dynamic=True — {reason} — {url}")
            return ExtractionResult(text=text, needs_dynamic=True, reason=reason)

    # ── Caso 4: segnali JS dinamici + output borderline ───────────────────────
    if _has_dynamic_signals(html) and word_count < MIN_WORDS * 2:
        reason = f"segnali JS dinamici rilevati + output borderline ({word_count} words)"
        logger.info(f"[HtmlExtractor] needs_dynamic=True — {reason} — {url}")
        return ExtractionResult(text=text, needs_dynamic=True, reason=reason)

    # ── Caso 5: link scaricabili presenti ────────────────────────────────────
    # Se la pagina contiene almeno un <a href> che punta a un file scaricabile,
    # forza crawl4ai per permettere al JS di iniettare i link inline nel DOM
    # prima della cattura markdown.
    if _HAS_BS4:
        try:
            _DOWNLOADABLE_EXTS = (
                '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
                '.zip', '.rar', '.gz', '.tar', '.7z', '.odt', '.ods',
                '.odp', '.csv',
            )
            _soup_dl = _BS(html, "html.parser")
            has_download_link = any(
                (a.get("href") or "").split("?")[0].lower().endswith(_DOWNLOADABLE_EXTS)
                for a in _soup_dl.find_all("a", href=True)
            )
            if has_download_link:
                reason = "link scaricabili rilevati — escalation per JS injection"
                logger.info(f"[HtmlExtractor] needs_dynamic=True — {reason} — {url}")
                return ExtractionResult(text=text, needs_dynamic=True, reason=reason)
        except Exception:
            pass

    # ── Tutto ok ──────────────────────────────────────────────────────────────
    logger.info(f"[HtmlExtractor] trafilatura OK ({word_count} words) — {url}")
    return ExtractionResult(text=text, needs_dynamic=False, reason=None)

--- END OF FILE: steps/step1_crawl/html_extractor.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/js_scripts.py ---

"""
steps/step1_crawl/js_scripts.py

Script JS iniettato da crawl4ai in ogni pagina prima della cattura.
Obiettivo: massimizzare il contenuto visibile espandendo menu, accordion,
tab, lazy-load, infinite scroll, ecc., rimanendo il più veloce possibile.

Step 8 (esistente): sanitizzazione attributi HTML
  - Rimuove style/class dagli span inline e altri tag decorativi puri.
    Questo risolve il caso di CMS (es. TYPO3, Joomla) che emettono span con
    font-family contenenti virgolette non escapate, rompendo il parser HTML
    e causando la perdita di interi blocchi di testo nel markdown generato.
  - Rimuove l'attributo style dai tag di blocco (p, h1-h6, div, li, td, th)
    senza toccare il tag stesso.

Step 9 (nuovo): rescue del testo nascosto in <button> e <summary>
  - Trafilatura e la maggior parte dei parser Markdown ignorano per design
    il testo dentro <button> e <summary>, trattandoli come elementi UI.
  - I CMS moderni (accordion, tab FAQ, widget collassabili) usano però questi
    tag per contenere testo informativo rilevante (es. le DOMANDE di una FAQ).
  - Soluzione: prima della cattura, i <button> e <summary> che contengono
    testo significativo (>15 char) e NON sono bottoni UI reali vengono
    convertiti in <div class="rescued-content-heading"> così il parser li
    include nel markdown risultante.
  - Criteri di esclusione (non viene convertito):
      • type="submit" / type="reset" / type="button" con form associato
      • dentro [id*="cookie"], [class*="cookie"], chat widget, gdpr, popup
      • testo < 15 caratteri (icone, "+" , "▼", ecc.)
      • già gestiti dalla logica di espansione accordion (step 2)
"""
# ho rimosso await per risolvere l'errore "Playwright execution error: Page.evaluate: SyntaxError: Invalid or unexpected token"
CRAWLER_JS_CODE = r"""
(async () => {
    const sleep = ms => new Promise(r => setTimeout(r, ms));

    // ── 0. ATTENDI IL DOM ────────────────────────────────────────────────────
    await new Promise(resolve => {
        if (document.readyState === 'complete') { resolve(); return; }
        window.addEventListener('load', resolve, { once: true });
        setTimeout(resolve, 4000);
    });

    // ── 1. INFINITE SCROLL (max 5 scroll, early-exit se altezza stabile) ────
    let lastHeight = 0;
    for (let i = 0; i < 5; i++) {
        window.scrollTo(0, document.body.scrollHeight);
        await sleep(400);
        const h = document.body.scrollHeight;
        if (h === lastHeight) break;
        lastHeight = h;
    }
    window.scrollTo(0, 0);

    // ── 2. EXPAND COLLAPSED SECTIONS ────────────────────────────────────────
    // Selettori generici che coprono Bootstrap, Foundation, Tailwind,
    // Material UI, custom accordion, <details>/<summary>, submenu nav, ecc.
    const EXPAND_SELECTORS = [
        // WAI-ARIA collapsed
        '[aria-expanded="false"]',
        // Bootstrap 4/5
        '.accordion-button.collapsed',
        '[data-bs-toggle="collapse"]',
        '[data-toggle="collapse"]',
        // Tabs (seleziona solo quelle non attive)
        '[role="tab"]:not([aria-selected="true"])',
        '[data-bs-toggle="tab"]',
        '[data-toggle="tab"]',
        // Details/Summary HTML nativo
        'details:not([open]) > summary',
        // Generici "show more / leggi di più"
        '[class*="show-more"]',
        '[class*="read-more"]',
        '[class*="expand"]',
        // Submenu nav items con figli nascosti
        'nav li.has-children > a',
        'nav li.menu-item-has-children > a',
        '.nav-item.dropdown > .nav-link',
        // Materialize / Foundation
        '.collapsible-header',
        '[data-accordion-item]',
    ];

    // Helper: salta elementi che NON vogliamo aprire (cookie banner, chat, ecc.)
    const shouldSkip = el => !!el.closest(
        '[id*="cookie"], [class*="cookie"], [id*="chat"], [class*="chat-widget"], ' +
        '[id*="gdpr"], [class*="gdpr"], [id*="popup"], [class*="popup"]'
    );

    // Prima passata: tutti i trigger visibili (non cookie/chat)
    for (const sel of EXPAND_SELECTORS) {
        document.querySelectorAll(sel).forEach(trigger => {
            try {
                if (shouldSkip(trigger)) return;
                if (trigger.tagName === 'SUMMARY') {
                    // Apre il <details> direttamente senza click (più affidabile)
                    trigger.parentElement.setAttribute('open', '');
                } else {
                    trigger.click();
                }
            } catch (_) {}
        });
    }

    await sleep(600);

    // ── 3. LAZY-LOAD IMAGES (trigger IntersectionObserver manuale) ───────────
    document.querySelectorAll('img[data-src], img[data-lazy], img[loading="lazy"]').forEach(img => {
        try {
            if (img.dataset.src)  img.src = img.dataset.src;
            if (img.dataset.lazy) img.src = img.dataset.lazy;
        } catch (_) {}
    });

    // ── 4. PAGINAZIONE TABELLE ───────────────────────────────────────────────
    // 4a. FooTable / Ninja Tables
    const footables = document.querySelectorAll(
        'table.ninja_footable, table.foo-table, table.footable'
    );
    for (const table of footables) {
        const tbody = table.querySelector('tbody');
        const tfoot = table.querySelector('tfoot');
        if (!tbody || !tfoot) continue;

        const firstNext = tfoot.querySelector('li[data-page="next"]:not(.disabled)');
        if (!firstNext) continue; // tabella a pagina unica, niente da fare

        const allRows = []; // accumulatore righe di tutte le pagine

        const MAX_PAGES = 200; // sicurezza anti-loop
        for (let page = 0; page < MAX_PAGES; page++) {
            // Cattura le righe della pagina corrente (quelle visibili nel tbody)
            tbody.querySelectorAll('tr[data-row_id]').forEach(row => {
                allRows.push(row.cloneNode(true));
            });

            // Controlla se esiste un "next" non disabilitato
            const nextLi = tfoot.querySelector('li[data-page="next"]:not(.disabled)');
            if (!nextLi) break; // siamo all'ultima pagina, usciamo

            const nextLink = nextLi.querySelector('a.footable-page-link');
            if (!nextLink) break;

            nextLink.click();
            await sleep(400); // attende il re-render AJAX di FooTable
        }

        // Sostituisce il tbody con tutte le righe accumulate
        tbody.innerHTML = '';
        allRows.forEach(row => tbody.appendChild(row));

        // Rimuove la UI di paginazione per non inquinare il markdown
        tfoot.remove();
    }

    // 4b. DataTables ──────────────────────────────────────────────────────────
    document.querySelectorAll('.dataTables_wrapper table, table.dataTable').forEach(async table => {
        const wrapper = table.closest('.dataTables_wrapper') || table.parentElement;
        const MAX_PAGES = 50;
        for (let page = 0; page < MAX_PAGES; page++) {
            const nextBtn = wrapper.querySelector(
                '.paginate_button.next:not(.disabled):not([disabled])'
            );
            if (!nextBtn) break;
            nextBtn.click();
            await sleep(400);
        }
    });

    // 4c. Paginazione generica (aria-label / data-page) ───────────────────────
    const genericNextSelectors = [
        '[data-paginate] [data-page="next"]:not(.disabled)',
        '[aria-label="Next page"]:not([disabled]):not(.disabled)',
        '[aria-label="next"]:not([disabled]):not(.disabled)',
        'button[class*="next"]:not([disabled]):not(.disabled)',
    ];
    const alreadyHandled = new Set(
        [...document.querySelectorAll('table.ninja_footable, table.foo-table, table.footable, .dataTables_wrapper')]
    );
    for (const sel of genericNextSelectors) {
        const MAX_PAGES = 30;
        for (let page = 0; page < MAX_PAGES; page++) {
            const btn = [...document.querySelectorAll(sel)].find(
                el => ![...alreadyHandled].some(handled => handled.contains(el))
            );
            if (!btn) break;
            btn.click();
            await sleep(400);
        }
    }

    // ── 5. CARICAMENTO CONTENUTI "LOAD MORE" ────────────────────────────────
    const LOAD_MORE_SELECTORS = [
        '[class*="load-more"]',
        '[class*="loadmore"]',
        '[id*="load-more"]',
        'button[class*="more"]',
    ];
    for (const sel of LOAD_MORE_SELECTORS) {
        const btn = document.querySelector(sel);
        if (btn && !shouldSkip(btn)) {
            for (let i = 0; i < 3; i++) {
                btn.click();
                await sleep(600);
            }
        }
    }

    // ── 6. TABS: ATTIVA OGNI TAB E ATTENDI IL RENDER ─────────────────────────
    const tabLists = document.querySelectorAll('[role="tablist"]');
    for (const tabList of tabLists) {
        const tabs = tabList.querySelectorAll('[role="tab"]');
        for (const tab of tabs) {
            if (shouldSkip(tab)) continue;
            try {
                tab.click();
                await sleep(300);
            } catch (_) {}
        }
    }

    // ── 7. RIMUOVI RUMORE UI ─────────────────────────────────────────────────
    // ATTENZIONE: rimuoviamo DOPO aver espanso tutto per non interferire
    // con accordion / menu che usano header/nav come trigger
    const NOISE_SELECTORS = [
        'nav[role="navigation"]',
        'nav.breadcrumb-container',  // breadcrumb (solo navigazione, no contenuto)
        'footer',
        '[role="banner"]',
        '[type="submit"]',
        '[id*="cookie"]', '[class*="cookie"]',
        '[id*="chat"]',   '[class*="chat-widget"]',
        '[class*="share-bar"]',
        '[class*="social-share"]',
        '.wp-block-social-links',
        // Pulsanti condivisione social (Twitter, LinkedIn, Facebook, …)
        '[class*="btn-share"]',
        '[class*="share-button"]',
        '[class*="btn-dropdown"][aria-expanded]',
        // Chip / tag di categorizzazione (utili per la ricerca, non per il testo)
        '[class*="chip-tag"]',
        '[class*="tags-container"]',
        // Icone decorative standalone (svg sprite use, font-awesome, ecc.)
        'svg:not(:has(text))',
        'iframe[src*="ads"]',
        'iframe[src*="doubleclick"]',
    ];
    NOISE_SELECTORS.forEach(sel => {
        document.querySelectorAll(sel).forEach(el => {
            try { el.remove(); } catch (_) {}
        });
    });

    // ── 8. SANITIZZAZIONE ATTRIBUTI INLINE ──────────────────────────────────
    // Alcuni CMS (TYPO3, Joomla, editor WYSIWYG) emettono span con attributi
    // style contenenti virgolette non escapate, es:
    //   <span style='font-family:"Times New Roman",serif'>
    // Il browser li parsa correttamente nel DOM, ma quando crawl4ai serializza
    // l'HTML per passarlo a markdownify, le virgolette rompono il parsing e
    // l'intero contenuto dello span viene perso.
    //
    // Soluzione: per i tag puramente decorativi (span, em, i, b, strong, u, s,
    // small, sub, sup, mark, cite, q) rimuoviamo gli attributi style e class
    // dal DOM *prima* della cattura. Il testo resta intatto nel DOM, solo la
    // decorazione viene rimossa — il markdown risultante è più pulito e stabile.
    //
    // Per i tag di blocco (p, li, td, th, div, heading) rimuoviamo solo style
    // (non class, che può servire a crawl4ai per identificare il contenuto).

    const INLINE_DECORATIVE_TAGS = [
        'span', 'em', 'i', 'b', 'strong', 'u', 's',
        'small', 'sub', 'sup', 'mark', 'cite', 'q',
    ];
    const BLOCK_TAGS = ['p', 'li', 'td', 'th', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'];

    INLINE_DECORATIVE_TAGS.forEach(tag => {
        document.querySelectorAll(tag).forEach(el => {
            try {
                el.removeAttribute('style');
                el.removeAttribute('class');
            } catch (_) {}
        });
    });

    BLOCK_TAGS.forEach(tag => {
        document.querySelectorAll(tag).forEach(el => {
            try {
                el.removeAttribute('style');
                // Non rimuoviamo class dai blocchi: crawl4ai può usarla per
                // identificare aree di contenuto principale vs boilerplate
            } catch (_) {}
        });
    });

    // ── 9. RESCUE TESTO IN <button> E <summary> ──────────────────────────────
    //
    // PROBLEMA: trafilatura e markdownify ignorano per design il testo dentro
    // <button> e <summary>, perché li trattano come elementi UI interattivi.
    // Tuttavia molti CMS moderni (accordion, tab FAQ, widget collassabili) li
    // usano per contenere testo informativo rilevante, ad esempio:
    //
    //   <button class="w-tabs-section-header">
    //       <div class="w-tabs-section-title">Perché si è adottato il sistema...?</div>
    //   </button>
    //
    // In questo caso la DOMANDA di una FAQ verrebbe persa completamente.
    //
    // SOLUZIONE: convertiamo in <div class="rescued-content-heading"> i button/
    // summary che soddisfano TUTTI questi criteri:
    //   1. Il testo estratto (innerText) è > MIN_TEXT_LENGTH caratteri
    //   2. Non è un bottone UI reale:
    //      - niente type="submit" / type="reset"
    //      - niente form associato (form= attribute o dentro <form>)
    //      - niente dentro cookie banner, chat widget, gdpr, popup
    //   3. Non è già stato rimosso dagli step precedenti
    //
    // La conversione è conservativa: sostituisce solo il tag esterno,
    // preservando il testo e i figli. Non tocca il DOM circostante.
    // Se il browser non supporta replaceWith, salta silenziosamente.
    //
    // RISCHIO ZERO di regressione: i siti che funzionavano prima continuano
    // a funzionare, perché i <button> UI reali sono già stati rimossi al
    // Step 7 ([type="submit"]) o non contengono testo lungo.

    const MIN_TEXT_LENGTH = 15; // caratteri minimi per considerare il testo "contenuto"

    // Contesti da escludere — stessa lista di shouldSkip più form
    const isUIButton = el => {
        // Tipo submit/reset → bottone UI
        const t = (el.getAttribute('type') || '').toLowerCase();
        if (t === 'submit' || t === 'reset') return true;
        // Dentro un <form> con altri input → probabile UI
        const form = el.closest('form');
        if (form && form.querySelector('input, select, textarea')) return true;
        // Contesti noise (cookie, chat, gdpr, popup)
        if (shouldSkip(el)) return true;
        return false;
    };

    // Selettori da rescuare: button e summary con testo significativo
    // Esclude summary già dentro <details open> che ha già il contenuto visibile
    // (ma li rescuiamo comunque perché il loro testo-domanda serve nel markdown)
    const RESCUE_TAGS = ['button', 'summary'];

    for (const tagName of RESCUE_TAGS) {
        document.querySelectorAll(tagName).forEach(el => {
            try {
                // Salta se è un bottone UI reale
                if (isUIButton(el)) return;

                // Estrai il testo visibile (innerText include i figli)
                const text = (el.innerText || el.textContent || '').trim();
                if (text.length < MIN_TEXT_LENGTH) return;

                // Crea il div sostitutivo, copiando i figli
                const div = document.createElement('div');
                div.className = 'rescued-content-heading';

                // Muovi tutti i figli nel nuovo div
                while (el.firstChild) {
                    div.appendChild(el.firstChild);
                }

                // Sostituisci l'elemento originale
                el.replaceWith(div);
            } catch (_) {}
        });
    }

    // -- 10. INLINE DOWNLOAD LINKS --
    //
    // OBIETTIVO: per ogni elemento scaricabile trovato nel DOM, inietta un
    // nodo testo inline con l'URL assoluto subito dopo il blocco di testo
    // contestuale. Questo permette al chunker (step 2) di associare
    // naturalmente il link al testo che lo descrive.
    //
    // OUTPUT nel markdown:
    //   Descrizione del servizio
    //   Modulo: https://esempio.it/downloads/file.pdf
    //   (linea vuota per aiutare il chunking)
    //
    // CASI COPERTI:
    //   A. <a href="...pdf"> statici
    //   B. <a> senza estensione ma con Content-Disposition (non rilevabile
    //      lato DOM - esclusi, gestiti da Playwright)
    //   C. <button data-href|data-url|data-file|data-link="...">
    //   D. <button> o <a> dentro un container che ha un attributo href/data-*
    //      su un antenato (pattern CMS: wrapper clickable)
    //   E. <button> senza href dove l'URL e' ricavabile da un <a> sibling
    //      nello stesso container padre (pattern: card con testo + button)

    const DOWNLOADABLE_EXTS = [
        '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
        '.zip', '.rar', '.gz', '.tar', '.7z',
        '.odt', '.ods', '.odp', '.csv',
    ];

    const isDownloadableUrl = url => {
        if (!url) return false;
        const clean = url.split('?')[0].split('#')[0].toLowerCase();
        return DOWNLOADABLE_EXTS.some(ext => clean.endsWith(ext));
    };

    // Risolve un href relativo in URL assoluto
    const toAbsolute = href => {
        try {
            return new URL(href, document.baseURI).href;
        } catch (_) {
            return null;
        }
    };

    // Estrae l'URL scaricabile da un elemento, con fallback progressivi
    const extractDownloadUrl = el => {
        // 1. href diretto
        const href = el.getAttribute('href');
        if (href && isDownloadableUrl(href)) return toAbsolute(href);

        // 2. data-href, data-url, data-file, data-link, data-src, data-download
        const dataAttrs = ['data-href', 'data-url', 'data-file',
                           'data-link', 'data-src', 'data-download'];
        for (const attr of dataAttrs) {
            const val = el.getAttribute(attr);
            if (val && isDownloadableUrl(val)) return toAbsolute(val);
        }

        // 3. Antenato con href scaricabile (wrapper clickable)
        let ancestor = el.parentElement;
        for (let i = 0; i < 4 && ancestor; i++) {
            const aHref = ancestor.getAttribute('href');
            if (aHref && isDownloadableUrl(aHref)) return toAbsolute(aHref);
            for (const attr of dataAttrs) {
                const val = ancestor.getAttribute(attr);
                if (val && isDownloadableUrl(val)) return toAbsolute(val);
            }
            ancestor = ancestor.parentElement;
        }

        // 4. <a> sibling nello stesso container (pattern: card con button)
        const parent = el.parentElement;
        if (parent) {
            const siblingA = parent.querySelector('a[href]');
            if (siblingA) {
                const sibHref = siblingA.getAttribute('href');
                if (sibHref && isDownloadableUrl(sibHref)) return toAbsolute(sibHref);
            }
        }

        return null;
    };

    // Trova il blocco di testo contestuale piu' vicino all'elemento
    // (il container padre piu' prossimo che abbia testo significativo)
    const findContextBlock = el => {
        let node = el.parentElement;
        for (let i = 0; i < 6 && node && node !== document.body; i++) {
            const text = (node.innerText || node.textContent || '').trim();
            // Blocco valido: ha testo > 20 char oltre al testo del bottone stesso
            const elText = (el.innerText || el.textContent || '').trim();
            const contextText = text.replace(elText, '').trim();
            if (contextText.length > 20) return node;
            node = node.parentElement;
        }
        return el.parentElement;
    };

    // Label da usare come prefisso - usa il testo del link/button se informativo,
    // altrimenti "Documento"
    const GENERIC_LABELS = new Set([
        'scarica', 'download', 'scarica pdf', 'download pdf',
        'apri', 'open', 'clicca qui', 'click here', 'qui', 'here',
        'pdf', 'doc', 'file', 'allegato',
    ]);

    const extractLabel = (el, fallbackFilename) => {
        const raw = (el.innerText || el.textContent || '').trim()
            .replace(/\s+/g, ' ')
            .toLowerCase();
        if (raw && raw.length > 2 && !GENERIC_LABELS.has(raw)) {
            // Capitalizza prima lettera
            return raw.charAt(0).toUpperCase() + raw.slice(1);
        }
        // Usa il nome file senza estensione come label
        if (fallbackFilename) {
            return fallbackFilename
                .replace(/[-_]/g, ' ')
                .replace(/\.[^.]+$/, '')
                .trim();
        }
        return 'Documento';
    };

    // Set per evitare di iniettare lo stesso URL piu' volte nella stessa pagina
    const injectedUrls = new Set();

    // Candidati: tutti i <a> e <button> nel DOM
    document.querySelectorAll('a, button').forEach(el => {
        try {
            // Salta elementi in contesti noise (cookie, chat, gdpr, ecc.)
            if (shouldSkip(el)) return;
            if (el.closest(
                'header, footer, nav, aside, ' +
                '[role="navigation"], [role="banner"], [role="contentinfo"], ' +
                '[id*="menu"], [id*="header"], [id*="footer"], [id*="nav"], ' +
                '[class*="menu"], [class*="header"], [class*="footer"], ' +
                '[class*="nav"], [class*="sidebar"], [class*="breadcrumb"]'
            )) return;
            // Salta elementi dentro header, footer, nav, sidebar
            if (el.closest('header, footer, nav, aside, [role="navigation"], [role="banner"], [id*="menu"], [class*="menu"], [class*="sidebar"], [class*="header"], [class*="footer"]')) return;

            const dlUrl = extractDownloadUrl(el);
            if (!dlUrl) return;
            if (injectedUrls.has(dlUrl)) {
                // URL gia' iniettato: rimuovi solo l'elemento originale
                // senza aggiungere un secondo blocco
                el.remove();
                return;
            }
            injectedUrls.add(dlUrl);

            // Estrai label e filename per il testo iniettato
            const filename = dlUrl.split('/').pop().split('?')[0];
            const label = extractLabel(el, filename);

            // Crea il nodo di testo da iniettare
            // Formato: "Label: URL\n" + paragrafo vuoto per il chunker
            const wrapper = document.createElement('p');
            wrapper.className = 'injected-download-ref';
            wrapper.textContent = `${label}: ${dlUrl}`;

            // Paragrafo vuoto per separazione chunk
            const spacer = document.createElement('p');
            spacer.className = 'injected-download-spacer';
            spacer.innerHTML = '&nbsp;';

            // Inserisci dopo il blocco contestuale
            const contextBlock = findContextBlock(el);
            contextBlock.insertAdjacentElement('afterend', spacer);
            contextBlock.insertAdjacentElement('afterend', wrapper);

            // Rimuovi l'elemento originale (bottone/link) per evitare
            // che markdownify lo trasformi in un link orfano senza contesto
            el.remove();

        } catch (_) {}
    });

})();
"""

--- END OF FILE: steps/step1_crawl/js_scripts.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/storage.py ---

import os
import json
import hashlib
from typing import Dict, Any, List, Set, Tuple, Optional
from .config import RAW_DIR
from .utils import url_to_filename


class StorageManager:
    def __init__(self, site_name: str, download_files: bool):
        self.site_name = site_name
        self.output_dir = os.path.join(RAW_DIR, self.site_name)
        self.downloads_dir = os.path.join(self.output_dir, "downloads")
        self.state_file = os.path.join(self.output_dir, "bfs_state.json")

        os.makedirs(self.output_dir, exist_ok=True)
        if download_files:
            os.makedirs(self.downloads_dir, exist_ok=True)

    def _filepath(self, url: str) -> str:
        return os.path.join(self.output_dir, url_to_filename(url) + ".md")

    def get_markdown_path(self, url: str) -> Optional[str]:
        """Ritorna il path del file markdown per un URL (esiste o no)."""
        return self._filepath(url)

    def is_page_saved(self, url: str) -> bool:
        return os.path.exists(self._filepath(url))

    def save_markdown(self, url: str, content: str):
        content_hash = hashlib.md5(content.encode()).hexdigest()
        filepath = self._filepath(url)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(f"---\nurl: {url}\nhash: {content_hash}\n---\n\n")
            f.write(content)

    # ── Resumability BFS ──────────────────────────────────────────────────────

    def save_bfs_state(self, queue: List[Tuple[str, int]], visited: Set[str]):
        state = {"queue": queue, "visited": list(visited)}
        with open(self.state_file, "w") as f:
            json.dump(state, f)

    def load_bfs_state(self) -> Optional[Dict[str, Any]]:
        if os.path.exists(self.state_file):
            with open(self.state_file, "r") as f:
                return json.load(f)
        return None

    def clear_bfs_state(self):
        if os.path.exists(self.state_file):
            os.remove(self.state_file)

--- END OF FILE: steps/step1_crawl/storage.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/test.js ---


(async () => {
    const sleep = ms => new Promise(r => setTimeout(r, ms));

    // ── 0. ATTENDI IL DOM ────────────────────────────────────────────────────
    await new Promise(resolve => {
        if (document.readyState === 'complete') { resolve(); return; }
        window.addEventListener('load', resolve, { once: true });
        setTimeout(resolve, 4000);
    });

    // ── 1. INFINITE SCROLL (max 5 scroll, early-exit se altezza stabile) ────
    let lastHeight = 0;
    for (let i = 0; i < 5; i++) {
        window.scrollTo(0, document.body.scrollHeight);
        await sleep(400);
        const h = document.body.scrollHeight;
        if (h === lastHeight) break;
        lastHeight = h;
    }
    window.scrollTo(0, 0);

    // ── 2. EXPAND COLLAPSED SECTIONS ────────────────────────────────────────
    // Selettori generici che coprono Bootstrap, Foundation, Tailwind,
    // Material UI, custom accordion, <details>/<summary>, submenu nav, ecc.
    const EXPAND_SELECTORS = [
        // WAI-ARIA collapsed
        '[aria-expanded="false"]',
        // Bootstrap 4/5
        '.accordion-button.collapsed',
        '[data-bs-toggle="collapse"]',
        '[data-toggle="collapse"]',
        // Tabs (seleziona solo quelle non attive)
        '[role="tab"]:not([aria-selected="true"])',
        '[data-bs-toggle="tab"]',
        '[data-toggle="tab"]',
        // Details/Summary HTML nativo
        'details:not([open]) > summary',
        // Generici "show more / leggi di più"
        '[class*="show-more"]',
        '[class*="read-more"]',
        '[class*="expand"]',
        // Submenu nav items con figli nascosti
        'nav li.has-children > a',
        'nav li.menu-item-has-children > a',
        '.nav-item.dropdown > .nav-link',
        // Materialize / Foundation
        '.collapsible-header',
        '[data-accordion-item]',
    ];

    // Helper: salta elementi che NON vogliamo aprire (cookie banner, chat, ecc.)
    const shouldSkip = el => !!el.closest(
        '[id*="cookie"], [class*="cookie"], [id*="chat"], [class*="chat-widget"], ' +
        '[id*="gdpr"], [class*="gdpr"], [id*="popup"], [class*="popup"]'
    );

    // Prima passata: tutti i trigger visibili (non cookie/chat)
    for (const sel of EXPAND_SELECTORS) {
        document.querySelectorAll(sel).forEach(trigger => {
            try {
                if (shouldSkip(trigger)) return;
                if (trigger.tagName === 'SUMMARY') {
                    // Apre il <details> direttamente senza click (più affidabile)
                    trigger.parentElement.setAttribute('open', '');
                } else {
                    trigger.click();
                }
            } catch (_) {}
        });
    }

    await sleep(600);

    // ── 3. LAZY-LOAD IMAGES (trigger IntersectionObserver manuale) ───────────
    document.querySelectorAll('img[data-src], img[data-lazy], img[loading="lazy"]').forEach(img => {
        try {
            if (img.dataset.src)  img.src = img.dataset.src;
            if (img.dataset.lazy) img.src = img.dataset.lazy;
        } catch (_) {}
    });

    // ── 4. PAGINAZIONE TABELLE ───────────────────────────────────────────────
    // 4a. FooTable / Ninja Tables
    const footables = document.querySelectorAll(
        'table.ninja_footable, table.foo-table, table.footable'
    );
    for (const table of footables) {
        const tbody = table.querySelector('tbody');
        const tfoot = table.querySelector('tfoot');
        if (!tbody || !tfoot) continue;

        const firstNext = tfoot.querySelector('li[data-page="next"]:not(.disabled)');
        if (!firstNext) continue; // tabella a pagina unica, niente da fare

        const allRows = []; // accumulatore righe di tutte le pagine

        const MAX_PAGES = 200; // sicurezza anti-loop
        for (let page = 0; page < MAX_PAGES; page++) {
            // Cattura le righe della pagina corrente (quelle visibili nel tbody)
            tbody.querySelectorAll('tr[data-row_id]').forEach(row => {
                allRows.push(row.cloneNode(true));
            });

            // Controlla se esiste un "next" non disabilitato
            const nextLi = tfoot.querySelector('li[data-page="next"]:not(.disabled)');
            if (!nextLi) break; // siamo all'ultima pagina, usciamo

            const nextLink = nextLi.querySelector('a.footable-page-link');
            if (!nextLink) break;

            nextLink.click();
            await sleep(400); // attende il re-render AJAX di FooTable
        }

        // Sostituisce il tbody con tutte le righe accumulate
        tbody.innerHTML = '';
        allRows.forEach(row => tbody.appendChild(row));

        // Rimuove la UI di paginazione per non inquinare il markdown
        tfoot.remove();
    }

    // 4b. DataTables ──────────────────────────────────────────────────────────
    document.querySelectorAll('.dataTables_wrapper table, table.dataTable').forEach(async table => {
        const wrapper = table.closest('.dataTables_wrapper') || table.parentElement;
        const MAX_PAGES = 50;
        for (let page = 0; page < MAX_PAGES; page++) {
            const nextBtn = wrapper.querySelector(
                '.paginate_button.next:not(.disabled):not([disabled])'
            );
            if (!nextBtn) break;
            nextBtn.click();
            await sleep(400);
        }
    });

    // 4c. Paginazione generica (aria-label / data-page) ───────────────────────
    const genericNextSelectors = [
        '[data-paginate] [data-page="next"]:not(.disabled)',
        '[aria-label="Next page"]:not([disabled]):not(.disabled)',
        '[aria-label="next"]:not([disabled]):not(.disabled)',
        'button[class*="next"]:not([disabled]):not(.disabled)',
    ];
    const alreadyHandled = new Set(
        [...document.querySelectorAll('table.ninja_footable, table.foo-table, table.footable, .dataTables_wrapper')]
    );
    for (const sel of genericNextSelectors) {
        const MAX_PAGES = 30;
        for (let page = 0; page < MAX_PAGES; page++) {
            const btn = [...document.querySelectorAll(sel)].find(
                el => ![...alreadyHandled].some(handled => handled.contains(el))
            );
            if (!btn) break;
            btn.click();
            await sleep(400);
        }
    }

    // ── 5. CARICAMENTO CONTENUTI "LOAD MORE" ────────────────────────────────
    const LOAD_MORE_SELECTORS = [
        '[class*="load-more"]',
        '[class*="loadmore"]',
        '[id*="load-more"]',
        'button[class*="more"]',
    ];
    for (const sel of LOAD_MORE_SELECTORS) {
        const btn = document.querySelector(sel);
        if (btn && !shouldSkip(btn)) {
            for (let i = 0; i < 3; i++) {
                btn.click();
                await sleep(600);
            }
        }
    }

    // ── 6. TABS: ATTIVA OGNI TAB E ATTENDI IL RENDER ─────────────────────────
    const tabLists = document.querySelectorAll('[role="tablist"]');
    for (const tabList of tabLists) {
        const tabs = tabList.querySelectorAll('[role="tab"]');
        for (const tab of tabs) {
            if (shouldSkip(tab)) continue;
            try {
                tab.click();
                await sleep(300);
            } catch (_) {}
        }
    }

    // ── 7. RIMUOVI RUMORE UI ─────────────────────────────────────────────────
    // ATTENZIONE: rimuoviamo DOPO aver espanso tutto per non interferire
    // con accordion / menu che usano header/nav come trigger
    const NOISE_SELECTORS = [
        'nav[role="navigation"]',
        'nav.breadcrumb-container',  // breadcrumb (solo navigazione, no contenuto)
        'footer',
        '[role="banner"]',
        '[type="submit"]',
        '[id*="cookie"]', '[class*="cookie"]',
        '[id*="chat"]',   '[class*="chat-widget"]',
        '[class*="share-bar"]',
        '[class*="social-share"]',
        '.wp-block-social-links',
        // Pulsanti condivisione social (Twitter, LinkedIn, Facebook, …)
        '[class*="btn-share"]',
        '[class*="share-button"]',
        '[class*="btn-dropdown"][aria-expanded]',
        // Chip / tag di categorizzazione (utili per la ricerca, non per il testo)
        '[class*="chip-tag"]',
        '[class*="tags-container"]',
        // Icone decorative standalone (svg sprite use, font-awesome, ecc.)
        'svg:not(:has(text))',
        'iframe[src*="ads"]',
        'iframe[src*="doubleclick"]',
    ];
    NOISE_SELECTORS.forEach(sel => {
        document.querySelectorAll(sel).forEach(el => {
            try { el.remove(); } catch (_) {}
        });
    });

    // ── 8. SANITIZZAZIONE ATTRIBUTI INLINE ──────────────────────────────────
    // Alcuni CMS (TYPO3, Joomla, editor WYSIWYG) emettono span con attributi
    // style contenenti virgolette non escapate, es:
    //   <span style='font-family:"Times New Roman",serif'>
    // Il browser li parsa correttamente nel DOM, ma quando crawl4ai serializza
    // l'HTML per passarlo a markdownify, le virgolette rompono il parsing e
    // l'intero contenuto dello span viene perso.
    //
    // Soluzione: per i tag puramente decorativi (span, em, i, b, strong, u, s,
    // small, sub, sup, mark, cite, q) rimuoviamo gli attributi style e class
    // dal DOM *prima* della cattura. Il testo resta intatto nel DOM, solo la
    // decorazione viene rimossa — il markdown risultante è più pulito e stabile.
    //
    // Per i tag di blocco (p, li, td, th, div, heading) rimuoviamo solo style
    // (non class, che può servire a crawl4ai per identificare il contenuto).

    const INLINE_DECORATIVE_TAGS = [
        'span', 'em', 'i', 'b', 'strong', 'u', 's',
        'small', 'sub', 'sup', 'mark', 'cite', 'q',
    ];
    const BLOCK_TAGS = ['p', 'li', 'td', 'th', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'];

    INLINE_DECORATIVE_TAGS.forEach(tag => {
        document.querySelectorAll(tag).forEach(el => {
            try {
                el.removeAttribute('style');
                el.removeAttribute('class');
            } catch (_) {}
        });
    });

    BLOCK_TAGS.forEach(tag => {
        document.querySelectorAll(tag).forEach(el => {
            try {
                el.removeAttribute('style');
                // Non rimuoviamo class dai blocchi: crawl4ai può usarla per
                // identificare aree di contenuto principale vs boilerplate
            } catch (_) {}
        });
    });

    // ── 9. RESCUE TESTO IN <button> E <summary> ──────────────────────────────
    //
    // PROBLEMA: trafilatura e markdownify ignorano per design il testo dentro
    // <button> e <summary>, perché li trattano come elementi UI interattivi.
    // Tuttavia molti CMS moderni (accordion, tab FAQ, widget collassabili) li
    // usano per contenere testo informativo rilevante, ad esempio:
    //
    //   <button class="w-tabs-section-header">
    //       <div class="w-tabs-section-title">Perché si è adottato il sistema...?</div>
    //   </button>
    //
    // In questo caso la DOMANDA di una FAQ verrebbe persa completamente.
    //
    // SOLUZIONE: convertiamo in <div class="rescued-content-heading"> i button/
    // summary che soddisfano TUTTI questi criteri:
    //   1. Il testo estratto (innerText) è > MIN_TEXT_LENGTH caratteri
    //   2. Non è un bottone UI reale:
    //      - niente type="submit" / type="reset"
    //      - niente form associato (form= attribute o dentro <form>)
    //      - niente dentro cookie banner, chat widget, gdpr, popup
    //   3. Non è già stato rimosso dagli step precedenti
    //
    // La conversione è conservativa: sostituisce solo il tag esterno,
    // preservando il testo e i figli. Non tocca il DOM circostante.
    // Se il browser non supporta replaceWith, salta silenziosamente.
    //
    // RISCHIO ZERO di regressione: i siti che funzionavano prima continuano
    // a funzionare, perché i <button> UI reali sono già stati rimossi al
    // Step 7 ([type="submit"]) o non contengono testo lungo.

    const MIN_TEXT_LENGTH = 15; // caratteri minimi per considerare il testo "contenuto"

    // Contesti da escludere — stessa lista di shouldSkip più form
    const isUIButton = el => {
        // Tipo submit/reset → bottone UI
        const t = (el.getAttribute('type') || '').toLowerCase();
        if (t === 'submit' || t === 'reset') return true;
        // Dentro un <form> con altri input → probabile UI
        const form = el.closest('form');
        if (form && form.querySelector('input, select, textarea')) return true;
        // Contesti noise (cookie, chat, gdpr, popup)
        if (shouldSkip(el)) return true;
        return false;
    };

    // Selettori da rescuare: button e summary con testo significativo
    // Esclude summary già dentro <details open> che ha già il contenuto visibile
    // (ma li rescuiamo comunque perché il loro testo-domanda serve nel markdown)
    const RESCUE_TAGS = ['button', 'summary'];

    for (const tagName of RESCUE_TAGS) {
        document.querySelectorAll(tagName).forEach(el => {
            try {
                // Salta se è un bottone UI reale
                if (isUIButton(el)) return;

                // Estrai il testo visibile (innerText include i figli)
                const text = (el.innerText || el.textContent || '').trim();
                if (text.length < MIN_TEXT_LENGTH) return;

                // Crea il div sostitutivo, copiando i figli
                const div = document.createElement('div');
                div.className = 'rescued-content-heading';

                // Muovi tutti i figli nel nuovo div
                while (el.firstChild) {
                    div.appendChild(el.firstChild);
                }

                // Sostituisci l'elemento originale
                el.replaceWith(div);
            } catch (_) {}
        });
    }

    // -- 10. INLINE DOWNLOAD LINKS --
    //
    // OBIETTIVO: per ogni elemento scaricabile trovato nel DOM, inietta un
    // nodo testo inline con l'URL assoluto subito dopo il blocco di testo
    // contestuale. Questo permette al chunker (step 2) di associare
    // naturalmente il link al testo che lo descrive.
    //
    // OUTPUT nel markdown:
    //   Descrizione del servizio
    //   Modulo: https://esempio.it/downloads/file.pdf
    //   (linea vuota per aiutare il chunking)
    //
    // CASI COPERTI:
    //   A. <a href="...pdf"> statici
    //   B. <a> senza estensione ma con Content-Disposition (non rilevabile
    //      lato DOM - esclusi, gestiti da Playwright)
    //   C. <button data-href|data-url|data-file|data-link="...">
    //   D. <button> o <a> dentro un container che ha un attributo href/data-*
    //      su un antenato (pattern CMS: wrapper clickable)
    //   E. <button> senza href dove l'URL e' ricavabile da un <a> sibling
    //      nello stesso container padre (pattern: card con testo + button)

    const DOWNLOADABLE_EXTS = [
        '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
        '.zip', '.rar', '.gz', '.tar', '.7z',
        '.odt', '.ods', '.odp', '.csv',
    ];

    const isDownloadableUrl = url => {
        if (!url) return false;
        const clean = url.split('?')[0].split('#')[0].toLowerCase();
        return DOWNLOADABLE_EXTS.some(ext => clean.endsWith(ext));
    };

    // Risolve un href relativo in URL assoluto
    const toAbsolute = href => {
        try {
            return new URL(href, document.baseURI).href;
        } catch (_) {
            return null;
        }
    };

    // Estrae l'URL scaricabile da un elemento, con fallback progressivi
    const extractDownloadUrl = el => {
        // 1. href diretto
        const href = el.getAttribute('href');
        if (href && isDownloadableUrl(href)) return toAbsolute(href);

        // 2. data-href, data-url, data-file, data-link, data-src, data-download
        const dataAttrs = ['data-href', 'data-url', 'data-file',
                           'data-link', 'data-src', 'data-download'];
        for (const attr of dataAttrs) {
            const val = el.getAttribute(attr);
            if (val && isDownloadableUrl(val)) return toAbsolute(val);
        }

        // 3. Antenato con href scaricabile (wrapper clickable)
        let ancestor = el.parentElement;
        for (let i = 0; i < 4 && ancestor; i++) {
            const aHref = ancestor.getAttribute('href');
            if (aHref && isDownloadableUrl(aHref)) return toAbsolute(aHref);
            for (const attr of dataAttrs) {
                const val = ancestor.getAttribute(attr);
                if (val && isDownloadableUrl(val)) return toAbsolute(val);
            }
            ancestor = ancestor.parentElement;
        }

        // 4. <a> sibling nello stesso container (pattern: card con button)
        const parent = el.parentElement;
        if (parent) {
            const siblingA = parent.querySelector('a[href]');
            if (siblingA) {
                const sibHref = siblingA.getAttribute('href');
                if (sibHref && isDownloadableUrl(sibHref)) return toAbsolute(sibHref);
            }
        }

        return null;
    };

    // Trova il blocco di testo contestuale piu' vicino all'elemento
    // (il container padre piu' prossimo che abbia testo significativo)
    const findContextBlock = el => {
        let node = el.parentElement;
        for (let i = 0; i < 6 && node && node !== document.body; i++) {
            const text = (node.innerText || node.textContent || '').trim();
            // Blocco valido: ha testo > 20 char oltre al testo del bottone stesso
            const elText = (el.innerText || el.textContent || '').trim();
            const contextText = text.replace(elText, '').trim();
            if (contextText.length > 20) return node;
            node = node.parentElement;
        }
        return el.parentElement;
    };

    // Label da usare come prefisso - usa il testo del link/button se informativo,
    // altrimenti "Documento"
    const GENERIC_LABELS = new Set([
        'scarica', 'download', 'scarica pdf', 'download pdf',
        'apri', 'open', 'clicca qui', 'click here', 'qui', 'here',
        'pdf', 'doc', 'file', 'allegato',
    ]);

    const extractLabel = (el, fallbackFilename) => {
        const raw = (el.innerText || el.textContent || '').trim()
            .replace(/\s+/g, ' ')
            .toLowerCase();
        if (raw && raw.length > 2 && !GENERIC_LABELS.has(raw)) {
            // Capitalizza prima lettera
            return raw.charAt(0).toUpperCase() + raw.slice(1);
        }
        // Usa il nome file senza estensione come label
        if (fallbackFilename) {
            return fallbackFilename
                .replace(/[-_]/g, ' ')
                .replace(/\.[^.]+$/, '')
                .trim();
        }
        return 'Documento';
    };

    // Set per evitare di iniettare lo stesso URL piu' volte nella stessa pagina
    const injectedUrls = new Set();

    // Candidati: tutti i <a> e <button> nel DOM
    document.querySelectorAll('a, button').forEach(el => {
        try {
            // Salta elementi in contesti noise (cookie, chat, gdpr, ecc.)
            if (shouldSkip(el)) return;
            if (el.closest(
                'header, footer, nav, aside, ' +
                '[role="navigation"], [role="banner"], [role="contentinfo"], ' +
                '[id*="menu"], [id*="header"], [id*="footer"], [id*="nav"], ' +
                '[class*="menu"], [class*="header"], [class*="footer"], ' +
                '[class*="nav"], [class*="sidebar"], [class*="breadcrumb"]'
            )) return;
            // Salta elementi dentro header, footer, nav, sidebar
            if (el.closest('header, footer, nav, aside, [role="navigation"], [role="banner"], [id*="menu"], [class*="menu"], [class*="sidebar"], [class*="header"], [class*="footer"]')) return;

            const dlUrl = extractDownloadUrl(el);
            if (!dlUrl) return;
            if (injectedUrls.has(dlUrl)) {
                // URL gia' iniettato: rimuovi solo l'elemento originale
                // senza aggiungere un secondo blocco
                el.remove();
                return;
            }
            injectedUrls.add(dlUrl);

            // Estrai label e filename per il testo iniettato
            const filename = dlUrl.split('/').pop().split('?')[0];
            const label = extractLabel(el, filename);

            // Crea il nodo di testo da iniettare
            // Formato: "Label: URL\n" + paragrafo vuoto per il chunker
            const wrapper = document.createElement('p');
            wrapper.className = 'injected-download-ref';
            wrapper.textContent = `${label}: ${dlUrl}`;

            // Paragrafo vuoto per separazione chunk
            const spacer = document.createElement('p');
            spacer.className = 'injected-download-spacer';
            spacer.innerHTML = '&nbsp;';

            // Inserisci dopo il blocco contestuale
            const contextBlock = findContextBlock(el);
            contextBlock.insertAdjacentElement('afterend', spacer);
            contextBlock.insertAdjacentElement('afterend', wrapper);

            // Rimuovi l'elemento originale (bottone/link) per evitare
            // che markdownify lo trasformi in un link orfano senza contesto
            el.remove();

        } catch (_) {}
    });

})();


--- END OF FILE: steps/step1_crawl/test.js ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/utils.py ---

# utils.py
# Utility functions for step1_crawl

def normalize_url(url):
    return url.strip().lower()

import re
from urllib.parse import urlparse, urlunparse, urlencode, parse_qs, urldefrag

def get_site_name(url: str) -> str:
    netloc = urlparse(url).netloc.replace("www.", "")
    return netloc.replace(":", "_") # Converte localhost:8000 in localhost_8000

def url_to_filename(url: str) -> str:
    # Sanitizzazione semplice dell'URL per renderlo un nome file valido
    clean = re.sub(r'[^a-zA-Z0-9]', '_', url)
    return clean[:150] # Limite lunghezza nome file

def canonicalize_url(url: str) -> str:
    """Rimuove frammenti, normalizza host e rimuove parametri di tracciamento."""
    url, _ = urldefrag(url)
    p = urlparse(url)
    
    TRACKING_PARAMS = {'utm_source', 'utm_medium', 'utm_campaign', 'utm_term',
                       'utm_content', 'fbclid', 'gclid', 'ref', 'source'}
    
    qs = {k: v for k, v in parse_qs(p.query).items() if k not in TRACKING_PARAMS}
    query = urlencode({k: v[0] for k, v in qs.items()}, quote_via=lambda s, *_: s)
    path = p.path.rstrip('/') or '/'
    
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, p.params, query, ''))

--- END OF FILE: steps/step1_crawl/utils.py ---
----------------------------------------

--- START OF FILE: utils/__init__.py ---

import re
from urllib.parse import urlparse, urlunparse, urlencode, parse_qs, urldefrag

def get_site_name(url: str) -> str:
    netloc = urlparse(url).netloc.replace("www.", "")
    return netloc.replace(":", "_") # Gestisce le porte come localhost:8000

def url_to_filename(url: str) -> str:
    clean = re.sub(r'[^a-zA-Z0-9]', '_', url)
    return clean[:150]

def canonicalize_url(url: str) -> str:
    url, _ = urldefrag(url)
    p = urlparse(url)
    TRACKING_PARAMS = {'utm_source', 'utm_medium', 'utm_campaign', 'utm_term',
                       'utm_content', 'fbclid', 'gclid', 'ref', 'source'}
    qs = {k: v for k, v in parse_qs(p.query).items() if k not in TRACKING_PARAMS}
    query = urlencode({k: v[0] for k, v in qs.items()}, quote_via=lambda s, *_: s)
    path = p.path.rstrip('/') or '/'
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, p.params, query, ''))

--- END OF FILE: utils/__init__.py ---
----------------------------------------

--- START OF FILE: utils/chunk_loader.py ---

"""
chunk_loader.py — Carica i chunk direttamente dal filesystem (cartella chunks/)
leggendo i metadati dal Frontmatter YAML.
Addio database SQLite!
"""

import os
import re
from glob import glob
from dataclasses import dataclass
from typing import List, Dict

from config import PROCESSED_DIR

@dataclass
class Document:
    """Struttura compatibile con LangChain e con lo Step 3/4"""
    page_content: str
    metadata: Dict[str, str]

class ChunkLoader:
    def __init__(self, processed_dir: str = PROCESSED_DIR):
        self.processed_dir = processed_dir
        # Regex per estrarre l'header YAML (tra i ---) e il corpo del testo
        self._yaml_pattern = re.compile(r"^---\n(.*?)\n---\n(.*)", re.DOTALL)

    def get_documents(self, site_name: str, only_unembedded: bool = False, **kwargs) -> List[Document]:
        """
        Legge tutti i file .md nella cartella chunks/ del sito e restituisce
        una lista di Documenti pronti per l'embedding.
        
        Nota: L'argomento 'only_unembedded' è accettato per retrocompatibilità 
        con lo Step 3, ma viene ignorato poiché l'architettura attuale prevede
        il riprocessamento e l'upsert di tutti i chunk ad ogni run.
        """
        chunks_dir = os.path.join(self.processed_dir, site_name, "chunks")
        if not os.path.exists(chunks_dir):
            return []

        docs = []
        md_files = glob(os.path.join(chunks_dir, "*.md"))

        for filepath in md_files:
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()

            match = self._yaml_pattern.search(content)
            if match:
                yaml_text = match.group(1)
                text_body = match.group(2).strip()

                # Parsing manuale ultra-veloce dello YAML (chiave: valore)
                metadata = {}
                for line in yaml_text.splitlines():
                    if ":" in line:
                        k, v = line.split(":", 1)
                        # Rimuove apici eventuali lasciati dal salvataggio
                        metadata[k.strip()] = v.strip().strip("'\"")

                docs.append(Document(page_content=text_body, metadata=metadata))

        # Ordina i documenti per chunk_id così l'embedding e il caricamento sono deterministici
        docs.sort(key=lambda d: d.metadata.get("chunk_id", ""))
        return docs

--- END OF FILE: utils/chunk_loader.py ---
----------------------------------------

--- START OF FILE: utils/run_chunk_dedup_only.py ---

"""
run_chunk_dedup_only.py — Utility: deduplicazione chunk su DB esistente.

Due operazioni distinte:

  1. DEDUP INTER-CHUNK (cross-file):
     Confronta chunk di documenti diversi. Se due chunk sono near-duplicate
     (Jaccard >= threshold), il secondo viene rimosso dal DB e il suo
     file .md spostato in duplicates/.

  2. PULIZIA INTRA-CHUNK (ripetizioni interne):
     Per ogni chunk, divide il testo in blocchi (paragrafi/liste) e rimuove
     i blocchi ripetuti. Il file .md originale viene copiato in duplicates/
     con suffisso .original.md; il file corrente viene sovrascritto.
     Tipicamente causato da allucinazioni LLM su PDF.

Uso (dalla root del progetto, es. rag_pipeline/):
    python utils/run_chunk_dedup_only.py --site cagliariportaaporta.it
    python utils/run_chunk_dedup_only.py --site cagliariportaaporta.it --threshold 0.72
    python utils/run_chunk_dedup_only.py --site cagliariportaaporta.it --dry-run
    python utils/run_chunk_dedup_only.py --site cagliariportaaporta.it --include-embedded

Argomenti:
    --site              Nome del sito. Obbligatorio.
    --threshold         Soglia Jaccard inter-chunk [0.0–1.0].
                        Default: CHUNK_DEDUP_THRESHOLD da config (0.72).
    --dry-run           Mostra cosa verrebbe fatto senza modificare nulla.
    --include-embedded  Processa anche chunk già embeddati (default: esclusi).
    --skip-inter        Salta la dedup inter-chunk.
    --skip-intra        Salta la pulizia intra-chunk.
    --verbose           Log DEBUG.

Output directory:
    data/processed/<site>/duplicates/
        <chunk_id>.md           — file rimossi (inter-chunk duplicati)
        <chunk_id>.original.md  — versioni originali dei chunk modificati (intra)
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import shutil
import sqlite3
import sys
from collections import defaultdict
from typing import List, Tuple

# ── Path setup ────────────────────────────────────────────────────────────────
_SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SCRIPT_DIR)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from config import CHUNK_DEDUP_THRESHOLD, PROCESSED_DIR
from pipeline_registry import PipelineRegistry
from steps.step2_extract.chunk_deduplicator import ChunkDeduplicator

# ─────────────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("chunk_dedup_tool")


# ── Costanti ──────────────────────────────────────────────────────────────────

# Soglia Jaccard per blocchi intra-chunk.
# 0.85 = solo ripetizioni quasi-esatte (safe default per allucinazioni LLM).
_INTRA_BLOCK_SIMILARITY = 0.85


# ── Helpers path ──────────────────────────────────────────────────────────────

def _chunks_dir(site_name: str) -> str:
    return os.path.join(PROCESSED_DIR, site_name, "chunks")


def _duplicates_dir(site_name: str) -> str:
    return os.path.join(PROCESSED_DIR, site_name, "duplicates")


def _chunk_filepath(site_name: str, chunk_id: str) -> str:
    safe_id = chunk_id.replace("/", "_").replace("\\", "_")
    return os.path.join(_chunks_dir(site_name), safe_id + ".md")


def _ensure_duplicates_dir(site_name: str, dry_run: bool) -> str:
    path = _duplicates_dir(site_name)
    if not dry_run:
        os.makedirs(path, exist_ok=True)
    return path


# ── Parsing file .md ──────────────────────────────────────────────────────────

def _parse_chunk_file(path: str) -> Tuple[str, str, str]:
    """
    Legge un file chunk .md e lo divide in tre parti:
        frontmatter  — blocco YAML tra i primi due "---"
        prefix       — righe [Documento: ...] fino al separatore "---"
        body         — testo informativo puro

    Struttura attesa:
        ---
        chunk_id: ...
        ...
        ---
        [Documento: ...]
        [Lingua: ...]
        [Sezione: ...]
        ---
        testo del chunk  ← body

    Returns:
        (frontmatter, prefix, body)
        In caso di errore o formato inatteso: ("", "", "")
    """
    if not os.path.exists(path):
        return "", "", ""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
    except OSError:
        return "", "", ""

    if not content.startswith("---"):
        return "", "", content.strip()

    # Fine frontmatter YAML: primo "\n---\n" dopo la riga iniziale "---"
    fm_end = content.find("\n---\n", 3)
    if fm_end == -1:
        return content, "", ""

    frontmatter = content[: fm_end + 5]   # include "\n---\n"
    rest        = content[fm_end + 5:]    # tutto dopo il frontmatter

    # Separatore prefisso/corpo: secondo "\n---\n"
    sep = rest.find("\n---\n")
    if sep == -1:
        # Nessun prefisso metadati: tutto il resto è body
        return frontmatter, "", rest.strip()

    prefix = rest[: sep + 1]              # righe [Documento: ...]
    body   = rest[sep + 5:].strip()       # testo puro

    return frontmatter, prefix, body


def _rebuild_chunk_file(frontmatter: str, prefix: str, body: str) -> str:
    """Ricostruisce il contenuto completo del file chunk."""
    if prefix:
        return f"{frontmatter}{prefix}\n---\n{body}\n"
    return f"{frontmatter}{body}\n"


# ── Pulizia intra-chunk ───────────────────────────────────────────────────────

def _split_into_blocks(text: str) -> List[str]:
    """
    Divide il testo in blocchi logici (paragrafi separati da riga vuota).
    Blocchi sotto 30 caratteri vengono ignorati.
    """
    raw = re.split(r"\n{2,}", text)
    return [b.strip() for b in raw if len(b.strip()) >= 30]


def _normalize_block(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _block_similarity(a: str, b: str) -> float:
    """Jaccard su shingle di 4 parole tra due blocchi normalizzati."""
    def shingles(t: str) -> set:
        words = t.split()
        if len(words) < 4:
            return {t}
        return {" ".join(words[i:i+4]) for i in range(len(words) - 3)}

    sa = shingles(_normalize_block(a))
    sb = shingles(_normalize_block(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _deduplicate_blocks(body: str) -> Tuple[str, int]:
    """
    Rimuove blocchi ripetuti dal corpo del chunk.

    Ogni blocco viene confrontato con tutti i blocchi già accettati.
    Se la similarità supera _INTRA_BLOCK_SIMILARITY, viene scartato.

    Returns:
        (body_pulito, n_blocchi_rimossi)
    """
    blocks = _split_into_blocks(body)
    if len(blocks) < 2:
        return body, 0

    kept: List[str] = []
    removed = 0

    for block in blocks:
        is_dup = any(
            _block_similarity(block, seen) >= _INTRA_BLOCK_SIMILARITY
            for seen in kept
        )
        if is_dup:
            removed += 1
            logger.debug(f"      blocco rimosso: {block[:80]!r}")
        else:
            kept.append(block)

    if removed == 0:
        return body, 0

    return "\n\n".join(kept), removed


# ── Operazioni su file ────────────────────────────────────────────────────────

def _copy_to_duplicates(site_name: str, chunk_id: str, suffix: str, dry_run: bool) -> None:
    src = _chunk_filepath(site_name, chunk_id)
    if not os.path.exists(src):
        return
    if dry_run:
        return
    safe_id = chunk_id.replace("/", "_").replace("\\", "_")
    dst = os.path.join(_duplicates_dir(site_name), safe_id + suffix)
    shutil.copy2(src, dst)
    logger.debug(f"    → duplicates/{safe_id}{suffix}")


# ══════════════════════════════════════════════════════════════════════════════
# STEP 1: dedup inter-chunk
# ══════════════════════════════════════════════════════════════════════════════

def run_inter_chunk_dedup(
    site_name: str,
    all_chunks: List[dict],
    deduplicator: ChunkDeduplicator,
    dry_run: bool,
) -> List[str]:
    """
    Confronta chunk di documenti diversi e rimuove i near-duplicate.
    Ritorna la lista di chunk_id da rimuovere dal DB.
    """
    logger.info("── INTER-CHUNK DEDUP ────────────────────────────────────────")

    by_file: dict[str, list[dict]] = defaultdict(list)
    for chunk in all_chunks:
        by_file[chunk["source_file"]].append(chunk)
    for lst in by_file.values():
        lst.sort(key=lambda c: c["chunk_index"])

    logger.info(f"File sorgente: {len(by_file)}")

    total_removed = 0
    total_files_affected = 0
    ids_to_remove: List[str] = []

    for source_file, chunks_list in sorted(by_file.items()):
        if len(chunks_list) < 2:
            continue

        raw_chunks: List[Tuple[str, str]] = []
        for c in chunks_list:
            _, _, body = _parse_chunk_file(_chunk_filepath(site_name, c["chunk_id"]))
            raw_chunks.append(("", body if body else c["chunk_id"]))

        _, _, removed_indices = deduplicator.deduplicate_with_indices(raw_chunks)

        if not removed_indices:
            continue

        removed_chunks = [chunks_list[i] for i in removed_indices]
        total_files_affected += 1
        total_removed += len(removed_chunks)

        logger.info(
            f"  {source_file}: {len(chunks_list)} → "
            f"{len(chunks_list) - len(removed_chunks)} (-{len(removed_chunks)} duplicati)"
        )

        for rc in removed_chunks:
            logger.debug(f"    - {rc['chunk_id']}")
            _copy_to_duplicates(site_name, rc["chunk_id"], ".md", dry_run)
            if not dry_run:
                src = _chunk_filepath(site_name, rc["chunk_id"])
                if os.path.exists(src):
                    os.remove(src)
            ids_to_remove.append(rc["chunk_id"])

    logger.info(f"Inter-chunk: {total_removed} rimossi in {total_files_affected} file")
    return ids_to_remove


# ══════════════════════════════════════════════════════════════════════════════
# STEP 2: pulizia intra-chunk
# ══════════════════════════════════════════════════════════════════════════════

def run_intra_chunk_dedup(
    site_name: str,
    all_chunks: List[dict],
    dry_run: bool,
) -> int:
    """
    Rimuove blocchi ripetuti all'interno di ogni singolo chunk.
    Copia l'originale in duplicates/<id>.original.md, riscrive il file pulito.
    Ritorna il numero di chunk modificati.
    """
    logger.info("── INTRA-CHUNK DEDUP ────────────────────────────────────────")

    modified = 0

    for chunk in all_chunks:
        chunk_id = chunk["chunk_id"]
        path = _chunk_filepath(site_name, chunk_id)

        if not os.path.exists(path):
            continue

        frontmatter, prefix, body = _parse_chunk_file(path)
        if not body:
            continue

        clean_body, n_removed = _deduplicate_blocks(body)
        if n_removed == 0:
            continue

        modified += 1
        logger.info(f"  {chunk_id}: {n_removed} blocchi rimossi")

        if not dry_run:
            # 1. Salva originale in duplicates/
            _copy_to_duplicates(site_name, chunk_id, ".original.md", dry_run=False)
            # 2. Riscrivi con il corpo pulito
            new_content = _rebuild_chunk_file(frontmatter, prefix, clean_body)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new_content)

    logger.info(f"Intra-chunk: {modified} chunk modificati")
    return modified


# ══════════════════════════════════════════════════════════════════════════════
# DB
# ══════════════════════════════════════════════════════════════════════════════

def _apply_db_removals(
    site_name: str,
    registry: PipelineRegistry,
    ids_to_remove: List[str],
    all_chunks: List[dict],
) -> None:
    if not ids_to_remove:
        return

    ids_set = set(ids_to_remove)
    conn = sqlite3.connect(registry.db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.executemany(
            "DELETE FROM chunks WHERE chunk_id = ? AND site = ?",
            [(cid, site_name) for cid in ids_to_remove],
        )
        affected_files = {c["source_file"] for c in all_chunks if c["chunk_id"] in ids_set}
        for source_file in affected_files:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM chunks WHERE source_file = ? AND site = ?",
                (source_file, site_name),
            ).fetchone()
            conn.execute(
                "UPDATE files SET chunks_count = ? WHERE filename = ? AND site = ?",
                (row["cnt"] if row else 0, source_file, site_name),
            )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        logger.error(f"Errore DB: {exc}")
        raise
    finally:
        conn.close()


# ══════════════════════════════════════════════════════════════════════════════
# Entry point
# ══════════════════════════════════════════════════════════════════════════════

def run(
    site_name: str,
    threshold: float,
    dry_run: bool,
    include_embedded: bool,
    skip_inter: bool,
    skip_intra: bool,
) -> None:
    output_dir = os.path.join(PROCESSED_DIR, site_name)
    db_path    = os.path.join(output_dir, "pipeline.db")

    if not os.path.exists(db_path):
        logger.error(f"DB non trovato: {db_path}")
        logger.error("Esegui prima lo step 2 per questo sito.")
        sys.exit(1)

    registry     = PipelineRegistry(site_name, output_dir)
    deduplicator = ChunkDeduplicator(threshold=threshold)

    all_chunks = registry.get_all_chunks()
    if not all_chunks:
        logger.info("Nessun chunk nel DB.")
        return

    logger.info(f"Sito:                       {site_name}")
    logger.info(f"Chunk nel DB:               {len(all_chunks)}")
    logger.info(f"Soglia Jaccard inter-chunk: {threshold}")
    logger.info(f"Soglia Jaccard intra-block: {_INTRA_BLOCK_SIMILARITY}")
    if dry_run:
        logger.info("Modalità: DRY-RUN (nessuna modifica)")

    if not include_embedded:
        before = len(all_chunks)
        all_chunks = [c for c in all_chunks if c["embedded"] == 0]
        excluded = before - len(all_chunks)
        if excluded:
            logger.info(
                f"Chunk embeddati esclusi:    {excluded} "
                f"(usa --include-embedded per includerli)"
            )

    if not all_chunks:
        logger.info("Nessun chunk da processare.")
        return

    _ensure_duplicates_dir(site_name, dry_run)
    logger.info("=" * 60)

    ids_to_remove: List[str] = []

    if not skip_inter:
        ids_to_remove = run_inter_chunk_dedup(
            site_name, all_chunks, deduplicator, dry_run
        )

    if not skip_intra:
        ids_remove_set = set(ids_to_remove)
        chunks_for_intra = [c for c in all_chunks if c["chunk_id"] not in ids_remove_set]
        run_intra_chunk_dedup(site_name, chunks_for_intra, dry_run)

    logger.info("=" * 60)

    if dry_run:
        logger.info("[DRY-RUN] Nessuna modifica applicata.")
        return

    _apply_db_removals(site_name, registry, ids_to_remove, all_chunks)
    logger.info(f"Chunk rimasti nel DB:  {registry.chunk_count()}")
    logger.info(f"Originali salvati in:  {_duplicates_dir(site_name)}")


# ── CLI ───────────────────────────────────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Deduplicazione chunk inter e intra su DB pipeline esistente.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--site",      required=True, metavar="NOME_SITO")
    parser.add_argument("--threshold", type=float, default=CHUNK_DEDUP_THRESHOLD,
                        metavar="FLOAT",
                        help=f"Soglia Jaccard inter-chunk (default: {CHUNK_DEDUP_THRESHOLD})")
    parser.add_argument("--dry-run",           action="store_true")
    parser.add_argument("--include-embedded",  action="store_true")
    parser.add_argument("--skip-inter",        action="store_true",
                        help="Salta dedup inter-chunk.")
    parser.add_argument("--skip-intra",        action="store_true",
                        help="Salta pulizia intra-chunk.")
    parser.add_argument("--verbose",           action="store_true")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    if not (0.0 < args.threshold < 1.0):
        logger.error(f"--threshold deve essere tra 0.0 e 1.0 (ricevuto: {args.threshold})")
        sys.exit(1)
    run(
        site_name        = args.site,
        threshold        = args.threshold,
        dry_run          = args.dry_run,
        include_embedded = args.include_embedded,
        skip_inter       = args.skip_inter,
        skip_intra       = args.skip_intra,
    )


if __name__ == "__main__":
    main()

--- END OF FILE: utils/run_chunk_dedup_only.py ---
----------------------------------------

