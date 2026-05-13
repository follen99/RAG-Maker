# Risultati Test di Copertura Testuale

## Tabella Riassuntiva

| Sorgente | Token Recall | ROUGE-1 | Entity Recall | Section Coverage |
|---|---|---|---|---|
| allen-paradise.md | 99.5% ✅ | 100.0% ✅ | 100.0% ✅ | 100.0% ✅ |
| appunti.md | 97.1% ✅ | 100.0% ✅ | 100.0% ✅ | 100.0% ✅ |
| deepbase.md | 88.4% ⚠️ | 74.8% ⚠️ | 54.2% ⚠️ | 56.8% ⚠️ |
| keepalive.md | 97.3% ✅ | 100.0% ✅ | 100.0% ✅ | 100.0% ✅ |
| rag-chatbot.md | 99.9% ✅ | 100.0% ✅ | 100.0% ✅ | 100.0% ✅ |
| vending-locator.md | 92.7% ✅ | 85.1% ✅ | 0.0% ⚠️ | 100.0% ✅ |
| vinted-bot.md | 99.4% ✅ | 100.0% ✅ | 100.0% ✅ | 100.0% ✅ |
| **Aggregato** | **96.3%** | **94.3%** | **79.2%** | **93.8%** |

**Target:** Token Recall > 90% | ROUGE-1 > 85% | Entity Recall > 95% | Section Coverage = 100%

## Analisi Problemi Rilevati

- **deepbase.md**: sezioni mancanti → oppure, oppure, schema completo
- **deepbase.md**: entità mancanti → https://github.com/follen99">giuliano, https://github.com/follen99/deepbase/issues">🐛, https://github.com/follen99/deepbase/stargazers">⭐, https://img.shields.io/badge/license-gpl%203-purple?style=for-the-badge", https://img.shields.io/badge/pypi-ready-orange?style=for-the-badge&logo=pypi&logocolor=white"
- **vending-locator.md**: entità mancanti → 30%, 33%

## Metriche Aggregate

| Metrica | Valore |
|---|---|
| Token Recall medio | 96.3% |
| ROUGE-1 Recall medio | 94.3% |
| Entity Recall medio | 79.2% |
| Section Coverage medio | 93.8% |
