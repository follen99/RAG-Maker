# Project Context: gui

================================================================================
### PROJECT STRUCTURE ###
================================================================================

> Total Size: 130.14 KB | Est. Tokens: ~33,315
📁 gui/
├── 📄 config.py (0.6% | ~213t)
├── 📁 routers/ (10.8% | ~3.6k t)
│   ├── 📄 files.py (3.9% | ~1.3k t)
│   ├── 📄 pipeline.py (4.2% | ~1.4k t)
│   └── 📄 site_map.py (2.8% | ~917t)
├── 📄 run.sh (2.4% | ~793t)
├── 📄 server.py (2.2% | ~731t)
├── 📁 services/ (28.3% | ~9.4k t)
│   ├── 📄 file_manager.py (11.1% | ~3.7k t)
│   ├── 📄 runner.py (15.0% | ~5.0k t)
│   └── 📄 site_map_service.py (2.1% | ~706t)
├── 📁 static/
└── 📁 templates/ (55.7% | ~18.5k t)
    └── 📄 index.html (55.7% | ~18.5k t)


================================================================================
### FILE CONTENTS ###
================================================================================

--- START OF FILE: config.py ---

"""
gui/config.py — Configurazione centralizzata dei path per la GUI RAG Pipeline.

Tutti i moduli devono importare da qui invece di ricalcolare i path
con Path(__file__).parent.parent.
"""

import os
from pathlib import Path

# Radice del progetto (test-scraperv2/)
_GUI_DIR = Path(__file__).parent
PROJECT_ROOT = _GUI_DIR.parent

# Path alla pipeline RAG (sempre rag_pipeline, qui risiede main.py)
RAG_PIPELINE_DIR = PROJECT_ROOT / "rag_pipeline"
RAG_PIPELINE_PATH = str(RAG_PIPELINE_DIR)

# Path dati (possibile sovrascrittura via env DATA_DIR, utile in Docker o installazioni custom)
# Se non specificato, usa il formato predefinito del repository.
DATA_DIR = Path(os.getenv("DATA_DIR", RAG_PIPELINE_DIR / "data"))

# Eseguibile Python del venv
VENV_PYTHON = RAG_PIPELINE_DIR / ".venv" / "bin" / "python"
MAIN_PY = RAG_PIPELINE_DIR / "main.py"

--- END OF FILE: config.py ---
----------------------------------------

--- START OF FILE: run.sh ---

#!/usr/bin/env bash
# run.sh — Avvia la GUI RAG Pipeline
# Eseguire dalla root del progetto (test-scraperv2/) oppure da gui/
#
# Uso:
#   cd test-scraperv2
#   bash gui/run.sh
#
# Per esposizione esterna (es. cloudflare tunnel):
#   bash gui/run.sh --host 0.0.0.0

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
VENV_PYTHON="$PROJECT_ROOT/rag_pipeline/.venv/bin/python"
VENV_PIP="$PROJECT_ROOT/rag_pipeline/.venv/bin/pip"

HOST="${1:---host}"
if [ "$1" = "--host" ] && [ -n "$2" ]; then
  HOST_VAL="$2"
else
  HOST_VAL="127.0.0.1"
fi

PORT="${PORT:-8080}"

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  RAG Pipeline GUI"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Python  : $VENV_PYTHON"
echo "  Host    : $HOST_VAL:$PORT"
echo "  URL     : http://$HOST_VAL:$PORT"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# Installa dipendenze GUI se mancanti
if ! "$VENV_PYTHON" -c "import fastapi" 2>/dev/null; then
  echo "📦 Installazione dipendenze GUI..."
  "$VENV_PIP" install -r "$SCRIPT_DIR/requirements.txt" --quiet
fi

# Verifica che Playwright sia installato e i browser siano disponibili
echo "🔍 Verifica configurazione Playwright..."
if ! "$VENV_PYTHON" -c "import playwright" 2>/dev/null; then
  echo "❌ ERRORE: Playwright non è installato"
  echo "   Esegui: $VENV_PIP install playwright"
  exit 1
fi

# Verifica che i browser di Playwright siano installati
if ! "$VENV_PYTHON" -c "from playwright.sync_api import sync_playwright; p = sync_playwright(); p.start()" 2>/dev/null; then
  echo "⚠️  I browser di Playwright potrebbero non essere installati"
  echo "   Esegui: $VENV_PYTHON -m playwright install"
  echo ""
  read -p "Vuoi installare i browser ora? (s/n) " -n 1 -r
  echo
  if [[ $REPLY =~ ^[Ss]$ ]]; then
    "$VENV_PYTHON" -m playwright install
  else
    echo "❌ I browser di Playwright sono necessari per la pipeline di crawling"
    exit 1
  fi
fi

echo "✅ Configurazione Playwright verificata"
echo ""

# Verifica cartella statica richiesta da FastAPI/Starlette.
# Se manca in gui/, tenta prima di collegarla da <root>/static, altrimenti la crea.
GUI_STATIC_DIR="$SCRIPT_DIR/static"
ROOT_STATIC_DIR="$PROJECT_ROOT/static"
if [ ! -d "$GUI_STATIC_DIR" ]; then
  echo "🔍 Verifica directory statica GUI..."
  if [ -d "$ROOT_STATIC_DIR" ]; then
    echo "🩹 Creazione symlink static -> ../static"
    ln -s "$ROOT_STATIC_DIR" "$GUI_STATIC_DIR"
  else
    echo "🩹 Creazione directory statica locale: $GUI_STATIC_DIR"
    mkdir -p "$GUI_STATIC_DIR"
  fi
fi

cd "$SCRIPT_DIR"
# Usa la stessa cartella dati per la GUI e per la pipeline (allineamento con Docker)
export DATA_DIR="${DATA_DIR:-$PROJECT_ROOT/data}"
export RAG_BACKEND_HOST="127.0.0.1"
export RAG_BACKEND_PORT="5000"

exec "$VENV_PYTHON" -m uvicorn server:app \
  --host "$HOST_VAL" \
  --port "$PORT" \
  --reload \
  --reload-dir "$SCRIPT_DIR"

--- END OF FILE: run.sh ---
----------------------------------------

--- START OF FILE: server.py ---

"""
server.py — Entry point della GUI FastAPI per la pipeline RAG.

Avvio:
    ../rag_pipeline/.venv/bin/python -m uvicorn server:app --reload --port 8080

Oppure tramite run.sh nella stessa cartella.
"""

import sys
from pathlib import Path

# Assicura che i moduli locali (routers/, services/, config.py) siano importabili
sys.path.insert(0, str(Path(__file__).parent))

import httpx
from fastapi import FastAPI, Request
from fastapi import HTTPException
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from routers.pipeline import router as pipeline_router
from routers.files import router as files_router
from routers.site_map import router as site_map_router

app = FastAPI(
    title="RAG Pipeline GUI",
    description="Interfaccia web per la gestione della pipeline RAG",
    version="1.1.0",
)

_BASE = Path(__file__).parent
_STATIC_DIR = _BASE / "static"
_STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(_BASE / "templates"))

