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
