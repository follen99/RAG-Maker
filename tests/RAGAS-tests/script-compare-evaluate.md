# Analysis: rag_benchmark_report.py

> **[LIGHT MODE]** Questo file è stato generato in modalità risparmio token: vengono incluse solo le firme dei metodi/funzioni e i commenti iniziali dei file. Il corpo del codice è omesso. Se hai bisogno di approfondire un file, una classe o un metodo specifico, chiedi all'utente di fornire la porzione di codice completa.

### STRUCTURE

N/A

### CONTENT

> FILE: rag_benchmark_report.py
#!/usr/bin/env python3
"""
RAG Benchmark Report Generator
Generates an HTML comparison report from multiple RAG benchmark JSON files.

Usage:
  python rag_benchmark_report.py --folder ./runs
  python rag_benchmark_report.py --filelist paths.txt
  python rag_benchmark_report.py  (auto-discovers in current directory)

paths.txt format (one per line, can be folder or .json file):
  ./runs/run1/
  ./runs/run2/result.json
  /absolute/path/to/file.json
"""

# ═══════════════════════════════════════════════════════════════════════════
# ESTRUCTURA DEL REPORT
# ═══════════════════════════════════════════════════════════════════════════
#
# 📋 SEZIONI DEL REPORT HTML:
#
# 1. RUN CONFIGURATION Cards
#    - Scheda per ogni run con colore distintivo (c0-c7)
#    - Info: modello RAG, embedding, evaluator, top-k, n_questions, success_rate
#    - HW: CPU, GPU, RAM, timestamp
#
# 2. AGGREGATE METRICS Table
#    - Tabella con bold sul valore migliore per colonna
#    - Colonne: I 4 metriche di quality (correctness, context_rel, faithfulness, answer_rel)
#    - Colonne perf: avg_quality, avg_latency (↓ lower is better), avg_tok/s (↑),
#      avg_output_tokens, avg_retrieval_score, avg_n_retrieved
#
# 3. QUALITY ANALYSIS Section (4 tabs)
#    - Radar chart: visualizza i 4 metric di quality per run (0-100)
#    - Bar chart: metriche di quality raggruppate per metrica
#    - Line chart: qualità media per ogni domanda (per-question)
#    - Bar by category: qualità media per categoria (se presenti)
#    - Tutti con Export PNG button
#
# 4. PERFORMANCE Section
#    - Scatter plot: latency (x) vs quality (y) per ogni question
#    - Line chart: tokens/s per question
#    - Bar chart: avg latency per run (lower is better)
#    - Bar chart: avg tok/s per run (higher is better)
#
# 5. PER-QUESTION DETAIL Table
#    - Riga per domanda con badge colorato (verde ≥80, giallo ≥50, rosso <50)
#    - Colonna per run: badge qualità + latenza + tok/s
#
# 🧮 METRICHE DERIVATE (calcolate automaticamente):
#    - tokens_per_sec = output_token_count / latency_sec
#    - avg_retrieval_score = media degli score di retrieval
#    - avg_quality = media dei 4 evaluation metrics (correctness, context_rel, faithfulness, answer_rel)
#    - success_rate = (count successful results / total results) * 100%
#    - quality per question = media dei 4 eval scores per quella domanda
#
# ═══════════════════════════════════════════════════════════════════════════

def find_json_files(path: Path) -> list[Path]: ...
    """Return all *_evaluated.json files under a path (file or folder)."""
def collect_files(args) -> list[Path]: ...
def load_runs(files: list[Path]) -> list[dict]: ...
def enrich_run(run: dict) -> dict: ...
    """Add derived fields to each result entry."""
def run_label(run: dict) -> str: ...
def run_short_label(run: dict) -> str: ...
    """Shorter label for chart axes."""
def aggregate_run(run: dict) -> dict: ...
    """Compute per-run aggregated stats."""
def color_class(i: int) -> str: ...
def safe(val, fmt = None, decimals = 2): ...
def score_cls(val): ...
def json_val(v): ...
def build_html(runs: list[dict]) -> str: ...
def main(): ...
