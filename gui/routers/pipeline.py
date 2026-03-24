"""
routers/pipeline.py

Endpoint per l'esecuzione degli step della pipeline RAG.
Usa Server-Sent Events (SSE) per streamare i log in tempo reale.
"""

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional

from services.runner import (
    build_step1_command,
    build_pipeline_command,
    stream_command,
    start_chat_server,
    stop_chat_server,
    is_chat_server_running
)

router = APIRouter(prefix="/pipeline", tags=["pipeline"])


class Step1Request(BaseModel):
    url: str
    single_page: bool = False
    no_files: bool = False
    overwrite: bool = False
    max_depth: int = 3


class PipelineRequest(BaseModel):
    url: str
    steps: str = "2,3,4"
    no_files: bool = False
    overwrite: bool = False


class ChatStartRequest(BaseModel):
    url: str


@router.post("/run/step1")
async def run_step1(req: Step1Request):
    return {"status": "use GET /pipeline/stream/step1 with query params"}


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


# --- ENDPOINT PER IL SERVER CHAT (STEP 4) ---

@router.post("/chat-server/start")
async def api_start_chat(req: ChatStartRequest):
    success = await start_chat_server(req.url)
    return {"status": "started" if success else "already_running"}

@router.post("/chat-server/stop")
async def api_stop_chat():
    success = await stop_chat_server()
    return {"status": "stopped" if success else "not_running"}

@router.get("/chat-server/status")
async def api_status_chat():
    return {"running": is_chat_server_running()}