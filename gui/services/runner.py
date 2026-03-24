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
from pathlib import Path
from typing import AsyncIterator, Optional

_GUI_DIR = Path(__file__).parent.parent
_PROJECT_ROOT = _GUI_DIR.parent
RAG_PIPELINE_DIR = _PROJECT_ROOT / "rag_pipeline"
VENV_PYTHON = RAG_PIPELINE_DIR / ".venv" / "bin" / "python"
MAIN_PY = RAG_PIPELINE_DIR / "main.py"

# Variabile globale per mantenere il riferimento al processo del server chat
_chat_process: Optional[asyncio.subprocess.Process] = None


def get_python_executable() -> str:
    if VENV_PYTHON.exists():
        return str(VENV_PYTHON)
    return sys.executable


def build_step1_command(url: str, single_page: bool = False, no_files: bool = False, overwrite: bool = False, max_depth: int = 3) -> list[str]:
    cmd = [get_python_executable(), str(MAIN_PY), url, "--steps", "1"]
    if single_page: cmd.append("--single-page")
    if no_files: cmd.append("--no-files")
    if overwrite: cmd.append("--overwrite")
    if max_depth != 3: cmd.extend(["--max-depth", str(max_depth)])
    return cmd


def build_pipeline_command(url: str, steps: str = "2,3,4", no_files: bool = False, overwrite: bool = False) -> list[str]:
    cmd = [get_python_executable(), str(MAIN_PY), url, "--steps", steps]
    if no_files: cmd.append("--no-files")
    if overwrite: cmd.append("--overwrite")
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

# --- GESTIONE BACKGROUND SERVER CHAT (STEP 4) ---

async def start_chat_server(url: str) -> bool:
    global _chat_process
    
    if _chat_process is not None and _chat_process.returncode is None:
        return False

    cmd = [get_python_executable(), str(MAIN_PY), url, "--steps", "4"]
    
    # Su Linux/Mac usiamo preexec_fn=os.setsid per creare un "Process Group"
    # in modo da poter uccidere Uvicorn e tutti i suoi processi figli.
    _chat_process = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(RAG_PIPELINE_DIR),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
        preexec_fn=os.setsid if os.name == 'posix' else None
    )
    return True

async def stop_chat_server() -> bool:
    global _chat_process
    if _chat_process is None or _chat_process.returncode is not None:
        return False
    
    # Uccidiamo l'intero gruppo di processi per essere certi che Uvicorn muoia e liberi Qdrant
    if os.name == 'posix':
        try:
            os.killpg(os.getpgid(_chat_process.pid), signal.SIGTERM)
        except ProcessLookupError:
            pass
    else:
        _chat_process.terminate()
        
    try:
        await asyncio.wait_for(_chat_process.wait(), timeout=3.0)
    except asyncio.TimeoutError:
        if os.name == 'posix':
            try:
                os.killpg(os.getpgid(_chat_process.pid), signal.SIGKILL)
            except Exception: pass
        else:
            _chat_process.kill()
        
    _chat_process = None
    return True

def is_chat_server_running() -> bool:
    global _chat_process
    if _chat_process is None:
        return False
    return _chat_process.returncode is None