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
import psutil
import subprocess
import json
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


@app.get("/api/system-stats")
async def get_system_stats():
    """Ottiene le informazioni di sistema: CPU, RAM, GPU."""
    stats = {}
    
    # CPU
    try:
        cpu_percent = psutil.cpu_percent(interval=1)
        cpu_count = psutil.cpu_count()
        cpu_freq = psutil.cpu_freq()
        stats['cpu'] = {
            'usage': cpu_percent,
            'cores': cpu_count,
            'freq_ghz': cpu_freq.current / 1000 if cpu_freq else 0
        }
    except Exception as e:
        stats['cpu'] = None
    
    # Memory
    try:
        mem = psutil.virtual_memory()
        stats['memory'] = {
            'total_gb': mem.total / (1024 ** 3),
            'used_gb': mem.used / (1024 ** 3),
            'usage_percent': mem.percent
        }
    except Exception as e:
        stats['memory'] = None
    
    # GPU (prova prima con nvidia-smi, poi con nvtop se available)
    gpu_data = []
    gpu_error = None
    
    try:
        # Prova nvidia-smi
        result = subprocess.run(
            ['nvidia-smi', '--query-gpu=index,name,utilization.gpu,utilization.memory,memory.used,memory.total,temperature.gpu,clocks.current.graphics',
             '--format=csv,noheader,nounits'],
            capture_output=True,
            text=True,
            timeout=5
        )
        
        if result.returncode == 0 and result.stdout.strip():
            for line in result.stdout.strip().split('\n'):
                if not line.strip():
                    continue
                parts = [p.strip() for p in line.split(',')]
                if len(parts) >= 8:
                    try:
                        gpu_data.append({
                            'index': int(parts[0]),
                            'name': parts[1],
                            'usage': float(parts[2]),
                            'memory_usage': float(parts[3]),
                            'memory_used_mb': float(parts[4]),
                            'memory_total_mb': float(parts[5]),
                            'temperature': int(float(parts[6])),
                            'clock_mhz': int(float(parts[7]))
                        })
                    except (ValueError, IndexError):
                        pass
        else:
            gpu_error = "NVIDIA GPU non rilevata o nvidia-smi non disponibile"
    
    except FileNotFoundError:
        gpu_error = "nvidia-smi non trovato. Installare NVIDIA drivers."
    except subprocess.TimeoutExpired:
        gpu_error = "Timeout nel contattare nvidia-smi"
    except Exception as e:
        gpu_error = f"Errore nel recupero GPU: {str(e)}"
    
    stats['gpu'] = gpu_data if gpu_data else []
    if gpu_error and not gpu_data:
        stats['gpu_error'] = gpu_error
    
    return stats


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def proxy_api(path: str, request: Request):
    """Proxy verso il backend RAG in esecuzione su 127.0.0.1:5000."""
    url = f"http://127.0.0.1:5000/api/{path}"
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