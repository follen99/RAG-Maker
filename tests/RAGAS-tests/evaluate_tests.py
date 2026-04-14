#!/usr/bin/env python3
"""
Generic LLM-as-a-judge evaluator for one domain folder under tests/RAGAS-tests.

Usage examples:
  python evaluate_tests.py --domain test-cagliari-faq
  python evaluate_tests.py --domain test-cagliari-faq --limit 10 --judge-model gemini-2.0-flash
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from google import genai
from google.genai import types as genai_types
from dotenv import load_dotenv
from tqdm import tqdm


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

BASE_DIR = Path(__file__).parent
RAG_PIPELINE_DIR = BASE_DIR.parent.parent / "rag_pipeline"

# Carica .env da RAGAS-tests e rag_pipeline
load_dotenv(BASE_DIR / ".env", override=False)
load_dotenv(RAG_PIPELINE_DIR / ".env", override=False)

# === CONFIGURAZIONE EVALUATION (da env) ===
EVALUATOR_MODEL = os.getenv("LLM_MODEL", "models/gemini-2.0-flash")
# ==========================================


@dataclass
class RateLimiter:
    rpm_limit: int
    tpm_limit: int
    rpd_limit: int

    request_times: list[float] = field(default_factory=list)
    token_count: int = 0
    daily_requests: int = 0
    minute_start: float = field(default_factory=time.time)
    day_start: float = field(default_factory=time.time)

    def wait_if_needed(self, estimated_tokens: int = 100) -> None:
        now = time.time()

        # Daily window reset.
        if now - self.day_start >= 86400:
            self.day_start = now
            self.daily_requests = 0

        # Minute window reset.
        if now - self.minute_start >= 60:
            self.minute_start = now
            self.token_count = 0

        if self.daily_requests >= self.rpd_limit:
            wait_time = max(1.0, 86400 - (now - self.day_start))
            logger.warning("RPD limit reached, waiting %.1fs", wait_time)
            time.sleep(wait_time)
            self.day_start = time.time()
            self.daily_requests = 0

        if self.token_count + estimated_tokens > self.tpm_limit:
            wait_time = max(1.0, 60 - (now - self.minute_start))
            logger.info("TPM limit reached, waiting %.1fs", wait_time)
            time.sleep(wait_time)
            self.minute_start = time.time()
            self.token_count = 0

        one_minute_ago = now - 60
        self.request_times = [t for t in self.request_times if t > one_minute_ago]
        if len(self.request_times) >= self.rpm_limit:
            wait_time = max(1.0, 60 - (now - self.request_times[0]))
            logger.info("RPM limit reached, waiting %.1fs", wait_time)
            time.sleep(wait_time)
            now = time.time()
            one_minute_ago = now - 60
            self.request_times = [t for t in self.request_times if t > one_minute_ago]

        self.request_times.append(time.time())
        self.daily_requests += 1
        self.token_count += estimated_tokens


@dataclass
class Checkpoint:
    evaluated_indices: list[int] = field(default_factory=list)
    evaluated_ids: list[int] = field(default_factory=list)


def resolve_domain_dir(domain_arg: str) -> Path:
    candidate = Path(domain_arg)
    if candidate.exists() and candidate.is_dir():
        return candidate.resolve()

    candidate = BASE_DIR / domain_arg
    if candidate.exists() and candidate.is_dir():
        return candidate.resolve()

    raise FileNotFoundError(f"Domain folder not found: {domain_arg}")


def extract_json_from_text(text: str) -> dict | None:
    pattern = r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}"
    matches = re.findall(pattern, text)
    for match in matches:
        try:
            value = json.loads(match)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            continue
    return None


def evaluate_item(
    item: dict,
    model_name: str,
    temperature: float,
    top_p: float,
    limiter: RateLimiter,
) -> dict | None:
    query = item.get("query", "")
    expected_answer = item.get("expected_answer", "")
    generated_answer = item.get("generated_answer", "")
    contexts = item.get("retrieved_contexts", []) or []
    contexts_text = "\n".join(contexts) if contexts else "No contexts"

    prompt = f"""You are an expert evaluator for RAG quality.

Evaluate this generated answer using the four metrics below and return only JSON.

QUERY:
{query}

EXPECTED ANSWER:
{expected_answer}

GENERATED ANSWER:
{generated_answer}

RETRIEVED CONTEXTS:
{contexts_text}

Scoring range for each metric: integer 0-100.

- answer_correctness: factual alignment with expected answer.
- context_relevance: how useful retrieved contexts are for answering.
- faithfulness: whether the answer is grounded in provided contexts (no hallucinations).
- answer_relevance: directness and pertinence to user query.

