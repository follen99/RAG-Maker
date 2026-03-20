"""
app.py — Frontend Flask.

Serve la UI web e fa da proxy verso il backend FastAPI (api.py).
Non contiene logica RAG — tutto passa per HTTP al backend.

Avvio standalone (separato dal backend):
    python app.py pydantic-ai --port 8080

Il backend deve girare su RAG_BACKEND_PORT (default 5000).
"""

import argparse
import os
import sys

import httpx
from flask import Flask, render_template, request, jsonify, Response

from main import KNOWN_SITES

app = Flask(__name__)

BACKEND_HOST = os.getenv("RAG_BACKEND_HOST", "127.0.0.1")
BACKEND_PORT = int(os.getenv("RAG_BACKEND_PORT", 5000))
BACKEND_URL  = f"http://{BACKEND_HOST}:{BACKEND_PORT}"

site_name_display = "Sconosciuto"
site_key_display  = "sconosciuto"


# ── Pagina principale ─────────────────────────────────────────────────────────

@app.route("/")
def index() -> str:
    return render_template("index.html", site_name=site_name_display, site_key=site_key_display)


# ── Proxy verso il backend ────────────────────────────────────────────────────

@app.route("/api/chat", methods=["POST"])
def chat() -> Response:
    data = request.get_json(force=True)
    try:
        resp = httpx.post(f"{BACKEND_URL}/api/chat", json=data, timeout=180.0)
        return jsonify(resp.json()), resp.status_code
    except httpx.ConnectError:
        return jsonify({"error": "Backend non raggiungibile. Avvia prima lo step 4."}), 503
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/reset", methods=["POST"])
def reset() -> Response:
    try:
        resp = httpx.post(f"{BACKEND_URL}/api/reset", timeout=10.0)
        return jsonify(resp.json()), resp.status_code
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/status", methods=["GET"])
def status() -> Response:
    try:
        resp = httpx.get(f"{BACKEND_URL}/api/status", timeout=10.0)
        return jsonify(resp.json()), resp.status_code
    except httpx.ConnectError:
        return jsonify({"error": "Backend non raggiungibile"}), 503
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


# ── Entrypoint ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Avvia il frontend RAG")
    parser.add_argument("site",   help="Nome del sito o URL sitemap")
    parser.add_argument("--port", type=int, default=8080, help="Porta Flask (default: 8080)")
    args = parser.parse_args()

    sitemap_url       = KNOWN_SITES.get(args.site, args.site)
    site_name_display = sitemap_url
    site_key_display  = args.site

    print(f"Frontend RAG avviato su http://0.0.0.0:{args.port}")
    print(f"Backend atteso su {BACKEND_URL}")
    app.run(host="0.0.0.0", port=args.port, debug=False)