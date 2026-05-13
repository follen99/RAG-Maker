# Risultati Test di Copertura Testuale

## Tabella Riassuntiva

| Sorgente | Token Recall | ROUGE-1 | Entity Recall | Section Coverage |
|---|---|---|---|---|
| api.md | 82.8% ⚠️ | 82.6% ⚠️ | 100.0% ✅ | 100.0% ✅ |
| blog.md | 98.1% ✅ | 100.0% ✅ | 100.0% ✅ | 100.0% ✅ |
| careers.md | 10.8% ⚠️ | 8.3% ⚠️ | 0.0% ⚠️ | 16.7% ⚠️ |
| case-studies.md | 53.8% ⚠️ | 49.4% ⚠️ | 57.1% ⚠️ | 14.3% ⚠️ |
| index.md | 84.8% ⚠️ | 83.9% ⚠️ | 87.5% ⚠️ | 80.8% ⚠️ |
| pricing.md | 63.5% ⚠️ | 71.6% ⚠️ | 83.3% ⚠️ | 40.0% ⚠️ |
| stack.md | 95.5% ✅ | 97.0% ✅ | 100.0% ✅ | 100.0% ✅ |
| webinars.md | 75.3% ⚠️ | 71.6% ⚠️ | 100.0% ✅ | 0.0% ⚠️ |
| **Aggregato** | **70.6%** | **70.5%** | **78.5%** | **56.5%** |

**Target:** Token Recall > 90% | ROUGE-1 > 85% | Entity Recall > 95% | Section Coverage = 100%

## Analisi Problemi Rilevati

- **careers.md**: sezioni mancanti → senior ai engineer, responsabilità, requisiti
- **careers.md**: entità mancanti → 3.000, 55.000, 65.000, 70.000, 85.000
- **case-studies.md**: sezioni mancanti → banca nazionale – automazione customer service, ospedale san raffaele – analisi documentale, retailgiant – recommendation engine
- **case-studies.md**: entità mancanti → 3.000, 40%, 60%, 75%, 90%
- **index.md**: sezioni mancanti → 🔬 testsite pro, finanza – finalytics pro, sanità – mediscan ai
- **index.md**: entità mancanti → 10.000, 70%, 94.7%, 99.97%
- **pricing.md**: sezioni mancanti → 💰 listino prezzi, professional (più popolare), 📊 calcolatore roi
- **pricing.md**: entità mancanti → 0.008, 20%, €0.008
- **webinars.md**: sezioni mancanti → 🎥 webinar passati, introduzione ai large language models per il business, costruire un rag production-ready

## Metriche Aggregate

| Metrica | Valore |
|---|---|
| Token Recall medio | 70.6% |
| ROUGE-1 Recall medio | 70.5% |
| Entity Recall medio | 78.5% |
| Section Coverage medio | 56.5% |
