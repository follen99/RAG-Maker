"""
server.py — Entry point della GUI FastAPI per la pipeline RAG.

Avvio:
    ../rag_pipeline/.venv/bin/python -m uvicorn server:app --reload --port 8080

Oppure tramite run.sh nella stessa cartella.
"""

import sys
import os
from pathlib import Path

# Assicura che i moduli locali (routers/, services/) siano importabili
sys.path.insert(0, str(Path(__file__).parent))

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from routers.pipeline import router as pipeline_router
from routers.files import router as files_router

app = FastAPI(
    title="RAG Pipeline GUI",
    description="Interfaccia web per la gestione della pipeline RAG",
    version="1.0.0",
)

# Static files & templates
_BASE = Path(__file__).parent
app.mount("/static", StaticFiles(directory=str(_BASE / "static")), name="static")
templates = Jinja2Templates(directory=str(_BASE / "templates"))

# Routers
app.include_router(pipeline_router)
app.include_router(files_router)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/health")
async def health():
    return {"status": "ok"}