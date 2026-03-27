# GUI PATCH PLAN - Eliminazione File Reale (batch con conferma)

## 1) Obiettivo
Introdurre nella tab File una funzionalita di eliminazione reale dal filesystem con queste UX:
- Accanto al bottone Modifica (sui file markdown) comparira un controllo Elimina a icona.
- Il controllo Elimina sara un checkbox/toggle visuale che, quando selezionato, usa stile danger (rosso/accento distruttivo).
- Si potranno selezionare piu file per eliminazione.
- Quando esiste almeno 1 file marcato per delete, comparira un bottone generale Elimina selezionati nella toolbar.
- Al click, apertura confirm dialog con riepilogo.
- Alla conferma, eliminazione effettiva dei file dal filesystem.
- Refresh della lista e reset dello stato delete dopo operazione.

## 2) Scope funzionale
In scope:
- File markdown e documenti elencati in tab File (attivi e ignorati), identificati da rel_path.
- Cancellazione fisica del file target (non spostamento).
- UI di selezione delete indipendente dalla selezione knowledge-base (selectedSet).

Fuori scope (per questa patch):
- Undo/cestino.
- Eliminazione massiva per dominio.
- Rimozione cartelle vuote con pulizia profonda ricorsiva (si puo fare best-effort solo sulle cartelle note).

## 3) Assunzioni operative
- La source of truth file resta la API backend /files/list/{domain}.
- rel_path e l'identificatore univoco usato lato UI/backend.
- L'operazione delete deve supportare sia path in root che in ignored/ e downloads/.
- I file non trovati al momento della delete non devono rompere tutta la batch: ritorno per-file status.

## 4) Design tecnico ad alto livello
Frontend:
- Nuovo stato JS: deleteSet = new Set().
- Nuovo controllo per riga file: delete checkbox/icon button in danger state se checked.
- Nuovo bottone toolbar Elimina selezionati, visibile solo se deleteSet.size > 0.
- Handler per toggle delete riga, clear stato a fine delete e su reload file.
- Confirm dialog prima della chiamata backend.
- Chiamata API batch delete con domain + lista rel_path.

Backend:
- Nuovo endpoint POST /files/delete.
- Nuovo model Pydantic DeleteRequest con domain + rel_paths.
- Service function delete_files(...) in file_manager.py:
  - validazione path traversal
  - cancellazione file uno ad uno
  - report dettagliato: deleted_count, missing_count, failed_count, details
  - eventuale cleanup cartelle vuote note (downloads, ignored/downloads, ignored) best-effort.

## 5) Sottosteps implementativi dettagliati

### STEP A - Preparazione stato frontend e wiring base
1. In [gui/templates/index.html](gui/templates/index.html) aggiungere stato globale JS:
	- let deleteSet = new Set();
2. Aggiungere helper UI:
	- updateDeleteToolbarVisibility()
	- clearDeleteSelection()
	- toggleDeleteFile(rel_path, checked)
	- getDeleteSelectionCount()
3. Integrare reset stato delete in punti chiave:
	- Dopo _fetchFiles(domain) completato con successo, riallineare deleteSet con i file correnti (rimuovere entry orfane).
	- Dopo delete batch completata, svuotare deleteSet.

Output atteso STEP A:
- Stato delete gestibile separatamente da selectedSet, nessuna regressione su applySelection.

### STEP B - UI toolbar e CTA distruttiva
1. Nella toolbar Files ([gui/templates/index.html](gui/templates/index.html)) aggiungere bottone:
	- id="btnDeleteSelected"
	- label iniziale tipo "Elimina selezionati (0)" oppure solo "Elimina selezionati"
	- class/style danger coerente col tema esistente (var --red / --red-dim)
	- hidden/disabled quando deleteSet e vuoto.
2. Aggiornare CSS:
	- nuova variante bottone danger (es. .btn-danger-soft o simile)
	- hover/focus accessibili e chiaramente distruttivi.
3. In updateDeleteToolbarVisibility:
	- mostra/nasconde bottone
	- aggiorna label col count corrente.

Output atteso STEP B:
- CTA delete compare solo quando serve, evidenza chiara operazione distruttiva.

### STEP C - Azione delete per singola riga file
1. In fileItemHtml(f) estendere file-actions:
	- mantenere Visualizza/Modifica esistenti.
	- aggiungere controllo delete a icona vicino a Modifica (per markdown) e vicino a Visualizza (per document).
2. Requisito UX specifico utente:
	- controllo deve essere checkbox reale oppure input checkbox stilizzato come icona/pulsante.
	- in stato checked deve illuminarsi in danger accent.
3. Event handling:
	- onclick/onchange non deve triggerare altri handler di riga.
	- chiamare toggleDeleteFile(rel_path, checked).
4. Accessibilita minima:
	- title/aria-label chiaro ("Marca per eliminazione").

Output atteso STEP C:
- Ogni riga file puo essere marcata per delete visualmente in rosso.

### STEP D - Flusso confirm + chiamata API delete batch
1. Aggiungere funzione JS deleteSelectedFiles().
2. Pre-check lato UI:
	- se !currentDomain o deleteSet vuoto -> return.
