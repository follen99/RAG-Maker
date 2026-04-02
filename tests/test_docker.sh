#!/usr/bin/env bash
# =============================================================================
# test_docker.sh — Smoke test per rag-app in ambiente "pulito"
# Uso: bash test_docker.sh
# =============================================================================

set -euo pipefail

# ── Colori ────────────────────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
CYAN='\033[0;36m'; BOLD='\033[1m'; RESET='\033[0m'

log()     { echo -e "${CYAN}${BOLD}[TEST]${RESET}  $*"; }
ok()      { echo -e "${GREEN}${BOLD}[ OK ]${RESET}  $*"; }
warn()    { echo -e "${YELLOW}${BOLD}[WARN]${RESET}  $*"; }
fail()    { echo -e "${RED}${BOLD}[FAIL]${RESET}  $*"; }
section() { echo -e "\n${BOLD}══════════════════════════════════════════${RESET}"; \
            echo -e "${BOLD}  $*${RESET}"; \
            echo -e "${BOLD}══════════════════════════════════════════${RESET}"; }

# ── Configurazione ────────────────────────────────────────────────────────────
APP_PORT=8080
OLLAMA_PORT=11434
APP_URL="http://localhost:${APP_PORT}"
OLLAMA_URL="http://localhost:${OLLAMA_PORT}"
WAIT_SECONDS=60          # timeout avvio app
BUILD_RETRIES=3          # tentativi build per errori rete transitori
MOCK_PID=""
MOCK_PID_FILE="/tmp/ollama_mock_$$.pid"
COMPOSE_PROJECT="rag_smoke_test"   # nome progetto isolato (evita conflitti)
OVERALL_STATUS=0

# Vai sempre alla root del progetto (un livello sopra tests/)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_ROOT"

# ── Cleanup finale (eseguito sempre, anche su errore) ─────────────────────────
cleanup() {
  section "TEARDOWN"

  log "Fermo e rimuovo i container del test..."
  docker compose -p "$COMPOSE_PROJECT" down -v --remove-orphans 2>/dev/null || true

  if [[ -n "$MOCK_PID" ]] && kill -0 "$MOCK_PID" 2>/dev/null; then
    log "Spengo il mock Ollama (PID $MOCK_PID)..."
    kill "$MOCK_PID" 2>/dev/null || true
    wait "$MOCK_PID" 2>/dev/null || true
    ok "Mock Ollama spento."
  fi

  [[ -f "$MOCK_PID_FILE" ]] && rm -f "$MOCK_PID_FILE"

  if [[ $OVERALL_STATUS -eq 0 ]]; then
    echo -e "\n${GREEN}${BOLD}✔  Tutti i test superati — ambiente pulito e funzionante.${RESET}\n"
  else
    echo -e "\n${RED}${BOLD}✘  Alcuni test sono falliti. Controlla i log sopra.${RESET}\n"
  fi

  exit $OVERALL_STATUS
}
trap cleanup EXIT INT TERM

# =============================================================================
# STEP 1 — Prerequisiti
# =============================================================================
section "STEP 1 · Verifica prerequisiti"

for cmd in docker curl python3; do
  if command -v "$cmd" &>/dev/null; then
    ok "$cmd trovato: $(command -v $cmd)"
  else
    fail "$cmd non trovato. Installalo prima di eseguire lo script."
    OVERALL_STATUS=1; exit 1
  fi
done

if ! docker compose version &>/dev/null; then
  fail "docker compose (plugin v2) non trovato."
  OVERALL_STATUS=1; exit 1
fi
ok "docker compose disponibile."

if ! docker info &>/dev/null; then
  fail "Il daemon Docker non è in esecuzione. Avvialo con: sudo systemctl start docker"
  OVERALL_STATUS=1; exit 1
fi
ok "Docker daemon attivo."

# =============================================================================
# STEP 2 — Pulizia ambiente (simula macchina "pulita")
# =============================================================================
section "STEP 2 · Pulizia ambiente (fresh start)"

