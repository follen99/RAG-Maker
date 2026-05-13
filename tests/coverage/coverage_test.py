"""
coverage_test.py — Test di copertura testuale per pipeline RAG scraper
Confronta i file markdown prodotti dallo scraper con i file oracolo.

USO:
    python coverage_test.py --oracle ./oracle/ --scraped ./scraped/ --output ./results/

STRUTTURA ATTESA:
    oracle/
        index.md
        pricing.md
        careers.md
        ...
    scraped/
        index.md          ← stesso nome del file oracolo corrispondente
        pricing.md
        ...

OUTPUT:
    results/coverage_report.json   ← dati completi per-file
    results/coverage_summary.md    ← tabella pronta per la tesi
    results/missing_detail.json    ← entità e sezioni mancanti per diagnosi
"""

import os
import re
import json
import argparse
from pathlib import Path
from rouge_score import rouge_scorer


# ---------------------------------------------------------------------------
# 1. NORMALIZZAZIONE
# ---------------------------------------------------------------------------

def normalize(text: str) -> str:
    """
    Rimuove sintassi Markdown e normalizza il testo per il confronto.
    Applica le stesse trasformazioni a oracolo e scraped.
    """
    # Rimuovi blocchi codice
    text = re.sub(r'```[\s\S]*?```', ' ', text)
    text = re.sub(r'`[^`]+`', ' ', text)
    # Rimuovi heading markdown
    text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)
    # Rimuovi link markdown [testo](url)
    text = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', text)
    # Rimuovi immagini ![alt](url)
    text = re.sub(r'!\[[^\]]*\]\([^\)]+\)', ' ', text)
    # Rimuovi bold/italic
    text = re.sub(r'\*{1,3}([^*]+)\*{1,3}', r'\1', text)
    text = re.sub(r'_{1,3}([^_]+)_{1,3}', r'\1', text)
    # Rimuovi separatori
    text = re.sub(r'^[-*_]{3,}$', ' ', text, flags=re.MULTILINE)
    # Rimuovi simboli tabelle
    text = re.sub(r'\|', ' ', text)
    text = re.sub(r'^[-:]+$', ' ', text, flags=re.MULTILINE)
    # Lowercase
    text = text.lower()
    # Normalizza spazi
    text = re.sub(r'\s+', ' ', text).strip()
    return text


# ---------------------------------------------------------------------------
# 2. ESTRAZIONE ENTITÀ (regex-based, no dipendenze NLP esterne)
# ---------------------------------------------------------------------------

ENTITY_PATTERNS = [
    # Importi con simbolo euro
    (r'€\s?[\d.,]+(?:\s?(?:mila|milioni|mld))?', 'importo'),
    # Partite IVA italiane
    (r'\bIT\d{11}\b', 'piva'),
    # Codici fiscali
    (r'\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b', 'cf'),
    # Date in formato gg/mm/aaaa o gg-mm-aaaa
    (r'\b\d{1,2}[\/\-]\d{1,2}[\/\-]\d{4}\b', 'data'),
    # Anni isolati (1990-2099)
    (r'\b(?:19|20)\d{2}\b', 'anno'),
    # Numeri con separatore migliaia
    (r'\b\d{1,3}(?:[.,]\d{3})+\b', 'numero_grande'),
    # Percentuali
    (r'\b\d+(?:[.,]\d+)?\s?%', 'percentuale'),
    # Indirizzi email
    (r'\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b', 'email'),
    # URL
    (r'https?://[^\s]+', 'url'),
    # Numeri di telefono italiani
    (r'\b(?:\+39\s?)?(?:0\d{1,4}[\s\-]?\d{4,8}|\d{10})\b', 'telefono'),
]

def extract_entities(text: str) -> set:
    """Estrae entità dal testo usando pattern regex."""
    entities = set()
    for pattern, _ in ENTITY_PATTERNS:
        matches = re.findall(pattern, text, re.IGNORECASE)
        entities.update(m.strip().lower() for m in matches)
    return entities


# ---------------------------------------------------------------------------
# 3. ESTRAZIONE SEZIONI (heading markdown)
# ---------------------------------------------------------------------------

def extract_sections(text: str) -> list:
    """Estrae i titoli delle sezioni dal testo markdown originale (pre-normalizzazione)."""
    headings = re.findall(r'^#{1,6}\s+(.+)$', text, flags=re.MULTILINE)
    return [h.strip().lower() for h in headings]


# ---------------------------------------------------------------------------
# 4. METRICHE
# ---------------------------------------------------------------------------

def token_recall(oracle_norm: str, scraped_norm: str) -> float:
    """Token recall: quanti token dell'oracolo sono presenti nello scraped."""
    oracle_tokens = set(oracle_norm.split())
    scraped_tokens = set(scraped_norm.split())
    if not oracle_tokens:
        return 1.0
    common = oracle_tokens & scraped_tokens
    return len(common) / len(oracle_tokens)