3. Confirm dialog:
	- messaggio con count file e warning irreversibile.
	- opzionale (raccomandato): mostra primi N filename in elenco sintetico.
4. Se confermato:
	- disabilitare bottone delete durante la request.
	- POST a /files/delete con body:
	  {
		 domain: currentDomain,
		 rel_paths: Array.from(deleteSet)
	  }
5. Gestione risposta:
	- log con deleted_count / missing_count / failed_count.
	- se failed_count > 0 log warning/error con dettagli essenziali.
6. Post-operazione:
	- await _fetchFiles(currentDomain)
	- clearDeleteSelection()
	- update toolbar delete.

Output atteso STEP D:
- Eliminazione batch con conferma e feedback robusto in log.

### STEP E - Backend API: nuovo endpoint delete
1. In [gui/routers/files.py](gui/routers/files.py):
	- importare nuova service function delete_files.
	- creare Pydantic model:
	  class DeleteRequest(BaseModel):
		 domain: str
		 rel_paths: List[str]
	- aggiungere endpoint POST /files/delete.
2. Comportamento endpoint:
	- validare payload non vuoto (rel_paths almeno 1).
	- chiamare delete_files(...).
	- ritornare struttura JSON con conteggi e dettagli.
	- HTTP 200 anche con errori parziali (per batch report), HTTP 4xx/5xx solo su errori globali.

Output atteso STEP E:
- API disponibile e utilizzabile dalla UI per delete multipla.

### STEP F - Service layer: delete reale e sicura
1. In [gui/services/file_manager.py](gui/services/file_manager.py) implementare:
	- def delete_files(rag_pipeline_path: str, domain: str, rel_paths: List[str]) -> dict
2. Sicurezza path:
	- usare Path.resolve + relative_to(raw_dir) come gia fatto in get_raw_file_path.
	- rifiutare traversal e path fuori dominio.
3. Cancellazione:
	- per ogni rel_path valido:
	  - se file esiste e file: unlink
	  - se non esiste: missing
	  - se eccezione: failed con reason
4. Cleanup best-effort cartelle note (solo se vuote):
	- raw/ignored/downloads
	- raw/ignored
	- raw/downloads (solo se vuota)
5. Ritorno dettagliato:
	- requested_count
	- deleted_count
	- missing_count
	- failed_count
	- deleted_rel_paths, missing_rel_paths, failed_items[{rel_path, error}]

Output atteso STEP F:
- Delete robusta, sicura e osservabile.

### STEP G - Aggancio UI con risultato backend
1. In deleteSelectedFiles(), usare il payload di ritorno per:
	- appendLog informativo in caso successo totale
	- appendLog warning/error in caso parziale/fallimento
2. Mantenere coerenza con naming log gia in uso:
	- [INFO], [DONE], [WARNING], [ERROR]
3. Evitare regressioni su:
	- toggleFile / selectedSet
	- applySelection()
	- preview/edit/save markdown

Output atteso STEP G:
- UX consistente con il resto della dashboard.

### STEP H - Test plan manuale (obbligatorio)
1. Caso base markdown:
	- seleziona 2 md per delete -> bottone compare -> conferma -> file spariti da lista e filesystem.
2. Caso documenti:
	- seleziona pdf/doc da downloads e ignored/downloads -> delete ok.
3. Caso misto attivi+ignorati:
	- batch con file da root e ignored.
4. Caso file gia rimosso (race):
	- missing_count incrementa, operazione non crasha.
5. Caso errore permessi:
	- failed_count incrementa, dettagli visibili in log.
6. Caso annulla confirm:
	- nessuna chiamata backend, stato invariato.
7. Regressione selezione KB:
	- selectedSet e applySelection continuano a funzionare invariati.

Output atteso STEP H:
- Feature validata end-to-end senza regressioni principali.

## 6) Criteri di accettazione (Definition of Done)
- Presenza controllo elimina per riga file, visivamente danger quando attivo.
- Possibilita di selezionare piu file per delete.
- Bottone generale Elimina selezionati visibile solo con almeno 1 item marcato.
- Confirm dialog obbligatorio prima della cancellazione.
- Eliminazione reale filesystem eseguita su backend.
- Report operazione in UI (successi/parziali/errori).
- Nessuna regressione su preview/edit/save/apply-selection.

## 7) Note implementative importanti per l'agente esecutore
- Non riusare selectedSet per la delete: tenere deleteSet separato per evitare collisioni concettuali.
- Non usare il nome file come chiave: usare sempre rel_path.
- Non fare delete lato frontend simulata: la source of truth e backend filesystem.
- Gestire sempre path traversal lato backend, anche se il frontend invia dati "puliti".
- Se si usa confirm() nativo browser va bene per questa patch; modale custom opzionale e non richiesta.

## 8) Sequenza consigliata di commit (facoltativa)
1. Frontend scaffolding stato/cs/buttons (senza chiamate backend).
2. Backend endpoint + service delete_files.
3. Integrazione FE-BE delete batch + logs.
4. Hardening edge case + rifinitura UI danger.
5. Test manuale e fix regressioni.
