"""
services/runner.py

Esegue main.py come subprocess usando il venv di rag_pipeline,
streama stdout/stderr riga per riga via asyncio.
Gestisce anche l'avvio/stop in background dello step 4 (Chat).
"""

import asyncio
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


async def start_chat_server(url: str) -> bool:
    global _chat_process

    if is_chat_server_running():
        return False

    cmd = [get_python_executable(), str(MAIN_PY), url, "--steps", "4"]

    _chat_process = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(RAG_PIPELINE_DIR),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
        preexec_fn=os.setsid if os.name == "posix" else None,
    )
    _write_pid(_chat_process.pid)
    return True


async def stop_chat_server() -> bool:
    global _chat_process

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