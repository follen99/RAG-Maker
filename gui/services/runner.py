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

def _resolve_pid_file() -> Path:
    """
    Restituisce un path PID scrivibile.
    Priorita':
    1) env CHAT_PID_FILE
    2) DATA_DIR/.chat_server.pid
    3) /tmp/rag_pipeline_gui/.chat_server.pid
    """
    candidates: list[Path] = []

    env_pid = (os.getenv("CHAT_PID_FILE") or "").strip()
    if env_pid:
        candidates.append(Path(env_pid))

    candidates.append(Path(DATA_DIR) / ".chat_server.pid")
    candidates.append(Path("/tmp") / "rag_pipeline_gui" / ".chat_server.pid")

    for candidate in candidates:
        try:
            candidate.parent.mkdir(parents=True, exist_ok=True)
            with candidate.open("a", encoding="utf-8"):
                pass
            return candidate
        except Exception:
            continue

    # Fallback estremo: /tmp dovrebbe essere sempre scrivibile in container.
    return Path("/tmp/.chat_server.pid")


_PID_FILE = _resolve_pid_file()
_PORT_FILE = _PID_FILE.with_suffix(".port")
CHAT_BACKEND_HOST = os.getenv("RAG_BACKEND_HOST", "127.0.0.1")
# Porta preferita; se occupata (es. altro container sulla 5000) si sceglie una porta libera.
_PREFERRED_PORT = int(os.getenv("RAG_BACKEND_PORT", "5000"))
CHAT_BACKEND_STATUS_PATH = "/api/status"


def _write_port(port: int) -> None:
    try:
        _PORT_FILE.write_text(str(port))
    except Exception:
        pass


def _read_port() -> Optional[int]:
    try:
        return int(_PORT_FILE.read_text().strip())
    except Exception:
        return None


def _clear_port() -> None:
    try:
        _PORT_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def get_chat_backend_port() -> int:
    """Porta effettiva del backend chat (persistita all'avvio), altrimenti la preferita."""
    return _read_port() or _PREFERRED_PORT


def _port_is_free(host: str, port: int) -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def _pick_free_port(host: str) -> int:
    """Ritorna la porta preferita se libera, altrimenti una porta effimera libera."""
    if _port_is_free(host, _PREFERRED_PORT):
        return _PREFERRED_PORT
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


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
    # La porta è valida solo finché il backend è vivo: puliscila insieme al PID.
    _clear_port()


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
        conn = http.client.HTTPConnection(CHAT_BACKEND_HOST, get_chat_backend_port(), timeout=timeout)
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


def _probe_chat_site_sync(timeout: float = 1.0) -> Optional[str]:
    """Ritorna il site_name servito dal backend chat, o None se non raggiungibile."""
    try:
        conn = http.client.HTTPConnection(CHAT_BACKEND_HOST, get_chat_backend_port(), timeout=timeout)
        conn.request("GET", CHAT_BACKEND_STATUS_PATH)
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", errors="replace")
        conn.close()
        if resp.status != 200:
            return None
        data = json.loads(body)
        info = data.get("info", {}) if isinstance(data, dict) else {}
        site = info.get("site_name") if isinstance(info, dict) else None
        return site or None
    except Exception:
        return None


async def current_chat_site() -> Optional[str]:
    """site_name attualmente servito dal chat server (None se non attivo/raggiungibile)."""
    if not is_chat_server_running():
        return None
    return await asyncio.to_thread(_probe_chat_site_sync, 1.0)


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
    # Sceglie una porta libera (la preferita se disponibile) per evitare conflitti con
    # altri servizi già in ascolto sulla porta di default (es. un altro container sulla 5000).
    port = _pick_free_port(CHAT_BACKEND_HOST)
    _write_port(port)
    api_module = RAG_PIPELINE_DIR / "steps" / "step4_retrieve" / "api.py"
    cmd = [
        get_python_executable(),
        str(api_module),
        url,
        "--host",
        CHAT_BACKEND_HOST,
        "--port",
        str(port),
    ]

    async with _chat_log_lock:
        _chat_server_logs.clear()
        _append_chat_log(f'[CHAT] Avvio server chat (porta {port}) con URL: ' + url)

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