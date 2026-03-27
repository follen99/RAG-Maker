"""
gui/config.py — Configurazione centralizzata dei path per la GUI RAG Pipeline.

Tutti i moduli devono importare da qui invece di ricalcolare i path
con Path(__file__).parent.parent.
"""

from pathlib import Path

# Radice del progetto (test-scraperv2/)
_GUI_DIR = Path(__file__).parent
PROJECT_ROOT = _GUI_DIR.parent

# Path alla pipeline RAG
RAG_PIPELINE_PATH = str(PROJECT_ROOT / "rag_pipeline")
RAG_PIPELINE_DIR  = PROJECT_ROOT / "rag_pipeline"

# Eseguibile Python del venv
VENV_PYTHON = RAG_PIPELINE_DIR / ".venv" / "bin" / "python"
MAIN_PY     = RAG_PIPELINE_DIR / "main.py"