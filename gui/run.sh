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

cd "$SCRIPT_DIR"
exec "$VENV_PYTHON" -m uvicorn server:app \
  --host "$HOST_VAL" \
  --port "$PORT" \
  --reload \
  --reload-dir "$SCRIPT_DIR"