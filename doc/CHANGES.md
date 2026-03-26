# Changelog — GUI RAG Pipeline (2026-03-25)

## Implementazione GUI_PATCH_PLAN - Blocco avvio chat senza embedding

### Fase 4 (completata): Allineamento logica dominio

**File modificati:**
- `gui/services/file_manager.py`

**Azioni:**
1. Aggiornata funzione `get_site_name()` per allinearsi alla logica di pipeline:
   - Rimuove prefisso "www."
   - Converte porta ":" → "_" (es. localhost:8000 → localhost_8000)
   - Prima rimuoveva solo la porta, creando disallineamenti con vectorstore/raw

**Risultato:**
- Domain normalizzazione ora coerente tra GUI backend, pipeline e retrieverfrontend endpoint `/files/domain-from-url` usa questa funzione, garantendo source of truth unica.

---

### Fase 1 (completata): Validazione KB prima dell'avvio chat

**File modificati:**
- `gui/services/runner.py`
- `gui/routers/pipeline.py`

**Azioni:**
1. Aggiunto helper `check_kb_preflight(url)` in `runner.py`:
   - Normalizza dominio con `get_site_name()`
   - Verifica existence di `data/vectorstore/{domain}`
   - Verifica existence collection Qdrant con `QdrantClient.collection_exists()`
   - Ritorna dict con {ok, code, message, details}
   - Codici di errore: "invalid_url" | "missing_vectorstore" | "missing_collection" | "error"

2. Integrato preflight check in `start_chat_server()`:
   - Eseguito prima di avviare subprocess
   - Se fallisce, ritorna status="preflight_failed" + last_error descrittivo
   - Non avvia mai un server chat senza KB validata

3. Esposto endpoint `GET /pipeline/chat-server/preflight?url=...`:
   - Permette alla UI di fare preflight check anticipato
   - Ritorna lo stesso payload di check_kb_preflight

**Risultato:**
- Chat non parte mai con KB mancante o incompleta
- UX guidato verso Step 2→3 quando KB assente

---

### Fase 2 (completata): Readiness robusta

**File modificati:**
- `gui/services/runner.py`

**Azioni:**
1. Migliorato `_probe_chat_api_sync()`:
   - Non solo controlla HTTP 200
   - Parsa JSON di risposta `/api/status`
   - Valida assenza di errori nel payload
   - Controlla campo `info.error` per KB errors
   - Ritorna false se collection non accessible

**Risultato:**
- Nessun falso positivo di "server pronto" quando KB manca o è corrotta
- Readiness genuina sincronizzata con disponibilità effettiva

---

### Fase 3 (completata): UX errore chiara

**File modificati:**
- `gui/templates/index.html`

**Azioni:**
1. Aggiunto handler stato "preflight_failed" in `toggleChatServer()`:
   - Mostra messaggio esplicito dell'errore in log
   - Appende bot message con istruzioni guidate
   - CTA testuale: "1. Esegui Step 2 (Estrai dati) 2. Poi Step 3 (Crea embedding)"
   - Input chat rimane disabilitato finché KB non è valida

**Risultato:**
- Errore comprensibile e azionabile, non UTX confusa di "server pronto ma inutilizzabile"
- Utente sa esattamente cosa fare per risolvere

---

### P1 (completata): Identificatore file univoco (rel_path)

**File modificati:**
- `gui/services/file_manager.py`
- `gui/routers/files.py`
- `gui/templates/index.html`

**Azioni sul backend:**
1. Aggiornata funzione `apply_selection()` per usare `rel_path` anziché basename
   - Evita ambiguità quando due file hanno stesso nome in path diversi (es. `downloads/doc.pdf` e `ignored/downloads/doc.pdf`)
   - Parametro rinominato: `selected_filenames` → `selected_rel_paths`

2. Aggiornati endpoint `/files/preview/{domain}/{rel_path:path}` e `/files/save/{domain}/{rel_path:path}`:
   - Ora accettano path relativo con directory (es. "downloads/file.pdf" o "ignored/test.md")
   - Prima accettavano solo basename

**Azioni sul frontend:**
1. Aggiornata inizializzazione `selectedSet`:
   - Usa `f.rel_path` anziché `f.filename`
   - `selectedSet = new Set(allFiles.filter(f => f.selected).map(f => f.rel_path))`

2. Aggiornato HTML elemento file item:
   - Cambiato data attribute: `data-filename` → `data-rel-path`
   - Callback passano `rel_path` a `toggleFile()` e `openMdPreview/Editor()`

3. Aggiornata funzione `fileItemHtml()`:
   - Controlla selection con `selectedSet.has(f.rel_path)`
   - Callbacks passano rel_path

4. Aggiornate funzioni di manipolazione lista:
   - `toggleFile(rel_path, checked)`
   - `toggleSelectAll()`
   - Utilizzano rel_path come identificatore

**Risultato:**
- Nessuna ambiguità tra file con stesso basename in diverse directory
- Supporto completo per file in subdirectory con identificazione univoca

---

## File modificati in questa chat

- `gui/services/file_manager.py` — fix normalizzazione dominio + aggiornamento apply_selection
- `gui/services/runner.py` — aggiunta check_kb_preflight + miglioramento readiness probe
- `gui/routers/pipeline.py` — aggiunto endpoint /chat-server/preflight
- `gui/routers/files.py` — aggiornati endpoint preview/save per rel_path
- `gui/templates/index.html` — gestione errori preflight + cambio identificatori da filename a rel_path

---

## Verifiche completate

✅ Nessun errore di sintassi Python  
✅ Allineamento normalizzazione dominio (Phase 4)  
✅ Preflight check integrato e endpoint esposto (Phase 1)  
✅ Readiness robusta con validazione KB (Phase 2)  
✅ Messaggi errore chiari e guidati (Phase 3)  
✅ Identificatori file univoci con rel_path (P1)

---

## Prossimi step consigliati

1. **Test manuale preflight:**
   - Eseguire solo Step 1 → test avvio chat (deve fallire con "missing_vectorstore")
   - Eseguire Step 2 → test nuovamente (deve fallire con "missing_collection")
   - Eseguire Step 3 → test nuovamente (deve succedere con "ok")

2. **Test ambiguità file (P1):**
   - Creare due file con stesso nome in path diversi
   - Verificare che la selezione li gestisca indipendentemente

3. **Test localhost con porta:**
   - Usare URL "http://localhost:8001" e verificare domain sia "localhost_8001"
   - Verificare coerenza tra GUI, raw dir e vectorstore

4. **Regressione:**
   - Eseguire runPipeline completo (step 2→3)
   - Verificare che applicazione selezione file funzioni
   - Verificare che editor markdown funzioni con rel_path
