# GUI Patch Plan — Blocco avvio chat senza embedding

## Obiettivo patch
Quando l'utente prova ad avviare la chat su un sito senza dati embedded (step 3 non eseguito o incompleto), la GUI deve mostrare un errore esplicito e non deve avviare una chat che poi fallisce alla prima domanda.

## Problema attuale (root cause)
1. La readiness della chat in GUI e basata su HTTP 200 di /api/status del backend step 4.
2. /api/status restituisce 200 anche quando il retriever non trova vectorstore/collection: l'errore finisce dentro info.error.
3. Il runner GUI interpreta comunque il backend come "ready", quindi la UI abilita la chat.
4. Il fallimento emerge solo su /api/chat, generando una UX confusa (chat apparentemente avviata ma inutilizzabile).

## Scope della patch
- Preventivo lato backend GUI (preflight prima dello start chat).
- Contratto API piu chiaro per readiness e motivi di errore.
- UX lato frontend con messaggi espliciti e azione suggerita (eseguire step 2->3).
- Hardening di alcune incoerenze logiche emerse durante l'analisi.

---

## Piano di implementazione (feature richiesta)

### Fase 1 — Validazione KB prima dell'avvio chat
File coinvolti:
- gui/services/runner.py
- gui/routers/pipeline.py

Azioni:
1. Aggiungere un helper di preflight in gui/services/runner.py che, dato un URL:
	- risolve il site_name con la stessa logica della pipeline (vedi anche Fase 4, punto dominio);
	- verifica presenza del vector DB del sito in rag_pipeline/data/vectorstore/<site_name>;
	- verifica esistenza collection attesa (nome normalizzato con . e - -> _), usando QdrantClient(path=...).collection_exists(...).
2. Definire risposta strutturata del preflight, ad esempio:
	- ok: true/false
	- code: "missing_vectorstore" | "missing_collection" | "invalid_url" | "ok"
	- message: testo user-friendly
	- details: path/collection per debug
3. Integrare il preflight in start_chat_server(...):
	- se preflight fallisce, non avviare subprocess;
	- restituire stato esplicito, ad esempio status: "preflight_failed", con last_error descrittivo e code.
4. Esporre opzionalmente endpoint dedicato GET /pipeline/chat-server/preflight?url=... per consentire controllo anticipato dalla UI (utile per feedback prima del click).

Output atteso:
- Chat non parte mai senza embedding validi per il dominio selezionato.

### Fase 2 — Readiness robusta (non solo HTTP 200)
File coinvolti:
- gui/services/runner.py
- (opzionale ma consigliato) rag_pipeline/steps/step4_retrieve/api.py

Azioni:
1. Modificare il probe readiness GUI:
	- oltre allo status code 200, parsare JSON di /api/status;
	- considerare ready=true solo se non ci sono errori in info e la collection e utilizzabile.
2. (Consigliato) Rendere esplicito il contratto backend step 4:
	- /api/status ritorna status="error" o HTTP 503 se retriever non pronto.
	- mantenere payload diagnostico coerente per la GUI.
3. Aggiornare is_chat_server_ready() per propagare messaggi significativi (es. "Vector store non trovato: ...").

Output atteso:
- Nessun falso positivo di "server pronto" quando la KB manca.

### Fase 3 — UX errore chiara in interfaccia
File coinvolti:
- gui/templates/index.html

Azioni:
1. In toggleChatServer(): gestire lo stato "preflight_failed" con messaggio specifico in log e badge.
2. Mostrare nel contesto chat un testo esplicito, esempio:
	- "Nessun embedding trovato per <dominio>. Esegui prima Refresh data (step 2 -> 3)."
3. Non abilitare input chat in questo scenario.
4. Aggiungere CTA testuale nel log (o piccolo hint vicino al bottone) per guidare l'utente ad avviare step 2->3.

Output atteso:
- Errore comprensibile e azionabile, senza chat vuota.