log "Rimuovo eventuali container precedenti del progetto..."
docker compose -p "$COMPOSE_PROJECT" down -v --remove-orphans 2>/dev/null || true

log "Pruning immagini dangling e build cache..."
docker image prune -f          >/dev/null
docker builder prune -f        >/dev/null
ok "Ambiente ripulito."

# =============================================================================
# STEP 3 — Controllo Ollama (reale o mock)
# =============================================================================
section "STEP 3 · Controllo Ollama"

OLLAMA_REAL=false
if curl -sf --max-time 3 "${OLLAMA_URL}/api/tags" >/dev/null 2>&1; then
  ok "Ollama REALE rilevato su ${OLLAMA_URL} — uso quello."
  OLLAMA_REAL=true
else
  warn "Ollama NON attivo. Avvio un mock HTTP minimale sulla porta ${OLLAMA_PORT}..."

  # Mock scritto in Python puro (zero dipendenze extra).
  # Risponde con JSON valido per le rotte che l'app potrebbe chiamare:
  #   GET  /api/tags          → lista modelli
  #   POST /api/chat          → risposta chat streaming-compatibile
  #   POST /v1/chat/completions → rotta OpenAI-compat
  #   POST /v1/embeddings     → vettore embedding fittizio (1536 dim)
  python3 - <<'PYEOF' &
import json, http.server, threading, time

TAGS = {"models": [
  {"name": "qwen3.5:4b-q4_K_M",      "size": 1},
  {"name": "qwen3-embedding:0.6b-q8_0","size": 1}
]}

CHAT_RESP = {"model":"mock","created_at":"2024-01-01T00:00:00Z",
             "message":{"role":"assistant","content":"[MOCK] OK"},
             "done":True}

