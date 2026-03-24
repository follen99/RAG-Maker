"""
services/runner.py

Esegue main.py come subprocess usando il venv di rag_pipeline,
streama stdout/stderr riga per riga via asyncio.
"""

import asyncio
import os
import sys
from pathlib import Path
from typing import AsyncIterator, Optional

# Path assoluto della cartella rag_pipeline (calcolato rispetto a questo file)
# Struttura: test-scraperv2/gui/services/runner.py
#            test-scraperv2/rag_pipeline/
_GUI_DIR = Path(__file__).parent.parent          # test-scraperv2/gui/
_PROJECT_ROOT = _GUI_DIR.parent                  # test-scraperv2/
RAG_PIPELINE_DIR = _PROJECT_ROOT / "rag_pipeline"
VENV_PYTHON = RAG_PIPELINE_DIR / ".venv" / "bin" / "python"
MAIN_PY = RAG_PIPELINE_DIR / "main.py"


def get_python_executable() -> str:
    """Ritorna il path dell'eseguibile Python corretto."""
    if VENV_PYTHON.exists():
        return str(VENV_PYTHON)
    # Fallback: python del sistema
    return sys.executable


def build_step1_command(
    url: str,
    single_page: bool = False,
    no_files: bool = False,
    overwrite: bool = False,
    max_depth: int = 3,
) -> list[str]:
    """Costruisce il comando per lo step 1 (crawl)."""
    python = get_python_executable()
    cmd = [python, str(MAIN_PY), url, "--steps", "1"]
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
    """Costruisce il comando per gli step 2-3-4."""
    python = get_python_executable()
    cmd = [python, str(MAIN_PY), url, "--steps", steps]
    if no_files:
        cmd.append("--no-files")
    if overwrite:
        cmd.append("--overwrite")
    return cmd


async def stream_command(cmd: list[str]) -> AsyncIterator[str]:
    """
    Esegue il comando e yielda le righe di output (stdout + stderr) man mano.
    Ogni riga è una stringa SSE-formatted: "data: <testo>\n\n"
    """
    env = os.environ.copy()
    # Forza output unbuffered
    env["PYTHONUNBUFFERED"] = "1"

    yield f"data: [CMD] {' '.join(cmd)}\n\n"

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,  # merge stderr in stdout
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