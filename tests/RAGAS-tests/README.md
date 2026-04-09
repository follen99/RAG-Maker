# RAGAS-tests (simple workflow)

This folder contains reusable scripts to run and evaluate RAG tests across multiple domain folders.

## Scripts Overview

### `run_tests.py` — Query RAG Backend
Runs all questions from a domain's golden dataset through your RAG backend and collects responses.

- **Input**: `domain/golden_dataset.json` (list of queries + expected answers)
- **Output**: `domain/results/run_latest.json` (RAG responses + latency + retrieved contexts)
- **Checkpoint**: `domain/results/.checkpoint.json` (tracks processed items for resume)
- **Features**: Async HTTP, health check, item-level resume, periodic checkpoint saves

Usage:
```bash
python run_tests.py --domain test-cagliari-faq --endpoint http://127.0.0.1:8080
python run_tests.py --domain test-cagliari-faq --limit 5  # Process only 5 pending items
```

### `evaluate_tests.py` — Rate with LLM Judge
Uses Google Gemini (or other LLM) to score each RAG response against the expected answer.

- **Input**: `domain/results/run_latest.json` (RAG responses)
- **Output**: `domain/results/run_latest_evaluated.json` (scores + metadata)
- **Checkpoint**: `domain/results/.checkpoint_eval.json` (tracks evaluated items)
- **Metrics**: answer_correctness, context_relevance, faithfulness, answer_relevance (each 0-100)
- **Features**: Rate limiting (RPM/TPM/RPD), JSON extraction from LLM output, incremental evaluation

Usage:
```bash
python evaluate_tests.py --domain test-cagliari-faq
python evaluate_tests.py --domain test-cagliari-faq --judge-model gemini-1.5-pro --limit 10
```

Config via `.env`:
```
GOOGLE_API_KEY=...
LLM_MODEL=gemini-2.0-flash
EVALUATION_TEMPERATURE=0.2
RATE_LIMIT_RPM=15
```

### `run_suite.py` — Orchestrator
Runs step2 + step3 sequentially for one or multiple domains in a single command.

- **Auto-discovers** domains with `golden_dataset.json`
- **Calls** `run_tests.py` then `evaluate_tests.py` for each domain
- **Options**: Filter domains, skip evaluation, override judge model

Usage:
```bash
python run_suite.py --domains all --endpoint http://127.0.0.1:8080
python run_suite.py --domains test-cagliari-faq,other-domain --skip-eval
python run_suite.py --domains all --judge-model gemini-1.5-pro
```

## Domain folder format

Each domain should live directly under this folder (example: `test-cagliari-faq/`) and contain:

- `golden_dataset.json` (recommended) or `golden_dataset*.json/.js`
- `knowledge_base/` (optional, for your own reference)
- `results/` (created/updated automatically)

Expected dataset item format:

```json
{
  "query": "...",
  "expected_answer": "...",
  "source_file": "...",
  "category": "standard"
}
```

## Workflow

```
┌─────────────────────────────────────────────────────────────────┐
│ 1. Create golden_dataset.json (manual)                          │
│    Format: [{"query": "...", "expected_answer": "...", ...}]   │
└────────────────┬────────────────────────────────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────────────────────────────────┐
│ 2. run_tests.py (query your RAG)                                │
│    Input:  domain/golden_dataset.json                           │
│    Output: domain/results/run_latest.json                       │
│    - Sends each query to RAG backend                            │
│    - Records answer + retrieved contexts + latency             │
│    - Saves checkpoint to allow resume                           │
└────────────────┬────────────────────────────────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────────────────────────────────┐
│ 3. evaluate_tests.py (judge responses with LLM)                 │
│    Input:  domain/results/run_latest.json                       │
│    Output: domain/results/run_latest_evaluated.json             │
│    - Scores each RAG response (0-100) on 4 metrics              │
│    - Compares against expected_answer                           │
│    - Rates context relevance, faithfulness, etc.                │
└────────────────┬────────────────────────────────────────────────┘
                 │
                 ▼
         ┌──────────────┐
         │ Report Metrics
         │ - Avg correctness
         │ - Avg latency
         │ - Per-category breakdown
         └──────────────┘
```

Shortcuts:
- Run steps 2+3 in one call: `python run_suite.py --domains all`
- Run only step 2: `python run_suite.py --domains all --skip-eval`

## Setup

1. Copy `.env.example` to `.env` in this folder.
2. Fill `GOOGLE_API_KEY`.
3. Ensure your RAG backend is running (default endpoint: `http://127.0.0.1:8080`).

## Common Commands

**Run single domain (both steps):**
```bash
python run_suite.py --domains test-cagliari-faq --endpoint http://127.0.0.1:8080
```

**Run all domains (both steps):**
```bash
python run_suite.py --domains all --endpoint http://127.0.0.1:8080
```

**Step 2 only (query):**
```bash
python run_tests.py --domain test-cagliari-faq --endpoint http://127.0.0.1:8080
```

**Step 3 only (evaluate):**
```bash
python evaluate_tests.py --domain test-cagliari-faq
```

**Advanced options:**

- `--limit N` — Process only next N pending items (resume-aware)
- `--skip-eval` — Skip evaluation step in suite mode
- `--judge-model MODEL` — Override LLM judge (e.g., `gemini-1.5-pro`)
- `--timeout SECONDS` — HTTP timeout for RAG queries (default: 60)
- `--checkpoint-interval N` — Save progress every N queries (default: 5)

Examples:
```bash
# Evaluate only first 10 items of all domains
python run_suite.py --domains all --limit 10

# Use faster judge model for quick feedback
python run_suite.py --domains all --judge-model gemini-2.0-flash

# Query only, skip evaluation
python run_suite.py --domains test-cagliari-faq,other-domain --skip-eval
```

## Output files per domain

Inside `results/`:

- `run_latest.json` - query results from RAG
- `.checkpoint.json` - processed ids for query step
- `run_latest_evaluated.json` - LLM judge scores
- `.checkpoint_eval.json` - processed ids for evaluation step

## Adding a New Domain

1. Create a new folder: `tests/RAGAS-tests/my-domain/`
2. Add your golden dataset: `my-domain/golden_dataset.json`
3. (Optional) Add knowledge docs: `my-domain/knowledge_base/`
4. Run:
```bash
python run_suite.py --domains my-domain --endpoint http://127.0.0.1:8080
```

The `results/` folder will be created automatically.

## Understanding Evaluation Scores

Each response is scored 0–100 on four metrics:

- **answer_correctness** — How factually accurate is the generated answer compared to the expected answer?
- **context_relevance** — How useful are the retrieved contexts for answering the query?
- **faithfulness** — Does the RAG answer rely only on provided contexts, or does it hallucinate?
- **answer_relevance** — How directly and clearly does the answer match the user's query?

The summary after each evaluation run shows:
```
Answer correctness: 85.30/100
Context relevance:  92.10/100
Faithfulness:       88.50/100
Answer relevance:   90.00/100
Average latency:    2.35s
```

Lower scores in any metric indicate areas for RAG improvement (e.g., retrieve better docs, adjust LLM prompts, improve embeddings).
