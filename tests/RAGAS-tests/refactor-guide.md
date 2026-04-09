# RAG Test Suite — Refactor Instructions for AI Agent

> Questo file è pensato per essere eseguito da un AI agent con accesso al filesystem del progetto.
> Segui gli step in ordine. Ogni step è atomico e verificabile prima di procedere al successivo.

---

## Contesto

La test suite ha questa struttura:

```
RAGAS-tests/
├── evaluate_tests.py
├── run_suite.py
├── run_tests.py
└── <domain-folder>/            ← es. test-cagliari-faq/
    ├── golden_dataset.json
    ├── golden_dataset_cagliari.js
    ├── knowledge_base/
    └── results/
        ├── run_latest.json
        └── run_latest_evaluated.json
```

---

## Step 1 — Analisi preliminare

**Obiettivo:** capire la struttura attuale prima di modificare qualsiasi file.

1. Leggi `run_tests.py` integralmente.
2. Leggi `evaluate_tests.py` integralmente.
3. Leggi `run_suite.py` integralmente.
4. Leggi un esempio di `run_latest_evaluated.json` (usa quello in `test-cagliari-faq/results/`).
5. Identifica:
   - Dove viene costruito l'oggetto risultato per ogni domanda (il dict con `id`, `query`, `generated_answer`, ecc.)
   - Dove viene scritto il file `run_latest.json` o `run_latest_evaluated.json`
   - Se esiste già qualche riferimento al modello RAG usato, o solo al modello di evaluation

> ✅ Verifica: annota i numeri di riga rilevanti prima di procedere.

---

## Step 2 — Aggiungere `run_metadata` al JSON di output

**Obiettivo:** ogni file di risultato deve contenere un blocco `run_metadata` al livello radice, separato dall'array `results`.

### 2a — Modifica `run_tests.py`

Individua il punto in cui viene costruito il payload finale scritto su `run_latest.json`.

Cambia la struttura da:

```python
# struttura attuale (ipotetica)
results = [...]
json.dump(results, f)
```

A:

```python
output = {
    "run_metadata": {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "rag_model": RAG_MODEL,           # vedi Step 3
        "embedding_model": EMBEDDING_MODEL, # vedi Step 3
        "retriever_config": {
            "top_k": TOP_K,               # adatta alle variabili già presenti
        },
        "evaluator_model": None           # verrà popolato da evaluate_tests.py
    },
    "results": results
}
json.dump(output, f, ensure_ascii=False, indent=2)
```

> Se il file JSON attuale è un array puro `[...]`, questa modifica cambierà il formato — aggiorna di conseguenza anche i lettori (vedi Step 2b).

### 2b — Modifica `evaluate_tests.py`

1. Aggiorna il punto in cui legge `run_latest.json`: ora deve gestire sia il vecchio formato array che il nuovo formato con `run_metadata` (retrocompatibilità).

```python
with open(run_file) as f:
    raw = json.load(f)

# retrocompatibilità
if isinstance(raw, list):
    results = raw
    metadata = {}
else:
    results = raw["results"]
    metadata = raw.get("run_metadata", {})
```

2. Alla fine, quando scrive `run_latest_evaluated.json`, propaga e aggiorna il metadata:

```python
metadata["evaluator_model"] = EVALUATOR_MODEL  # modello usato per evaluation

output = {
    "run_metadata": metadata,
    "results": evaluated_results
}
json.dump(output, f, ensure_ascii=False, indent=2)
```

> ✅ Verifica: esegui un dry-run e controlla che il JSON prodotto abbia la chiave `run_metadata` al livello radice.

---

## Step 3 — Aggiungere variabili di configurazione esplicite

**Obiettivo:** `RAG_MODEL` e `EMBEDDING_MODEL` devono essere variabili esplicite, non hardcoded o implicite.

### 3a — In `run_tests.py`

Aggiungi in cima al file (o dove sono già le configurazioni):

```python
# === CONFIGURAZIONE RUN ===
RAG_MODEL = "gpt-4o"                        # modello LLM usato per generare le risposte
EMBEDDING_MODEL = "text-embedding-3-large"  # modello di embedding usato nel retriever
TOP_K = 5                                   # numero di documenti recuperati dal retriever
# ==========================
```

Se questi valori vengono già letti da env o config file, adattali di conseguenza ma assicurati che finiscano nel `run_metadata`.

### 3b — In `evaluate_tests.py`

