#!/usr/bin/env bash
# run.sh — Avvia la GUI RAG Pipeline
# Eseguire dalla root del progetto (test-scraperv2/) oppure da gui/
#
# Uso:
#   cd test-scraperv2
#   bash gui/run.sh
#
# Per esposizione esterna (es. cloudflare tunnel):
#   bash gui/run.sh --host 0.0.0.0

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
VENV_PYTHON="$PROJECT_ROOT/rag_pipeline/.venv/bin/python"
VENV_PIP="$PROJECT_ROOT/rag_pipeline/.venv/bin/pip"

HOST="${1:---host}"
if [ "$1" = "--host" ] && [ -n "$2" ]; then
  HOST_VAL="$2"
else
  HOST_VAL="127.0.0.1"
fi

PORT="${PORT:-8080}"

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  RAG Pipeline GUI"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Python  : $VENV_PYTHON"
echo "  Host    : $HOST_VAL:$PORT"
echo "  URL     : http://$HOST_VAL:$PORT"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# Installa dipendenze GUI se mancanti
if ! "$VENV_PYTHON" -c "import fastapi" 2>/dev/null; then
  echo "📦 Installazione dipendenze GUI..."
  "$VENV_PIP" install -r "$SCRIPT_DIR/requirements.txt" --quiet
fi

# Verifica che Playwright sia installato e i browser siano disponibili
echo "🔍 Verifica configurazione Playwright..."
if ! "$VENV_PYTHON" -c "import playwright" 2>/dev/null; then
  echo "❌ ERRORE: Playwright non è installato"
  echo "   Esegui: $VENV_PIP install playwright"
  exit 1
fi

# Verifica che i browser di Playwright siano installati
if ! "$VENV_PYTHON" -c "from playwright.sync_api import sync_playwright; p = sync_playwright(); p.start()" 2>/dev/null; then
  echo "⚠️  I browser di Playwright potrebbero non essere installati"
  echo "   Esegui: $VENV_PYTHON -m playwright install"
  echo ""
  read -p "Vuoi installare i browser ora? (s/n) " -n 1 -r
  echo
  if [[ $REPLY =~ ^[Ss]$ ]]; then
    "$VENV_PYTHON" -m playwright install
  else
    echo "❌ I browser di Playwright sono necessari per la pipeline di crawling"
    exit 1
  fi
fi

echo "✅ Configurazione Playwright verificata"
echo ""

# Verifica cartella statica richiesta da FastAPI/Starlette.
# Se manca in gui/, tenta prima di collegarla da <root>/static, altrimenti la crea.
GUI_STATIC_DIR="$SCRIPT_DIR/static"
ROOT_STATIC_DIR="$PROJECT_ROOT/static"
if [ ! -d "$GUI_STATIC_DIR" ]; then
  echo "🔍 Verifica directory statica GUI..."
  if [ -d "$ROOT_STATIC_DIR" ]; then
    echo "🩹 Creazione symlink static -> ../static"
    ln -s "$ROOT_STATIC_DIR" "$GUI_STATIC_DIR"
  else
    echo "🩹 Creazione directory statica locale: $GUI_STATIC_DIR"
    mkdir -p "$GUI_STATIC_DIR"
  fi
fi

cd "$SCRIPT_DIR"
# Usa la stessa cartella dati per la GUI e per la pipeline (allineamento con Docker)
export DATA_DIR="${DATA_DIR:-$PROJECT_ROOT/data}"
export RAG_BACKEND_HOST="127.0.0.1"
export RAG_BACKEND_PORT="5000"

# ── Gestione porta occupata ───────────────────────────────────────────────────
# Verifica affidabile della disponibilità della porta: un bind reale rileva anche
# i socket "ereditati" da processi che ss/lsof (senza root) non attribuiscono.
_port_is_free() {
  "$VENV_PYTHON" - "$HOST_VAL" "$1" <<'PY' 2>/dev/null
import socket, sys
host, port = sys.argv[1], int(sys.argv[2])
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    s.bind((host, port)); sys.exit(0)   # libera
except OSError:
    sys.exit(1)                          # occupata
finally:
    s.close()
PY
}

# PID in ascolto sulla porta (best-effort: ss → lsof; senza root vede solo i propri).
_port_pids() {
  local p="$1" pids=""
  if command -v ss >/dev/null 2>&1; then
    pids=$(ss -ltnHp "sport = :$p" 2>/dev/null | grep -oE 'pid=[0-9]+' | grep -oE '[0-9]+' | sort -u)
  fi
  if [ -z "$pids" ] && command -v lsof >/dev/null 2>&1; then
    pids=$(lsof -tiTCP:"$p" -sTCP:LISTEN 2>/dev/null | sort -u)
  fi
  echo "$pids"
}

ensure_port_free() {
  local p="$1"
  if _port_is_free "$p"; then
    return 0
  fi

  echo ""
  echo "⚠️  La porta $p è già in uso."
  local pids; pids=$(_port_pids "$p")
  local is_docker=0
  if [ -n "$pids" ]; then
    echo "   Processi in ascolto su :$p —"
    for pid in $pids; do
      local usr cmd
      usr=$(ps -o user= -p "$pid" 2>/dev/null | tr -d ' ')
      cmd=$(ps -o args= -p "$pid" 2>/dev/null | cut -c1-140)
      echo "     • PID $pid (${usr:-?}): ${cmd:-<sconosciuto>}"
      case "$cmd" in
        *docker-proxy*) is_docker=1 ;;
      esac
    done
  else
    echo "   (Impossibile identificare il PID senza privilegi: potrebbe essere un processo di root o un container Docker.)"
  fi

  if [ "$is_docker" = "1" ]; then
    echo "   ↳ La porta è pubblicata da un container Docker: liberala con 'docker compose down' (NON con kill)."
    exit 1
  fi

  read -p "Vuoi liberare la porta $p ora? (s/n) " -n 1 -r; echo
  if [[ ! $REPLY =~ ^[Ss]$ ]]; then
    echo "❌ Avvio annullato (porta $p occupata)."
    echo "   Per liberarla manualmente:  fuser -k $p/tcp    oppure    kill <PID>"
    exit 1
  fi

  # Terminazione: prima i PID noti (SIGTERM → SIGKILL), poi fallback fuser.
  if [ -n "$pids" ]; then
    for pid in $pids; do kill -TERM "$pid" 2>/dev/null || true; done
    sleep 2
    for pid in $pids; do
      if kill -0 "$pid" 2>/dev/null; then kill -KILL "$pid" 2>/dev/null || true; fi
    done
  elif command -v fuser >/dev/null 2>&1; then
    fuser -k "$p"/tcp 2>/dev/null || true
  fi
  sleep 1

  if _port_is_free "$p"; then
    echo "✅ Porta $p liberata. Riprovo l'avvio…"
    echo ""
    return 0
  fi

  echo "❌ Non sono riuscito a liberare la porta $p."
  echo "   Forse serve sudo:  sudo fuser -k $p/tcp    (o, se è Docker,  docker compose down)"
  exit 1
}

ensure_port_free "$PORT"

exec "$VENV_PYTHON" -m uvicorn server:app \
  --host "$HOST_VAL" \
  --port "$PORT" \
  --reload \
  --reload-dir "$SCRIPT_DIR"