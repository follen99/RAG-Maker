# Changelog — GUI RAG Pipeline (2026-03-25)

## File modificati in questa chat

- `gui/services/runner.py`
- `gui/routers/pipeline.py`
- `gui/templates/index.html`

---

## Modifiche applicate in questa chat

1. Chat server readiness + stati
   - `start_chat_server` attende readiness su `/api/status` (timeout 20s).
   - Endpoint `POST /pipeline/chat-server/start` restituisce:
     - `started_ready`, `already_running_ready`, `already_running_not_ready`, `startup_timeout`.
   - Endpoint `GET /pipeline/chat-server/readiness` e `GET /pipeline/chat-server/status` ritornano:
     - `running`, `ready`, `pid`, `last_error`.

2. Chat server restart in caso di cambio sito
   - Stato frontend: `chatBoundUrl`, `chatBoundDomain`, `chatTransitionInProgress`.
   - `selectDomain(domain)` ora imposta sempre `urlInput` con `https://domain` e chiama `updateAll()` + `loadFiles()`.
   - `_ensureChatDomainConsistency(url, domain)` arresta e riavvia la chat se si cambia dominio.

3. Log chat unificati
   - `services/runner.py` cattura stdout/stderr chat in buffer circolare `_chat_server_logs`.
   - nuovo endpoint `GET /pipeline/chat-server/logs?cursor=`.
   - frontend `pollChatServerLogs` appende log chat nella tab Log.

4. Rendering markdown chat sicuro
   - `marked.js` + `DOMPurify` integrati in UI.
   - `appendBotMessage` renderizza e sanitizza markdown.
   - CSS aggiuntivo per formattazione markdown in bubble.

5. Stato UI clear + domain info
   - badge con stati: inattivo / avvio / attivo.
   - al `ready`, viene mostrato `Chat attiva su: <domain>` e placeholder personalizzato.
   - disabilitazione invio chat finché non pronto.

---

## Rimozioni

- Tutte le informazioni relative alla versione precedente sono state rimosse.
- Ora il changelog tiene solo il tracking delle modifiche di questa chat.

### 1. Path centralizzati in `config.py` (nuovo file)
**Problema:** `RAG_PIPELINE_PATH` e i path correlati erano ricalcolati con `Path(__file__).parent.parent` in modo indipendente sia in `routers/files.py` che in `services/runner.py`.

**Soluzione:** Creato `gui/config.py` come unica fonte di verità per tutti i path di progetto. Tutti i moduli importano da lì.

---

### 2. Stato chat server resiliente al reload di uvicorn (`services/runner.py`)
**Problema:** Il processo chat era tenuto solo in una variabile globale in memoria (`_chat_process`). Con `--reload` attivo, uvicorn ricrea il modulo azzerando il riferimento ma senza killare il processo figlio, lasciandolo zombi in background.

**Soluzione:** Aggiunto un file PID su disco (`.chat_server.pid` nella dir di rag_pipeline). `is_chat_server_running()` controlla prima la memoria, poi il file PID, verificando se il processo è ancora vivo con `os.kill(pid, 0)`. Al termine, il PID file viene rimosso. Questo funziona correttamente anche dopo un reload.

---

### 3. Derivazione dominio: frontend usa il backend come fonte di verità (`index.html`)
**Problema:** `updateAll()` calcolava `currentDomain` con `new URL(url).hostname` localmente, divergendo dalla funzione `get_site_name()` del backend su URL con porte non standard. L'endpoint `/files/domain-from-url` esisteva ma non veniva usato.

**Soluzione:** Aggiunta la funzione `_syncDomain(url)` che chiama `/files/domain-from-url` e aggiorna `currentDomain`. Viene invocata dopo il completamento dello step 1 e prima di `loadFiles()`. Per la preview del comando nella sidebar si continua a usare il parsing locale (veloce, solo per la UI).

---

### 4. Refactoring JS: eliminato il monkey-patching di `updateAll` (`index.html`)
**Problema:** `updateAll` veniva sovrascritta due volte con il pattern `const orig = fn; fn = () => { orig(); ... }`. Era presente anche dead code (`_origRunStep1 = runStep1` inutilizzato).

**Soluzione:** Unica funzione `updateAll()` che gestisce tutti gli effetti collaterali (command preview, bottoni, stato chat toggle button). Rimosso il dead code.