app.include_router(pipeline_router)
app.include_router(files_router)
app.include_router(site_map_router)


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def proxy_api(path: str, request: Request):
    """Proxy verso il backend RAG in esecuzione su 127.0.0.1:5000."""
    url = f"http://127.0.0.1:5000/api/{path}"
    body = await request.body()
    headers = {k: v for k, v in request.headers.items() if k.lower() not in {
        "host", "content-length", "accept-encoding", "connection", "keep-alive", "upgrade", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding"
    }}

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.request(
                request.method,
                url,
                headers=headers,
                params=request.query_params,
                content=body,
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Backend API non raggiungibile su {url}: {exc}",
        ) from exc

    excluded_headers = {"content-length", "transfer-encoding", "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "upgrade"}
    response_headers = {k: v for k, v in resp.headers.items() if k.lower() not in excluded_headers}

    return Response(content=resp.content, status_code=resp.status_code, headers=response_headers)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    # Starlette >=1.0 expects the request before the template name
    return templates.TemplateResponse(request, "index.html")


@app.get("/health")
async def health():
    return {"status": "ok"}

--- END OF FILE: server.py ---
----------------------------------------

--- START OF FILE: services/file_manager.py ---

"""
services/file_manager.py

Gestisce la lettura e lo spostamento dei file scraped nella cartella raw.
Struttura attesa:
  rag_pipeline/data/raw/<domain>/           ← file .md attivi
  rag_pipeline/data/raw/<domain>/downloads/ ← pdf/doc attivi
  rag_pipeline/data/raw/<domain>/ignored/   ← file md esclusi
  rag_pipeline/data/raw/<domain>/ignored/downloads/ ← pdf/doc esclusi
"""

import os
import shutil
import html
from pathlib import Path
from urllib.parse import urlparse
from urllib.parse import unquote
from dataclasses import dataclass, field
from typing import List, Optional


def get_site_name(url: str) -> str:
    """Replica esattamente la logica di rag_pipeline/utils/__init__.py:get_site_name."""
    netloc = urlparse(url).netloc.replace("www.", "")
    return netloc.replace(":", "_")  # Gestisce le porte come localhost:8000 → localhost_8000


@dataclass
class ScrapedFile:
    filename: str       # nome file con estensione
    rel_path: str       # path relativo alla raw dir
    abs_path: str       # path assoluto
    file_type: str      # "markdown" | "document"
    selected: bool      # True = nella cartella attiva, False = in ignored/
    size_bytes: int
    # RIMOSSO: preview non viene più caricata durante il listing
    # (era inefficiente: apriva tutti i file anche se non mostrati)


from config import DATA_DIR


def get_raw_dir(rag_pipeline_path: str, domain: str) -> str:
    # Priorità: DATA_DIR/raw/<domain> se esiste, altrimenti rag_pipeline/data/raw/<domain>.
    raw_path_from_data_dir = os.path.join(str(DATA_DIR), "raw", domain)
    if os.path.isdir(raw_path_from_data_dir):
        return raw_path_from_data_dir

    return os.path.join(rag_pipeline_path, "data", "raw", domain)


def list_files(rag_pipeline_path: str, domain: str) -> List[ScrapedFile]:
    """Ritorna tutti i file (attivi + ignorati) per il dominio dato."""
    raw_dir = get_raw_dir(rag_pipeline_path, domain)
    if not os.path.isdir(raw_dir):
        return []

    ignored_dir = os.path.join(raw_dir, "ignored")
    results: List[ScrapedFile] = []

    # File .md nella root (attivi)
    for fname in sorted(os.listdir(raw_dir)):
        fpath = os.path.join(raw_dir, fname)
        if os.path.isfile(fpath) and fname.endswith(".md"):
            results.append(_make_entry(fpath, fname, selected=True, file_type="markdown"))

    # File .md in ignored/
    if os.path.isdir(ignored_dir):
        for fname in sorted(os.listdir(ignored_dir)):
            fpath = os.path.join(ignored_dir, fname)
            if os.path.isfile(fpath) and fname.endswith(".md"):
                results.append(_make_entry(fpath, fname, selected=False, file_type="markdown"))

    # Documenti in downloads/ (attivi)
    downloads_dir = os.path.join(raw_dir, "downloads")
    if os.path.isdir(downloads_dir):
        for fname in sorted(os.listdir(downloads_dir)):
            fpath = os.path.join(downloads_dir, fname)
            if os.path.isfile(fpath) and _is_document(fname):
                results.append(_make_entry(fpath, f"downloads/{fname}", selected=True, file_type="document"))

    # Documenti ignorati: supporta sia ignored/downloads/ che downloads/ignored/
    for ignored_dl_dir in _ignored_download_dirs(raw_dir):
        if not os.path.isdir(ignored_dl_dir):
            continue
        for fname in sorted(os.listdir(ignored_dl_dir)):
            fpath = os.path.join(ignored_dl_dir, fname)
            if os.path.isfile(fpath) and _is_document(fname):
                rel_doc_path = os.path.relpath(fpath, raw_dir).replace(os.sep, "/")
                results.append(_make_entry(fpath, rel_doc_path, selected=False, file_type="document"))

    return results


def apply_selection(rag_pipeline_path: str, domain: str, selected_rel_paths: List[str]) -> dict:
    """
    Sposta i file in base alla selezione usando rel_path come identificatore univoco:
    - selected_rel_paths: lista di rel_path (es. ["file.md", "downloads/doc.pdf", "ignored/test.md"]) da mantenere attivi
    - tutti gli altri vanno in ignored/
    Ritorna un dict con contatori moved_in / moved_out.
    """
    raw_dir = get_raw_dir(rag_pipeline_path, domain)
    ignored_dir = os.path.join(raw_dir, "ignored")
    ignored_dl_dir = _preferred_ignored_download_dir(raw_dir)
    downloads_dir = os.path.join(raw_dir, "downloads")

    os.makedirs(ignored_dir, exist_ok=True)

    selected_set = set(selected_rel_paths)
    moved_out = 0
    moved_in = 0

    all_files = list_files(rag_pipeline_path, domain)

    for f in all_files:
        should_be_selected = f.rel_path in selected_set

        if f.selected and not should_be_selected:
            # File attualmente attivo deve essere ignorato
            if f.file_type == "document":
                os.makedirs(ignored_dl_dir, exist_ok=True)
                dest = os.path.join(ignored_dl_dir, os.path.basename(f.abs_path))
            else:
                dest = os.path.join(ignored_dir, os.path.basename(f.abs_path))
            shutil.move(f.abs_path, dest)
            moved_out += 1

        elif not f.selected and should_be_selected:
            # File attualmente ignorato deve essere attivato
            if f.file_type == "document":
                os.makedirs(downloads_dir, exist_ok=True)
                dest = os.path.join(downloads_dir, os.path.basename(f.abs_path))
            else:
                dest = os.path.join(raw_dir, os.path.basename(f.abs_path))
            shutil.move(f.abs_path, dest)
            moved_in += 1

    return {"moved_in": moved_in, "moved_out": moved_out}


def get_file_content(rag_pipeline_path: str, domain: str, filename: str) -> str:
    """
    Ritorna il contenuto testuale di un file .md.
    Cerca in: root attiva, ignored/, downloads/ (non usato per md ma per robustezza).
    """
    raw_dir = get_raw_dir(rag_pipeline_path, domain)
    search_dirs = [
        raw_dir,
        os.path.join(raw_dir, "ignored"),
    ]
    for base in search_dirs:
        fpath = os.path.join(base, filename)
        if os.path.isfile(fpath):
            with open(fpath, "r", encoding="utf-8", errors="replace") as fh:
                return fh.read()
    return ""


def save_file_content(rag_pipeline_path: str, domain: str, filename: str, content: str) -> bool:
    """
    Sovrascrive il contenuto di un file .md in modo atomico
    (scrivi su .tmp, poi os.replace per evitare file corrotti in caso di crash).
    Ritorna True se il file è stato trovato e salvato, False altrimenti.
    """
    raw_dir = get_raw_dir(rag_pipeline_path, domain)
    search_dirs = [
        raw_dir,
        os.path.join(raw_dir, "ignored"),
    ]
    for base in search_dirs:
        fpath = os.path.join(base, filename)
        if os.path.isfile(fpath):
            tmp_path = fpath + ".tmp"
            try:
                with open(tmp_path, "w", encoding="utf-8") as fh:
                    fh.write(content)
                os.replace(tmp_path, fpath)
            except Exception:
                # Pulisci il .tmp se qualcosa è andato storto
                try:
                    os.unlink(tmp_path)
                except Exception:
                    pass
                raise
            return True
    return False


def get_raw_file_path(rag_pipeline_path: str, domain: str, subpath: str) -> Optional[str]:
    """
    Ritorna il path assoluto di un file dato il suo subpath relativo alla raw dir
    (es. "downloads/documento.pdf" o "ignored/downloads/altro.pdf").
    Restituisce None se il file non esiste o tenta un path traversal.
    """
    raw_dir = Path(get_raw_dir(rag_pipeline_path, domain)).resolve()
    normalized_subpath = str(subpath).strip().replace("\\", "/").lstrip("/")
    if not normalized_subpath:
        return None

    candidate_subpaths = [normalized_subpath]
    if normalized_subpath.startswith("ignored/downloads/"):
        candidate_subpaths.append(normalized_subpath.replace("ignored/downloads/", "downloads/ignored/", 1))
    elif normalized_subpath.startswith("downloads/ignored/"):
        candidate_subpaths.append(normalized_subpath.replace("downloads/ignored/", "ignored/downloads/", 1))

    # Risolvi il path assoluto e verifica che sia dentro raw_dir (no traversal)
    for candidate in candidate_subpaths:
        try:
            target = (raw_dir / candidate).resolve()
            target.relative_to(raw_dir)  # lancia ValueError se fuori da raw_dir
        except (ValueError, Exception):
            continue
        if target.is_file():
            return str(target)
    return None


def delete_files(rag_pipeline_path: str, domain: str, rel_paths: List[str]) -> dict:
    """Cancella i file specificati da raw/<domain>/ (anche ignored/downloads)."""
    raw_dir = Path(get_raw_dir(rag_pipeline_path, domain)).resolve()
    report = {
        'requested_count': len(rel_paths),
        'deleted_count': 0,
        'missing_count': 0,
        'failed_count': 0,
        'deleted_rel_paths': [],
        'missing_rel_paths': [],
        'failed_items': [],
    }

    for rel_path in rel_paths:
        # Normalizziamo slash e rimuoviamo leading/trailing
        sanitized_rel = html.unescape(unquote(str(rel_path))).strip().replace('\\', '/').lstrip('/')
        if not sanitized_rel:
            report['missing_count'] += 1
            report['missing_rel_paths'].append(rel_path)
            continue

        try:
            abs_path = get_raw_file_path(rag_pipeline_path, domain, sanitized_rel)
            if abs_path is None:
                # Fallback robusto: alcuni dataset storici hanno rel_path incoerenti.
                # Proviamo una risoluzione per basename solo se il match e' univoco.
                abs_path = _resolve_delete_fallback(raw_dir, sanitized_rel)
            if abs_path is None:
                # file non esistente o path traversal
                report['missing_count'] += 1
                report['missing_rel_paths'].append(rel_path)
                continue

            p = Path(abs_path)
            if not p.is_file():
                report['missing_count'] += 1
                report['missing_rel_paths'].append(rel_path)
                continue

            p.unlink()
            report['deleted_count'] += 1
            report['deleted_rel_paths'].append(rel_path)

        except Exception as e:
            report['failed_count'] += 1
            report['failed_items'].append({'rel_path': rel_path, 'error': str(e)})

    # Pulizia best-effort cartelle vuote
    try:
        ignored_downloads = raw_dir / 'ignored' / 'downloads'
        downloads_ignored = raw_dir / 'downloads' / 'ignored'
        ignored = raw_dir / 'ignored'
        downloads = raw_dir / 'downloads'

        if ignored_downloads.exists() and ignored_downloads.is_dir() and not any(ignored_downloads.iterdir()):
            ignored_downloads.rmdir()
        if downloads_ignored.exists() and downloads_ignored.is_dir() and not any(downloads_ignored.iterdir()):
            downloads_ignored.rmdir()
        if ignored.exists() and ignored.is_dir() and not any(ignored.iterdir()):
            ignored.rmdir()
        if downloads.exists() and downloads.is_dir() and not any(downloads.iterdir()):
            downloads.rmdir()
    except Exception:
        # Non fatal
        pass

    report['failed_count'] = len(report['failed_items'])
    return report


def list_domains(rag_pipeline_path: str) -> List[str]:
    """Ritorna tutti i domini presenti in data/raw/."""
    # Manteniamo la stessa risoluzione path usata dal resto del file manager:
    # 1) DATA_DIR/raw (configurabile, default corretto per questo progetto)
    # 2) fallback legacy: rag_pipeline/data/raw
    candidates = [
        os.path.join(str(DATA_DIR), "raw"),
        os.path.join(rag_pipeline_path, "data", "raw"),
    ]

    raw_root = next((p for p in candidates if os.path.isdir(p)), None)
    if raw_root is None:
        return []

    return sorted([
        d for d in os.listdir(raw_root)
        if os.path.isdir(os.path.join(raw_root, d))
    ])


# ── helpers ───────────────────────────────────────────────────────────────────

def _is_document(fname: str) -> bool:
    return fname.lower().endswith((".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv"))


def _ignored_download_dirs(raw_dir: str) -> List[str]:
    """Possibili directory usate nel tempo per i documenti ignorati."""
    return [
        os.path.join(raw_dir, "ignored", "downloads"),
        os.path.join(raw_dir, "downloads", "ignored"),
    ]


def _preferred_ignored_download_dir(raw_dir: str) -> str:
    """Sceglie dove salvare i documenti ignorati, preservando il layout già presente."""
    legacy = os.path.join(raw_dir, "ignored", "downloads")
    alt = os.path.join(raw_dir, "downloads", "ignored")

    if os.path.isdir(alt):
        return alt
    return legacy


def _resolve_delete_fallback(raw_dir: Path, sanitized_rel: str) -> Optional[str]:
    """Risoluzione best-effort per delete quando il rel_path non corrisponde al path reale."""
    all_files = [p for p in raw_dir.rglob('*') if p.is_file()]
    rel_map = {p.relative_to(raw_dir).as_posix(): p for p in all_files}

    # Match diretto su path relativo completo
    direct = rel_map.get(sanitized_rel)
    if direct is not None:
        return str(direct)

    # Match alias di layout storico
    alt_rel = sanitized_rel
    if sanitized_rel.startswith('ignored/downloads/'):
        alt_rel = sanitized_rel.replace('ignored/downloads/', 'downloads/ignored/', 1)
    elif sanitized_rel.startswith('downloads/ignored/'):
        alt_rel = sanitized_rel.replace('downloads/ignored/', 'ignored/downloads/', 1)
    if alt_rel != sanitized_rel and alt_rel in rel_map:
        return str(rel_map[alt_rel])

    # Match su suffisso (path incompleto lato UI)
    suffix_candidates = [
        p for rel, p in rel_map.items()
        if rel.endswith('/' + sanitized_rel) or rel == sanitized_rel
    ]
    if len(suffix_candidates) == 1:
        return str(suffix_candidates[0])

    # Ultimo fallback: basename univoco
    basename = Path(sanitized_rel).name
    if not basename or basename in {".", ".."}:
        return None
    candidates = [p for p in all_files if p.name == basename]

    # Evita cancellazioni ambigue se esistono omonimi in piu' directory.
    if len(candidates) == 1:
        return str(candidates[0])
    return None


def _make_entry(abs_path: str, rel_path: str, selected: bool, file_type: str) -> ScrapedFile:
    fname = os.path.basename(abs_path)
    size = os.path.getsize(abs_path)
    return ScrapedFile(
        filename=fname,
        rel_path=rel_path,
        abs_path=abs_path,
        file_type=file_type,
        selected=selected,
        size_bytes=size,
    )

--- END OF FILE: services/file_manager.py ---
----------------------------------------

--- START OF FILE: services/runner.py ---

"""
services/runner.py

Esegue main.py come subprocess usando il venv di rag_pipeline,
streama stdout/stderr riga per riga via asyncio.
Gestisce anche l'avvio/stop in background dello step 4 (Chat).
"""

import asyncio
import http.client
import json
import os
import signal
import sys
from pathlib import Path
from typing import AsyncIterator, Optional

from config import VENV_PYTHON, MAIN_PY, RAG_PIPELINE_DIR, DATA_DIR
from services.file_manager import get_site_name

try:
    from qdrant_client import QdrantClient
    QDRANT_AVAILABLE = True
except ImportError:
    QDRANT_AVAILABLE = False

# Variabile globale per il processo chat.
# NOTA: con uvicorn --reload il modulo viene re-importato ad ogni reload,
# azzerando questo riferimento senza killare il processo figlio.
# Per questo usiamo un file PID su disco come fonte di verità.
_chat_process: Optional[asyncio.subprocess.Process] = None
_chat_server_logs: list[str] = []
_chat_log_lock = asyncio.Lock()
_CHAT_LOG_MAX = 2000


def get_python_executable() -> str:
    if VENV_PYTHON.exists():
        return str(VENV_PYTHON)
    return sys.executable


def _build_subprocess_env(extra_env: Optional[dict[str, str]] = None) -> dict[str, str]:
    """
    Costruisce un env sicuro per i subprocess della pipeline.
    Evita che librerie come crawl4ai tentino di scrivere in '/.crawl4ai'
    quando HOME non e' impostata o punta a '/'.
    """
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"

    # HOME deve essere sempre scrivibile; in container rootless spesso manca.
    home = (env.get("HOME") or "").strip()
    if not home or home == "/":
        home = str(DATA_DIR)

    home_path = Path(home)
    try:
        home_path.mkdir(parents=True, exist_ok=True)
    except Exception:
        home_path = Path("/tmp")
    env["HOME"] = str(home_path)

    # Cache directory esplicita (riduce fallback imprevedibili delle dipendenze).
    xdg_cache_home = Path(env.get("XDG_CACHE_HOME", str(home_path / ".cache")))
    try:
        xdg_cache_home.mkdir(parents=True, exist_ok=True)
    except Exception:
        xdg_cache_home = Path("/tmp") / ".cache"
        xdg_cache_home.mkdir(parents=True, exist_ok=True)
    env["XDG_CACHE_HOME"] = str(xdg_cache_home)

    # Directory dedicata crawl4ai, con fallback su /tmp.
    crawl4ai_home = Path(env.get("CRAWL4AI_HOME", str(home_path / ".crawl4ai")))
    try:
        crawl4ai_home.mkdir(parents=True, exist_ok=True)
    except Exception:
        crawl4ai_home = Path("/tmp") / ".crawl4ai"
        crawl4ai_home.mkdir(parents=True, exist_ok=True)
    env["CRAWL4AI_HOME"] = str(crawl4ai_home)

    if extra_env:
        env.update(extra_env)

    return env


def build_step1_command(
    url: str,
    single_page: bool = False,
    no_files: bool = False,
    overwrite: bool = False,
    max_depth: int = 3,
    interactive_crawl: bool = False,
) -> list[str]:
    cmd = [get_python_executable(), str(MAIN_PY), url, "--steps", "1"]
    if single_page:
        cmd.append("--single-page")
    if no_files:
        cmd.append("--no-files")
    if overwrite:
        cmd.append("--overwrite")
    if max_depth != 3:
        cmd.extend(["--max-depth", str(max_depth)])
    if interactive_crawl:
        cmd.append("--interactive-crawl")
    return cmd


def build_pipeline_command(
    url: str,
    steps: str = "2,3,4",
    no_files: bool = False,
    overwrite: bool = False,
) -> list[str]:
    cmd = [get_python_executable(), str(MAIN_PY), url, "--steps", steps]
    if no_files:
        cmd.append("--no-files")
    if overwrite:
        cmd.append("--overwrite")
    return cmd


async def stream_command(cmd: list[str]) -> AsyncIterator[str]:
    env = _build_subprocess_env()
    yield f"data: [CMD] {' '.join(cmd)}\n\n"

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=str(RAG_PIPELINE_DIR),
            env=env,
        )
        async for line in proc.stdout:
            text = line.decode("utf-8", errors="replace").rstrip()
            if text:
                yield f"data: {text}\n\n"

        await proc.wait()
        rc = proc.returncode

        if rc == 0:
            yield "data: [DONE] ✅ Completato con successo.\n\n"
        else:
            yield f"data: [ERROR] ❌ Processo terminato con codice {rc}\n\n"
        yield "data: [EXIT]\n\n"

    except Exception as e:
        yield f"data: [ERROR] Errore nell'avvio del processo: {e}\n\n"
        yield "data: [EXIT]\n\n"


async def run_discovery_only(url: str, max_depth: int = 3) -> AsyncIterator[str]:
    """
    Esegue solo la fase di discovery (Fase 1).
    Streama stdout/stderr, poi emette un evento speciale: __DISCOVERY_COMPLETE__
    alla fine per segnalare al frontend che la mappa è pronta.
    """
    cmd = build_step1_command(
        url=url,
        max_depth=max_depth,
        interactive_crawl=True,
    )
    
    env = _build_subprocess_env()
    yield f"data: [CMD] {' '.join(cmd)}\n\n"

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=str(RAG_PIPELINE_DIR),
            env=env,
        )
        async for line in proc.stdout:
            text = line.decode("utf-8", errors="replace").rstrip()
            if text:
                yield f"data: {text}\n\n"

        await proc.wait()
        rc = proc.returncode

        if rc == 0:
            yield "data: [DONE] ✅ Discovery completato.\n\n"
            # Segnale speciale per il frontend
            yield "data: __DISCOVERY_COMPLETE__\n\n"
        else:
            yield f"data: [ERROR] ❌ Discovery terminato con codice {rc}\n\n"
        yield "data: [EXIT]\n\n"

    except Exception as e:
        yield f"data: [ERROR] Errore nella discovery: {e}\n\n"
        yield "data: [EXIT]\n\n"


async def run_crawl_with_filter(
    url: str,
    selected_urls: list[str],
    no_files: bool = False,
    overwrite: bool = False,
) -> AsyncIterator[str]:
    """
    Esegue il crawl usando la selezione confermata.
    Crea un file temporaneo JSON con gli URL selezionati e lo passa
    via variabile d'ambiente CRAWL_URL_FILTER_FILE.
    """
    import tempfile
    import json
    
    # Crea file temporaneo con gli URL selezionati
    filter_data = {"urls": selected_urls}
    
    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".json",
        delete=False,
        dir="/tmp",
    ) as f:
        json.dump(filter_data, f)
        filter_file = f.name
    
    try:
        cmd = build_step1_command(
            url=url,
            no_files=no_files,
            overwrite=overwrite,
            interactive_crawl=False,
        )
        
        env = _build_subprocess_env({"CRAWL_URL_FILTER_FILE": filter_file})
        
        yield f"data: [CMD] {' '.join(cmd)}\n\n"
        yield f"data: [INFO] Usando {len(selected_urls)} URL selezionati dal filtro\n\n"

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=str(RAG_PIPELINE_DIR),
            env=env,
        )
        async for line in proc.stdout:
            text = line.decode("utf-8", errors="replace").rstrip()
            if text:
                yield f"data: {text}\n\n"

        await proc.wait()
        rc = proc.returncode

        if rc == 0:
            yield "data: [DONE] ✅ Crawl completato con successo.\n\n"
        else:
            yield f"data: [ERROR] ❌ Crawl terminato con codice {rc}\n\n"
        yield "data: [EXIT]\n\n"

    except Exception as e:
        yield f"data: [ERROR] Errore nel crawl filtrato: {e}\n\n"
        yield "data: [EXIT]\n\n"
    finally:
        # Pulisci il file temporaneo
        try:
            os.unlink(filter_file)
        except Exception:
            pass



#
# Il problema con --reload: uvicorn ricrea il modulo ad ogni modifica,
# azzerando _chat_process. Per sapere se il processo è ancora vivo usiamo
# un file PID su disco. Se esiste e il PID risponde, il server è attivo.

_PID_FILE = RAG_PIPELINE_DIR / ".chat_server.pid"
CHAT_BACKEND_HOST = "127.0.0.1"
CHAT_BACKEND_PORT = 5000
CHAT_BACKEND_STATUS_PATH = "/api/status"


# ── Preflight check: Validazione KB prima del chat ───────────────────────────────

