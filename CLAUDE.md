# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A local-first RAG (Retrieval-Augmented Generation) pipeline that turns any website into a queryable chatbot: crawl → clean/chunk → embed → retrieve/chat. Everything runs offline against a local LLM (Ollama by default; OpenAI/Google-compatible providers also supported). There's also a FastAPI-based web GUI (`gui/`) that drives the pipeline via subprocesses.

The real project lives in `rag_pipeline/` (own venv, own git-ish lifecycle). `gui/` is a separate FastAPI app that wraps `rag_pipeline/main.py` as subprocesses and streams logs to a browser UI. `tests/` and `doc/` sit at the repo root.

## Running things

All pipeline commands run from `rag_pipeline/` using its own venv:

```bash
cd rag_pipeline
.venv/bin/python main.py <site> [--steps 1,2,3,4] [options]
```

`<site>` can be a short name from `KNOWN_SITES` in `main.py` (e.g. `pydantic-ai`), a sitemap URL, a homepage URL, or a specific sub-page URL (BFS starts from there but crawls the whole domain).

Key flags: `--steps 1,2,3,4` (1=crawl, 2=extract, 3=embed, 4=chatbot), `--no-files` (skip attachment downloads), `--force` (re-crawl existing pages), `--overwrite` (full re-processing at every step), `--single-page` (no discovery, just one URL), `--max-depth N` (BFS depth), `--test-url URL`, `--interactive-crawl` (build a site map and let the user pick URLs before crawling).

Steps 1–3 are incremental by default: already-crawled pages, already-extracted files, and already-embedded chunks are skipped unless `--overwrite`/`--force` is passed. This incrementality is tracked in per-site SQLite (`pipeline_registry.py`), not by re-scanning output files.

Step 4 starts two coordinated processes: a FastAPI backend (`steps/step4_retrieve/api.py`, port 5000) and either an interactive CLI or the Flask/Jinja frontend (`app.py`, port 8080) which proxies to the backend.

```bash
# Backend + CLI chat
.venv/bin/python main.py <site> --steps 4

# Web frontend (separate terminal, backend must already be running)
.venv/bin/python app.py <site> --port 8080
```

Chunk deduplication utility (Jaccard/MinHash inter-chunk + intra-chunk near-duplicate removal):

```bash
.venv/bin/python utils/run_chunk_dedup_only.py --site <site> [--dry-run] [--verbose]
```

### GUI (`gui/`)

A separate FastAPI app that shells out to `rag_pipeline/main.py` (via `gui/services/runner.py`) and streams stdout to the browser over SSE. It reuses `rag_pipeline`'s venv — it does not have its own.

```bash
bash gui/run.sh                  # binds 127.0.0.1:8080 by default
bash gui/run.sh --host 0.0.0.0   # expose externally (e.g. behind a tunnel)
```

`gui/config.py` centralizes path resolution (`PROJECT_ROOT`, `RAG_PIPELINE_DIR`, `DATA_DIR`, `VENV_PYTHON`) — new gui code should import from there rather than recomputing paths with `Path(__file__).parent.parent`.

### Docker

`docker-compose.yml` + `Dockerfile` build and run the GUI in a container, binding `./data` and pointing `OLLAMA_URL`/`OLLAMA_BASE_URL` at `host.docker.internal` so the container can reach an Ollama instance running on the host.

### Tests

There is no single test runner across the repo; tests are task-specific scripts, not a pytest suite wired to CI.

- `tests/coverage/coverage_test.py` — compares scraped markdown against hand-built "oracle" markdown per site using ROUGE, to measure crawl/extraction text-coverage quality:
  ```bash
  python tests/coverage/coverage_test.py --oracle ./oracle/ --scraped ./scraped/ --output ./results/
  ```
- `tests/questions/<site>/*.json` — Q&A oracles per site, split by category (`standard`, `factual`, `multi_hop`, `negation`, `reformulation`) used to evaluate RAG answer quality against a known-correct answer set. See `tests/questions/prompt.md` for the exact generation methodology if you need to produce more of these for a new site.
- `tests/docker-tests/` — standalone scripts exercising crawler/sitemap/filter behavior directly (not pytest — run as plain scripts, e.g. `python tests/docker-tests/test_sitemap.py`).
- `tests/website/` — a small static test site (with its own `server.py`) used as a controlled crawl target for exercising the pipeline end-to-end without hitting real external sites.

## Architecture

### The 4-step pipeline (`rag_pipeline/steps/`)

Each step is independent, resumable, and keyed by "site" (a folder name derived from the domain). State for steps 2–3 lives in one SQLite DB per site (WAL mode): `data/processed/<site>/pipeline.db`, managed by `pipeline_registry.py`. This replaced older JSON manifests — don't reintroduce JSON-based tracking.

**Step 1 — Crawl** (`step1_crawl/`): URL discovery cascades sitemap XML → static BFS (aiohttp) → dynamic BFS (crawl4ai/Playwright) if the static pass finds almost nothing. Page extraction uses a fail-fast escalation: try lightweight `trafilatura` first; `html_extractor.py` decides (via table/list completeness ratios, JS-dynamic-content signals, minimum word count) whether to escalate to a headless-browser pass via `crawl4ai`, which injects custom JS (`js_scripts.py`) to expand accordions/infinite-scroll/paginated tables before extraction. Whichever extraction yields more words wins (safety net) — crawl4ai is not blindly trusted over trafilatura. Output: one `.md` per page in `data/raw/<site>/` with a YAML frontmatter (`url:`, `hash:`); attachments (PDF/DOC/XLS/CSV) download concurrently into `data/raw/<site>/downloads/`.