def rouge1_recall(oracle_norm: str, scraped_norm: str) -> float:
    """ROUGE-1 recall."""
    scorer = rouge_scorer.RougeScorer(['rouge1'], use_stemmer=False)
    score = scorer.score(oracle_norm, scraped_norm)
    return round(score['rouge1'].recall, 4)


def entity_recall(oracle_text: str, scraped_text: str) -> tuple:
    """
    Entity recall: quante entità dell'oracolo sono presenti nello scraped.
    Restituisce (recall, lista_entità_mancanti).
    """
    oracle_entities = extract_entities(oracle_text)
    scraped_entities = extract_entities(scraped_text)
    if not oracle_entities:
        return 1.0, []
    missing = oracle_entities - scraped_entities
    recall = (len(oracle_entities) - len(missing)) / len(oracle_entities)
    return round(recall, 4), sorted(missing)


def section_coverage(oracle_text: str, scraped_text: str) -> tuple:
    """
    Section coverage: quante sezioni dell'oracolo sono presenti nello scraped.
    Restituisce (coverage, lista_sezioni_mancanti).
    """
    oracle_sections = extract_sections(oracle_text)
    scraped_norm = normalize(scraped_text)
    if not oracle_sections:
        return 1.0, []
    missing = []
    found = 0
    for section in oracle_sections:
        section_norm = normalize(section)
        if section_norm in scraped_norm:
            found += 1
        else:
            missing.append(section)
    coverage = found / len(oracle_sections)
    return round(coverage, 4), missing


# ---------------------------------------------------------------------------
# 5. ANALISI PER FILE
# ---------------------------------------------------------------------------

def analyze_pair(oracle_path: Path, scraped_path: Path) -> dict:
    """Confronta un file oracolo con il corrispondente file scraped."""
    oracle_text = oracle_path.read_text(encoding='utf-8')
    
    if not scraped_path.exists():
        return {
            "source": oracle_path.name,
            "status": "MISSING",
            "token_recall": 0.0,
            "rouge1_recall": 0.0,
            "entity_recall": 0.0,
            "section_coverage": 0.0,
            "missing_entities": list(extract_entities(oracle_text)),
            "missing_sections": extract_sections(oracle_text),
            "oracle_tokens": len(oracle_text.split()),
            "scraped_tokens": 0,
        }

    scraped_text = scraped_path.read_text(encoding='utf-8')

    oracle_norm = normalize(oracle_text)
    scraped_norm = normalize(scraped_text)

    tok_rec = round(token_recall(oracle_norm, scraped_norm), 4)
    r1_rec = rouge1_recall(oracle_norm, scraped_norm)
    ent_rec, missing_ents = entity_recall(oracle_text, scraped_text)
    sec_cov, missing_secs = section_coverage(oracle_text, scraped_text)

    return {
        "source": oracle_path.name,
        "status": "OK",
        "token_recall": tok_rec,
        "rouge1_recall": r1_rec,
        "entity_recall": ent_rec,
        "section_coverage": sec_cov,
        "missing_entities": missing_ents,
        "missing_sections": missing_secs,
        "oracle_tokens": len(oracle_text.split()),
        "scraped_tokens": len(scraped_text.split()),
    }


# ---------------------------------------------------------------------------
# 6. AGGREGAZIONE E REPORT
# ---------------------------------------------------------------------------

def aggregate(results: list) -> dict:
    """Calcola le medie aggregate su tutti i file."""
    keys = ["token_recall", "rouge1_recall", "entity_recall", "section_coverage"]
    agg = {}
    for k in keys:
        values = [r[k] for r in results]
        agg[k] = round(sum(values) / len(values), 4) if values else 0.0
    return agg


def render_markdown_table(results: list, aggregated: dict) -> str:
    """Genera la tabella markdown pronta per la tesi."""
    def fmt(v):
        return f"{v*100:.1f}%"

    def status_icon(v, threshold):
        return "✅" if v >= threshold else "⚠️"

    lines = []
    lines.append("| Sorgente | Token Recall | ROUGE-1 | Entity Recall | Section Coverage |")
    lines.append("|---|---|---|---|---|")

    for r in results:
        if r["status"] == "MISSING":
            lines.append(f"| {r['source']} | ❌ FILE MANCANTE | — | — | — |")
            continue
        tr = f"{fmt(r['token_recall'])} {status_icon(r['token_recall'], 0.90)}"
        rr = f"{fmt(r['rouge1_recall'])} {status_icon(r['rouge1_recall'], 0.85)}"
        er = f"{fmt(r['entity_recall'])} {status_icon(r['entity_recall'], 0.95)}"
        sc = f"{fmt(r['section_coverage'])} {status_icon(r['section_coverage'], 1.00)}"
        lines.append(f"| {r['source']} | {tr} | {rr} | {er} | {sc} |")

    # Riga aggregato
    tr = f"**{fmt(aggregated['token_recall'])}**"
    rr = f"**{fmt(aggregated['rouge1_recall'])}**"
    er = f"**{fmt(aggregated['entity_recall'])}**"
    sc = f"**{fmt(aggregated['section_coverage'])}**"
    lines.append(f"| **Aggregato** | {tr} | {rr} | {er} | {sc} |")

    return "\n".join(lines)