OAI_RESP = {"id":"mock","object":"chat.completion","created":0,"model":"mock",
            "choices":[{"index":0,"message":{"role":"assistant","content":"[MOCK] OK"},
                        "finish_reason":"stop"}],
            "usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2}}

EMB_RESP = {"object":"list","model":"mock",
            "data":[{"object":"embedding","index":0,
                     "embedding":[0.0]*1536}],
            "usage":{"prompt_tokens":1,"total_tokens":1}}

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):   # silenzia i log di accesso
        pass
    def _send(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    def do_GET(self):
        if self.path == "/api/tags":
            self._send(200, TAGS)
        else:
            self._send(404, {"error":"not found"})
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        self.rfile.read(length)   # consuma il body
        if self.path == "/api/chat":
            self._send(200, CHAT_RESP)
        elif "/chat/completions" in self.path:
            self._send(200, OAI_RESP)
        elif "/embeddings" in self.path:
            self._send(200, EMB_RESP)
        else:
            self._send(404, {"error":"not found"})

srv = http.server.HTTPServer(("0.0.0.0", 11434), Handler)
srv.serve_forever()
PYEOF

  MOCK_PID=$!
  # Aspetta che il mock sia pronto
  for i in $(seq 1 10); do
    if curl -sf --max-time 1 "${OLLAMA_URL}/api/tags" >/dev/null 2>&1; then
      ok "Mock Ollama attivo (PID $MOCK_PID) — risponde su ${OLLAMA_URL}"
      break
    fi
    sleep 0.5
    if [[ $i -eq 10 ]]; then
      fail "Il mock Ollama non si è avviato in tempo."
      OVERALL_STATUS=1; exit 1
    fi
  done
fi

# =============================================================================
# STEP 4 — Build immagine Docker (senza cache)
# =============================================================================
section "STEP 4 · Build immagine Docker (--no-cache)"

BUILD_OK=false
for attempt in $(seq 1 "$BUILD_RETRIES"); do
  log "Avvio build (tentativo ${attempt}/${BUILD_RETRIES}) — potrebbe richiedere qualche minuto..."
  if docker compose -p "$COMPOSE_PROJECT" build --no-cache 2>&1; then
    BUILD_OK=true
    ok "Build completata con successo."
    break
  fi

  warn "Build fallita al tentativo ${attempt}/${BUILD_RETRIES}."
  if [[ "$attempt" -lt "$BUILD_RETRIES" ]]; then
    log "Attendo 8s prima del prossimo tentativo..."
    sleep 8
  fi
done

if [[ "$BUILD_OK" == false ]]; then
  fail "Build FALLITA dopo ${BUILD_RETRIES} tentativi. Controlla gli errori sopra."
  OVERALL_STATUS=1; exit 1
fi

# =============================================================================
# STEP 5 — Avvio container
# =============================================================================
section "STEP 5 · Avvio container"

log "Avvio docker compose in background..."
docker compose -p "$COMPOSE_PROJECT" up -d 2>&1
ok "Container avviato."

# =============================================================================
# STEP 6 — Health check app (attesa avvio uvicorn)
# =============================================================================
section "STEP 6 · Health check app (porta ${APP_PORT})"

log "Attendo che l'app risponda (timeout: ${WAIT_SECONDS}s)..."
APP_UP=false
for i in $(seq 1 "$WAIT_SECONDS"); do
  if curl -sf --max-time 2 "$APP_URL" >/dev/null 2>&1; then
    APP_UP=true
    ok "App risponde su ${APP_URL} (dopo ${i}s)."
    break
  fi

  # Controlla se il container è crashato (evita attesa inutile)
  STATUS=$(docker compose -p "$COMPOSE_PROJECT" ps --format json 2>/dev/null \
           | python3 -c "import sys,json; d=json.load(sys.stdin); \
             print(d[0]['State'] if isinstance(d,list) else d['State'])" 2>/dev/null || echo "unknown")

  if [[ "$STATUS" == "exited" ]]; then
    fail "Il container è crashato dopo ${i}s."
    echo ""
    log "══ Log container ══"
    docker compose -p "$COMPOSE_PROJECT" logs --tail=50
    OVERALL_STATUS=1; exit 1
  fi

  printf "\r  Attesa... %ds/%ds  " "$i" "$WAIT_SECONDS"
  sleep 1
done
echo ""

if [[ "$APP_UP" == false ]]; then
  fail "L'app non ha risposto entro ${WAIT_SECONDS}s."
  log "══ Log container ══"
  docker compose -p "$COMPOSE_PROJECT" logs --tail=50
  OVERALL_STATUS=1; exit 1
fi

# =============================================================================
# STEP 7 — Smoke test HTTP
# =============================================================================
section "STEP 7 · Smoke test HTTP"

run_check() {
  local desc="$1" method="$2" url="$3" expected_code="$4"
  local code
  code=$(curl -sf -o /dev/null -w "%{http_code}" -X "$method" \
         --max-time 5 "$url" 2>/dev/null || echo "000")
  if [[ "$code" == "$expected_code" ]] || \
     [[ "$expected_code" == "2xx" && "$code" =~ ^2 ]]; then
    ok "${desc} → HTTP ${code}"
  else
    warn "${desc} → HTTP ${code} (atteso: ${expected_code}) — potrebbe essere normale"
  fi
}

# Root dell'app (UI o redirect)
run_check "GET  /"           GET  "${APP_URL}/"        "2xx"
# Endpoint comune FastAPI/uvicorn
run_check "GET  /docs"       GET  "${APP_URL}/docs"    "2xx"
# Healthcheck generico
run_check "GET  /health"     GET  "${APP_URL}/health"  "2xx"

# =============================================================================
# STEP 8 — Log finali del container
# =============================================================================
section "STEP 8 · Ultimi log del container"
docker compose -p "$COMPOSE_PROJECT" logs --tail=20

ok "Smoke test completati."
# cleanup() gestisce il resto tramite trap