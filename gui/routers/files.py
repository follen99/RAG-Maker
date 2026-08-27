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
    delete_domain,
)
from services.runner import (
    is_chat_server_running,
    current_chat_site,
    stop_chat_server,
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


class DeleteDomainRequest(BaseModel):
    domain: str


@router.post("/delete-domain")
async def delete_domain_endpoint(req: DeleteDomainRequest):
    """
    Elimina TUTTI i dati di un dominio (raw + processed/chunk + vectorstore).
    Se il chat server sta servendo proprio quel dominio, viene fermato prima
    (rilascia il lock su Qdrant).
    """
    domain = (req.domain or "").strip()
    if not domain:
        raise HTTPException(status_code=400, detail="domain richiesto")

    # Ferma il chat server se sta servendo questo dominio (evita lock sul vectorstore).
    try:
        if is_chat_server_running() and (await current_chat_site()) == domain:
            await stop_chat_server()
    except Exception:
        pass  # best-effort: procediamo comunque con la rimozione

    try:
        result = delete_domain(RAG_PIPELINE_PATH, domain)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore eliminazione dominio: {e}")

    return {"status": "ok", "domain": domain, **result}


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