---

### 5. Variabile `chatServerRunning` rinominata e gestita in modo coerente (`index.html`)
**Problema:** La variabile era chiamata `isChatServerRunning` (nome di funzione, non di variabile), e veniva mutata direttamente prima della risposta del server creando window di inconsistenza.

**Soluzione:** Rinominata in `chatServerRunning` (booleano esplicito). Lo stato viene aggiornato solo tramite `updateChatUI()` che viene chiamata da `checkChatServerStatus()`. Il polling è stato portato a 5 secondi (da 3) per ridurre il rumore.

---

### 6. Preview rimossa dal listing file (`services/file_manager.py`)
**Problema:** `list_files()` apriva e leggeva 400 byte di ogni file `.md` ad ogni chiamata, anche se la preview non era mai mostrata nella lista.

**Soluzione:** Rimosso il campo `preview` da `ScrapedFile` e da `_make_entry()`. Il contenuto viene caricato solo on-demand tramite l'endpoint `/files/preview/`.

---

### 7. Endpoint `PUT /files/save` per editing documenti (`routers/files.py`, `services/file_manager.py`)
**Nuovo:** Aggiunta funzione `save_file_content()` con scrittura atomica (write su `.tmp` → `os.replace()`), che evita file corrotti in caso di crash durante il salvataggio. Esposta tramite `PUT /files/save/{domain}/{filename}`.

---

### 8. Endpoint `GET /files/raw/{domain}/{subpath:path}` per file binari (`routers/files.py`, `services/file_manager.py`)
**Nuovo:** Aggiunta funzione `get_raw_file_path()` che risolve il path assoluto di un file binario nella raw dir, con validazione anti-path-traversal (`Path.relative_to()`). L'endpoint serve il file con il `Content-Type` corretto via `FileResponse`.

---

### 9. Rendering markdown con `marked.js` + `DOMPurify` (`index.html`)
**Nuovo:** Aggiunta la dipendenza CDN di `marked.js` (parser markdown) e `DOMPurify` (sanitizzazione XSS). La preview di file `.md` ora mostra l'HTML renderizzato invece del testo grezzo. Il contenuto è sempre sanitizzato prima di essere iniettato nel DOM.

---

### 10. Editor inline per file `.md` (`index.html`)
**Nuovo:** I file markdown hanno ora due bottoni azione nella lista: 👁 (anteprima renderizzata) e ✏️ (editor). Il modal include un toggle Anteprima/Modifica. L'editor è una `<textarea>` con font monospace. Il salvataggio usa `PUT /files/save` con feedback visivo nello status bar del modal. La chiusura con modifiche non salvate mostra un `confirm()`.

---

### 11. Viewer PDF (`index.html`)
**Nuovo:** I file `.pdf` nella lista documenti mostrano un bottone 👁 che apre il modal con un `<iframe>` che punta a `/files/raw/...`. Il browser usa il proprio visualizzatore PDF nativo. È presente anche un link di download diretto.

---

## Note operative

- Il file `.chat_server.pid` viene creato in `rag_pipeline/` quando il server chat è avviato e rimosso allo stop. Se il processo viene killato externamente (es. `kill` da terminale), al successivo check il PID stale viene rilevato e il file viene pulito automaticamente.
- Il viewer PDF dipende dal supporto nativo del browser per i PDF inline (Chrome, Firefox, Edge: supportato; Safari: supportato).
- L'editor markdown non include un diff/undo avanzato: il browser fornisce undo nativo nella textarea tramite Ctrl+Z.

# Da implementare
- migliore gestione dei siti, se clicco su un link diverso dal sito attuale bisogna ricaricare la chat su quei dati fermando la chat e ricaricandola sui nuovi dati.
- attivare la chat solo quando è effettivamente attiva, al momento dice "attiva" ma se invio un messaggio dopo poco si verifica un errore.
- mostrare anche i log della chat, oltre a quelli degli step precedenti
- supporto rendering markdown per la chat
- voglio che quando clicco un sito sulla lista in absso dei siti disponibili, questo venga aggiornato anche nel campo di testo in alto "url del sito" (anche quando questo campo è già presente) e che la chat avviata e i files listati sia sempre relativa al sito collegato. la chat deve riportare un testo che fa capire quale sito sta effettivamente servendo