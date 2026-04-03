"""
routers/pipeline.py

Endpoint per l'esecuzione degli step della pipeline RAG.
Usa Server-Sent Events (SSE) per streamare i log in tempo reale.
"""

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from services.runner import (
    build_step1_command,
    build_pipeline_command,
    stream_command,
    run_discovery_only,
    run_crawl_with_filter,
    start_chat_server,
    stop_chat_server,
    is_chat_server_running,
    is_chat_server_ready,
    get_chat_server_pid,
    get_chat_server_logs,
    check_kb_preflight,
)

router = APIRouter(prefix="/pipeline", tags=["pipeline"])


class ChatStartRequest(BaseModel):
    url: str


class CrawlFilteredRequest(BaseModel):
    url: str
    selected_urls: list[str]


@router.get("/stream/step1")
async def stream_step1(
    url: str,
    single_page: bool = False,
    no_files: bool = False,
    overwrite: bool = False,
    max_depth: int = 3,
    interactive_crawl: bool = False,
):
    if interactive_crawl:
        # Redirect alla logica a due fasi: discovery first
        return StreamingResponse(
            run_discovery_only(url, max_depth),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    
    # Comportamento standard (non interattivo)
    cmd = build_step1_command(
        url=url,
        single_page=single_page,
        no_files=no_files,
        overwrite=overwrite,
        max_depth=max_depth,
        interactive_crawl=False,
    )
    return StreamingResponse(
        stream_command(cmd),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/stream/pipeline")
async def stream_pipeline(
    url: str,
    steps: str = "2,3,4",
    no_files: bool = False,
    overwrite: bool = False,
):
    cmd = build_pipeline_command(
        url=url,
        steps=steps,
        no_files=no_files,
        overwrite=overwrite,
    )
    return StreamingResponse(
        stream_command(cmd),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/stream/step1/discover")
async def stream_step1_discover(url: str, max_depth: int = 3):
    """
    SSE: esegue solo la discovery (Fase 1).
    Alla fine, emette un evento speciale: data: __DISCOVERY_COMPLETE__
    La GUI usa questo segnale per attivare il tab "Mappa sito".
    """
    return StreamingResponse(
        run_discovery_only(url, max_depth),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/stream/step1/crawl-filtered")
async def stream_step1_crawl_filtered(
    url: str,
    no_files: bool = False,
    overwrite: bool = False,
):
    """
    SSE: esegue il crawl usando la selezione confermata via /site-map/confirm.
    La selezione deve essere già presente dal router site_map.
    """
    from routers.site_map import _pending_selections
    from services.file_manager import get_site_name
    
    domain = get_site_name(url)
    selected_urls = _pending_selections.get(domain)
    
    if not selected_urls:
        return StreamingResponse(
            _error_stream("Errore: nessuna selezione confermata. Usa /site-map/confirm prima."),
            status_code=409,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    
    return StreamingResponse(
        run_crawl_with_filter(url, selected_urls, no_files, overwrite),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _error_stream(message: str):
    """Helper per generare uno stream di errore."""
    yield f"data: [ERROR] {message}\n\n"
    yield "data: [EXIT]\n\n"




@router.post("/chat-server/start")
async def api_start_chat(req: ChatStartRequest):
    result = await start_chat_server(req.url)
    return result


@router.post("/chat-server/stop")
async def api_stop_chat():
    success = await stop_chat_server()
    return {"status": "stopped" if success else "not_running"}


@router.get("/chat-server/status")
async def api_status_chat():
    running = is_chat_server_running()
    ready, last_error = await is_chat_server_ready() if running else (False, None)
    return {"running": running, "ready": ready, "pid": get_chat_server_pid(), "last_error": last_error}


@router.get("/chat-server/readiness")
async def api_readiness_chat():
    running = is_chat_server_running()
    ready, last_error = await is_chat_server_ready() if running else (False, None)
    return {"running": running, "ready": ready, "pid": get_chat_server_pid(), "last_error": last_error}


@router.get("/chat-server/preflight")
async def api_preflight_chat(url: str):
    """
    Preflight check: valida se il knowledge base è disponibile per il dominio.
    Utile per mostrare errori prima di avviare effettivamente la chat.
    """
    result = check_kb_preflight(url)
    return result


@router.get("/chat-server/logs")
async def api_chat_server_logs(cursor: int = 0):
    lines, next_cursor = await get_chat_server_logs(cursor)
    running = is_chat_server_running()
    ready, last_error = await is_chat_server_ready() if running else (False, None)
    return {
        "lines": lines,
        "next_cursor": next_cursor,
        "running": running,
        "ready": ready,
        "pid": get_chat_server_pid(),
        "last_error": last_error,
    }