Return only valid JSON:
{{"answer_correctness": 0, "context_relevance": 0, "faithfulness": 0, "answer_relevance": 0}}
"""

    try:
        limiter.wait_if_needed(estimated_tokens=len(prompt.split()) + 120)
        client = genai.Client()
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=genai_types.GenerateContentConfig(
                temperature=temperature,
                top_p=top_p,
                max_output_tokens=200,
            ),
        )

        parsed = extract_json_from_text((response.text or "").strip())
        if not parsed:
            return None

        output = {
            "answer_correctness": int(parsed.get("answer_correctness", 0)),
            "context_relevance": int(parsed.get("context_relevance", 0)),
            "faithfulness": int(parsed.get("faithfulness", 0)),
            "answer_relevance": int(parsed.get("answer_relevance", 0)),
        }

        valid = all(0 <= int(v) <= 100 for v in output.values())
        return output if valid else None
    except Exception as exc:
        logger.error("Evaluation error: %s", exc)
        return None


def load_checkpoint(checkpoint_file: Path) -> Checkpoint:
    if checkpoint_file.exists():
        try:
            with open(checkpoint_file, "r", encoding="utf-8") as file:
                data = json.load(file)
            return Checkpoint(
                evaluated_indices=data.get("evaluated_indices", []),
                evaluated_ids=data.get("evaluated_ids", []),
            )
        except Exception as exc:
            logger.warning("Could not load checkpoint %s: %s", checkpoint_file, exc)
    return Checkpoint()


def save_checkpoint(checkpoint_file: Path, checkpoint: Checkpoint) -> None:
    checkpoint_file.parent.mkdir(parents=True, exist_ok=True)
    with open(checkpoint_file, "w", encoding="utf-8") as file:
        json.dump(asdict(checkpoint), file, indent=2)


def summarize(results: list[dict]) -> None:
    evaluated = [r for r in results if r.get("evaluation") is not None]
    print("\n" + "=" * 64)
    print("EVALUATION SUMMARY")
    print("=" * 64)
    print(f"Evaluated items: {len(evaluated)}/{len(results)}")

    if not evaluated:
        print("No evaluated results")
        print("=" * 64 + "\n")
        return

    def avg(metric: str) -> float:
        scores = [int(r["evaluation"][metric]) for r in evaluated]
        return sum(scores) / len(scores)

    latencies = [float(r.get("latency_sec", 0.0)) for r in evaluated]
    avg_latency = sum(latencies) / len(latencies) if latencies else 0.0

    print(f"Answer correctness: {avg('answer_correctness'):.2f}/100")
    print(f"Context relevance:  {avg('context_relevance'):.2f}/100")
    print(f"Faithfulness:       {avg('faithfulness'):.2f}/100")
    print(f"Answer relevance:   {avg('answer_relevance'):.2f}/100")
    print(f"Average latency:    {avg_latency:.2f}s")
    print("=" * 64 + "\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate run results for one domain folder")
    parser.add_argument("--domain", required=True, help="Domain folder name or absolute path")
    parser.add_argument("--input-file", default=None, help="Optional path to run json (default: domain/results/run_latest.json)")
    parser.add_argument("--output-file", default=None, help="Optional path to evaluated json (default: domain/results/run_latest_evaluated.json)")
    parser.add_argument("--checkpoint-file", default=None, help="Optional checkpoint path (default: domain/results/.checkpoint_eval.json)")
    parser.add_argument("--limit", type=int, default=None, help="Evaluate only next N pending items")
    parser.add_argument("--judge-model", default=os.getenv("LLM_MODEL", "gemini-2.0-flash"), help="Gemini model for judging")
    parser.add_argument("--temperature", type=float, default=float(os.getenv("EVALUATION_TEMPERATURE", "0.2")))
    parser.add_argument("--top-p", type=float, default=float(os.getenv("EVALUATION_TOP_P", "0.95")))
    parser.add_argument("--rpm", type=int, default=int(os.getenv("RATE_LIMIT_RPM", "15")))
    parser.add_argument("--tpm", type=int, default=int(os.getenv("RATE_LIMIT_TPM", "250000")))
    parser.add_argument("--rpd", type=int, default=int(os.getenv("RATE_LIMIT_RPD", "500")))
    parser.add_argument("--api-key-env", default="GOOGLE_API_KEY", help="Environment variable containing Google API key")
    return parser.parse_args()


def main() -> None:
    load_dotenv(BASE_DIR / ".env", override=True)
    args = parse_args()

    if args.limit is not None and args.limit <= 0:
        logger.error("--limit must be > 0")
        sys.exit(1)

    domain_dir = resolve_domain_dir(args.domain)
    results_dir = domain_dir / "results"
    
    # Se l'input file non è specificato, cerca il file run più recente NON valutato.
    if args.input_file is None:
        # Evita di selezionare file già valutati (run_*_evaluated.json),
        # altrimenti --limit può risultare sempre "No pending items".
        run_files = [
            path
            for path in results_dir.glob("run_*.json")
            if not path.stem.endswith("_evaluated")
        ]
        if not run_files:
            # Fallback: usa run_latest.json se esiste (retrocompatibilità)
            input_file = results_dir / "run_latest.json"
        else:
            # Ordina per modifica e prendi il più recente
            input_file = max(run_files, key=lambda f: f.stat().st_mtime)
    else:
        input_file = Path(args.input_file).resolve()
    
    # Se l'output file non è specificato, usa il filename del modello RAG
    if args.output_file is None:
        # Estrai il nome del file di input e aggiungi _evaluated
        # Es: run_qwen3-5:4b-q4_K_M.json → run_qwen3-5:4b-q4_K_M_evaluated.json
        input_basename = input_file.stem
        if input_basename.endswith("_evaluated"):
            input_basename = input_basename[: -len("_evaluated")]
        output_file = results_dir / f"{input_basename}_evaluated.json"
    else:
        output_file = Path(args.output_file).resolve()
    
    checkpoint_file = Path(args.checkpoint_file).resolve() if args.checkpoint_file else (results_dir / ".checkpoint_eval.json")

    logger.info("Input file: %s", input_file)
    logger.info("Output file: %s", output_file)
    logger.info("Checkpoint file: %s", checkpoint_file)

    if not input_file.exists():
        logger.error("Input file not found: %s", input_file)
        sys.exit(1)

    api_key = os.getenv(args.api_key_env, "").strip()
    if not api_key:
        logger.error("Missing API key in env var: %s", args.api_key_env)
        sys.exit(1)

    # La nuova libreria legge GOOGLE_API_KEY dall'ambiente automaticamente.
    # Impostiamo comunque la variabile per sicurezza.
    os.environ[args.api_key_env] = api_key

    with open(input_file, "r", encoding="utf-8") as file:
        raw_data = json.load(file)

    # Retrocompatibilità: supporta sia array puro che nuovo formato con run_metadata
    run_metadata = {}
    if isinstance(raw_data, dict) and "results" in raw_data:
        run_metadata = raw_data.get("run_metadata", {})
        all_results = raw_data["results"]
    elif isinstance(raw_data, list):
        all_results = raw_data
    else:
        logger.error("Input file must be a JSON array or object with 'results' key")
        sys.exit(1)

    checkpoint = load_checkpoint(checkpoint_file)
    evaluated_indices = set(checkpoint.evaluated_indices)
    evaluated_ids = set(checkpoint.evaluated_ids)

    for idx, item in enumerate(all_results):
        item_id = item.get("id")
        if item.get("evaluation") is not None:
            evaluated_indices.add(idx)
            if item_id is not None:
                evaluated_ids.add(int(item_id))

    pending: list[tuple[int, dict]] = []
    for idx, item in enumerate(all_results):
        item_id = item.get("id")
        done = False
        if item_id is not None:
            done = int(item_id) in evaluated_ids or item.get("evaluation") is not None
        else:
            done = idx in evaluated_indices or item.get("evaluation") is not None
        if not done:
            pending.append((idx, item))

    todo = pending[: args.limit] if args.limit is not None else pending
    if not todo:
        logger.info("No pending items to evaluate for %s", domain_dir.name)
        summarize(all_results)
        return

    logger.info("Domain: %s", domain_dir.name)
    logger.info("Model: %s", args.judge_model)
    logger.info("Pending items: %s", len(todo))

    limiter = RateLimiter(rpm_limit=args.rpm, tpm_limit=args.tpm, rpd_limit=args.rpd)

    for idx, item in tqdm(todo, desc=f"Evaluating {domain_dir.name}"):
        score = evaluate_item(
            item=item,
            model_name=args.judge_model,
            temperature=args.temperature,
            top_p=args.top_p,
            limiter=limiter,
        )
        if score is None:
            logger.warning("Failed to evaluate item index %s", idx)
            continue

        item_id = item.get("id")
        all_results[idx]["evaluation"] = {
            "model": args.judge_model,
            **score,
        }
        evaluated_indices.add(idx)
        if item_id is not None:
            evaluated_ids.add(int(item_id))

        checkpoint.evaluated_indices = sorted(evaluated_indices)
        checkpoint.evaluated_ids = sorted(evaluated_ids)
        save_checkpoint(checkpoint_file, checkpoint)

    evaluated_only = [row for row in all_results if row.get("evaluation") is not None]

    if output_file.exists():
        try:
            with open(output_file, "r", encoding="utf-8") as file:
                previous_data = json.load(file)
            # Supporta sia array che nuovo formato con run_metadata
            if isinstance(previous_data, dict) and "results" in previous_data:
                previous = previous_data["results"]
            elif isinstance(previous_data, list):
                previous = previous_data
            else:
                previous = []
            merged: dict[str, dict] = {
                str(row.get("id", f"idx-{i}")): row for i, row in enumerate(previous) if isinstance(row, dict)
            }
            for i, row in enumerate(evaluated_only):
                merged[str(row.get("id", f"idx-{i}"))] = row
            evaluated_only = list(merged.values())
        except Exception as exc:
            logger.warning("Could not merge previous evaluated file: %s", exc)

    # Aggiorna run_metadata con evaluator_model e timestamp
    run_metadata["evaluator_model"] = args.judge_model
    run_metadata["timestamp"] = datetime.utcnow().isoformat() + "Z"
    
    # Prepara output con nuovo formato
    output = {
        "run_metadata": run_metadata,
        "results": evaluated_only
    }

    output_file.parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False)

    logger.info("Saved evaluated results: %s (%s items)", output_file, len(evaluated_only))
    summarize(all_results)


if __name__ == "__main__":
    main()