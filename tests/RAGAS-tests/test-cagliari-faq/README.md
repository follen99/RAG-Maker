---
domain: test-cagliari-faq
source_url: https://cagliariportaaporta.it/faq
last_run: 2026-04-09
rag_model: qwen3.5:4b-q4_K_M
embedding_model: qwen3-embedding:0.6b-q8_0
evaluator_model: models/gemini-3.1-flash-lite-preview
retriever_top_k: 5
notes: "Test suite per il FAQ del servizio di raccolta differenziata della città di Cagliari"
---

# Test Cagliari Porta a Porta — Test Suite

## List models for eval
```
curl -s "https://generativelanguage.googleapis.com/v1beta/models?key=YOUR_API_KEY"
```

## Knowledge Base

Fonte: [https://cagliariportaaporta.it/faq](https://cagliariportaaporta.it/faq)

Questo dominio testa il RAG pipeline su FAQ relative al servizio di raccolta differenziata "Porta a Porta" gestito dalla città di Cagliari.

## Configurazione

| Parametro | Valore |
|-----------|--------|
| LLM RAG | `gpt-4o` |
| Embedding | `text-embedding-3-large` |
| Evaluator | `models/gemini-2.0-flash` |
| Top-K retriever | 5 |

## Dataset

- **Golden dataset:** `golden_dataset.json`
- **N° domande:** 35
- **Categorie:**
  - standard: 14
  - procedura: 18
  - regolamenti: 3

## Risultati ultima run

> Aggiornare manualmente o via script dopo ogni run.

| Metrica | Score |
|---------|-------|
| Answer Correctness | - |
| Context Relevance | - |
| Faithfulness | - |
| Answer Relevance | 100.0/100 |

## Note

Test suite per il dominio di Cagliari, relativa al FAQ del servizio di raccolta differenziata. Il dataset contiene domande tecniche e procedurali su come utilizzare correttamente il sistema.

## File generati

- `run_latest.json`: risultati dell'ultima run (con metadati)
- `run_latest_evaluated.json`: risultati dell'ultima run con evaluation (con metadati)
- `run_YYYYMMDD_HHMMSS_<model>.json`: archivi di run nominati con timestamp e modello
