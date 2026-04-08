# TASK: Creazione del Test Runner Automatizzato per RAG

## Obiettivo
Creare uno script Python `tests/website/tests/test_runner.py` che funga da utente automatizzato. Deve leggere il `tests/website/tests/golden_dataset.json`, interrogare il backend RAG per ogni domanda, e salvare i risultati.

## Requisiti dello script

1. **Lettura Dataset:**
   - Carica `tests/website/tests/golden_dataset.json`.

2. **Integrazione con la Pipeline RAG:**
   - Implementa una funzione `query_rag(question: str) -> dict`. 
   - *Nota per l'Agente:* Analizza la codebase attuale (cerca nella cartella `rag_pipeline` o nei file della GUI/API) per capire come inoltrare una query al sistema RAG già esistente. Se il sistema espone una FastAPI (es. `POST /chat`), usa la libreria `requests`. Se si usa tramite classi Python, importale e richiamale.
   - La funzione deve restituire: `{"answer": "risposta generata", "contexts": ["lista", "fonti", "recuperate"]}`.

3. **Ciclo di Esecuzione e Metriche:**
   - Itera su tutte le domande del dataset (con una piccola barra di caricamento via `tqdm`).
   - Per ogni query, misura il tempo di risposta (latenza).

4. **Salvataggio Risultati:**
   - Salva i risultati in `tests/website/tests/results/run_latest.json`.
   - Struttura output per ogni item:
     ```json
     {
       "id": 1,
       "category": "table",
       "query": "Domanda...",
       "expected_answer": "Risposta ideale...",
       "generated_answer": "Risposta del RAG...",
       "retrieved_contexts": ["Contesto 1", "Contesto 2"],
       "latency_sec": 4.5
     }
     ```

5. **Gestione Errori:**
   - Inserisci un blocco `try-except` intorno alla chiamata RAG. Se fallisce o va in timeout, salva "ERROR" in `generated_answer` per non bloccare l'intero ciclo.

## Output Atteso
Scrivi il codice di `tests/test_runner.py`. Dopo averlo scritto, esegui un test con i primi 2 elementi del dataset per verificare che l'integrazione con il modulo RAG funzioni correttamente.


// leggi il file #file:step2_ask_questions.md e esegui tutti gli steps richiesti.