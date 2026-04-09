#!/usr/bin/env python3
"""
test_runner.py — Test Runner Automatizzato per RAG

Questo script legge il golden_dataset.json, interroga il backend RAG per ogni domanda,
salva i risultati con checkpointing periodico e misura metriche (latenza, accuracy).

Uso:
    python test_runner.py [--limit N] [--endpoint URL] [--checkpoint-interval N]

Opzioni:
    --limit N                 Processa i prossimi N item non ancora elaborati (default: tutti)
    --endpoint URL            URL base del backend RAG (default: http://127.0.0.1:8080)
    --checkpoint-interval N   Salva checkpoint ogni N query (default: 5)
    --resume                  Forza ripresa da run precedente se esiste
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx
from tqdm import tqdm

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURAZIONE
# ─────────────────────────────────────────────────────────────────────────────

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

DATASET_PATH = Path(__file__).parent / "golden_dataset.json"
RESULTS_DIR = Path(__file__).parent / "results"
RESULTS_FILE = RESULTS_DIR / "run_latest.json"
CHECKPOINT_FILE = RESULTS_DIR / ".checkpoint.json"


# ─────────────────────────────────────────────────────────────────────────────
# DATA CLASSES
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class TestItem:
    """Rappresenta un item del golden dataset."""
    query: str
    expected_answer: str
    source_file: str
    category: str
    id: int = field(default=0)


@dataclass
class TestResult:
    """Rappresenta il risultato di una query."""
    id: int
    category: str
    query: str
    expected_answer: str
    generated_answer: str
    retrieved_contexts: list[str] = field(default_factory=list)
    latency_sec: float = 0.0
    status: str = "pending"  # pending, success, error

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ─────────────────────────────────────────────────────────────────────────────
# CHECKPOINT MANAGER
# ─────────────────────────────────────────────────────────────────────────────

class CheckpointManager:
    """Gestisce salvataggio e ripresa dei risultati."""

    @staticmethod
    def save_checkpoint(processed_ids: set[int]) -> None:
        """Salva il checkpoint con gli ID già elaborati."""
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        with open(CHECKPOINT_FILE, "w") as f:
            json.dump({"processed_ids": list(processed_ids)}, f, indent=2)
        logger.info(f"Checkpoint salvato: {len(processed_ids)} item processati")

    @staticmethod
    def load_checkpoint() -> set[int]:
        """Carica il checkpoint con gli ID già elaborati."""
        if CHECKPOINT_FILE.exists():
            try:
                with open(CHECKPOINT_FILE) as f:
                    data = json.load(f)
                    processed = set(data.get("processed_ids", []))
                    logger.info(f"Checkpoint caricato: {len(processed)} item già processati")
                    return processed
            except Exception as e:
                logger.error(f"Errore caricamento checkpoint: {e}")
        return set()

    @staticmethod
    def save_results(results: list[TestResult]) -> None:
        """Salva i risultati in JSON."""
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        output = [r.to_dict() for r in results]
        with open(RESULTS_FILE, "w") as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        logger.info(f"Risultati salvati in: {RESULTS_FILE}")


# ─────────────────────────────────────────────────────────────────────────────
# RAG QUERYER
# ─────────────────────────────────────────────────────────────────────────────

class RAGQueryer:
    """Interfaccia per interrogare il backend RAG."""

    def __init__(self, endpoint: str = "http://127.0.0.1:5000", timeout: int = 60):
        self.endpoint = endpoint
        self.timeout = timeout
        self.chat_url = f"{endpoint}/api/chat"
        self.status_url = f"{endpoint}/api/status"

    async def health_check(self) -> bool:
        """Verifica se il backend è disponibile."""
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(self.status_url)
                return resp.status_code == 200
        except Exception as e:
            logger.error(f"Health check fallito: {e}")
            return False

    async def query(self, question: str) -> tuple[str, list[str], float]:
        """
        Interroga il backend RAG.

        Returns:
            (answer, contexts, latency_sec)
        """
        start_time = time.time()
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                payload = {"message": question}
                resp = await client.post(self.chat_url, json=payload)
                resp.raise_for_status()
                data = resp.json()

                answer = data.get("answer", "")
                sources = data.get("sources", [])
                
                # Estrai contesti dai sources (formato: {title, url, score})
                contexts = []
                for s in sources:
                    if isinstance(s, dict):
                        title = s.get("title", "Unnamed")
                        url = s.get("url", "")
                        score = s.get("score", 0.0)
                        context_str = f"{title} (URL: {url}, Score: {score})"
                        contexts.append(context_str)

                latency = time.time() - start_time
                return answer, contexts, latency

        except asyncio.TimeoutError:
            latency = time.time() - start_time
            logger.error(f"Timeout nella query (latency={latency:.2f}s)")
            return "ERROR: Timeout", [], latency
        except Exception as e:
            latency = time.time() - start_time
            logger.error(f"Errore nella query: {e} (latency={latency:.2f}s)")
            return f"ERROR: {str(e)}", [], latency


# ─────────────────────────────────────────────────────────────────────────────
# DATASET LOADER
# ─────────────────────────────────────────────────────────────────────────────

def load_dataset() -> list[TestItem]:
    """Carica il golden dataset completo."""
    if not DATASET_PATH.exists():
        raise FileNotFoundError(f"Dataset non trovato: {DATASET_PATH}")

    with open(DATASET_PATH) as f:
        data = json.load(f)

    items = []
    for idx, item in enumerate(data, 1):
        test_item = TestItem(
            id=idx,
            query=item.get("query", ""),
            expected_answer=item.get("expected_answer", ""),
            source_file=item.get("source_file", ""),
            category=item.get("category", "standard"),
        )
        items.append(test_item)

    logger.info(f"Dataset caricato: {len(items)} item")
    return items


# ─────────────────────────────────────────────────────────────────────────────
# MAIN RUNNER
# ─────────────────────────────────────────────────────────────────────────────

async def run_tests(
    dataset: list[TestItem],
    endpoint: str = "http://127.0.0.1:8080",
    checkpoint_interval: int = 5,
    resume: bool = False,
    limit: int | None = None,
) -> list[TestResult]:
    """Esegue i test. Se limit è specificato, processa i prossimi 'limit' item non ancora elaborati."""

    queryer = RAGQueryer(endpoint)

    # Health check
    logger.info("Esecuzione health check...")
    if not await queryer.health_check():
        raise RuntimeError(
            f"Backend RAG non disponibile su {endpoint}. "
            "Assicurati che il server sia avviato (porta 8080 di default)."
        )
    logger.info("Health check OK")

    # Carica checkpoint se esiste (per continuare da dove era rimasto)
    processed_ids = set()
    existing_results = []
    if RESULTS_FILE.exists():
        processed_ids = CheckpointManager.load_checkpoint()
        with open(RESULTS_FILE) as f:
            existing_results = [
                TestResult(**r) for r in json.load(f)
            ]
        logger.info(f"Ripresa da checkpoint: {len(existing_results)} risultati precedenti")

    # Filtra item già processati
    items_to_process = [item for item in dataset if item.id not in processed_ids]
    
    # Applica limit ai soli item da processare (non al dataset totale)
    if limit:
        items_to_process = items_to_process[:limit]
        logger.info(f"Limitate ai prossimi {limit} item da processare")
    
    if not items_to_process:
        logger.info("Tutti gli item sono già stati processati!")
        return existing_results

    # Esecuzione test
    new_results = []
    pbar = tqdm(total=len(items_to_process), desc="Test RAG in esecuzione")

    for idx, item in enumerate(items_to_process, 1):
        try:
            answer, contexts, latency = await queryer.query(item.query)
            result = TestResult(
                id=item.id,
                category=item.category,
                query=item.query,
                expected_answer=item.expected_answer,
                generated_answer=answer,
                retrieved_contexts=contexts,
                latency_sec=latency,
                status="success" if not answer.startswith("ERROR") else "error",
            )
        except Exception as e:
            logger.exception(f"Errore imprevisto per item {item.id}: {e}")
            result = TestResult(
                id=item.id,
                category=item.category,
                query=item.query,
                expected_answer=item.expected_answer,
                generated_answer=f"ERROR: {str(e)}",
                retrieved_contexts=[],
                latency_sec=0.0,
                status="error",
            )

        new_results.append(result)
        processed_ids.add(item.id)
        pbar.update(1)

        # Checkpoint periodico
        if idx % checkpoint_interval == 0:
            all_results = existing_results + new_results
            CheckpointManager.save_results(all_results)
            CheckpointManager.save_checkpoint(processed_ids)

    pbar.close()

    # Salvataggio finale
    all_results = existing_results + new_results
    CheckpointManager.save_results(all_results)
    CheckpointManager.save_checkpoint(processed_ids)

    return all_results


# ─────────────────────────────────────────────────────────────────────────────
# STATISTICS & REPORTING
# ─────────────────────────────────────────────────────────────────────────────

def print_summary(results: list[TestResult]) -> None:
    """Stampa un sommario dei risultati."""
    if not results:
        logger.warning("Nessun risultato da visualizzare")
        return

    total = len(results)
    successful = sum(1 for r in results if r.status == "success")
    errors = sum(1 for r in results if r.status == "error")
    latencies = [r.latency_sec for r in results if r.status == "success"]

    print("\n" + "=" * 70)
    print("SOMMARIO RISULTATI TEST RAG")
    print("=" * 70)
    print(f"Total: {total}")
    print(f"Success: {successful} ({100*successful/total if total > 0 else 0:.1f}%)")
    print(f"Errors: {errors}")

    if latencies:
        avg_latency = sum(latencies) / len(latencies)
        min_latency = min(latencies)
        max_latency = max(latencies)
        print(f"\nLatency (sec):")
        print(f"  Avg: {avg_latency:.2f}s")
        print(f"  Min: {min_latency:.2f}s")
        print(f"  Max: {max_latency:.2f}s")

    print(f"\nRisultati salvati in: {RESULTS_FILE}")
    print("=" * 70 + "\n")

    # Mostra i primi 3 risultati
    print("Primi 3 risultati:")
    for r in results[:3]:
        print(f"\n[ID {r.id}] {r.category.upper()}")
        print(f"Q: {r.query[:80]}...")
        print(f"Status: {r.status} | Latency: {r.latency_sec:.2f}s")
        print(f"Answer: {r.generated_answer[:100]}...")


# ─────────────────────────────────────────────────────────────────────────────
# CLI ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Test Runner Automatizzato per RAG",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Processa i prossimi N item non ancora elaborati",
    )
    parser.add_argument(
        "--endpoint",
        default="http://127.0.0.1:8080",
        help="URL base del backend RAG (default: http://127.0.0.1:8080)",
    )
    parser.add_argument(
        "--checkpoint-interval",
        type=int,
        default=5,
        help="Salva checkpoint ogni N query (default: 5)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Forza ripresa da un run precedente se esiste",
    )

    args = parser.parse_args()

    try:
        # Carica dataset completo
        dataset = load_dataset()

        # Esegui test
        results = asyncio.run(
            run_tests(
                dataset,
                endpoint=args.endpoint,
                checkpoint_interval=args.checkpoint_interval,
                resume=args.resume,
                limit=args.limit,
            )
        )

        # Sommario
        print_summary(results)

    except KeyboardInterrupt:
        logger.warning("Esecuzione interrotta dall'utente")
        sys.exit(1)
    except Exception as e:
        logger.exception(f"Errore fatale: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
