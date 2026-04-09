#!/usr/bin/env python3
"""
Aggiorna il README.md di un dominio con i risultati dell'ultima run.

Uso: python update_domain_readme.py <domain_folder>
Esempio: python update_domain_readme.py test-cagliari-faq/
"""

import json
import re
import sys
from pathlib import Path
from datetime import datetime


def update_readme(domain_path: Path | str) -> None:
    """Aggiorna il README.md con i risultati dell'ultima run."""
    domain_path = Path(domain_path)
    readme = domain_path / "README.md"
    results_dir = domain_path / "results"
    
    # Cerca il file *_evaluated.json più recente
    evaluated_files = list(results_dir.glob("run_*_evaluated.json"))
    if not evaluated_files:
        # Fallback: prova run_latest_evaluated.json (retrocompatibilità)
        results_file = results_dir / "run_latest_evaluated.json"
    else:
        # Ordina per modifica e prendi il più recente
        results_file = max(evaluated_files, key=lambda f: f.stat().st_mtime)

    if not results_file.exists():
        print(f"❌ Nessun risultato trovato in {results_dir}")
        return

    # Leggi il file di risultati
    with open(results_file, encoding="utf-8") as f:
        raw_data = json.load(f)

    # Retrocompatibilità: supporta sia array che nuovo formato con run_metadata
    run_metadata = {}
    if isinstance(raw_data, dict) and "results" in raw_data:
        run_metadata = raw_data.get("run_metadata", {})
        results = raw_data["results"]
    elif isinstance(raw_data, list):
        results = raw_data
    else:
        print(f"❌ Formato non riconosciuto in {results_file}")
        return

    # Calcola medie delle metriche
    metrics = ["answer_correctness", "context_relevance", "faithfulness", "answer_relevance"]
    averages = {}
    for metric in metrics:
        scores = [
            r["evaluation"][metric]
            for r in results
            if r.get("evaluation", {}).get(metric) is not None
        ]
        if scores:
            avg_value = round(sum(scores) / len(scores), 1)
            averages[metric] = f"{avg_value}/100"
        else:
            averages[metric] = "-"

    # Costruisci la tabella markdown
    table = (
        f"| Answer Correctness | {averages['answer_correctness']} |\n"
        f"| Context Relevance | {averages['context_relevance']} |\n"
        f"| Faithfulness | {averages['faithfulness']} |\n"
        f"| Answer Relevance | {averages['answer_relevance']} |"
    )

    # Leggi il README attuale
    if not readme.exists():
        print(f"❌ README non trovato in {readme}")
        return

    content = readme.read_text(encoding="utf-8")

    # Aggiorna la tabella risultati (pattern looser)
    pattern = r"(\| Answer Correctness \|[^\n]*\n\| Context Relevance \|[^\n]*\n\| Faithfulness \|[^\n]*\n)\| Answer Relevance \|[^\n]*"
    new_content = re.sub(
        pattern,
        lambda m: m.group(1) + "| Answer Relevance | " + averages["answer_relevance"] + " |",
        content
    )
    
    # Se il pattern sopra non ha trovato nulla, prova un pattern più generico
    if new_content == content:
        pattern = r"(\| Metrica \| Score \|\n\|[-|:\s]+\|\n)(.*?)(\n\n)"
        replacement = f"\\1{table}\\3"
        new_content = re.sub(pattern, replacement, content, flags=re.DOTALL)

    # Aggiorna il campo last_run nel frontmatter
    run_date = run_metadata.get("timestamp", datetime.utcnow().isoformat())[:10]
    new_content = re.sub(r"last_run: .*", f"last_run: {run_date}", new_content)

    # Aggiorna i campi dei modelli nel frontmatter se disponibili
    if "rag_model" in run_metadata:
        new_content = re.sub(
            r"rag_model: .*",
            f"rag_model: {run_metadata['rag_model']}",
            new_content,
        )
    if "embedding_model" in run_metadata:
        new_content = re.sub(
            r"embedding_model: .*",
            f"embedding_model: {run_metadata['embedding_model']}",
            new_content,
        )
    if "evaluator_model" in run_metadata and run_metadata["evaluator_model"]:
        new_content = re.sub(
            r"evaluator_model: .*",
            f"evaluator_model: {run_metadata['evaluator_model']}",
            new_content,
        )

    # Scrivi il README aggiornato
    readme.write_text(new_content, encoding="utf-8")
    print(f"✅ README aggiornato: {readme}")
    print(f"   - Answer Correctness: {averages['answer_correctness']}")
    print(f"   - Context Relevance: {averages['context_relevance']}")
    print(f"   - Faithfulness: {averages['faithfulness']}")
    print(f"   - Answer Relevance: {averages['answer_relevance']}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python update_domain_readme.py <domain_folder>")
        print("Esempio: python update_domain_readme.py test-cagliari-faq/")
        sys.exit(1)

    update_readme(sys.argv[1])