def check_kb_preflight(url: str) -> dict:
    """
    Valida se il knowledge base è disponibile per il dominio.
    Restituisce dict con campi:
    - ok: bool
    - code: "ok" | "missing_vectorstore" | "missing_collection" | "invalid_url" | "error"
    - message: testo user-friendly
    - details: dict con diagnostica
    """
    try:
        site_name = get_site_name(url)
        if not site_name:
            return {
                "ok": False,
                "code": "invalid_url",
                "message": f"URL non valido: {url}",
                "details": {"url": url},
            }

        # Percorso vectorstore (coerente con config.DATA_DIR di pipeline e GUI)
        candidate_paths = [
            Path(DATA_DIR) / "vectorstore" / site_name,
            RAG_PIPELINE_DIR / "data" / "vectorstore" / site_name,
        ]

        vectorstore_dir = None
        for p in candidate_paths:
            if p.exists():
                vectorstore_dir = p
                break

        if vectorstore_dir is None:
            expected_paths = [str(p) for p in candidate_paths]
            return {
                "ok": False,
                "code": "missing_vectorstore",
                "message": f"Knowledge base non trovato per il dominio '{site_name}'. Esegui Step 2 → Step 3.",
                "details": {"site_name": site_name, "expected_paths": expected_paths},
            }

        # Controlla raccolta Qdrant
        if not QDRANT_AVAILABLE:
            return {
                "ok": True,  # fallback ottimista se Qdrant non è importabile
                "code": "ok",
                "message": "Knowledge base trovato (validazione Qdrant saltata)",
                "details": {"site_name": site_name},
            }

        try:
            collection_name = site_name.replace(".", "_").replace("-", "_")
            client = QdrantClient(path=str(vectorstore_dir))
            if not client.collection_exists(collection_name):
                return {
                    "ok": False,
                    "code": "missing_collection",
                    "message": f"Raccolta Qdrant '{collection_name}' non trovata. Esegui Step 3 completo.",
                    "details": {
                        "site_name": site_name,
                        "collection_name": collection_name,
                        "path": str(vectorstore_dir),
                    },
                }
        except Exception as e:
            return {
                "ok": False,
                "code": "error",
                "message": f"Errore validazione raccolta: {str(e)}",
                "details": {"site_name": site_name, "error": str(e)},
            }

        return {
            "ok": True,
            "code": "ok",
            "message": f"Knowledge base pronto per '{site_name}'",
            "details": {"site_name": site_name, "collection_name": collection_name},
        }

    except Exception as e:
        return {
            "ok": False,
            "code": "error",
            "message": f"Errore preflight: {str(e)}",
            "details": {"error": str(e)},
        }


def _write_pid(pid: int) -> None:
    _PID_FILE.write_text(str(pid))


def _read_pid() -> Optional[int]:
    try:
        return int(_PID_FILE.read_text().strip())
    except Exception:
        return None


def _clear_pid() -> None:
    try:
        _PID_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def _pid_is_alive(pid: int) -> bool:
    """Controlla se un PID è ancora in esecuzione (senza killarlo)."""
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def _append_chat_log(line: str) -> None:
    _chat_server_logs.append(line)
    if len(_chat_server_logs) > _CHAT_LOG_MAX:
        del _chat_server_logs[:-_CHAT_LOG_MAX]


async def _watch_chat_server_logs(proc: asyncio.subprocess.Process) -> None:
    if proc.stdout is None:
        return

    while True:
        line = await proc.stdout.readline()
        if not line:
            break
        text = line.decode('utf-8', errors='replace').rstrip()
        if text:
            async with _chat_log_lock:
                _append_chat_log(text)

    async with _chat_log_lock:
        _append_chat_log('[CHAT] Processo chat terminato')


def get_chat_server_pid() -> Optional[int]:
    return _read_pid()


def _probe_chat_api_sync(timeout: float = 1.0) -> tuple[bool, Optional[str]]:
    """
    Probe avanzato che valida non solo HTTP 200 ma anche il contenuto.
    Restituisce (ready, error_message).
    """
    try:
        conn = http.client.HTTPConnection(CHAT_BACKEND_HOST, CHAT_BACKEND_PORT, timeout=timeout)
        conn.request("GET", CHAT_BACKEND_STATUS_PATH)
        resp = conn.getresponse()
        body = resp.read().decode('utf-8', errors='replace')
        conn.close()
        
        if resp.status != 200:
            return False, f"HTTP {resp.status}"
        
        # Valida il JSON
        try:
            data = json.loads(body)
            # Controlla se ci sono errori significativi nel payload
            # (es. info.error da rag_pipeline/steps/step4_retrieve/api.py)
            if isinstance(data, dict):
                # Se c'è un campo 'error' di primo livello, server non è ready
                if data.get("error"):
                    return False, f"Server error: {data.get('error')}"
                # Se c'è info con errore, not ready
                if "info" in data and isinstance(data["info"], dict):
                    if data["info"].get("error"):
                        return False, f"KB error: {data['info'].get('error')}"
            return True, None
        except json.JSONDecodeError:
            # Se il JSON è malformato, il server è in startup
            return False, "Invalid JSON response"
            
    except Exception as exc:
        return False, str(exc)


async def is_chat_server_ready(timeout: float = 1.0) -> tuple[bool, Optional[str]]:
    if not is_chat_server_running():
        return False, "not_running"
    ready, error = await asyncio.to_thread(_probe_chat_api_sync, timeout)
    return ready, error


def is_chat_server_running() -> bool:
    """
    Fonte di verità: file PID su disco.
    Funziona correttamente anche dopo un reload di uvicorn.
    """
    global _chat_process
    # Se abbiamo ancora il riferimento in memoria, usiamolo
    if _chat_process is not None:
        if _chat_process.returncode is None:
            return True
        else:
            _chat_process = None
            _clear_pid()
            return False
    # Altrimenti controlliamo il file PID (caso post-reload)
    pid = _read_pid()
    if pid is None:
        return False
    if _pid_is_alive(pid):
        return True
    # PID stale: puliamo
    _clear_pid()
    return False


async def get_chat_server_logs(cursor: int = 0) -> tuple[list[str], int]:
    if cursor < 0:
        cursor = 0

    async with _chat_log_lock:
        sliced = _chat_server_logs[cursor:]
        next_cursor = cursor + len(sliced)
    return sliced, next_cursor


async def start_chat_server(url: str, ready_timeout: float = 20.0) -> dict:
    global _chat_process

    # Preflight: Valida KB
    preflight_result = check_kb_preflight(url)
    if not preflight_result["ok"]:
        return {
            "status": "preflight_failed",
            "running": False,
            "ready": False,
            "pid": None,
            "last_error": preflight_result["message"],
            "code": preflight_result["code"],
        }

    if is_chat_server_running():
        pid = get_chat_server_pid()
        ready, err = await is_chat_server_ready()
        status = "already_running_ready" if ready else "already_running_not_ready"
        return {
            "status": status,
            "running": True,
            "ready": ready,
            "pid": pid,
            "last_error": err,
        }

    # Avvia direttamente il backend FastAPI senza CLI interattiva.
    # Nel container GUI non c'è stdin attachato, quindi il CLI di RetrievalStep termina subito con EOF.
    api_module = RAG_PIPELINE_DIR / "steps" / "step4_retrieve" / "api.py"
    cmd = [
        get_python_executable(),
        str(api_module),
        url,
        "--host",
        CHAT_BACKEND_HOST,
        "--port",
        str(CHAT_BACKEND_PORT),
    ]

    async with _chat_log_lock:
        _chat_server_logs.clear()
        _append_chat_log('[CHAT] Avvio server chat con URL: ' + url)

    _chat_process = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(RAG_PIPELINE_DIR),
        env=_build_subprocess_env(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        preexec_fn=os.setsid if os.name == "posix" else None,
    )
    _write_pid(_chat_process.pid)
    asyncio.create_task(_watch_chat_server_logs(_chat_process))

    deadline = asyncio.get_running_loop().time() + ready_timeout
    last_err = None

    while asyncio.get_running_loop().time() < deadline:
        if not is_chat_server_running():
            last_err = "process_exited"
            break

        ready, err = await is_chat_server_ready(timeout=2.0)
        if ready:
            return {
                "status": "started_ready",
                "running": True,
                "ready": True,
                "pid": get_chat_server_pid(),
                "last_error": None,
            }

        last_err = err
        await asyncio.sleep(1.0)

    # Timeout o crash
    await stop_chat_server()
    return {
        "status": "startup_timeout",
        "running": False,
        "ready": False,
        "pid": None,
        "last_error": last_err or "timeout",
    }


