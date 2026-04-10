#!/usr/bin/env python3
"""
Generic RAG test runner for one domain folder under tests/RAGAS-tests.

Usage examples:
  python run_tests.py --domain test-cagliari-faq --endpoint http://127.0.0.1:8080
  python run_tests.py --domain test-cagliari-faq --limit 10 --resume
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from tqdm import tqdm


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

BASE_DIR = Path(__file__).parent
RAG_PIPELINE_DIR = BASE_DIR.parent.parent / "rag_pipeline"

# Carica .env da RAGAS-tests e rag_pipeline
load_dotenv(BASE_DIR / ".env", override=False)
load_dotenv(RAG_PIPELINE_DIR / ".env", override=False)

# Importa config della pipeline per i fallback
_DEFAULT_RAG_MODEL = "qwen3.5:4b-q4_K_M"
_DEFAULT_EMBEDDING_MODEL = "qwen3-embedding:0.6b-q8_0"
_DEFAULT_TOP_K = 8

try:
    sys.path.insert(0, str(RAG_PIPELINE_DIR))
    from config import OLLAMA_MODEL as _CFG_RAG_MODEL
    from config import EMBEDDING_MODEL as _CFG_EMBEDDING_MODEL
    from config import RAG_TOP_K as _CFG_TOP_K
    _DEFAULT_RAG_MODEL = _CFG_RAG_MODEL
    _DEFAULT_EMBEDDING_MODEL = _CFG_EMBEDDING_MODEL
    _DEFAULT_TOP_K = _CFG_TOP_K
except ImportError:
    pass

# === CONFIGURAZIONE RUN (da env con fallback a config.py) ===
RAG_MODEL = os.getenv("OLLAMA_MODEL", _DEFAULT_RAG_MODEL)
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", _DEFAULT_EMBEDDING_MODEL)
TOP_K = int(os.getenv("RAG_TOP_K", _DEFAULT_TOP_K))
# ============================================================


def collect_hardware_info() -> dict[str, Any]:
    """
    Raccoglie informazioni hardware del sistema.
    Gestisce gli errori silenziosamente e ritorna "not-provided" per campi non disponibili.
    """
    hardware_info: dict[str, Any] = {
        "os": "not-provided",
        "kernel": "not-provided",
        "cpu_model": "not-provided",
        "cpu_cores": "not-provided",
        "ram_total": "not-provided",
        "gpu_model": "not-provided",
        "gpu_driver": "not-provided",
        "gpu_vram": "not-provided",
        "cuda_version": "not-provided",
    }

    try:
        # OS
        result = subprocess.run(
            "grep PRETTY_NAME /etc/os-release | cut -d '\"' -f 2",
            shell=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            hardware_info["os"] = result.stdout.strip()
    except Exception:
        pass

    try:
        # Kernel
        result = subprocess.run(
            "uname -r",
            shell=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            hardware_info["kernel"] = result.stdout.strip()
    except Exception:
        pass

    try:
        # CPU Model
        result = subprocess.run(
            "lscpu | grep 'Model name:' | sed -e 's/Model name:[[:space:]]*//'",
            shell=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            hardware_info["cpu_model"] = result.stdout.strip()
    except Exception:
        pass

    try:
        # CPU Cores
        result = subprocess.run(
            "nproc",
            shell=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            hardware_info["cpu_cores"] = int(result.stdout.strip())
    except Exception:
        pass

    try:
        # RAM Total (in formato human-readable)
        result = subprocess.run(
            "free -h | grep Mem | awk '{print $2}'",
            shell=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            hardware_info["ram_total"] = result.stdout.strip()
    except Exception:
        pass

    # GPU Info (NVIDIA)
    try:
        # Check if nvidia-smi is available
        result = subprocess.run(
            "command -v nvidia-smi",
            shell=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            # GPU Model, Driver, VRAM
            result = subprocess.run(
                "nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader",
                shell=True,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0 and result.stdout.strip():
                parts = result.stdout.strip().split(", ")
                if len(parts) >= 3:
                    hardware_info["gpu_model"] = parts[0].strip()
                    hardware_info["gpu_driver"] = parts[1].strip()
                    hardware_info["gpu_vram"] = parts[2].strip()

            # CUDA Version
            result = subprocess.run(
                "nvidia-smi | grep -o 'CUDA Version: [0-9.]*' | awk '{print $3}'",
                shell=True,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0 and result.stdout.strip():
                hardware_info["cuda_version"] = result.stdout.strip()
    except Exception:
        pass

    return hardware_info


@dataclass
class TestItem:
    id: int
    query: str
    expected_answer: str
    source_file: str
    category: str = "standard"


@dataclass
class TestResult:
    id: int
    category: str
    query: str
    expected_answer: str
    generated_answer: str
    retrieved_contexts: list[str] = field(default_factory=list)
    latency_sec: float = 0.0
    status: str = "pending"
    n_retrieved: int = 0
    retrieval_scores: list[float] = field(default_factory=list)
    output_token_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RAGQueryer:
    def __init__(self, endpoint: str, timeout: int = 60):
        self.endpoint = endpoint.rstrip("/")
        self.timeout = timeout
        self.chat_url = f"{self.endpoint}/api/chat"
        self.status_url = f"{self.endpoint}/api/status"

    async def health_check(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(self.status_url)
                return resp.status_code == 200
        except Exception as exc:
            logger.error("Health check failed: %s", exc)
            return False

    async def query(self, question: str) -> tuple[str, list[str], float]:
        start = time.time()
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(self.chat_url, json={"message": question})
                resp.raise_for_status()
                payload = resp.json()

            answer = payload.get("answer", "")
            sources = payload.get("sources", [])
            contexts: list[str] = []
            for source in sources:
                if isinstance(source, dict):
                    title = source.get("title", "Document")
                    url = source.get("url", "")
                    score = source.get("score", 0.0)
                    contexts.append(f"{title} (URL: {url}, Score: {score})")

            return answer, contexts, time.time() - start
        except asyncio.TimeoutError:
            latency = time.time() - start
            return "ERROR: Timeout", [], latency
        except Exception as exc:
            latency = time.time() - start
            return f"ERROR: {exc}", [], latency


def resolve_domain_dir(domain_arg: str) -> Path:
    candidate = Path(domain_arg)
    if candidate.exists() and candidate.is_dir():
        return candidate.resolve()

    candidate = BASE_DIR / domain_arg
    if candidate.exists() and candidate.is_dir():
        return candidate.resolve()

    raise FileNotFoundError(f"Domain folder not found: {domain_arg}")


def detect_dataset_file(domain_dir: Path) -> Path:
    exact = domain_dir / "golden_dataset.json"
    if exact.exists():
        return exact

    candidates = sorted(domain_dir.glob("golden_dataset*.json"))
    if not candidates:
        candidates = sorted(domain_dir.glob("golden_dataset*.js"))

    if not candidates:
        raise FileNotFoundError(
            f"No dataset found in {domain_dir}. Expected golden_dataset.json or golden_dataset*.json/.js"
        )

    return candidates[0]


def load_dataset(dataset_path: Path) -> list[TestItem]:
    with open(dataset_path, "r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, list):
        raise ValueError(f"Dataset must be a JSON array: {dataset_path}")

    items: list[TestItem] = []
    for idx, row in enumerate(data, 1):
        if not isinstance(row, dict):
            continue
        items.append(
            TestItem(
                id=idx,
                query=str(row.get("query", "")),
                expected_answer=str(row.get("expected_answer", "")),
                source_file=str(row.get("source_file", "")),
                category=str(row.get("category", "standard")),
            )
        )

    return items


def load_processed_ids(checkpoint_file: Path, existing_results: list[TestResult]) -> set[int]:
    processed_ids: set[int] = set()

    if checkpoint_file.exists():
        try:
            with open(checkpoint_file, "r", encoding="utf-8") as file:
                data = json.load(file)
            processed_ids.update(int(x) for x in data.get("processed_ids", []))
        except Exception as exc:
            logger.warning("Could not read checkpoint %s: %s", checkpoint_file, exc)

    for row in existing_results:
        processed_ids.add(int(row.id))

    return processed_ids


def save_checkpoint(checkpoint_file: Path, processed_ids: set[int]) -> None:
    checkpoint_file.parent.mkdir(parents=True, exist_ok=True)
    with open(checkpoint_file, "w", encoding="utf-8") as file:
        json.dump({"processed_ids": sorted(processed_ids)}, file, indent=2)


def load_existing_results(results_file: Path) -> list[TestResult]:
    if not results_file.exists():
        return []

    with open(results_file, "r", encoding="utf-8") as file:
        data = json.load(file)

    # Retrocompatibilità: supporta sia array puro che nuovo formato con run_metadata
    if isinstance(data, dict) and "results" in data:
        data = data["results"]
    elif not isinstance(data, list):
        return []

    out: list[TestResult] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        try:
            out.append(TestResult(**row))
        except TypeError:
            # Keep compatibility if fields evolve.
            out.append(
                TestResult(
                    id=int(row.get("id", 0)),
                    category=str(row.get("category", "standard")),
                    query=str(row.get("query", "")),
                    expected_answer=str(row.get("expected_answer", "")),
                    generated_answer=str(row.get("generated_answer", "")),
                    retrieved_contexts=row.get("retrieved_contexts", []) or [],
                    latency_sec=float(row.get("latency_sec", 0.0)),
                    status=str(row.get("status", "pending")),
                    n_retrieved=int(row.get("n_retrieved", 0)),
                    retrieval_scores=row.get("retrieval_scores", []) or [],
                    output_token_count=int(row.get("output_token_count", 0)),
                )
            )
    return out


def save_results(results_file: Path, results: list[TestResult], run_metadata: dict | None = None) -> None:
    results_file.parent.mkdir(parents=True, exist_ok=True)
    
    output = {
        "run_metadata": run_metadata or {},
        "results": [r.to_dict() for r in results]
    }
    
    with open(results_file, "w", encoding="utf-8") as file:
        json.dump(output, file, indent=2, ensure_ascii=False)


async def run_domain_tests(
    domain_dir: Path,
    endpoint: str,
    timeout: int,
    checkpoint_interval: int,
    limit: int | None,
) -> None:
    dataset_file = detect_dataset_file(domain_dir)
    results_dir = domain_dir / "results"
    checkpoint_file = results_dir / ".checkpoint.json"
    
    # Usa un nome file fisso basato sul modello (non timestamp)
    # Es: run_qwen3-5:4b-q4_K_M.json
    model_slug = RAG_MODEL.replace("/", "-").replace(".", "-")
    results_file = results_dir / f"run_{model_slug}.json"

    dataset = load_dataset(dataset_file)
    logger.info("Domain: %s", domain_dir.name)
    logger.info("Dataset: %s (%s items)", dataset_file.name, len(dataset))

    existing_results = load_existing_results(results_file)
    processed_ids = load_processed_ids(checkpoint_file, existing_results)

    items_to_process = [item for item in dataset if item.id not in processed_ids]
    if limit is not None:
        items_to_process = items_to_process[:limit]

    if not items_to_process:
        logger.info("No pending items for domain %s", domain_dir.name)
        return

    queryer = RAGQueryer(endpoint=endpoint, timeout=timeout)
    if not await queryer.health_check():
        raise RuntimeError(f"RAG backend not available at {endpoint}")

    logger.info("Pending items: %s", len(items_to_process))

    # Carica run_metadata dal file precedente se esiste, altrimenti crea uno nuovo
    old_run_metadata = None
    if results_file.exists():
        try:
            with open(results_file, "r", encoding="utf-8") as f:
                existing_data = json.load(f)
            if isinstance(existing_data, dict) and "run_metadata" in existing_data:
                old_run_metadata = existing_data.get("run_metadata", {})
        except Exception as exc:
            logger.warning("Could not read existing metadata: %s", exc)
    
    # Se è una continuazione di una run precedente, mantieni la prima timestamp
    # Se è una nuova run (primo ID), crea nuovo metadata
    is_continuation = old_run_metadata is not None and len(items_to_process) > 0
    
    # Prepara run_metadata (nuova o continuazione)
    if is_continuation and old_run_metadata:
        run_metadata = old_run_metadata
        # Aggiorna solo il timestamp dell'ultima esecuzione
        run_metadata["timestamp"] = datetime.utcnow().isoformat() + "Z"
    else:
        run_metadata = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "rag_model": RAG_MODEL,
            "embedding_model": EMBEDDING_MODEL,
            "retriever_config": {
                "top_k": TOP_K,
            },
            "evaluator_model": None,
            "hardware_info": collect_hardware_info(),
        }

    new_results: list[TestResult] = []
    with tqdm(total=len(items_to_process), desc=f"{domain_dir.name}") as progress:
        for idx, item in enumerate(items_to_process, 1):
            answer, contexts, latency = await queryer.query(item.query)
            
            # Estrai scores dai contesti
            retrieval_scores = []
            for ctx in contexts:
                # Formato: "Title (URL: url, Score: score)"
                try:
                    if "Score:" in ctx:
                        score_str = ctx.split("Score: ")[1].rstrip(")")
                        retrieval_scores.append(float(score_str))
                except (IndexError, ValueError):
                    pass
            
            # Stima token output (conteggio semplice)
            output_token_count = len(answer.split())
            
            result = TestResult(
                id=item.id,
                category=item.category,
                query=item.query,
                expected_answer=item.expected_answer,
                generated_answer=answer,
                retrieved_contexts=contexts,
                latency_sec=latency,
                status="error" if answer.startswith("ERROR") else "success",
                n_retrieved=len(contexts),
                retrieval_scores=retrieval_scores,
                output_token_count=output_token_count,
            )
            new_results.append(result)
            processed_ids.add(item.id)
            progress.update(1)

            if idx % checkpoint_interval == 0:
                merged = existing_results + new_results
                save_results(results_file, merged, run_metadata)
                save_checkpoint(checkpoint_file, processed_ids)

    merged = existing_results + new_results
    save_results(results_file, merged, run_metadata)
    
    save_checkpoint(checkpoint_file, processed_ids)

    successes = sum(1 for r in new_results if r.status == "success")
    logger.info(
        "Domain %s complete: %s new results (%s success, %s errors)",
        domain_dir.name,
        len(new_results),
        successes,
        len(new_results) - successes,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run RAG tests for one domain folder")
    parser.add_argument("--domain", required=True, help="Domain folder name or absolute path")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8080", help="RAG backend URL")
    parser.add_argument("--timeout", type=int, default=60, help="HTTP timeout in seconds")
    parser.add_argument("--limit", type=int, default=None, help="Process only next N pending items")
    parser.add_argument("--checkpoint-interval", type=int, default=5, help="Save every N processed items")
    parser.add_argument("--resume", action="store_true", help="Compatibility flag, resume is always enabled")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.limit is not None and args.limit <= 0:
        logger.error("--limit must be > 0")
        sys.exit(1)

    if args.checkpoint_interval <= 0:
        logger.error("--checkpoint-interval must be > 0")
        sys.exit(1)

    try:
        domain_dir = resolve_domain_dir(args.domain)
        asyncio.run(
            run_domain_tests(
                domain_dir=domain_dir,
                endpoint=args.endpoint,
                timeout=args.timeout,
                checkpoint_interval=args.checkpoint_interval,
                limit=args.limit,
            )
        )
    except KeyboardInterrupt:
        logger.warning("Interrupted by user")
        sys.exit(1)
    except Exception as exc:
        logger.exception("Fatal error: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