### Fase 4 — Allineamento logica dominio (fix correlato critico)
File coinvolti:
- gui/services/file_manager.py
- gui/templates/index.html

Problema emerso:
- La GUI usa una normalizzazione dominio diversa dalla pipeline (www e porta), con possibili mismatch tra raw/vectorstore/chat.

Azioni:
1. Uniformare get_site_name in GUI alla logica di rag_pipeline/utils/__init__.py:
	- rimuovere prefisso www.
	- convertire porta in underscore (localhost:8001 -> localhost_8001).
2. Ridurre uso di _domainLocal lato frontend come fonte primaria per il dominio "bound" della chat.
3. Usare il dominio risolto dal backend (/files/domain-from-url) come source of truth quando possibile.

Output atteso:
- Nessun disallineamento tra dominio visualizzato, cartelle raw e vectorstore.

---

## Altri problemi architetturali/logici trovati

### P1 — Identificatore file ambiguo nella selezione
File coinvolti:
- gui/templates/index.html
- gui/services/file_manager.py
- gui/routers/files.py

Problema:
- La selezione file usa solo filename (basename). Se due file hanno lo stesso nome in path diversi (caso documenti), la selezione puo applicarsi in modo errato.

Piano:
1. Passare rel_path come identificatore univoco frontend/backend.
2. Aggiornare apply_selection per confrontare rel_path e non basename.

### P2 — Readiness/log polling rumorosi
File coinvolti:
- gui/templates/index.html

Problema:
- check/poll ogni 5s puo generare log ripetitivi in scenari di errore persistente.

Piano:
1. Debounce dei warning ripetuti (stesso errore entro finestra temporale).
2. Distinguere warning transitorio da errore bloccante (preflight).

### P3 — Contratto stato start chat poco tipizzato
File coinvolti:
- gui/services/runner.py
- gui/routers/pipeline.py
- gui/templates/index.html

Problema:
- Gli stati sono stringhe ad-hoc; difficile manutenzione lato UI.

Piano:
1. Definire enum di stati server chat condivisi (costanti backend + mapping frontend).
2. Garantire campi sempre presenti: status, running, ready, code, last_error.

---

## Criteri di accettazione
1. Avvio chat su dominio senza embedding:
	- nessun processo chat avviato;
	- API start ritorna preflight_failed (o equivalente);
	- UI mostra errore esplicito e input chat resta disabilitato.
2. Avvio chat su dominio con embedding validi:
	- server parte normalmente;
	- readiness passa a true;
	- invio messaggi funziona.
3. Dominio con porta (es. localhost:8001):
	- mapping coerente su raw/vectorstore/chat.
4. Nessun falso "ready" quando collection manca o corrotta.

## Test plan (manuale)
1. Caso negativo senza step 3:
	- eseguire solo step 1 (o 1+2), poi click "Avvia Server Chat".
	- verificare messaggio guidato verso step 2->3.
2. Caso positivo completo:
	- eseguire step 2->3, avviare chat, inviare domanda.
3. Caso localhost con porta:
	- usare URL con porta e verificare dominio risolto corretto.
4. Regressione runPipeline con chat gia attiva:
	- stop automatico, refresh, restart; nessun stato incoerente.

## Ordine consigliato di implementazione
1. Fase 4 (allineamento dominio) — evita bug cascata.
2. Fase 1 (preflight bloccante).
3. Fase 2 (readiness robusta).
4. Fase 3 (UX).
5. Fix P1 (identificatore file) se possibile nella stessa patch, altrimenti patch successiva.

## Rischi e mitigazioni
1. Dipendenza da struttura interna Qdrant locale:
	- mitigazione: usare API ufficiale collection_exists, non introspezione file system interna.
2. Cambi contratto /api/status:
	- mitigazione: backward compatibility temporanea (status + info.error), poi cleanup.
3. Incremento complessita stato UI:
	- mitigazione: funzione unica di mapping stato->UI e set di costanti condivise.