**Step 2 — Extraction** (`step2_extract/`): Drops link-only/boilerplate pages (`link_filter.py`), builds a cross-file blacklist of repeated lines (nav/footer/menu boilerplate seen in ≥N files) and strips it plus intra-file duplicate lines, optionally runs an LLM cleaning pass (off by default, slow), then chunks semantically in `semantic_chunker.py` via a cascade: split by Markdown heading → if a section is still too large, split by paragraph (with Q&A-aware joining so a `?`-ending paragraph stays with its answer) → split by sentence → hard token-count fallback (`tiktoken`, cl100k_base). PDFs go through a separate path in `pdf_extractor.py` (pdftotext first, Ollama Vision OCR fallback if enabled). Output: `data/processed/<site>/chunks/*.md` with full YAML frontmatter (`chunk_id`, `source_file`, `source_url`, `chunk_index`, `total_chunks`, ...).

**Step 3 — Embedding** (`step3_embed/embedder.py`): Loads only chunks with `embedded=0` from the registry (incremental by default), computes dense vectors (Ollama embedding model via the OpenAI-compatible API) and sparse BM25 vectors (`FastEmbed`, fully local), upserts into Qdrant (on-disk, `data/vectorstore/<site>/`) in batches, checkpointing the registry after each batch so an interruption never re-embeds already-done work.

**Step 4 — Retrieval & Chat** (`step4_retrieve/`): `retriever.py` does hybrid (dense+BM25) search against Qdrant, filtered by score threshold, before `chatbot.py` builds an LLM prompt from the top-N chunks plus a sliding window of prior conversation turns, and calls the active model resolved from `llm_registry.py` (Ollama/OpenAI-compatible/Google). `api.py` exposes this over FastAPI (`/api/chat`, `/api/reset`, `/api/status`, `/api/thinking`, plus an OpenAI-compatible `/v1/chat/completions`, and the LLM model/settings endpoints below). `cli.py`/`commands.py` provide an extensible REPL (`/help`, `/status`, `/reset`, `/thinking on|off`) that talks to the backend over HTTP rather than importing it directly — CLI and web frontend are just two clients of the same API process.

**LLM model registry & rate limiting** (`llm_registry.py`, `rate_limiter.py`): chat-model configuration is *not* read from `.env` at runtime — it's persisted in `data/llm_settings.db` (SQLite, WAL, same style as `pipeline_registry.py` but global rather than per-site), split across two tables: `providers` (base URL + API key, one row per non-local provider — `openai`, `google`; Ollama has none, it uses the existing "URL Ollama" setting) and `models` (provider + API model string + TPM/RPM/RPD limits, `UNIQUE(provider, api_model)`). The API key belongs to the *provider*, not to individual models — every model under `openai` or `google` shares that provider's key. `.env`/`config.py` LLM variables (`LLM_PROVIDER`, `OLLAMA_MODEL`, `OPENAI_*`, `GOOGLE_*`) are read only once, as a **seed**, the first time the Step 4 backend starts with an empty `models` table; after that the DB is the source of truth and those `.env` values are ignored. The GUI's "Info sistema" modal organizes this by provider tab: a config card for base URL/API key (openai/google only), and per-tab model cards with TPM/RPM/RPD + live usage, whose "+ Aggiungi modello" dropdown is populated by live discovery against the provider (`GET /api/llm-models/available?provider=`, via Ollama's `/api/tags`, OpenAI-compatible's `/models`, or Google's `v1beta/models` list endpoint) — no free-text model names. `chatbot.py` resolves the active model fresh from the registry on every call (no restart needed to switch models or edit limits); `llm_registry.get_active_model()` transparently merges in the resolved provider `api_key`/`base_url`, so `chatbot.py`/`rate_limiter.py` are unaware the key moved to provider level. `rate_limiter.acquire()`/`record()` wrap each request: TPM/RPM over budget throttles (waits, capped by `LLM_RATE_LIMIT_MAX_WAIT`); RPD over budget fails immediately with the next reset time, since waiting hours isn't useful — changing a provider's API key resets the counters of *all* its models automatically (they're keyed by model + key fingerprint), or a single model's counters can be reset manually from the UI. Rate limiting applies only to Step 4 chat calls, not to Step 2's (disabled-by-default) LLM cleaning pass, PDF vision OCR, or Step 3 embedding calls.

### Config

Everything tunable lives in `rag_pipeline/config.py`, overridable via env vars or `rag_pipeline/.env` (see `.env.example` for the full list, grouped by step). When changing pipeline behavior, prefer adding a `config.py` constant (with env override) over hardcoding — this is the established pattern throughout every step.

### Extending

- New pipeline step: add `steps/step5_xxx/` with an `async run()` method, register it in `main.py`'s step dispatch.
- New CLI slash command: register in `steps/step4_retrieve/commands.py` via the `@register("/name", "description")` decorator — `/help` is generated from this registry automatically.
- New LLM provider: extend `RAGChatbot._provider()`/`_call_<provider>()` in `chatbot.py`, add config vars, and update the GUI's `/api/system-info` and `/api/system-update` handlers so the new provider is selectable at runtime.

### Known limitations (don't be surprised by these)

- No authenticated crawling (no login flows).
- `--overwrite` re-embeds everything; there's no embedding-level cache. Incremental runs (the default) only embed chunks the registry marks `embedded=0`.
- Chat sessions are isolated per `session_id` (clients send one; the CLI uses `"cli"`, the web UI a persisted UUID, and requests without one fall back to `"default"`). Session history lives in-memory in the backend process and is not persisted across restarts.
- The Step 4 backend binds a single port (`RAG_BACKEND_PORT`, default 5000) and serves one site at a time; launching a second `--steps 4` for the same site reuses the running backend, a different site errors out.
