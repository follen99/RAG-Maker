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


@router.get("/stream/step1")
async def stream_step1(
    url: str,
    single_page: bool = False,
    no_files: bool = False,
    overwrite: bool = False,
    max_depth: int = 3,
):
    cmd = build_step1_command(
        url=url,
        single_page=single_page,
        no_files=no_files,
        overwrite=overwrite,
        max_depth=max_depth,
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


# Chat server (step 4)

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