async def stop_chat_server() -> bool:
    global _chat_process

    async with _chat_log_lock:
        _append_chat_log('[CHAT] Arresto server chat richiesto')

    # Recupera PID da memoria o da file
    pid: Optional[int] = None
    pgid: Optional[int] = None

    if _chat_process is not None and _chat_process.returncode is None:
        pid = _chat_process.pid
    else:
        pid = _read_pid()

    if pid is None or not _pid_is_alive(pid):
        _chat_process = None
        _clear_pid()
        return False

    # Killa il process group (così anche uvicorn/figli muoiono)
    if os.name == "posix":
        try:
            pgid = os.getpgid(pid)
            os.killpg(pgid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

    # Attendi la terminazione (con timeout)
    if _chat_process is not None:
        try:
            await asyncio.wait_for(_chat_process.wait(), timeout=3.0)
        except asyncio.TimeoutError:
            if os.name == "posix" and pgid:
                try:
                    os.killpg(pgid, signal.SIGKILL)
                except Exception:
                    pass
            else:
                try:
                    os.kill(pid, signal.SIGKILL)
                except Exception:
                    pass
    else:
        # Processo non in memoria: aspetta un attimo e verifica
        await asyncio.sleep(1.0)
        if _pid_is_alive(pid):
            if os.name == "posix" and pgid:
                try:
                    os.killpg(pgid, signal.SIGKILL)
                except Exception:
                    pass

    _chat_process = None
    _clear_pid()
    return True

--- END OF FILE: services/runner.py ---
----------------------------------------

--- START OF FILE: services/site_map_service.py ---

"""
gui/services/site_map_service.py

Servizio per leggere il file site_map.xml generato dalla pipeline
e convertirlo in una struttura JSON consumabile dalla GUI.
"""

import os
import xml.etree.ElementTree as ET
from typing import Optional, Dict, Any
from pathlib import Path


def _xml_to_dict(elem: ET.Element, is_root: bool = False) -> Dict[str, Any]:
    """Converte un elemento XML ricorsivamente in un dizionario."""
    if is_root:
        # Elemento root (site-map tag)
        return {
            "url": elem.get("base-url", ""),
            "depth": 0,
            "selected": True,
            "children": [
                _xml_to_dict(child, is_root=False)
                for child in elem.findall("page")
            ],
        }
    else:
        # Elemento page
        return {
            "url": elem.get("url", ""),
            "depth": int(elem.get("depth", "0")),
            "selected": elem.get("selected", "true").lower() == "true",
            "children": [
                _xml_to_dict(child, is_root=False)
                for child in elem.findall("page")
            ],
        }


def _count_nodes(node: Dict[str, Any]) -> int:
    """Conta ricorsivamente il numero di nodi (escluso il root se depth=0)."""
    count = 0 if node["depth"] == 0 else 1
    for child in node.get("children", []):
        count += _count_nodes(child)
    return count


def load_site_map_json(data_dir: str, domain: str) -> Optional[Dict[str, Any]]:
    """
    Legge site_map.xml da data/raw/<domain>/site_map.xml
    e ritorna un dict con struttura:
    {
      "base_url": "https://...",
      "generated": "2024-01-01T12:00:00",
      "root": {  # ricorsivo
        "url": "...",
        "depth": 0,
        "selected": true,
        "children": [...]
      },
      "total": 42
    }
    
    Ritorna None se il file non esiste.
    """
    site_map_path = get_site_map_path(data_dir, domain)
    if not site_map_path or not os.path.exists(site_map_path):
        return None

    try:
        tree = ET.parse(site_map_path)
        root_elem = tree.getroot()

        root_data = _xml_to_dict(root_elem, is_root=True)
        total_urls = _count_nodes(root_data)

        return {
            "base_url": root_elem.get("base-url", ""),
            "generated": root_elem.get("generated", ""),
            "root": root_data,
            "total": total_urls,
        }
    except Exception as e:
        print(f"[ERROR] Errore nel parsing di {site_map_path}: {e}")
        return None


def get_site_map_path(data_dir: str, domain: str) -> Optional[str]:
    """
    Ritorna il path del file site_map.xml se esiste.
    Path atteso: <data_dir>/raw/<domain>/site_map.xml
    """
    path = os.path.join(data_dir, "raw", domain, "site_map.xml")
    if os.path.exists(path):
        return path
    return None


--- END OF FILE: services/site_map_service.py ---
----------------------------------------

--- START OF FILE: templates/index.html ---

<!DOCTYPE html>
<html lang="it">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>RAG Pipeline</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;700&family=Syne:wght@400;600;800&display=swap" rel="stylesheet">
  <!-- marked.js per rendering markdown, DOMPurify per sanitizzazione XSS -->
  <script src="https://cdnjs.cloudflare.com/ajax/libs/marked/9.1.6/marked.min.js"></script>
  <script src="https://cdnjs.cloudflare.com/ajax/libs/dompurify/3.0.6/purify.min.js"></script>
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

    :root {
      --bg:         #0a0c0f;
      --bg-panel:   #111318;
      --bg-card:    #161a22;
      --bg-hover:   #1d2230;
      --border:     #232a38;
      --border-lit: #2e3a52;
      --text:       #c8d0e0;
      --text-dim:   #5a6478;
      --text-muted: #3a4255;
      --accent:     #3b82f6;
      --accent-dim: #1e3a5f;
      --green:      #22c55e;
      --green-dim:  #14532d;
      --amber:      #f59e0b;
      --amber-dim:  #451a03;
      --red:        #ef4444;
      --red-dim:    #450a0a;
      --mono:       'JetBrains Mono', monospace;
      --sans:       'Syne', sans-serif;
    }

    html, body { height: 100%; background: var(--bg); color: var(--text); font-family: var(--mono); font-size: 13px; line-height: 1.6; }

    .app { display: grid; grid-template-rows: 52px 1fr; height: 100vh; overflow: hidden; }

    /* Header */
    header { display: flex; align-items: center; gap: 16px; padding: 0 24px; background: var(--bg-panel); border-bottom: 1px solid var(--border); z-index: 10; }
    header .logo { font-family: var(--sans); font-size: 15px; font-weight: 800; letter-spacing: -0.02em; color: #fff; }
    header .logo span { color: var(--accent); }
    header .status-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--text-muted); transition: background 0.3s; }
    header .status-dot.running { background: var(--amber); box-shadow: 0 0 6px var(--amber); animation: pulse 1s infinite; }
    header .status-dot.done    { background: var(--green); box-shadow: 0 0 6px var(--green); }
    header .status-dot.error   { background: var(--red);   box-shadow: 0 0 6px var(--red); }
    @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:0.4} }
    header .status-label { font-size: 11px; color: var(--text-dim); }

    .main { display: grid; grid-template-columns: 340px 1fr; overflow: hidden; }

    /* Sidebar */
    .sidebar { display: flex; flex-direction: column; background: var(--bg-panel); border-right: 1px solid var(--border); overflow-y: auto; overflow-x: hidden; }
    .section { border-bottom: 1px solid var(--border); padding: 18px 20px; }
    .section-title { font-family: var(--sans); font-size: 10px; font-weight: 600; letter-spacing: 0.12em; text-transform: uppercase; color: var(--text-dim); margin-bottom: 14px; }

    /* Form */
    label { display: block; font-size: 11px; color: var(--text-dim); margin-bottom: 5px; }
    input[type="text"], input[type="number"], select { width: 100%; background: var(--bg-card); border: 1px solid var(--border); border-radius: 4px; color: var(--text); font-family: var(--mono); font-size: 12px; padding: 8px 10px; outline: none; transition: border-color 0.2s; margin-bottom: 12px; }
    input[type="text"]:focus, input[type="number"]:focus { border-color: var(--accent); }
    .toggle-row { display: flex; align-items: center; justify-content: space-between; padding: 6px 0; color: var(--text); font-size: 12px; cursor: pointer; }
    .toggle-row:hover { color: #fff; }
    .toggle { position: relative; width: 36px; height: 20px; flex-shrink: 0; }
    .toggle input { opacity: 0; width: 0; height: 0; }
    .toggle-track { position: absolute; inset: 0; background: var(--bg-card); border: 1px solid var(--border); border-radius: 20px; transition: all 0.2s; cursor: pointer; }
    .toggle-track::after { content: ''; position: absolute; left: 3px; top: 50%; transform: translateY(-50%); width: 12px; height: 12px; border-radius: 50%; background: var(--text-muted); transition: all 0.2s; }
    .toggle input:checked + .toggle-track { background: var(--accent-dim); border-color: var(--accent); }
    .toggle input:checked + .toggle-track::after { left: calc(100% - 15px); background: var(--accent); }

    /* Command preview */
    .cmd-preview { background: var(--bg); border: 1px solid var(--border); border-radius: 4px; padding: 10px 12px; font-size: 11px; color: var(--accent); word-break: break-all; margin-bottom: 14px; min-height: 40px; line-height: 1.8; }
    .cmd-preview .cmd-arg  { color: var(--amber); }
    .cmd-preview .cmd-flag { color: var(--green); }

    /* Buttons */
    .btn { display: flex; align-items: center; justify-content: center; gap: 7px; width: 100%; padding: 9px 16px; border: 1px solid var(--border); border-radius: 4px; font-family: var(--mono); font-size: 12px; font-weight: 500; cursor: pointer; transition: all 0.15s; text-align: center; background: var(--bg-card); color: var(--text); margin-bottom: 8px; }
    .btn:hover { border-color: var(--border-lit); background: var(--bg-hover); color: #fff; }
    .btn:disabled { opacity: 0.4; cursor: not-allowed; }
    .btn-primary { background: var(--accent-dim); border-color: var(--accent); color: #93c5fd; }
    .btn-primary:hover { background: #1e40af; color: #fff; }
    .btn-green { background: var(--green-dim); border-color: var(--green); color: #86efac; }
    .btn-green:hover { background: #166534; color: #fff; }
    .btn-danger { background: var(--red-dim); border-color: var(--red); color: #fecaca; }
    .btn-danger:hover { background: #761b18; color: #fff; }
    .btn-sm { padding: 5px 10px; font-size: 11px; margin-bottom: 0; width: auto; }

    /* Content / tabs */
    .content { display: flex; flex-direction: column; overflow: hidden; }
    .tab-bar { display: flex; border-bottom: 1px solid var(--border); background: var(--bg-panel); padding: 0 20px; gap: 2px; flex-shrink: 0; }
    .tab { padding: 12px 16px; font-size: 11px; color: var(--text-dim); cursor: pointer; border-bottom: 2px solid transparent; transition: all 0.2s; white-space: nowrap; }
    .tab:hover { color: var(--text); }
    .tab.active { color: var(--accent); border-bottom-color: var(--accent); }
    .tab-content { flex: 1; overflow: hidden; display: none; }
    .tab-content.active { display: flex; flex-direction: column; }

    /* Log */
    .log-panel { flex: 1; overflow-y: auto; padding: 16px 20px; background: var(--bg); }
    .log-line { display: block; padding: 1px 0; font-size: 12px; line-height: 1.7; white-space: pre-wrap; word-break: break-all; }
    .log-line.info    { color: var(--text); }
    .log-line.cmd     { color: var(--accent); font-weight: 700; margin-bottom: 8px; }
    .log-line.done    { color: var(--green);  font-weight: 700; margin-top: 8px; }
    .log-line.error   { color: var(--red);    font-weight: 700; }
    .log-line.warning { color: var(--amber); }
    .log-toolbar { display: flex; align-items: center; gap: 10px; padding: 8px 20px; border-bottom: 1px solid var(--border); background: var(--bg-panel); flex-shrink: 0; }
    .log-toolbar .label { font-size: 11px; color: var(--text-dim); flex: 1; }

    /* Files */
    .files-panel { flex: 1; display: flex; flex-direction: column; overflow: hidden; }
    .files-toolbar { display: flex; align-items: center; gap: 10px; padding: 10px 20px; border-bottom: 1px solid var(--border); background: var(--bg-panel); flex-shrink: 0; flex-wrap: wrap; }
    .files-toolbar .count { font-size: 11px; color: var(--text-dim); flex: 1; }
    .files-search { flex: 1; min-width: 180px; background: var(--bg-card); border: 1px solid var(--border); border-radius: 4px; color: var(--text); font-family: var(--mono); font-size: 11px; padding: 5px 10px; outline: none; }
    .files-search:focus { border-color: var(--accent); }
    .files-list { flex: 1; overflow-y: auto; }
    .file-group-header { padding: 8px 20px; font-size: 10px; font-weight: 600; letter-spacing: 0.1em; text-transform: uppercase; color: var(--text-muted); background: var(--bg-panel); border-bottom: 1px solid var(--border); position: sticky; top: 0; z-index: 1; }
    .file-item { display: flex; align-items: center; gap: 12px; padding: 9px 20px; border-bottom: 1px solid var(--border); transition: background 0.12s; }
    .file-item:hover { background: var(--bg-hover); }
    .file-item.ignored { opacity: 0.5; }
    .file-item.delete-marked { background: rgba(239, 68, 68, 0.16); border-color: rgba(239, 68, 68, 0.35); }
    .file-item.ignored .file-name { text-decoration: line-through; color: var(--text-dim); }
    .file-checkbox { width: 15px; height: 15px; accent-color: var(--accent); cursor: pointer; flex-shrink: 0; }
    .file-icon { font-size: 14px; flex-shrink: 0; line-height: 1; }
    .file-name { flex: 1; font-size: 12px; word-break: break-all; }
    .file-size { font-size: 10px; color: var(--text-muted); flex-shrink: 0; }
    .file-badge { font-size: 9px; padding: 2px 6px; border-radius: 3px; flex-shrink: 0; }
    .badge-ignored { background: var(--red-dim);   color: var(--red); }
    .badge-active  { background: var(--green-dim); color: var(--green); }
    .badge-pdf     { background: var(--amber-dim); color: var(--amber); }
    .file-actions { display: inline-flex; gap: 6px; flex-shrink: 0; align-items: center; }
    .file-action-btn,
    .file-delete-toggle {
      position: relative;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 24px;
      height: 24px;
      border: 1px solid var(--border);
      border-radius: 4px;
      background: var(--bg-card);
      color: var(--text-dim);
      cursor: pointer;
      font-family: var(--mono);
      font-size: 12px;
      line-height: 1;
      padding: 0;
      transition: all 0.15s;
      flex-shrink: 0;
      margin-bottom: 0;
    }
    .file-action-icon,
    .file-delete-toggle .delete-icon {
      display: inline-flex;
      width: 100%;
      height: 100%;
      align-items: center;
      justify-content: center;
      line-height: 1;
      transform: translateY(1px);
      pointer-events: none;
    }
    .file-action-btn:hover,
    .file-delete-toggle:hover { border-color: var(--accent); color: var(--accent); }
    .file-delete-toggle input { position: absolute; opacity: 0; width: 100%; height: 100%; margin: 0; cursor: pointer; }
    .file-delete-toggle .delete-icon { font-size: 12px; color: inherit; transition: color 0.2s, transform 0.2s; }
    .file-delete-toggle.checked { border-color: var(--red); background: rgba(239, 68, 68, 0.2); }
    .file-delete-toggle.checked .delete-icon { color: var(--red); transform: scale(1.1); }
    .select-all-row { display: flex; align-items: center; gap: 8px; padding: 8px 20px; border-bottom: 1px solid var(--border); font-size: 11px; color: var(--text-dim); background: var(--bg-panel); }

    /* Running State */
    .btn.running { opacity: 0.6; cursor: not-allowed; }
    .btn.running:hover { background: var(--bg-card); border-color: var(--border); }

    /* Modal */
    .modal-overlay { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.7); z-index: 100; align-items: center; justify-content: center; }
    .modal-overlay.open { display: flex; }
    .modal { background: var(--bg-panel); border: 1px solid var(--border-lit); border-radius: 6px; width: 900px; max-width: 96vw; height: 85vh; display: flex; flex-direction: column; overflow: hidden; }
    .modal-header { display: flex; align-items: center; gap: 10px; padding: 14px 20px; border-bottom: 1px solid var(--border); flex-shrink: 0; }
    .modal-title { font-family: var(--sans); font-size: 14px; font-weight: 600; flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .modal-header-actions { display: flex; gap: 6px; flex-shrink: 0; align-items: center; }
    .modal-close { background: none; border: none; color: var(--text-dim); cursor: pointer; font-size: 18px; flex-shrink: 0; }
    .modal-close:hover { color: var(--text); }
    .modal-body { flex: 1; overflow: hidden; display: flex; flex-direction: column; }

    /* Markdown rendered */
    .modal-md-rendered { overflow-y: auto; padding: 20px 28px; flex: 1; }
    .modal-md-rendered h1 { font-family: var(--sans); color: #fff; font-size: 20px; margin: 1.2em 0 0.5em; }
    .modal-md-rendered h2 { font-family: var(--sans); color: #e2e8f0; font-size: 16px; border-bottom: 1px solid var(--border); padding-bottom: 6px; margin: 1.1em 0 0.5em; }
    .modal-md-rendered h3 { font-family: var(--sans); color: var(--accent); font-size: 13px; margin: 1em 0 0.4em; }
    .modal-md-rendered p  { margin-bottom: 0.8em; font-size: 13px; line-height: 1.8; }
    .modal-md-rendered a  { color: var(--accent); }
    .modal-md-rendered code { background: var(--bg-card); border: 1px solid var(--border); border-radius: 3px; padding: 1px 5px; font-family: var(--mono); font-size: 11px; }
    .modal-md-rendered pre  { background: var(--bg); border: 1px solid var(--border); border-radius: 4px; padding: 12px; overflow-x: auto; margin-bottom: 0.8em; }
    .modal-md-rendered pre code { background: none; border: none; padding: 0; }
    .modal-md-rendered ul, .modal-md-rendered ol { margin: 0.5em 0 0.8em 1.4em; }
    .modal-md-rendered li { margin-bottom: 0.3em; font-size: 13px; line-height: 1.7; }
    .modal-md-rendered blockquote { border-left: 3px solid var(--accent); margin: 0.8em 0; padding: 6px 14px; color: var(--text-dim); }
    .modal-md-rendered table { border-collapse: collapse; width: 100%; margin-bottom: 0.8em; font-size: 12px; }
    .modal-md-rendered th, .modal-md-rendered td { border: 1px solid var(--border); padding: 6px 10px; }
    .modal-md-rendered th { background: var(--bg-card); }
    .modal-md-rendered hr { border: none; border-top: 1px solid var(--border); margin: 1em 0; }

    /* Markdown editor */
    .modal-md-editor { flex: 1; display: flex; flex-direction: column; overflow: hidden; }
    .modal-md-editor textarea { flex: 1; background: var(--bg); border: none; border-top: 1px solid var(--border); color: var(--text); font-family: var(--mono); font-size: 12px; line-height: 1.7; padding: 16px 20px; resize: none; outline: none; }
    .editor-status { font-size: 10px; color: var(--text-dim); padding: 4px 20px; background: var(--bg-panel); border-top: 1px solid var(--border); height: 24px; flex-shrink: 0; }

    /* PDF viewer */
    .modal-pdf-viewer { flex: 1; background: #222; overflow: hidden; }
    .modal-pdf-viewer iframe { width: 100%; height: 100%; border: none; }

    /* Modal mode toggle buttons */
    .modal-mode-btn { background: var(--bg-card); border: 1px solid var(--border); border-radius: 3px; color: var(--text-dim); font-size: 10px; padding: 3px 9px; cursor: pointer; font-family: var(--mono); transition: all 0.15s; text-decoration: none; display: inline-flex; align-items: center; }
    .modal-mode-btn:hover { border-color: var(--border-lit); color: var(--text); }
    .modal-mode-btn.active { background: var(--accent-dim); border-color: var(--accent); color: #93c5fd; }
    .modal-mode-btn.save { border-color: var(--green); color: var(--green); }
    .modal-mode-btn.save:hover { background: var(--green-dim); }

    /* Chat */
    .chat-container { display: flex; flex-direction: column; height: 100%; overflow: hidden; background: var(--bg); }
    .chat-messages { flex: 1; overflow-y: auto; padding: 20px; display: flex; flex-direction: column; gap: 16px; scroll-behavior: smooth; }
    .chat-msg-wrapper { display: flex; width: 100%; }
    .chat-msg-wrapper.user { justify-content: flex-end; }
    .chat-msg-wrapper.bot  { justify-content: flex-start; }
    .chat-bubble { max-width: 75%; padding: 12px 16px; border-radius: 8px; font-size: 13px; line-height: 1.6; word-wrap: break-word; font-family: var(--sans); }
    .chat-msg-wrapper.user .chat-bubble { background: var(--accent-dim); border: 1px solid var(--accent); color: #fff; border-bottom-right-radius: 2px; }
    .chat-msg-wrapper.bot  .chat-bubble { background: var(--bg-card); border: 1px solid var(--border); color: var(--text); border-bottom-left-radius: 2px; }
    .chat-bubble p { margin: 0 0 0.6em; }
    .chat-bubble ul, .chat-bubble ol { margin: 0.5em 0 0.8em 1.1em; }
    .chat-bubble li { margin-bottom: 0.3em; }
    .chat-bubble pre { background: var(--bg); border: 1px solid var(--border); border-radius: 4px; padding: 10px; overflow-x: auto; margin: 0.5em 0; }
    .chat-bubble code { background: var(--bg-panel); border: 1px solid var(--border); border-radius: 3px; padding: 1px 4px; font-family: var(--mono); font-size: 12px; }
    .chat-bubble blockquote { border-left: 3px solid var(--accent); margin: 0.8em 0; padding: 6px 14px; color: var(--text-dim); }
    .chat-bubble table { border-collapse: collapse; width: 100%; margin: 0.5em 0; }
    .chat-bubble th, .chat-bubble td { border: 1px solid var(--border); padding: 6px 8px; }
    .chat-bubble img { max-width: 100%; height: auto; }
    .chat-sources { margin-top: 10px; padding-top: 10px; border-top: 1px dashed var(--border-lit); font-size: 10px; font-family: var(--mono); color: var(--text-dim); }
    .chat-source-item { display: inline-block; background: var(--bg-panel); border: 1px solid var(--border); padding: 2px 6px; border-radius: 4px; margin: 2px 4px 2px 0; }
    .chat-input-area { display: flex; gap: 10px; padding: 16px 20px; background: var(--bg-panel); border-top: 1px solid var(--border); }
    .chat-input-area input { margin-bottom: 0; flex: 1; border-radius: 20px; padding: 10px 16px; }
    .chat-input-area button { margin-bottom: 0; width: auto; border-radius: 20px; padding: 0 20px; }
    .typing-indicator { display: flex; gap: 4px; padding: 4px 0; }
    .typing-indicator span { width: 6px; height: 6px; background: var(--text-dim); border-radius: 50%; animation: bounce 1.4s infinite ease-in-out both; }
    .typing-indicator span:nth-child(1) { animation-delay: -0.32s; }
    .typing-indicator span:nth-child(2) { animation-delay: -0.16s; }
    @keyframes bounce { 0%,80%,100%{transform:scale(0)} 40%{transform:scale(1)} }

    /* Site map */
    .site-map-panel { display: flex; flex-direction: column; height: 100%; overflow: hidden; background: var(--bg); }
    .site-map-toolbar { display: flex; gap: 10px; align-items: center; padding: 12px 16px; background: var(--bg-panel); border-bottom: 1px solid var(--border); flex-wrap: wrap; flex-shrink: 0; }
    .site-map-toolbar .count { font-size: 11px; color: var(--text-dim); margin-left: auto; }
    #site-map-canvas { flex: 1; background: var(--bg); cursor: grab; }

    /* Misc */
    ::-webkit-scrollbar { width: 5px; height: 5px; }
    ::-webkit-scrollbar-track { background: transparent; }
    ::-webkit-scrollbar-thumb { background: var(--border-lit); border-radius: 3px; }
    .empty-state { display: flex; flex-direction: column; align-items: center; justify-content: center; height: 100%; color: var(--text-muted); gap: 10px; }
    .empty-state .icon { font-size: 32px; }
    .empty-state .msg  { font-size: 12px; }
    .domain-display { font-size: 11px; color: var(--accent); background: var(--accent-dim); padding: 3px 8px; border-radius: 3px; display: inline-block; margin-bottom: 12px; word-break: break-all; }
    .spinner { display: inline-block; width: 12px; height: 12px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.6s linear infinite; }
    @keyframes spin { to { transform: rotate(360deg); } }
  </style>
</head>
<body>
<div class="app">

  <header>
    <div class="logo">RAG<span>Pipeline</span></div>
    <div class="status-dot" id="statusDot"></div>
    <div class="status-label" id="statusLabel">inattivo</div>
  </header>

  <div class="main">
    <aside class="sidebar">
      <div class="section">
        <div class="section-title">Sito target</div>
        <label>URL del sito</label>
        <input type="text" id="urlInput" placeholder="https://example.com/pagina" oninput="updateAll()">
        <div id="domainDisplay" class="domain-display" style="display:none"></div>
        <div class="toggle-row" onclick="toggleCheck('singlePage')">
          <span>Singola pagina <code style="font-size:10px;color:var(--text-dim)">--single-page</code></span>
          <label class="toggle" onclick="event.stopPropagation()"><input type="checkbox" id="singlePage" onchange="updateAll()"><span class="toggle-track"></span></label>
        </div>
        <div class="toggle-row" onclick="toggleCheck('noFiles')">
          <span>No downloads <code style="font-size:10px;color:var(--text-dim)">--no-files</code></span>
          <label class="toggle" onclick="event.stopPropagation()"><input type="checkbox" id="noFiles" onchange="updateAll()"><span class="toggle-track"></span></label>
        </div>
        <div class="toggle-row" onclick="toggleCheck('overwrite')">
          <span>Sovrascrivi esistenti <code style="font-size:10px;color:var(--text-dim)">--overwrite</code></span>
          <label class="toggle" onclick="event.stopPropagation()"><input type="checkbox" id="overwrite" onchange="updateAll()"><span class="toggle-track"></span></label>
        </div>
        <div class="toggle-row" onclick="toggleCheck('interactiveCrawl')">
          <span>Interactive crawl <code style="font-size:10px;color:var(--text-dim)">--interactive-crawl</code></span>
          <label class="toggle" onclick="event.stopPropagation()"><input type="checkbox" id="interactiveCrawl" onchange="updateAll()"><span class="toggle-track"></span></label>
        </div>
        <div style="margin-top:4px">
          <label>Profondità BFS <code style="font-size:10px;color:var(--text-dim)">--max-depth</code></label>
          <input type="number" id="maxDepth" value="3" min="1" max="10" oninput="updateAll()" style="margin-bottom:0">
        </div>
      </div>

      <div class="section">
        <div class="section-title">Comando step 1</div>
        <div class="cmd-preview" id="cmdPreview">— inserisci un URL —</div>
        <div style="display:flex;gap:8px;">
          <button class="btn btn-primary" id="btnStep1" onclick="runStep1()" disabled style="flex:1">▶ Avvia Scraping (Step 1)</button>
          <button class="btn btn-danger" id="btnStopStep1" onclick="stopStep1()" disabled style="flex:0;display:none;background:var(--red);border-color:var(--red);color:#fff" title="Ferma la scansione">⏹ Stop</button>
        </div>
      </div>

      <div class="section">
        <div class="section-title">Pipeline knowledge base</div>
        <p style="font-size:11px;color:var(--text-dim);margin-bottom:12px;line-height:1.7">Esegue step 2 (estrazione), 3 (embedding). Prima applica la selezione dei file.</p>
        <button class="btn btn-green" id="btnPipeline" onclick="runPipeline()" disabled>⚡ Refresh data (2 → 3)</button>
      </div>

      <div class="section">
        <div class="section-title">Inferenza RAG</div>
        <p style="font-size:11px;color:var(--text-dim);margin-bottom:12px;line-height:1.7">Avvia le API per abilitare il chatbot (Step 4).</p>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
          <span style="font-size:11px;color:var(--text-dim)">Stato del Server:</span>
          <span id="chatServerBadge" style="font-size:10px;padding:3px 6px;border-radius:3px;background:var(--bg-card);border:1px solid var(--border);color:var(--text-dim)">Controllo...</span>
        </div>
        <button class="btn btn-primary" id="btnToggleChat" onclick="toggleChatServer()" disabled>▶ Avvia Server Chat</button>
      </div>

      <div class="section">
        <div class="section-title">Domini esistenti</div>
        <div id="domainList" style="font-size:11px;color:var(--text-dim)">caricamento...</div>
      </div>
    </aside>

    <div class="content">
      <div class="tab-bar">
        <div class="tab active" onclick="switchTab('log')"   id="tab-log">📋 Log</div>
        <div class="tab"        onclick="switchTab('site-map')" id="tab-site-map" disabled>🗺 Mappa sito</div>
        <div class="tab"        onclick="switchTab('files')" id="tab-files">📁 File Scraped</div>
        <div class="tab"        onclick="switchTab('chat')"  id="tab-chat">💬 Inferenza</div>
      </div>

      <!-- Log tab -->
      <div class="tab-content active" id="tabcontent-log">
        <div class="log-toolbar">
          <span class="label" id="logLabel">Nessun processo avviato</span>
          <button class="btn btn-sm" onclick="clearLog()">Cancella</button>
          <label class="toggle" title="Auto-scroll"><input type="checkbox" id="autoScroll" checked><span class="toggle-track"></span></label>
          <span style="font-size:11px;color:var(--text-dim)">Auto-scroll</span>
        </div>
        <div class="log-panel" id="logPanel">
          <div class="empty-state"><div class="icon">⌨️</div><div class="msg">Inserisci un URL e avvia lo scraping</div></div>
        </div>
      </div>

      <!-- Site map tab -->
      <div class="tab-content" id="tabcontent-site-map">
        <div class="site-map-panel">
          <div class="site-map-toolbar">
            <button class="btn btn-sm" onclick="selectAllSiteMap()">Seleziona tutto</button>
            <button class="btn btn-sm" onclick="deselectAllSiteMap()">Deseleziona tutto</button>
            <button class="btn btn-sm" onclick="reloadSiteMap()">↻ Ricarica</button>
            <span class="count" id="siteMapCount">—</span>
            <button class="btn btn-sm btn-primary" id="btnConfirmSelection" onclick="confirmSelection()" disabled>✓ Conferma e avvia crawl</button>
          </div>
          <svg id="site-map-canvas" style="width:100%;height:100%;border-top:1px solid var(--border)"></svg>
        </div>
      </div>

      <!-- Files tab -->
      <div class="tab-content" id="tabcontent-files">
        <div class="files-panel">
          <div class="files-toolbar">
            <span class="count" id="filesCount">—</span>
            <input type="text" class="files-search" id="filesSearch" placeholder="Cerca file..." oninput="filterFiles()">
            <button class="btn btn-sm" onclick="loadFiles()">↻ Ricarica</button>
            <button class="btn btn-sm btn-primary" onclick="applySelection()">✓ Applica selezione</button>
            <button class="btn btn-sm btn-danger" id="btnDeleteSelected" onclick="deleteSelectedFiles()" disabled>🗑 Elimina selezionati</button>
          </div>
          <div class="select-all-row">
            <input type="checkbox" id="selectAll" class="file-checkbox" onchange="toggleSelectAll(this.checked)">
            <span>Seleziona / deseleziona tutto</span>
          </div>
          <div class="files-list" id="filesList">
            <div class="empty-state"><div class="icon">📂</div><div class="msg">Avvia lo scraping per vedere i file</div></div>
          </div>
        </div>
      </div>

      <!-- Chat tab -->
      <div class="tab-content" id="tabcontent-chat">
        <div class="chat-container">
          <div class="chat-messages" id="chatMessages">
            <div class="empty-state" id="chatEmptyState">
              <div class="icon">💬</div>
              <div class="msg">Avvia il server e scrivi un messaggio per testare il RAG.</div>
            </div>
          </div>
          <div id="chatContext" style="font-size:11px;color:var(--text-dim);padding:8px 20px;">Chat non avviata</div>
          <div class="chat-input-area">
            <input type="text" id="chatInput" placeholder="Chiedi qualcosa alla knowledge base..." onkeypress="if(event.key==='Enter') sendChatMessage()" disabled>
            <button class="btn btn-primary" id="btnSendChat" onclick="sendChatMessage()" disabled>Invia ➢</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</div>

<!-- Modal preview / edit / pdf -->
<div class="modal-overlay" id="previewModal" onclick="closeModal(event)">
  <div class="modal">
    <div class="modal-header">
      <div class="modal-title" id="previewTitle">—</div>
      <div class="modal-header-actions" id="previewActions"></div>
      <button class="modal-close" onclick="closeModal()">✕</button>
    </div>
    <div class="modal-body" id="previewBody"></div>
  </div>
</div>

<script>
// ── Config ────────────────────────────────────────────────────────────────────
// Usa il proxy GUI verso il backend RAG (evita CORS e porta 5000 non esposta al browser).
const CHAT_API_BASE = window.location.protocol + '//' + window.location.host + '/api';

// ── State ─────────────────────────────────────────────────────────────────────
let currentDomain           = '';
let allFiles                = [];
let selectedSet             = new Set();
let deleteSet               = new Set();
let activeEventSource       = null;
let chatServerRunning       = false;
let chatServerReady         = false;
let chatBoundUrl            = '';
let chatBoundDomain         = '';
let chatTransitionInProgress = false;
let chatLogCursor           = 0;

// Stato del modal corrente
let modal = { filename: '', content: '', isDirty: false, mode: 'view' };

// Stato della mappa sito
let siteMapData = null;  // Dati caricati da /api/site-map
let siteMapD3 = null;    // Istanza D3 dell'albero
let siteMapNodes = [];   // Nodi D3 (per il rendering)
let siteMapSelectedCount = 0;  // Conteggio dei nodi selezionati

// ── Init ──────────────────────────────────────────────────────────────────────
window.addEventListener('DOMContentLoaded', () => {
  loadDomains();
  checkChatServerStatus();
  pollChatServerLogs();
  setInterval(() => {
    checkChatServerStatus();
    pollChatServerLogs();
  }, 5000);
});

// ── Utils ─────────────────────────────────────────────────────────────────────
function esc(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}
function formatSize(b) {
  if (b < 1024) return b + 'B';
  if (b < 1048576) return (b/1024).toFixed(1) + 'KB';
  return (b/1048576).toFixed(1) + 'MB';
}
function getUrl()       { return document.getElementById('urlInput').value.trim(); }
function isSinglePage() { return document.getElementById('singlePage').checked; }
function isNoFiles()    { return document.getElementById('noFiles').checked; }
function isOverwrite()  { return document.getElementById('overwrite').checked; }
function isInteractiveCrawl() { return document.getElementById('interactiveCrawl').checked; }
function getMaxDepth()  { return parseInt(document.getElementById('maxDepth').value) || 3; }
function toggleCheck(id) { const el = document.getElementById(id); el.checked = !el.checked; updateAll(); }

function getDeleteSelectionCount() {
  return deleteSet.size;
}

function clearDeleteSelection() {
  deleteSet.clear();
  updateDeleteToolbarVisibility();
  renderFiles(allFiles);
}

function updateDeleteToolbarVisibility() {
  const btn = document.getElementById('btnDeleteSelected');
  if (!btn) return;
  const count = getDeleteSelectionCount();
  btn.textContent = count > 0 ? `🗑 Elimina selezionati (${count})` : '🗑 Elimina selezionati';
  btn.disabled = count === 0;
}

function toggleDeleteFile(rel_path, checked) {
  if (checked) deleteSet.add(rel_path); else deleteSet.delete(rel_path);
  const row = document.querySelector('.file-item[data-rel-path="' + CSS.escape(rel_path) + '"]');
  if (row) {
    row.classList.toggle('delete-marked', checked);
  }
  updateDeleteToolbarVisibility();
}

// ── Dominio: fonte di verità = backend ────────────────────────────────────────
function _domainLocal(url) { try { return new URL(url).hostname; } catch { return ''; } }

async function _syncDomain(url) {
  try {
    const r = await fetch(`/files/domain-from-url?url=${encodeURIComponent(url)}`);
    const d = await r.json();
    if (d.domain) currentDomain = d.domain;
  } catch (_) {}
}

async function _ensureChatDomainConsistency(url, domain) {
  if (!chatServerReady || !chatBoundDomain || !domain || domain === chatBoundDomain || chatTransitionInProgress) return;

  chatTransitionInProgress = true;
  appendLog(`[INFO] Dominio cambiato da ${chatBoundDomain} a ${domain}, riavvio chat in corso...`);

  try {
    await fetch('/pipeline/chat-server/stop', { method: 'POST' });
    chatServerRunning = false;
    chatServerReady = false;
    chatBoundDomain = '';
    chatBoundUrl = '';

    const r = await fetch('/pipeline/chat-server/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url }),
    });
    const data = await r.json();

    if (data.status === 'started_ready' || data.status === 'already_running_ready') {
      chatBoundDomain = domain;
      chatBoundUrl = url;
      appendLog('[DONE] Server chat riavviato per dominio ' + domain);
    } else {
      appendLog('[ERROR] Riavvio chat fallito: ' + (data.last_error || data.status));
    }
  } catch (e) {
    appendLog('[ERROR] Errore riavvio chat: ' + e.message);
  } finally {
    chatTransitionInProgress = false;
    setTimeout(checkChatServerStatus, 1000);
  }
}

// ── Update UI ─────────────────────────────────────────────────────────────────
function updateAll() {
  const url    = getUrl();
  const domain = _domainLocal(url);
  currentDomain = domain;

  const dd = document.getElementById('domainDisplay');
  if (domain) { dd.textContent = domain; dd.style.display = 'inline-block'; }
  else        { dd.style.display = 'none'; }

  // Command preview
  const prev = document.getElementById('cmdPreview');
  if (!url) { prev.textContent = '— inserisci un URL —'; }
  else {
    let parts = ['<span>python3 main.py</span>'];
    parts.push(`<span class="cmd-arg">"${esc(url)}"</span>`);
    parts.push('<span class="cmd-flag">--steps 1</span>');
    if (isSinglePage()) parts.push('<span class="cmd-flag">--single-page</span>');
    if (isNoFiles())    parts.push('<span class="cmd-flag">--no-files</span>');
    if (isOverwrite())  parts.push('<span class="cmd-flag">--overwrite</span>');
    if (getMaxDepth() !== 3) parts.push(`<span class="cmd-flag">--max-depth ${getMaxDepth()}</span>`);
    prev.innerHTML = parts.join(' ');
  }

  const valid = url.startsWith('http');
  document.getElementById('btnStep1').disabled    = !valid;
  document.getElementById('btnPipeline').disabled = !valid;
  if (!chatServerRunning) document.getElementById('btnToggleChat').disabled = !valid;

  // Controlla se la chat è attiva su un dominio diverso da quello selezionato.
  if (valid) _ensureChatDomainConsistency(url, domain);
}

// ── Tabs ──────────────────────────────────────────────────────────────────────
function switchTab(name) {
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  document.getElementById('tabcontent-' + name).classList.add('active');
  if (name === 'files' && currentDomain) loadFiles();
}

// ── Log ───────────────────────────────────────────────────────────────────────
function clearLog() { document.getElementById('logPanel').innerHTML = ''; chatLogCursor = 0; }

function appendLog(text) {
  const panel = document.getElementById('logPanel');
  const empty = panel.querySelector('.empty-state');
  if (empty) empty.remove();
  const line = document.createElement('span');
  line.className = 'log-line ' + (
    text.startsWith('[CMD]')   ? 'cmd'     :
    text.startsWith('[DONE]')  ? 'done'    :
    text.startsWith('[ERROR]') ? 'error'   :
    (text.includes('WARNING') || text.includes('[WARN]')) ? 'warning' : 'info'
  );
  line.textContent = text;
  panel.appendChild(line);
  panel.appendChild(document.createElement('br'));
  if (document.getElementById('autoScroll').checked) panel.scrollTop = panel.scrollHeight;
}

function setStatus(state, label) {
  document.getElementById('statusDot').className = 'status-dot ' + state;
  document.getElementById('statusLabel').textContent = label;
}

// ── Step 1 ────────────────────────────────────────────────────────────────────
function runStep1() {
  const url = getUrl();
  if (!url) return;
  if (activeEventSource) activeEventSource.close();

  clearLog();
  setStatus('running', 'step 1 in esecuzione...');
  document.getElementById('logLabel').textContent = 'Step 1 — Scraping';
  switchTab('log');

  // Disabilita il bottone di start e mostra il bottone di stop
  const btnStart = document.getElementById('btnStep1');
  const btnStop = document.getElementById('btnStopStep1');
  btnStart.disabled = true;
  btnStart.classList.add('running');
  btnStop.disabled = false;
  btnStop.style.display = 'block';

  const isInteractive = isInteractiveCrawl();
  const endpoint = isInteractive ? '/pipeline/stream/step1/discover' : '/pipeline/stream/step1';
  const p = new URLSearchParams({ 
    url, 
    single_page: isSinglePage(), 
    no_files: isNoFiles(), 
    overwrite: isOverwrite(), 
    max_depth: getMaxDepth(),
    interactive_crawl: isInteractive
  });
  
  activeEventSource = new EventSource(endpoint + '?' + p);

  activeEventSource.onmessage = (e) => {
    const msg = e.data;
    
    if (msg === '__DISCOVERY_COMPLETE__') {
      // La discovery è completata, carica e mostra la mappa
      appendLog("✓ Discovery terminata, caricando mappa sito...");
      fetchAndRenderSiteMap().then(() => {
        // Abilita il tab mappa e selezionalo
        const tabBtn = document.getElementById('tab-site-map');
        if (tabBtn) {
          tabBtn.disabled = false;
          switchTab('site-map');
        }
        setStatus('waiting', '⏳ In attesa della selezione...');
        document.getElementById('logLabel').textContent = 'In attesa di conferma dalla mappa sito';
      });
    } else if (msg === '[EXIT]') {
      if (!isInteractive) {
        // Crawl normale completato
        activeEventSource.close(); activeEventSource = null;
        setStatus('done', 'step 1 completato');
        document.getElementById('logLabel').textContent = 'Step 1 completato';
        _resetStep1Buttons();
        _syncDomain(url).then(() => { if (currentDomain) loadFilesBackground(); });
      } else {
        // Discovery-only mode: il vero crawl avverrà dopo la conferma
        activeEventSource.close(); activeEventSource = null;
      }
    } else {
      appendLog(msg);
    }
  };
  
  activeEventSource.onerror = () => {
    setStatus('error', 'errore connessione');
    appendLog('[ERROR] Connessione SSE interrotta');
    activeEventSource.close(); activeEventSource = null;
    _resetStep1Buttons();
  };
}

function stopStep1() {
  if (activeEventSource) {
    activeEventSource.close();
    activeEventSource = null;
  }
  appendLog('[INFO] Scansione fermata dall\'utente');
  setStatus('idle', 'inattivo');
  document.getElementById('logLabel').textContent = 'Scansione interrotta';
  _resetStep1Buttons();
}

function _resetStep1Buttons() {
  const btnStart = document.getElementById('btnStep1');
  const btnStop = document.getElementById('btnStopStep1');
  const url = getUrl();
  const isValid = url.startsWith('http');
  
  btnStart.disabled = !isValid;
  btnStart.classList.remove('running');
  btnStop.disabled = true;
  btnStop.style.display = 'none';
}

// ── Pipeline 2→3 ──────────────────────────────────────────────────────────────
async function runPipeline() {
  const url = getUrl();
  if (!url) return;
  if (activeEventSource) activeEventSource.close();

  clearLog();
  setStatus('running', 'pipeline in esecuzione...');
  document.getElementById('logLabel').textContent = 'Pipeline (step 2 → 3)';
  switchTab('log');

  const wasChatRunning = chatServerRunning;
  if (wasChatRunning) {
    appendLog('[INFO] ⏳ Sospensione temporanea Server Chat per sbloccare il database...');
    await fetch('/pipeline/chat-server/stop', { method: 'POST' });
    chatServerRunning = false;
    await new Promise(r => setTimeout(r, 1500));
  }

  const p = new URLSearchParams({ url, steps: '2,3', no_files: isNoFiles(), overwrite: isOverwrite() });
  activeEventSource = new EventSource('/pipeline/stream/pipeline?' + p);

  activeEventSource.onmessage = async (e) => {
    if (e.data === '[EXIT]') {
      activeEventSource.close(); activeEventSource = null;
      setStatus('done', 'pipeline completata');
      document.getElementById('logLabel').textContent = 'Pipeline completata';
      if (wasChatRunning) {
        appendLog('[INFO] ⏳ Riavvio automatico del Server Chat...');
        const r = await fetch('/pipeline/chat-server/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url }) });
        const d = await r.json();
        if (d.status === 'started_ready' || d.status === 'already_running_ready') {
          appendLog('[DONE] 🤖 Server Chat di nuovo operativo!');
          appendBotMessage('🔄 Knowledge base aggiornata. I nuovi documenti sono stati caricati.');
          chatBoundUrl = url;
          chatBoundDomain = _domainLocal(url);
        } else if (d.status === 'startup_timeout') {
          appendLog('[ERROR] Riavvio server chat fallito: ' + (d.last_error || 'timeout'));
        } else {
          appendLog('[INFO] Stato server chat: ' + d.status);
        }
      }
      setTimeout(checkChatServerStatus, 1500);
    } else {
      appendLog(e.data);
    }
  };
  activeEventSource.onerror = () => {
    setStatus('error', 'errore connessione');
    appendLog('[ERROR] Connessione SSE interrotta');
    activeEventSource.close(); activeEventSource = null;
  };
}

// ── Files ─────────────────────────────────────────────────────────────────────
async function loadFilesBackground() { if (currentDomain) await _fetchFiles(currentDomain); }

async function loadFiles() {
  if (!currentDomain) await _syncDomain(getUrl());
  if (!currentDomain) {
    document.getElementById('filesList').innerHTML = '<div class="empty-state"><div class="icon">⚠️</div><div class="msg">Inserisci prima un URL valido</div></div>';
    return;
  }
  await _fetchFiles(currentDomain);
}

async function _fetchFiles(domain) {
  const list = document.getElementById('filesList');
  list.innerHTML = '<div class="empty-state"><div class="icon"><span class="spinner"></span></div><div class="msg">Caricamento...</div></div>';
  try {
    const r    = await fetch('/files/list/' + encodeURIComponent(domain));
    if (!r.ok) throw new Error(r.statusText);
    const data = await r.json();
    allFiles    = data.files;
    selectedSet = new Set(allFiles.filter(f => f.selected).map(f => f.rel_path));
    // Mantieni solo file ancora presenti in deleteSet dopo ricarica
    const currentRelPaths = new Set(allFiles.map(f => f.rel_path));
    deleteSet = new Set(Array.from(deleteSet).filter(p => currentRelPaths.has(p)));
    updateDeleteToolbarVisibility();
    renderFiles(allFiles);
    updateFilesCount();
  } catch (e) {
    list.innerHTML = '<div class="empty-state"><div class="icon">❌</div><div class="msg">Errore: ' + esc(e.message) + '</div></div>';
  }
}

function renderFiles(files) {
  const list  = document.getElementById('filesList');
  const q     = document.getElementById('filesSearch').value.toLowerCase();
  const shown = q ? files.filter(f => f.filename.toLowerCase().includes(q)) : files;

  if (!shown.length) {
    list.innerHTML = '<div class="empty-state"><div class="icon">📭</div><div class="msg">Nessun file trovato</div></div>';
    return;
  }

  const md  = shown.filter(f => f.file_type === 'markdown');
  const doc = shown.filter(f => f.file_type === 'document');
  let html  = '';

  if (md.length)  { html += `<div class="file-group-header">📄 Pagine web (${md.length})</div>` + md.map(fileItemHtml).join(''); }
  if (doc.length) { html += `<div class="file-group-header">📎 Documenti (${doc.length})</div>` + doc.map(fileItemHtml).join(''); }

  list.innerHTML = html;
}

function fileItemHtml(f) {
  const sel  = selectedSet.has(f.rel_path);
  const badge = sel ? '<span class="file-badge badge-active">attivo</span>' : '<span class="file-badge badge-ignored">ignorato</span>';
  const docBadge = f.file_type === 'document' ? '<span class="file-badge badge-pdf">DOC</span>' : '';

  let actionButtons = '';
  if (f.file_type === 'markdown') {
    actionButtons = `<button class="file-action-btn" onclick="openMdPreview('${esc(f.rel_path)}',event)" title="Visualizza" aria-label="Visualizza"><span class="file-action-icon">👁</span></button>
      <button class="file-action-btn" onclick="openMdEditor('${esc(f.rel_path)}',event)" title="Modifica" aria-label="Modifica"><span class="file-action-icon">✏️</span></button>`;
  } else if (f.rel_path.toLowerCase().endsWith('.pdf')) {
    actionButtons = `<button class="file-action-btn" onclick="openPdf('${esc(f.rel_path)}','${esc(f.filename)}',event)" title="Visualizza PDF" aria-label="Visualizza PDF"><span class="file-action-icon">👁</span></button>`;
  }

  const deleteChecked = deleteSet.has(f.rel_path);

  return `<div class="file-item ${sel ? '' : 'ignored'} ${deleteChecked ? 'delete-marked' : ''}" data-rel-path="${esc(f.rel_path)}">
    <input type="checkbox" class="file-checkbox" ${sel ? 'checked' : ''} onchange="toggleFile('${esc(f.rel_path)}',this.checked)" onclick="event.stopPropagation()">
    <span class="file-icon">${f.file_type === 'document' ? '📎' : '📄'}</span>
    <span class="file-name">${esc(f.filename)}</span>
    ${docBadge}${badge}
    <span class="file-size">${formatSize(f.size_bytes)}</span>
    <div class="file-actions">
      ${actionButtons}
      <label class="file-delete-toggle ${deleteChecked ? 'checked' : ''}" title="Marca per eliminazione" aria-label="Marca per eliminazione" onclick="event.stopPropagation()">
        <input type="checkbox" ${deleteChecked ? 'checked' : ''} onchange="toggleDeleteFile('${esc(f.rel_path)}', this.checked)" onclick="event.stopPropagation()">
        <span class="delete-icon">🗑</span>
      </label>
    </div>
  </div>`;
}

function toggleFile(rel_path, checked) {
  if (checked) selectedSet.add(rel_path); else selectedSet.delete(rel_path);
  const row = document.querySelector('.file-item[data-rel-path="' + CSS.escape(rel_path) + '"]');
  if (row) {
    row.classList.toggle('ignored', !checked);
    const b = row.querySelector('.file-badge.badge-active, .file-badge.badge-ignored');
    if (b) { b.className = checked ? 'file-badge badge-active' : 'file-badge badge-ignored'; b.textContent = checked ? 'attivo' : 'ignorato'; }
  }
  updateFilesCount();
}
function toggleSelectAll(checked) { allFiles.forEach(f => { if (checked) selectedSet.add(f.rel_path); else selectedSet.delete(f.rel_path); }); renderFiles(allFiles); updateFilesCount(); }
function filterFiles() { renderFiles(allFiles); }
function updateFilesCount() { document.getElementById('filesCount').textContent = selectedSet.size + ' / ' + allFiles.length + ' file selezionati per costruire la base di conoscenza.'; }

async function applySelection() {
  if (!currentDomain) return;
  const btn = document.querySelector('[onclick="applySelection()"]');
  btn.disabled = true; btn.textContent = '⏳ Applicando...';
  try {
    const r    = await fetch('/files/apply-selection', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ domain: currentDomain, selected_filenames: Array.from(selectedSet) }) });
    const data = await r.json();
    appendLog('[INFO] Selezione applicata: ' + data.moved_in + ' file attivati, ' + data.moved_out + ' file ignorati');
    await _fetchFiles(currentDomain);
    switchTab('files');
  } catch (e) {
    appendLog('[ERROR] Errore nella selezione: ' + e.message);
  } finally {
    btn.disabled = false; btn.textContent = '✓ Applica selezione';
  }
}

async function deleteSelectedFiles() {
  if (!currentDomain || deleteSet.size === 0) return;
  const filesToDelete = Array.from(deleteSet);
  const showList = filesToDelete.slice(0, 10).join('\n');
  const confirmMsg = `Eliminare permanentemente ${filesToDelete.length} file dal dominio ${currentDomain}?\n\n${showList}${filesToDelete.length > 10 ? '\n… e altri ' + (filesToDelete.length - 10) + ' file' : ''}`;
  if (!confirm(confirmMsg)) {
    appendLog('[INFO] Cancellazione annullata dall\'utente');
    return;
  }

  const btn = document.getElementById('btnDeleteSelected');
  btn.disabled = true;

  try {
    const resp = await fetch('/files/delete', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({domain: currentDomain, rel_paths: filesToDelete}),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || resp.statusText);

    appendLog(`[DONE] Eliminati ${data.deleted_count} file, missing ${data.missing_count}, failed ${data.failed_count}`);
    if (data.missing_count > 0) appendLog(`[WARNING] File non trovati: ${data.missing_rel_paths.join(', ')}`);
    if (data.failed_count > 0) appendLog(`[ERROR] Falliti: ${data.failed_items.map(i => `${i.rel_path} (${i.error})`).join('; ')}`);

    clearDeleteSelection();
    await _fetchFiles(currentDomain);
  } catch (e) {
    appendLog('[ERROR] Errore durante delete: ' + e.message);
  } finally {
    updateDeleteToolbarVisibility();
    if (btn) btn.disabled = deleteSet.size === 0;
  }
}

// ── Modal ─────────────────────────────────────────────────────────────────────
function closeModal(e) {
  if (e && e.target !== document.getElementById('previewModal')) return;
  if (modal.isDirty && !confirm('Modifiche non salvate. Chiudere senza salvare?')) return;
  document.getElementById('previewModal').classList.remove('open');
  modal = { filename: '', content: '', isDirty: false, mode: 'view' };
}

// Markdown — apri in modalità preview
async function openMdPreview(filename, evt) {
  if (evt) evt.stopPropagation();
  _setModalShell(filename, _mdHeaderActions(false));
  document.getElementById('previewBody').innerHTML =
    '<div class="modal-md-rendered"><div class="empty-state" style="height:200px"><span class="spinner"></span></div></div>';
  document.getElementById('previewModal').classList.add('open');

  try {
    const r    = await fetch('/files/preview/' + encodeURIComponent(currentDomain) + '/' + encodeURIComponent(filename));
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    const data = await r.json();
    modal = { filename, content: data.content, isDirty: false, mode: 'view' };
    _renderMdView();
  } catch (e) {
    document.getElementById('previewBody').innerHTML = '<div class="modal-md-rendered"><p style="color:var(--red)">Errore: ' + esc(e.message) + '</p></div>';
  }
}

// Markdown — apri direttamente in modalità editor
async function openMdEditor(filename, evt) {
  if (evt) evt.stopPropagation();
  _setModalShell(filename, _mdHeaderActions(true));
  document.getElementById('previewBody').innerHTML =
    '<div class="modal-md-rendered"><div class="empty-state" style="height:200px"><span class="spinner"></span></div></div>';
  document.getElementById('previewModal').classList.add('open');

  try {
    const r    = await fetch('/files/preview/' + encodeURIComponent(currentDomain) + '/' + encodeURIComponent(filename));
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    const data = await r.json();
    modal = { filename, content: data.content, isDirty: false, mode: 'edit' };
    _renderMdEditor();
  } catch (e) {
    document.getElementById('previewBody').innerHTML = '<div class="modal-md-rendered"><p style="color:var(--red)">Errore: ' + esc(e.message) + '</p></div>';
  }
}

function _setModalShell(title, actionsHtml) {
  document.getElementById('previewTitle').textContent = title;
  document.getElementById('previewActions').innerHTML = actionsHtml;
}

function _mdHeaderActions(editActive) {
  return `<button class="modal-mode-btn ${editActive ? '' : 'active'}" onclick="switchModalMode('view')">Anteprima</button>
          <button class="modal-mode-btn ${editActive ? 'active' : ''}" onclick="switchModalMode('edit')">Modifica</button>
          <button class="modal-mode-btn save" id="btnSaveMd" onclick="saveMd()" style="display:${editActive ? 'inline-flex' : 'none'}">💾 Salva</button>`;
}

function switchModalMode(mode) {
  if (mode === modal.mode) return;
  modal.mode = mode;
  // Update button states
  const actions = document.getElementById('previewActions');
  actions.querySelectorAll('.modal-mode-btn:not(.save)').forEach((b, i) => {
    b.classList.toggle('active', (i === 0) === (mode === 'view'));
  });
  const saveBtn = document.getElementById('btnSaveMd');
  if (saveBtn) saveBtn.style.display = mode === 'edit' ? 'inline-flex' : 'none';

  if (mode === 'view') _renderMdView();
  else                 _renderMdEditor();
}

function _renderMdView() {
  const html = DOMPurify.sanitize(marked.parse(modal.content || ''));
  document.getElementById('previewBody').innerHTML = '<div class="modal-md-rendered">' + html + '</div>';
}

function _renderMdEditor() {
  document.getElementById('previewBody').innerHTML = `
    <div class="modal-md-editor">
      <textarea id="mdTa" spellcheck="false">${esc(modal.content)}</textarea>
      <div class="editor-status" id="editorStatus">Pronto — ${modal.filename}</div>
    </div>`;
  document.getElementById('mdTa').addEventListener('input', function() {
    modal.content  = this.value;
    modal.isDirty  = true;
    document.getElementById('editorStatus').textContent = '● Modifiche non salvate';
  });
}

async function saveMd() {
  const btn = document.getElementById('btnSaveMd');
  const st  = document.getElementById('editorStatus');
  if (btn) { btn.textContent = '⏳'; btn.disabled = true; }

  try {
    const r = await fetch(
      '/files/save/' + encodeURIComponent(currentDomain) + '/' + encodeURIComponent(modal.filename),
      { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ content: modal.content }) }
    );
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    modal.isDirty = false;
    if (st) st.textContent = '✓ Salvato';
    if (btn) { btn.textContent = '💾 Salva'; btn.disabled = false; }
    appendLog('[INFO] File salvato: ' + modal.filename);
  } catch (e) {
    if (st)  st.textContent  = '❌ Errore: ' + e.message;
    if (btn) { btn.textContent = '💾 Salva'; btn.disabled = false; }
    appendLog('[ERROR] Salvataggio fallito: ' + e.message);
  }
}

// PDF viewer
function openPdf(relPath, filename, evt) {
  if (evt) evt.stopPropagation();
  const url = '/files/raw/' + encodeURIComponent(currentDomain) + '/' + relPath;
  _setModalShell(filename,
    `<a href="${esc(url)}" download="${esc(filename)}" class="modal-mode-btn" style="text-decoration:none">⬇ Download</a>`
  );
  document.getElementById('previewBody').innerHTML = '<div class="modal-pdf-viewer"><iframe src="' + esc(url) + '"></iframe></div>';
  document.getElementById('previewModal').classList.add('open');
  modal = { filename, content: '', isDirty: false, mode: 'pdf' };
}

// ── Domains ───────────────────────────────────────────────────────────────────
async function loadDomains() {
  try {
    const r    = await fetch('/files/domains');
    const data = await r.json();
    const el   = document.getElementById('domainList');
    if (!data.domains.length) { el.textContent = 'Nessun sito ancora scansionato'; return; }
    el.innerHTML = data.domains.map(d =>
      `<div style="padding:4px 0;border-bottom:1px solid var(--border);cursor:pointer" onclick="selectDomain('${esc(d)}')" class="toggle-row">
         <span style="color:var(--accent)">${esc(d)}</span>
         <span style="font-size:10px;color:var(--text-muted)">→</span>
       </div>`
    ).join('');
  } catch (_) { document.getElementById('domainList').textContent = 'Errore caricamento'; }
}

function selectDomain(domain) {
  currentDomain = domain;
  const ui = document.getElementById('urlInput');
  const newUrl = 'https://' + domain;

  // Aggiorna sempre il campo URL, anche se già presente.
  ui.value = newUrl;
  updateAll();

  // Forza ricarica file per dominio selezionato.
  switchTab('files');
  loadFiles();

  // Se chat è in esecuzione, allinea il dominio effettivo
  if (chatServerReady && chatBoundDomain && chatBoundDomain !== domain && !chatTransitionInProgress) {
    _ensureChatDomainConsistency(newUrl, domain);
  }
}


// ── Chat server ───────────────────────────────────────────────────────────────
async function checkChatServerStatus() {
  try {
    const r    = await fetch('/pipeline/chat-server/readiness');
    const data = await r.json();
    updateChatUI(data);
    if (data.running && data.ready && !chatBoundDomain) {
      const domain = _domainLocal(getUrl());
      if (domain) {
        chatBoundDomain = domain;
        chatBoundUrl = getUrl();
      }
    }
  } catch (_) {
    updateChatUI({ running: false, ready: false });
  }
}

function updateChatUI({ running = false, ready = false, pid = null, last_error = null } = {}) {
  chatServerRunning = running;
  chatServerReady = ready;

  const badge     = document.getElementById('chatServerBadge');
  const btnToggle = document.getElementById('btnToggleChat');
  const chatInput = document.getElementById('chatInput');
  const btnSend   = document.getElementById('btnSendChat');

  if (!running) {
    badge.textContent = '○ Inattivo';
    badge.style.color = 'var(--text-dim)';
    badge.style.borderColor = 'var(--border)';
    badge.style.background = 'var(--bg-card)';

    btnToggle.textContent = '▶ Avvia Server Chat';
    btnToggle.className = 'btn btn-primary';
    btnToggle.removeAttribute('style');
    btnToggle.disabled = !getUrl().startsWith('http');

    chatInput.disabled = true;
    btnSend.disabled = true;

    const chatContext = document.getElementById('chatContext');
    if (chatContext) chatContext.textContent = 'Chat non avviata. Seleziona un dominio e avvia.';
  } else if (running && !ready) {
    badge.textContent = '● Avvio...';
    badge.style.color = 'var(--amber)';
    badge.style.borderColor = 'var(--amber)';
    badge.style.background = 'var(--amber-dim)';

    btnToggle.textContent = '⏳ Attendo server...';
    btnToggle.className = 'btn';
    btnToggle.style.color = 'var(--text-dim)';
    btnToggle.style.borderColor = 'var(--border)';
    btnToggle.disabled = true;

    chatInput.disabled = true;
    btnSend.disabled = true;

    const domain = chatBoundDomain || _domainLocal(getUrl()) || 'dominio non impostato';
    const chatContext = document.getElementById('chatContext');
    if (chatContext) chatContext.textContent = `Chat in avvio per: ${domain}`;
    chatInput.placeholder = `Attendi avvio server per ${domain}...`;
  } else {
    const domain = chatBoundDomain || _domainLocal(getUrl()) || 'dominio non impostato';
    badge.textContent = `● Attivo (${domain})`;
    badge.style.color = 'var(--green)';
    badge.style.borderColor = 'var(--green)';
    badge.style.background = 'var(--green-dim)';

    btnToggle.textContent = '◼ Ferma Server Chat';
    btnToggle.className = 'btn';
    btnToggle.style.color = 'var(--red)';
    btnToggle.style.borderColor = 'var(--red)';
    btnToggle.disabled = false;

    chatInput.disabled = false;
    btnSend.disabled = false;

    const chatContext = document.getElementById('chatContext');
    if (chatContext) chatContext.textContent = `Chat attiva su: ${domain}`;
    chatInput.placeholder = `Chiedi qualcosa alla knowledge base di ${domain}...`;
  }

  if (running && !ready && last_error) {
    appendLog('[WARNING] Server chat in esecuzione ma non pronto: ' + last_error);
  }
}

async function pollChatServerLogs() {
  try {
    const r = await fetch('/pipeline/chat-server/logs?cursor=' + chatLogCursor);
    if (!r.ok) return;
    const data = await r.json();
    if (Array.isArray(data.lines) && data.lines.length) {
      for (const line of data.lines) {
        appendLog('[CHAT] ' + line);
      }
      chatLogCursor = data.next_cursor;
    }
  } catch (e) {
    // non blocchiamo l'interfaccia in caso di problemi temporanei
  }
}

async function toggleChatServer() {
  const url = getUrl();
  const btn = document.getElementById('btnToggleChat');
  btn.disabled = true;

  if (chatServerRunning) {
    btn.textContent = 'Arresto...';
    await fetch('/pipeline/chat-server/stop', { method: 'POST' });
    chatBoundUrl = '';
    chatBoundDomain = '';
    chatServerReady = false;
    appendLog('[INFO] Server chat arrestato.');
  } else {
    if (!url) { btn.disabled = false; return; }
    btn.textContent = 'Avvio...';

    try {
      const r = await fetch('/pipeline/chat-server/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url }),
      });
      const data = await r.json();

      if (data.status === 'started_ready' || data.status === 'already_running_ready') {
        appendLog('[DONE] Server chat pronto.');
        appendBotMessage('🤖 Server chat pronto. Come posso aiutarti?');
        chatBoundUrl = url;
        chatBoundDomain = _domainLocal(url);
      } else if (data.status === 'already_running_not_ready') {
        appendLog('[INFO] Server chat già in esecuzione, in attesa readiness...');
      } else if (data.status === 'startup_timeout') {
        appendLog('[ERROR] Impossibile avviare server chat: ' + (data.last_error || 'timeout'));
      } else if (data.status === 'preflight_failed') {
        // Errore preflight: KB mancante o invalida
        const errorMsg = data.last_error || 'Errore sconosciuto';
        appendLog('[ERROR] ❌ Chat non disponibile: ' + errorMsg);
        appendBotMessage('⚠️ ' + errorMsg + '\n\nProva:\n1. Esegui Step 2 (Estrai dati)\n2. Poi Step 3 (Crea embedding)');
      } else {
        appendLog('[INFO] Stato avvio: ' + data.status);
      }

    } catch (e) {
      appendLog('[ERROR] Errore nell’avvio server chat: ' + e.message);
    }
  }

  setTimeout(checkChatServerStatus, 1000);
}

// ── Site Map ──────────────────────────────────────────────────────────────────
async function fetchAndRenderSiteMap() {
  const url = getUrl();
  if (!url) {
    appendLog("[ERROR] Nessun URL inserito");
    return;
  }
  
  appendLog("[INFO] Caricando mappa sito dal backend...");
  try {
    const r = await fetch(`/api/site-map/?url=${encodeURIComponent(url)}`);
    if (!r.ok) {
      appendLog("[ERROR] Mappa sito non trovata. Verifica che lo step 1 sia stato completato.");
      console.error('API Response:', r.status, r.statusText);
      return;
    }
    siteMapData = await r.json();
    appendLog(`✓ Mappa caricata: ${siteMapData.total} URL, base: ${siteMapData.base_url}`);
    
    // Attendi che il tab sia visibile prima di renderizzare
    await new Promise(resolve => setTimeout(resolve, 100));
    
    renderTree(siteMapData.root);
    updateSiteMapCount();
    appendLog(`✓ Mappa visualizzata`);
  } catch (e) {
    appendLog(`[ERROR] Errore nel caricamento della mappa: ${e.message}`);
    console.error('Fetch error:', e);
  }
}

function renderTree(root) {
  if (!root) return;
  
  // Ottieni le dimensioni del container; se non disponibili (tab hidden), usa defaults
  const canvas = document.getElementById('site-map-canvas');
  let width = canvas ? canvas.clientWidth : 0;
  let height = canvas ? canvas.clientHeight : 0;
  
  // Se il container è hidden (width/height = 0), forza dimensioni ragionevoli
  if (width === 0) width = 800;
  if (height === 0) height = 600;
  
  const margin = { top: 20, right: 40, bottom: 20, left: 40 };
  const svg = d3.select("#site-map-canvas")
    .attr("viewBox", `0 0 ${width} ${height}`);  // ✅ Corretto: stringa, non array
  
  svg.selectAll("*").remove();
  
  const g = svg.append("g")
    .attr("transform", `translate(${margin.left},${margin.top})`);
  
  const treeLayout = d3.tree()
    .size([width - margin.left - margin.right, height - margin.top - margin.bottom]);
  
  const hierarchy = d3.hierarchy(root);
  const treeData = treeLayout(hierarchy);
  
  siteMapNodes = treeData.descendants();
  
  // Links
  g.selectAll(".link")
    .data(treeData.links())
    .enter()
    .append("line")
    .attr("class", "link")
    .attr("x1", d => d.source.x)
    .attr("y1", d => d.source.y)
    .attr("x2", d => d.target.x)
    .attr("y2", d => d.target.y)
    .attr("stroke", "var(--border)")
    .attr("stroke-width", 1);
  
  // Nodes
  const nodes = g.selectAll(".node")
    .data(siteMapNodes)
    .enter()
    .append("circle")
    .attr("class", "node")
    .attr("cx", d => d.x)
    .attr("cy", d => d.y)
    .attr("r", d => d.data.selected ? 6 : 4)
    .attr("fill", d => d.data.depth === 0 ? "var(--accent)" : (d.data.selected ? "var(--green)" : "var(--text-muted)"))
    .attr("opacity", 0.8)
    .style("cursor", "pointer")
    .on("click", function(event, d) {
      event.stopPropagation();
      toggleNodeSelection(d);
      renderTree(siteMapData.root);
      updateSiteMapCount();
    });
  
  // Labels (mostra solo path, non full URL)
  g.selectAll(".label")
    .data(siteMapNodes.filter(d => d.depth > 0))
    .enter()
    .append("text")
    .attr("class", "label")
    .attr("x", d => d.x + 10)
    .attr("y", d => d.y + 4)
    .attr("font-size", "10px")
    .attr("fill", "var(--text-dim)")
    .text(d => d.data.url.split('/').slice(-1)[0] || '/')
    .style("pointer-events", "none");
  
  // Zoom
  const zoom = d3.zoom().on("zoom", (event) => {
    g.attr("transform", event.transform);
  });
  svg.call(zoom);
}

function toggleNodeSelection(node) {
  if (node.data.depth === 0) return;  // Skip root
  
  const isSelected = node.data.selected;
  
  // Toggle il nodo stesso
  node.data.selected = !isSelected;
  
  // Ricorsivamente toggle tutti i figli
  if (node.children) {
    node.children.forEach(child => {
      setNodeSelection(child, !isSelected);
    });
  }
}

function setNodeSelection(node, selected) {
  node.data.selected = selected;
  if (node.children) {
    node.children.forEach(child => {
      setNodeSelection(child, selected);
    });
  }
}

function selectAllSiteMap() {
  siteMapNodes.forEach(node => {
    if (node.data.depth > 0) node.data.selected = true;
  });
  renderTree(siteMapData.root);
  updateSiteMapCount();
  document.getElementById('btnConfirmSelection').disabled = false;
}

function deselectAllSiteMap() {
  siteMapNodes.forEach(node => {
    if (node.data.depth > 0) node.data.selected = false;
  });
  renderTree(siteMapData.root);
  updateSiteMapCount();
  document.getElementById('btnConfirmSelection').disabled = false;
}

function updateSiteMapCount() {
  if (!siteMapNodes) return;
  const total = siteMapNodes.filter(n => n.data.depth > 0).length;
  const selected = siteMapNodes.filter(n => n.data.depth > 0 && n.data.selected).length;
  siteMapSelectedCount = selected;
  document.getElementById('siteMapCount').textContent = `${selected} / ${total}`;
}

async function reloadSiteMap() {
  const url = getUrl();
  if (!url) {
    appendLog("[INFO] Nessun URL inserito");
    return;
  }
  
  appendLog("[INFO] Ricaricando mappa sito...");
  try {
    const r = await fetch(`/api/site-map/?url=${encodeURIComponent(url)}`);
    if (!r.ok) {
      appendLog("[ERROR] Mappa sito non trovata per questo dominio. Esegui prima lo Step 1.");
      return;
    }
    siteMapData = await r.json();
    renderTree(siteMapData.root);
    updateSiteMapCount();
    appendLog(`✓ Mappa ricaricata: ${siteMapData.total} URL totali`);
  } catch (e) {
    appendLog(`[ERROR] Errore nel caricamento della mappa: ${e.message}`);
  }
}

function getSelectedUrls() {
  const selected = [];
  function dfs(node) {
    if (node.data.depth > 0 && node.data.selected) {
      selected.push(node.data.url);
    }
    if (node.children) {
      node.children.forEach(child => dfs(child));
    }
  }
  siteMapNodes.forEach(node => dfs(node));
  return selected;
}

async function confirmSelection() {
  const url = getUrl();
  const selectedUrls = getSelectedUrls();
  
  if (selectedUrls.length === 0) {
    alert("Seleziona almeno un URL");
    return;
  }
  
  try {
    const r = await fetch('/api/site-map/confirm', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url, selected_urls: selectedUrls })
    });
    
    if (!r.ok) throw new Error('Errore nel salvataggio della selezione');
    
    appendLog(`✓ Selezione confermata: ${selectedUrls.length} URL`);
    document.getElementById('btnConfirmSelection').disabled = true;
    
    // Avvia il crawl con il filtro
    await startCrawlFiltered(url);
  } catch (e) {
    appendLog(`✗ Errore conferma: ${e.message}`);
  }
}

async function startCrawlFiltered(url) {
  const source = new EventSource(`/pipeline/stream/step1/crawl-filtered?url=${encodeURIComponent(url)}`);
  activeEventSource = source;
  
  appendLog("[CRAWL FILTERED START]");
  setStatus('running', '⏳ Crawl filtrato in corso...');
  
  source.onmessage = (event) => {
    const msg = event.data;
    if (msg === '__DISCOVERY_COMPLETE__') return;
    if (msg === '[EXIT]') {
      source.close();
      activeEventSource = null;
      setStatus('done', '✅ Crawl completato');
      _resetStep1Buttons();
    } else {
      appendLog(msg);
    }
  };
  
  source.onerror = () => {
    source.close();
    activeEventSource = null;
    appendLog("[❌ ERRORE NEL CRAWL]");
    setStatus('error', '❌ Errore nel crawl');
    _resetStep1Buttons();
  };
}

// ── Chat ──────────────────────────────────────────────────────────────────────
async function sendChatMessage() {
  const input = document.getElementById('chatInput');
  const text  = input.value.trim();
  if (!text || !chatServerRunning) return;
  input.value = '';
  const empty = document.getElementById('chatEmptyState');
  if (empty) empty.style.display = 'none';

  appendUserMessage(text);
  const loaderId = appendTypingIndicator();
  try {
    const r = await fetch(CHAT_API_BASE + '/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message: text }) });
    if (!r.ok) throw new Error('Errore API Server');
    const data = await r.json();
    removeElement(loaderId);
    appendBotMessage(data.answer, data.sources);
  } catch (e) {
    removeElement(loaderId);
    appendBotMessage('❌ Errore di comunicazione col server. Controlla che il processo sia ancora attivo o prova a riavviarlo.');
  }
}

function appendUserMessage(text) {
  _insertChat(`<div class="chat-msg-wrapper user"><div class="chat-bubble">${esc(text)}</div></div>`);
}

function appendBotMessage(text, sources) {
  let src = '';
  if (sources && sources.length) {
    const u = [...new Set(sources.map(s => s.url || s.source))];
    src = '<div class="chat-sources">Sorgenti:<br>' + u.map(s => `<span class="chat-source-item">${esc(s)}</span>`).join('') + '</div>';
  }

  const markdown = text || '';
  const html = DOMPurify.sanitize(marked.parse(markdown));

  _insertChat(`<div class="chat-msg-wrapper bot"><div class="chat-bubble">${html}${src}</div></div>`);
}

function appendTypingIndicator() {
  const id = 'loader-' + Date.now();
  _insertChat(`<div class="chat-msg-wrapper bot" id="${id}"><div class="chat-bubble" style="padding:10px 16px"><div class="typing-indicator"><span></span><span></span><span></span></div></div></div>`);
  return id;
}

function _insertChat(html) {
  const p = document.getElementById('chatMessages');
  p.insertAdjacentHTML('beforeend', html);
  p.scrollTop = p.scrollHeight;
}

function removeElement(id) { const el = document.getElementById(id); if (el) el.remove(); }
</script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js"></script>
</body>
</html>

--- END OF FILE: templates/index.html ---
----------------------------------------

--- START OF FILE: routers/files.py ---

"""
routers/files.py

Endpoint per la gestione dei file scraped:
- lista file per dominio
- preview/edit contenuto markdown
- serve file binari (pdf, doc, …) per visualizzazione
- applica selezione (sposta in/da ignored/)
"""

import mimetypes
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List

from config import RAG_PIPELINE_PATH
from services.file_manager import (
    list_files,
    apply_selection,
    get_file_content,
    save_file_content,
    get_raw_file_path,
    list_domains,
    get_site_name,
    delete_files,
)

router = APIRouter(prefix="/files", tags=["files"])


# ── Pydantic models ───────────────────────────────────────────────────────────

class FileEntry(BaseModel):
    filename: str
    rel_path: str
    file_type: str
    selected: bool
    size_bytes: int


class SelectionRequest(BaseModel):
    domain: str
    selected_filenames: List[str]


class SaveRequest(BaseModel):
    content: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/domains")
async def get_domains():
    """Ritorna la lista dei domini disponibili in data/raw/."""
    return {"domains": list_domains(RAG_PIPELINE_PATH)}


@router.get("/domain-from-url")
async def domain_from_url(url: str):
    """Ritorna il nome del dominio (cartella) dato un URL."""
    return {"domain": get_site_name(url)}


@router.get("/list/{domain}")
async def get_files(domain: str):
    """Lista tutti i file (attivi + ignorati) per il dominio dato."""
    files = list_files(RAG_PIPELINE_PATH, domain)
    return {
        "domain": domain,
        "files": [
            FileEntry(
                filename=f.filename,
                rel_path=f.rel_path,
                file_type=f.file_type,
                selected=f.selected,
                size_bytes=f.size_bytes,
            )
            for f in files
        ],
        "total": len(files),
        "selected_count": sum(1 for f in files if f.selected),
    }


@router.get("/preview/{domain}/{rel_path:path}")
async def preview_file(domain: str, rel_path: str):
    """Ritorna il contenuto completo di un file .md."""
    content = get_file_content(RAG_PIPELINE_PATH, domain, rel_path)
    if content == "" and not rel_path.endswith(".md"):
        raise HTTPException(status_code=400, detail="Solo file .md supportati per preview testuale")
    if content == "":
        raise HTTPException(status_code=404, detail="File non trovato")
    return {"filename": rel_path, "content": content}


@router.put("/save/{domain}/{rel_path:path}")
async def save_file(domain: str, rel_path: str, req: SaveRequest):
    """
    Sovrascrive il contenuto di un file .md.
    Scrittura atomica: .tmp → os.replace().
    """
    if not rel_path.endswith(".md"):
        raise HTTPException(status_code=400, detail="Solo file .md sono modificabili")
    try:
        found = save_file_content(RAG_PIPELINE_PATH, domain, rel_path, req.content)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore nel salvataggio: {e}")
    if not found:
        raise HTTPException(status_code=404, detail="File non trovato")
    return {"status": "ok", "filename": rel_path}


@router.get("/raw/{domain}/{subpath:path}")
async def serve_raw_file(domain: str, subpath: str):
    """
    Serve un file binario (pdf, doc, …) dalla raw dir del dominio.
    Il subpath è relativo alla raw dir, es. "downloads/documento.pdf".
    Usato dalla UI per visualizzare PDF e scaricare documenti.
    """
    abs_path = get_raw_file_path(RAG_PIPELINE_PATH, domain, subpath)
    if abs_path is None:
        raise HTTPException(status_code=404, detail="File non trovato")
    media_type, _ = mimetypes.guess_type(abs_path)
    media_type = media_type or "application/octet-stream"
    return FileResponse(abs_path, media_type=media_type)


class DeleteRequest(BaseModel):
    domain: str
    rel_paths: List[str]


@router.post("/delete")
async def delete_file_batch(req: DeleteRequest):
    """Cancella file dal filesystem. Restituisce report dettagliato parziale."""
    if not req.domain or not isinstance(req.rel_paths, list) or len(req.rel_paths) == 0:
        raise HTTPException(status_code=400, detail="domain e rel_paths richiesti (almeno 1)")

    result = delete_files(RAG_PIPELINE_PATH, req.domain, req.rel_paths)
    return {
        "status": "ok",
        "domain": req.domain,
        **result,
    }


@router.post("/apply-selection")
async def apply_file_selection(req: SelectionRequest):
    """
    Applica la selezione: sposta i file non selezionati in ignored/
    e riporta in root quelli ri-selezionati.
    """
    result = apply_selection(RAG_PIPELINE_PATH, req.domain, req.selected_filenames)
    return {
        "status": "ok",
        "domain": req.domain,
        **result,
    }

--- END OF FILE: routers/files.py ---
----------------------------------------

--- START OF FILE: routers/pipeline.py ---

"""
routers/pipeline.py

Endpoint per l'esecuzione degli step della pipeline RAG.
Usa Server-Sent Events (SSE) per streamare i log in tempo reale.
"""

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from services.runner import (
    build_step1_command,
    build_pipeline_command,
    stream_command,
    run_discovery_only,
    run_crawl_with_filter,
    start_chat_server,
    stop_chat_server,
    is_chat_server_running,
    is_chat_server_ready,
    get_chat_server_pid,
    get_chat_server_logs,
    check_kb_preflight,
)

router = APIRouter(prefix="/pipeline", tags=["pipeline"])


class ChatStartRequest(BaseModel):
    url: str


class CrawlFilteredRequest(BaseModel):
    url: str
    selected_urls: list[str]


@router.get("/stream/step1")
async def stream_step1(
    url: str,
    single_page: bool = False,
    no_files: bool = False,
    overwrite: bool = False,
    max_depth: int = 3,
    interactive_crawl: bool = False,
):
    if interactive_crawl:
        # Redirect alla logica a due fasi: discovery first
        return StreamingResponse(
            run_discovery_only(url, max_depth),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    
    # Comportamento standard (non interattivo)
    cmd = build_step1_command(
        url=url,
        single_page=single_page,
        no_files=no_files,
        overwrite=overwrite,
        max_depth=max_depth,
        interactive_crawl=False,
    )
    return StreamingResponse(
        stream_command(cmd),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/stream/pipeline")
async def stream_pipeline(
    url: str,
    steps: str = "2,3,4",
    no_files: bool = False,
    overwrite: bool = False,
):
    cmd = build_pipeline_command(
        url=url,
        steps=steps,
        no_files=no_files,
        overwrite=overwrite,
    )
    return StreamingResponse(
        stream_command(cmd),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/stream/step1/discover")
async def stream_step1_discover(url: str, max_depth: int = 3):
    """
    SSE: esegue solo la discovery (Fase 1).
    Alla fine, emette un evento speciale: data: __DISCOVERY_COMPLETE__
    La GUI usa questo segnale per attivare il tab "Mappa sito".
    """
    return StreamingResponse(
        run_discovery_only(url, max_depth),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/stream/step1/crawl-filtered")
async def stream_step1_crawl_filtered(
    url: str,
    no_files: bool = False,
    overwrite: bool = False,
):
    """
    SSE: esegue il crawl usando la selezione confermata via /site-map/confirm.
    La selezione deve essere già presente dal router site_map.
    """
    from routers.site_map import _pending_selections
    from services.file_manager import get_site_name
    
    domain = get_site_name(url)
    selected_urls = _pending_selections.get(domain)
    
    if not selected_urls:
        return StreamingResponse(
            _error_stream("Errore: nessuna selezione confermata. Usa /site-map/confirm prima."),
            status_code=409,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    
    return StreamingResponse(
        run_crawl_with_filter(url, selected_urls, no_files, overwrite),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _error_stream(message: str):
    """Helper per generare uno stream di errore."""
    yield f"data: [ERROR] {message}\n\n"
    yield "data: [EXIT]\n\n"




@router.post("/chat-server/start")
async def api_start_chat(req: ChatStartRequest):
    result = await start_chat_server(req.url)
    return result


@router.post("/chat-server/stop")
async def api_stop_chat():
    success = await stop_chat_server()
    return {"status": "stopped" if success else "not_running"}


@router.get("/chat-server/status")
async def api_status_chat():
    running = is_chat_server_running()
    ready, last_error = await is_chat_server_ready() if running else (False, None)
    return {"running": running, "ready": ready, "pid": get_chat_server_pid(), "last_error": last_error}


@router.get("/chat-server/readiness")
async def api_readiness_chat():
    running = is_chat_server_running()
    ready, last_error = await is_chat_server_ready() if running else (False, None)
    return {"running": running, "ready": ready, "pid": get_chat_server_pid(), "last_error": last_error}


@router.get("/chat-server/preflight")
async def api_preflight_chat(url: str):
    """
    Preflight check: valida se il knowledge base è disponibile per il dominio.
    Utile per mostrare errori prima di avviare effettivamente la chat.
    """
    result = check_kb_preflight(url)
    return result


@router.get("/chat-server/logs")
async def api_chat_server_logs(cursor: int = 0):
    lines, next_cursor = await get_chat_server_logs(cursor)
    running = is_chat_server_running()
    ready, last_error = await is_chat_server_ready() if running else (False, None)
    return {
        "lines": lines,
        "next_cursor": next_cursor,
        "running": running,
        "ready": ready,
        "pid": get_chat_server_pid(),
        "last_error": last_error,
    }

--- END OF FILE: routers/pipeline.py ---
----------------------------------------

--- START OF FILE: routers/site_map.py ---

"""
gui/routers/site_map.py

Router FastAPI per la gestione della mappa del sito:
- Lettura da XML
- Gestione della selezione e conferma
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Dict
from pathlib import Path
import os

from services.file_manager import get_site_name
from services.site_map_service import load_site_map_json, get_site_map_path
from config import RAG_PIPELINE_DIR, DATA_DIR

router = APIRouter(prefix="/api/site-map", tags=["site-map"])

# Dizionario globale per le selezioni in sospeso (keyed by domain)
_pending_selections: Dict[str, List[str]] = {}


class ConfirmSelectionRequest(BaseModel):
    url: str
    selected_urls: List[str]


async def _get_site_map_impl(url: str):
    """
    GET /api/site-map?url={url}
    
    Ritorna la struttura JSON della mappa del sito.
    Risposta:
    {
      "base_url": "https://...",
      "generated": "2024-01-01T12:00:00",
      "root": {...},
      "total": 42
    }
    
    404 se non esiste ancora.
    """
    domain = get_site_name(url)
    site_map_data = load_site_map_json(str(DATA_DIR), domain)
    
    if site_map_data is None:
        raise HTTPException(
            status_code=404,
            detail=f"Mappa del sito non trovata per il dominio {domain}",
        )
    
    return site_map_data


@router.get("")
@router.get("/")
async def get_site_map(url: str):
    """Compat endpoint for both /api/site-map and /api/site-map/."""
    return await _get_site_map_impl(url)


@router.get("/status")
async def get_site_map_status(url: str):
    """
    GET /api/site-map/status?url={url}
    
    Ritorna lo stato della mappa del sito.
    Risposta: { "ready": bool, "url_count": int, "path": str | null }
    
    Usato dal frontend per polling dopo discover_only.
    """
    domain = get_site_name(url)
    site_map_path = get_site_map_path(str(DATA_DIR), domain)
    site_map_data = load_site_map_json(str(DATA_DIR), domain)
    
    return {
        "ready": site_map_data is not None,
        "url_count": site_map_data["total"] if site_map_data else 0,
        "path": site_map_path,
    }


@router.post("/confirm")
async def confirm_selection(req: ConfirmSelectionRequest):
    """
    POST /api/site-map/confirm
    
    Body:
    {
      "url": "https://...",
      "selected_urls": ["https://.../page1", "https://.../page2", ...]
    }
    
    Risposta:
    {
      "ok": true,
      "count": 12
    }
    
    Salva la selezione in memoria e sblocca il crawl in attesa da parte di
    run_crawl_with_filter().
    """
    domain = get_site_name(req.url)
    _pending_selections[domain] = req.selected_urls
    
    return {
        "ok": True,
        "count": len(req.selected_urls),
    }


@router.get("/selection")
async def get_selection(url: str):
    """
    GET /api/site-map/selection?url={url}
    
    Ritorna la selezione confermata, oppure null se non ancora confermata.
    
    Risposta:
    {
      "selected_urls": ["https://.../page1", ...],
      "confirmed": true
    }
    o
    {
      "selected_urls": null,
      "confirmed": false
    }
    """
    domain = get_site_name(url)
    selected = _pending_selections.get(domain)
    
    if selected is None:
        return {
            "selected_urls": None,
            "confirmed": False,
        }
    
    return {
        "selected_urls": selected,
        "confirmed": True,
    }


def clear_selection(url: str) -> None:
    """
    Pulisce la selezione in memoria per un dominio.
    Usato internamente dopo che il crawl è completato.
    """
    domain = get_site_name(url)
    _pending_selections.pop(domain, None)


--- END OF FILE: routers/site_map.py ---
----------------------------------------

