#!/usr/bin/env python3
"""
Simple orchestrator for multi-domain RAG tests.

Usage examples:
  python run_suite.py --domains all --endpoint http://127.0.0.1:8080
  python run_suite.py --domains test-cagliari-faq,test-other-domain --skip-eval
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


BASE_DIR = Path(__file__).parent
RUNNER = BASE_DIR / "run_tests.py"
EVALUATOR = BASE_DIR / "evaluate_tests.py"
README_UPDATER = BASE_DIR / "update_domain_readme.py"


def has_dataset(domain_dir: Path) -> bool:
    if (domain_dir / "golden_dataset.json").exists():
        return True
    return any(domain_dir.glob("golden_dataset*.json")) or any(domain_dir.glob("golden_dataset*.js"))


def discover_domains() -> list[str]:
    domains: list[str] = []
    for entry in sorted(BASE_DIR.iterdir()):
        if not entry.is_dir():
            continue
        if has_dataset(entry):
            domains.append(entry.name)
    return domains


def parse_domains(domains_arg: str) -> list[str]:
    if domains_arg.strip().lower() == "all":
        return discover_domains()
    return [d.strip() for d in domains_arg.split(",") if d.strip()]


def run_cmd(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RAG test suite on multiple domains")
    parser.add_argument("--domains", default="all", help="Comma-separated domain names or 'all'")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8080", help="RAG backend URL")
    parser.add_argument("--limit", type=int, default=None, help="Run only next N pending items per domain")
    parser.add_argument("--checkpoint-interval", type=int, default=5, help="Save checkpoint every N items")
    parser.add_argument("--timeout", type=int, default=60, help="Query timeout seconds")
    parser.add_argument("--skip-eval", action="store_true", help="Run only step2 (query runner)")
    parser.add_argument("--judge-model", default=None, help="Optional judge model override")
    args = parser.parse_args()

    domains = parse_domains(args.domains)
    if not domains:
        print("No domains found to run.")
        sys.exit(1)

    print(f"Domains to process: {', '.join(domains)}")

    for domain in domains:
        print(f"\n=== Running domain: {domain} ===")

        run_cmd(
            [
                sys.executable,
                str(RUNNER),
                "--domain",
                domain,
                "--endpoint",
                args.endpoint,
                "--timeout",
                str(args.timeout),
                "--checkpoint-interval",
                str(args.checkpoint_interval),
            ]
            + (["--limit", str(args.limit)] if args.limit is not None else [])
        )

        if args.skip_eval:
            continue

        eval_cmd = [sys.executable, str(EVALUATOR), "--domain", domain]
        if args.limit is not None:
            eval_cmd += ["--limit", str(args.limit)]
        if args.judge_model:
            eval_cmd += ["--judge-model", args.judge_model]

        run_cmd(eval_cmd)
        
        # Aggiorna il README del dominio con i risultati della run
        print(f"Updating README for domain: {domain}")
        update_cmd = [sys.executable, str(README_UPDATER), domain]
        run_cmd(update_cmd)

    print("\nSuite completed.")


if __name__ == "__main__":
    main()
