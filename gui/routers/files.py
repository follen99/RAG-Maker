"""
routers/files.py

Endpoint per la gestione dei file scraped:
- lista file per dominio
- preview contenuto
- applica selezione (sposta in/da ignored/)
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List
from pathlib import Path

from services.file_manager import (
    list_files,
    apply_selection,
    get_file_content,
    list_domains,
    get_site_name,
    ScrapedFile,
)

router = APIRouter(prefix="/files", tags=["files"])

# Path di rag_pipeline relativo a questo file
_GUI_DIR = Path(__file__).parent.parent
_PROJECT_ROOT = _GUI_DIR.parent
RAG_PIPELINE_PATH = str(_PROJECT_ROOT / "rag_pipeline")


class FileEntry(BaseModel):
    filename: str
    rel_path: str
    file_type: str
    selected: bool
    size_bytes: int
    preview: str


class SelectionRequest(BaseModel):
    domain: str
    selected_filenames: List[str]


@router.get("/domains")
async def get_domains():
    """Ritorna la lista dei domini disponibili in data/raw/."""
    return {"domains": list_domains(RAG_PIPELINE_PATH)}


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
                preview=f.preview,
            )
            for f in files
        ],
        "total": len(files),
        "selected_count": sum(1 for f in files if f.selected),
    }


@router.get("/domain-from-url")
async def domain_from_url(url: str):
    """Ritorna il nome del dominio (cartella) dato un URL."""
    return {"domain": get_site_name(url)}


@router.get("/preview/{domain}/{filename}")
async def preview_file(domain: str, filename: str):
    """Ritorna il contenuto completo di un file .md."""
    content = get_file_content(RAG_PIPELINE_PATH, domain, filename)
    if not content:
        raise HTTPException(status_code=404, detail="File non trovato")
    return {"filename": filename, "content": content}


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