Verifica che il modello di evaluation sia già in una variabile. Se non lo è, aggiungila:

```python
EVALUATOR_MODEL = "models/gemini-3.1-flash-lite-preview"
```

> ✅ Verifica: le tre variabili (`RAG_MODEL`, `EMBEDDING_MODEL`, `EVALUATOR_MODEL`) devono essere tutte visibili nel JSON finale.

---

## Step 4 — Aggiungere campi di contesto al singolo risultato

**Obiettivo:** ogni entry nell'array `results` deve contenere campi aggiuntivi utili per analisi comparativa.

In `run_tests.py`, dove viene costruito il dict del singolo risultato, aggiungi:

```python
{
    "id": ...,
    "category": ...,
    "query": ...,
    "expected_answer": ...,
    "generated_answer": ...,
    "retrieved_contexts": ...,

    # --- NUOVI CAMPI ---
    "n_retrieved": len(retrieved_docs),          # quanti documenti ha restituito il retriever
    "retrieval_scores": [d.score for d in retrieved_docs],  # score di ogni documento recuperato
    "output_token_count": len(generated_answer.split()),     # stima token risposta (o usa tokenizer se disponibile)
    # -------------------

    "latency_sec": ...,
    "status": ...,
}
```

> Adatta i nomi delle variabili a quelli effettivamente usati nel codice. Se `retrieved_docs` ha una struttura diversa, adatta di conseguenza.

> ✅ Verifica: controlla che un entry nel JSON abbia i nuovi campi popolati correttamente.

---

## Step 5 — Archiviazione delle run per nome invece di sovrascrivere

**Obiettivo:** le run vengono salvate con nome descrittivo, `run_latest` rimane come riferimento all'ultima.

In `run_tests.py` (e analogo in `evaluate_tests.py`), modifica la logica di salvataggio:

```python
import shutil
from datetime import datetime

# Genera nome file basato su timestamp e modello
timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
model_slug = RAG_MODEL.replace("/", "-").replace(".", "-")
run_name = f"run_{timestamp}_{model_slug}"

results_dir = os.path.join(domain_path, "results")

# Salva la run con nome
run_file = os.path.join(results_dir, f"{run_name}.json")
with open(run_file, "w") as f:
    json.dump(output, f, ensure_ascii=False, indent=2)

# Aggiorna il symlink/copia latest
latest_file = os.path.join(results_dir, "run_latest.json")
shutil.copy2(run_file, latest_file)
```

Stessa logica in `evaluate_tests.py` per `run_latest_evaluated.json`:

```python
eval_file = os.path.join(results_dir, f"{run_name}_evaluated.json")
with open(eval_file, "w") as f:
    json.dump(output, f, ensure_ascii=False, indent=2)

shutil.copy2(eval_file, os.path.join(results_dir, "run_latest_evaluated.json"))
```

> ✅ Verifica: dopo un'esecuzione, nella cartella `results/` deve comparire un file con nome `run_YYYYMMDD_HHMMSS_<model>.json` oltre ai file `run_latest*`.

---

## Step 6 — Creare il README per dominio

**Obiettivo:** ogni cartella di dominio deve avere un `README.md` con frontmatter YAML che documenta la configurazione.

### 6a — Crea il template

Crea il file `RAGAS-tests/_domain_readme_template.md`:

```markdown
---
domain: <nome-dominio>
source_url: <url-della-knowledge-base>
last_run: <YYYY-MM-DD>
rag_model: <modello-LLM>
embedding_model: <modello-embedding>
evaluator_model: <modello-evaluation>
retriever_top_k: 5
notes: ""
---

# <Nome Dominio> — Test Suite

## Knowledge Base

Fonte: [`<url>`](<url>)

## Configurazione

| Parametro | Valore |
|-----------|--------|
| LLM RAG | `<rag_model>` |
| Embedding | `<embedding_model>` |
| Evaluator | `<evaluator_model>` |
| Top-K retriever | 5 |

## Dataset

- **Golden dataset:** `golden_dataset.json`
- **N° domande:** <contare le entry nel golden_dataset.json>
- **Categorie:** <elencare le categorie presenti>

## Risultati ultima run

> Aggiornare manualmente o via script dopo ogni run.

| Metrica | Score |
|---------|-------|
| Answer Correctness | - |
| Context Relevance | - |
| Faithfulness | - |
| Answer Relevance | - |

## Note

<note libere sul dominio, peculiarità della knowledge base, ecc.>
```

