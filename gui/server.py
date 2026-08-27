"""
server.py — Entry point della GUI FastAPI per la pipeline RAG.

Avvio:
    ../rag_pipeline/.venv/bin/python -m uvicorn server:app --reload --port 8080

Oppure tramite run.sh nella stessa cartella.
"""

import sys
from pathlib import Path

# Assicura che i moduli locali (routers/, services/, config.py) siano importabili
sys.path.insert(0, str(Path(__file__).parent))

import httpx
from fastapi import FastAPI, Request
from fastapi import HTTPException
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from routers.pipeline import router as pipeline_router
from routers.files import router as files_router
from routers.site_map import router as site_map_router

app = FastAPI(
    title="RAG Pipeline GUI",
    description="Interfaccia web per la gestione della pipeline RAG",
    version="1.1.0",
)

_BASE = Path(__file__).parent
_STATIC_DIR = _BASE / "static"
_STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(_BASE / "templates"))

app.include_router(pipeline_router)
app.include_router(files_router)
app.include_router(site_map_router)


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def proxy_api(path: str, request: Request):
    """Proxy verso il backend RAG (host/porta dinamici, allineati a runner)."""
    from services.runner import CHAT_BACKEND_HOST, get_chat_backend_port
    url = f"http://{CHAT_BACKEND_HOST}:{get_chat_backend_port()}/api/{path}"
    body = await request.body()
    headers = {k: v for k, v in request.headers.items() if k.lower() not in {
        "host", "content-length", "accept-encoding", "connection", "keep-alive", "upgrade", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding"
    }}

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.request(
                request.method,
                url,
                headers=headers,
                params=request.query_params,
                content=body,
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Backend API non raggiungibile su {url}: {exc}",
        ) from exc

    excluded_headers = {"content-length", "transfer-encoding", "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "upgrade"}
    response_headers = {k: v for k, v in resp.headers.items() if k.lower() not in excluded_headers}

    return Response(content=resp.content, status_code=resp.status_code, headers=response_headers)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    # Starlette >=1.0 expects the request before the template name
    return templates.TemplateResponse(request, "index.html")


@app.get("/health")
async def health():
    return {"status": "ok"}