def render_summary_md(results: list, aggregated: dict) -> str:
    """Genera il report markdown completo per la tesi."""
    table = render_markdown_table(results, aggregated)

    # Diagnosi problemi
    issues = []
    for r in results:
        if r.get("missing_sections"):
            issues.append(f"- **{r['source']}**: sezioni mancanti → {', '.join(r['missing_sections'][:3])}")
        if r.get("missing_entities") and r["entity_recall"] < 0.95:
            issues.append(f"- **{r['source']}**: entità mancanti → {', '.join(r['missing_entities'][:5])}")

    issues_text = "\n".join(issues) if issues else "_Nessun problema rilevato._"

    return f"""# Risultati Test di Copertura Testuale

## Tabella Riassuntiva

{table}

**Target:** Token Recall > 90% | ROUGE-1 > 85% | Entity Recall > 95% | Section Coverage = 100%

## Analisi Problemi Rilevati

{issues_text}

## Metriche Aggregate

| Metrica | Valore |
|---|---|
| Token Recall medio | {aggregated['token_recall']*100:.1f}% |
| ROUGE-1 Recall medio | {aggregated['rouge1_recall']*100:.1f}% |
| Entity Recall medio | {aggregated['entity_recall']*100:.1f}% |
| Section Coverage medio | {aggregated['section_coverage']*100:.1f}% |
"""


# ---------------------------------------------------------------------------
# 7. MAIN
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Coverage test: oracolo vs scraped")
    parser.add_argument("--oracle",  required=True, help="Cartella con i file markdown oracolo")
    parser.add_argument("--scraped", required=True, help="Cartella con i file markdown prodotti dallo scraper")
    parser.add_argument("--output",  default="./coverage_results", help="Cartella di output")
    args = parser.parse_args()

    oracle_dir  = Path(args.oracle)
    scraped_dir = Path(args.scraped)
    output_dir  = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    oracle_files = sorted(oracle_dir.glob("*.md"))
    if not oracle_files:
        print(f"[ERRORE] Nessun file .md trovato in {oracle_dir}")
        return

    print(f"Trovati {len(oracle_files)} file oracolo. Inizio analisi...\n")

    results = []
    for oracle_path in oracle_files:
        scraped_path = scraped_dir / oracle_path.name
        result = analyze_pair(oracle_path, scraped_path)
        results.append(result)

        status = result["status"]
        tr  = f"{result['token_recall']*100:.1f}%"
        r1  = f"{result['rouge1_recall']*100:.1f}%"
        er  = f"{result['entity_recall']*100:.1f}%"
        sc  = f"{result['section_coverage']*100:.1f}%"
        missing_s = len(result.get("missing_sections", []))
        missing_e = len(result.get("missing_entities", []))

        print(f"[{status}] {oracle_path.name}")
        print(f"       Token Recall: {tr}  |  ROUGE-1: {r1}  |  Entity Recall: {er}  |  Section Coverage: {sc}")
        if missing_s:
            print(f"       ⚠️  Sezioni mancanti ({missing_s}): {result['missing_sections'][:3]}")
        if missing_e:
            print(f"       ⚠️  Entità mancanti ({missing_e}): {result['missing_entities'][:5]}")
        print()

    aggregated = aggregate(results)

    print("=" * 60)
    print("AGGREGATO")
    print(f"  Token Recall:     {aggregated['token_recall']*100:.1f}%")
    print(f"  ROUGE-1 Recall:   {aggregated['rouge1_recall']*100:.1f}%")
    print(f"  Entity Recall:    {aggregated['entity_recall']*100:.1f}%")
    print(f"  Section Coverage: {aggregated['section_coverage']*100:.1f}%")
    print("=" * 60)

    # Salva JSON completo
    report = {"results": results, "aggregated": aggregated}
    json_path = output_dir / "coverage_report.json"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')

    # Salva markdown per la tesi
    md_path = output_dir / "coverage_summary.md"
    md_path.write_text(render_summary_md(results, aggregated), encoding='utf-8')

    # Salva dettaglio entità e sezioni mancanti
    missing_path = output_dir / "missing_detail.json"
    missing_detail = [
        {
            "source": r["source"],
            "missing_sections": r.get("missing_sections", []),
            "missing_entities": r.get("missing_entities", []),
        }
        for r in results
        if r.get("missing_sections") or r.get("missing_entities")
    ]
    missing_path.write_text(json.dumps(missing_detail, indent=2, ensure_ascii=False), encoding='utf-8')

    print(f"\nOutput salvato in: {output_dir}/")
    print(f"  coverage_report.json  ← dati completi")
    print(f"  coverage_summary.md   ← tabella per la tesi")
    print(f"  missing_detail.json   ← diagnosi lacune")


if __name__ == "__main__":
    main()
