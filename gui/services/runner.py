"""
services/runner.py

Esegue main.py come subprocess usando il venv di rag_pipeline,
streama stdout/stderr riga per riga via asyncio.
Gestisce anche l'avvio/stop in background dello step 4 (Chat).
"""

import asyncio
import http.client
import os
import signal
import sys
from typing import AsyncIterator, Optional

from config import VENV_PYTHON, MAIN_PY, RAG_PIPELINE_DIR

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


def build_step1_command(
    url: str,
    single_page: bool = False,
    no_files: bool = False,
    overwrite: bool = False,
    max_depth: int = 3,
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
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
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


# ── Gestione background chat server (step 4) ──────────────────────────────────
#
# Il problema con --reload: uvicorn ricrea il modulo ad ogni modifica,
# azzerando _chat_process. Per sapere se il processo è ancora vivo usiamo
# un file PID su disco. Se esiste e il PID risponde, il server è attivo.

_PID_FILE = RAG_PIPELINE_DIR / ".chat_server.pid"
CHAT_BACKEND_HOST = "127.0.0.1"
CHAT_BACKEND_PORT = 5000
CHAT_BACKEND_STATUS_PATH = "/api/status"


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
    try:
        conn = http.client.HTTPConnection(CHAT_BACKEND_HOST, CHAT_BACKEND_PORT, timeout=timeout)
        conn.request("GET", CHAT_BACKEND_STATUS_PATH)
        resp = conn.getresponse()
        _ = resp.read()
        conn.close()
        if resp.status == 200:
            return True, None
        return False, f"HTTP {resp.status}"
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

    cmd = [get_python_executable(), str(MAIN_PY), url, "--steps", "4"]

    async with _chat_log_lock:
        _chat_server_logs.clear()
        _append_chat_log('[CHAT] Avvio server chat con URL: ' + url)

    _chat_process = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(RAG_PIPELINE_DIR),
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