### 6b — Crea il README per ogni dominio esistente

Per ogni cartella di dominio trovata in `RAGAS-tests/`:

1. Copia il template come `README.md` nella cartella del dominio.
2. Sostituisci i placeholder con i valori reali:
   - `domain`: nome della cartella
   - `source_url`: URL trovato nel nome del file `.md` dentro `knowledge_base/` (es. `https___cagliariportaaporta_it_faq.md` → `https://cagliariportaaporta.it/faq`)
   - `rag_model`, `embedding_model`, `evaluator_model`: leggi da `run_latest_evaluated.json` se già presente il `run_metadata`, altrimenti usa i valori di default
   - `N° domande`: conta le entry in `golden_dataset.json`
   - `Categorie`: estrai i valori unici del campo `category` da `golden_dataset.json`
   - `last_run`: data del file `run_latest_evaluated.json`

> ✅ Verifica: ogni cartella dominio deve avere un `README.md` leggibile e con il frontmatter YAML compilato.

---

## Step 7 — (Opzionale) Script di aggiornamento automatico README

**Obiettivo:** aggiungere una funzione o script che aggiorna automaticamente il README dopo ogni run.

Crea `RAGAS-tests/update_domain_readme.py`:

```python
"""
Aggiorna il README.md di un dominio con i risultati dell'ultima run.
Uso: python update_domain_readme.py <domain_folder>
"""
import json, sys, re
from pathlib import Path
from datetime import datetime

def update_readme(domain_path: Path):
    readme = domain_path / "README.md"
    results_file = domain_path / "results" / "run_latest_evaluated.json"

    if not results_file.exists():
        print(f"Nessun risultato trovato in {domain_path}")
        return

    with open(results_file) as f:
        data = json.load(f)

    metadata = data.get("run_metadata", {})
    results = data.get("results", data if isinstance(data, list) else [])

    # Calcola medie
    metrics = ["answer_correctness", "context_relevance", "faithfulness", "answer_relevance"]
    averages = {}
    for m in metrics:
        scores = [r["evaluation"][m] for r in results if r.get("evaluation", {}).get(m) is not None]
        averages[m] = round(sum(scores) / len(scores), 1) if scores else "-"

    # Aggiorna sezione risultati nel README
    table = (
        f"| Answer Correctness | {averages['answer_correctness']} |\n"
        f"| Context Relevance | {averages['context_relevance']} |\n"
        f"| Faithfulness | {averages['faithfulness']} |\n"
        f"| Answer Relevance | {averages['answer_relevance']} |"
    )

    content = readme.read_text()

    # Sostituisce la tabella risultati (pattern semplice)
    pattern = r"(\| Metrica \| Score \|\n\|[-|]+\|\n)(.*?)(\n\n)"
    replacement = f"\\1{table}\\3"
    new_content = re.sub(pattern, replacement, content, flags=re.DOTALL)

    # Aggiorna last_run nel frontmatter
    run_date = metadata.get("timestamp", datetime.utcnow().isoformat())[:10]
    new_content = re.sub(r"last_run: .*", f"last_run: {run_date}", new_content)

    readme.write_text(new_content)
    print(f"README aggiornato: {readme}")

if __name__ == "__main__":
    update_readme(Path(sys.argv[1]))
```

Poi in `run_suite.py`, dopo ogni domain run, aggiungi:

```python
import subprocess
subprocess.run(["python", "update_domain_readme.py", domain_path])
```

> ✅ Verifica: esegui `python update_domain_readme.py test-cagliari-faq/` e controlla che il README riporti i valori corretti.

---

## Checklist finale

- [ ] Step 1: struttura codice analizzata e variabili rilevanti annotate
- [ ] Step 2: `run_metadata` presente nel JSON di output
- [ ] Step 3: `RAG_MODEL`, `EMBEDDING_MODEL`, `EVALUATOR_MODEL` come variabili esplicite
- [ ] Step 4: nuovi campi `n_retrieved`, `retrieval_scores`, `output_token_count` nei risultati
- [ ] Step 5: run archiviate con nome, `run_latest*` aggiornato come copia
- [ ] Step 6: `README.md` creato per ogni dominio con frontmatter YAML compilato
- [ ] Step 7 (opzionale): script `update_domain_readme.py` integrato in `run_suite.py`