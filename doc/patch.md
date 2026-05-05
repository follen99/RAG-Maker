# Aggiunta Popup Informativo e Modifiche "On the Fly"

Questo documento descrive i passaggi ad alto livello per implementare un popup nell'header della GUI. Il popup mostrerà le informazioni e le configurazioni di sistema, ognuna affiancata da un tasto "Copia", e permetterà di modificarle a runtime in maniera modulare.

## Passaggi Necessari

### 1. Interfaccia della Modale (Frontend)
- **File interessati:** gui/templates/index.html
- **Azione:** Aggiungere un pulsante "Info" (es. icona ℹ️) a destra dell'header.
- **Azione:** Definire la struttura HTML (nascosta di default) e gli stili per il popup.
- **Azione:** Fornire un design modulare in cui ogni riga mostri in formato "Etichetta - Valore - Tasto Copia".

### 2. Recupero Dati Modulare (Backend)
- **File interessati:** gui/server.py (o router in gui/routers/), rag_pipeline/config.py
- **Azione:** Esporre un endpoint REST (es. `GET /api/system-info`) che ritorni la configurazione corrente (LLM, Embedding, URL Ollama, Top K, Thinking mode) come una lista di proprietà. Creare un payload standardizzato garantisce estrema semplicità (modularità) se in futuro ci sarà bisogno di visualizzare altre nuove informazioni.

### 3. Popolamento e Funzione Copia (Frontend)
- **File interessati:** gui/templates/index.html (Vanilla Javascript)
- **Azione:** Al click del tasto "Info", richiamare i dati e generare dinamicamente col Javascript il contenuto (ciclando sulla risposta in modo modulare).
- **Azione:** Implementare la funzionalità sul Tasto Copia (usando `navigator.clipboard.writeText`) per permettere il rapido salvataggio delle stringhe di configurazione.

### 4. Gestione Modifiche "On the fly" (Backend e Frontend)
- **File interessati:** gui/templates/index.html, gui/server.py, gui/services/runner.py
- **Azione:** Per quei parametri considerati "editabili" (LLM, Top K, ecc), invece di un semplice testo, mostrare nel popup una tendina o un campo d'input.
- **Azione:** Integrare un endpoint (es. `POST /api/system-update`) per ricevere le modifiche.
- **Azione:** Applicare le modifiche backend forzando un soft-restart "a caldo" del modulo di Chat RAG.
