# TASK: Creazione Evaluator LLM-as-a-Judge

## Obiettivo
Creare uno script Python `tests/evaluator.py` che legga i risultati del test runner e usi un LLM per valutare la qualità delle risposte del RAG.

## Requisiti dello script

1. **Lettura Dati:**
   - Carica `tests/results/run_latest.json`.

2. **Integrazione LLM per Valutazione:**
   - Crea una funzione che invii al LLM (usa la stessa libreria/modello usata per generare il golden dataset) un prompt di valutazione.
   - Il prompt deve passare: la `query`, la `expected_answer`, la `generated_answer` e i `retrieved_contexts`.
   - Chiedi al LLM di restituire *esclusivamente* un JSON con due metriche (voto da 1 a 5):
     - `answer_correctness`: Quanto la generated_answer è accurata rispetto alla expected_answer.
     - `context_relevance`: Quanto i retrieved_contexts contengono effettivamente le informazioni utili per rispondere.

3. **Ciclo di Valutazione:**
   - Itera su tutti gli elementi del file JSON.
   - Aggiungi i punteggi `answer_correctness` e `context_relevance` a ciascun oggetto.

4. **Salvataggio e Report:**
   - Salva i dati arricchiti in `tests/results/run_latest_evaluated.json`.
   - Calcola e stampa a schermo le medie generali:
     - Media complessiva Correctness e Relevance.
     - Media suddivisa per `category` (es. punteggio medio sulle "table" vs "standard").
     - Latenza media.

## Output Atteso
Scrivi ed esegui `tests/evaluator.py`. Gestisci eventuali errori di parsing JSON se il modello di valutazione inserisce del testo extra (usa le regex o funzioni di estrazione JSON sicure).