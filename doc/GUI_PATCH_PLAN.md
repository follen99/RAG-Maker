# Piano di azione patch GUI (chat + log + markdown)

## Obiettivo
Implementare in modo robusto 4 miglioramenti richiesti:
1. Switch sito con reload della chat sui dati corretti.
2. Chat abilitata solo quando il server e' davvero pronto.
3. Visualizzazione log chat nella GUI.
4. Rendering markdown sicuro nelle risposte chat.

## Stato attuale (analisi rapida)
- La GUI gestisce lo stato chat principalmente in `chatServerRunning` lato frontend (`gui/templates/index.html`).
- Lo stato `running` deriva da `GET /pipeline/chat-server/status`, che verifica solo il processo vivo (`gui/routers/pipeline.py` + `gui/services/runner.py`).
- `start_chat_server()` restituisce successo appena il processo parte, ma non attende la disponibilita' API della chat.
- I log del server chat sono scartati (`stdout/stderr -> DEVNULL`) in `gui/services/runner.py`.
- Le risposte bot in chat sono inserite con `text.replace(/\n/g,'<br>')` senza markdown parsing, e senza sanitizzazione HTML.
- Cambio dominio: non esiste un flusso esplicito di stop+restart della chat quando l'utente cambia sito mentre la chat e' attiva.

## Strategia generale
Procedere in 4 milestone incrementali, mantenendo backward compatibility degli endpoint esistenti e introducendo nuovi endpoint/stati senza rompere la UI attuale.

---

## Milestone 1 - Stato chat affidabile (processo vs prontezza API)

### Task 1.1 - Introdurre stato "ready" nel backend GUI
File:
- `gui/services/runner.py`
- `gui/routers/pipeline.py`

Azioni:
- Aggiungere una funzione asincrona che verifichi la reale disponibilita' API chat (es. probe HTTP verso `http://127.0.0.1:5000/api/health` o endpoint equivalente).
- Separare concetti:
  - `running`: processo esistente.
  - `ready`: API chat rispondente.
- Esporre un endpoint nuovo (es. `GET /pipeline/chat-server/readiness`) che ritorna almeno:
  - `running` (bool)
  - `ready` (bool)
  - `pid` opzionale
  - `last_error` opzionale (se startup fallisce).

Output atteso:
- Lo stato non e' piu' un singolo booleano ambiguo.

### Task 1.2 - Avvio chat con attesa readiness
File:
- `gui/services/runner.py`

Azioni:
- In `start_chat_server(url)`, dopo spawn processo, attendere readiness per un timeout breve (es. 10-20s), con polling.
- Se readiness non arriva:
  - segnalare errore semantico all'API (non solo `already_running`).
  - opzionalmente terminare il processo appena avviato per evitare zombie non pronti.

Output atteso:
- `POST /pipeline/chat-server/start` distingue almeno:
  - `started_ready`
  - `already_running_ready`
  - `startup_timeout` / `startup_error`.

### Task 1.3 - UI: abilita input chat solo su `ready`
File:
- `gui/templates/index.html`

Azioni:
- Modificare polling `checkChatServerStatus()` per usare endpoint readiness.
- `updateChatUI()` deve ricevere due stati: `running`, `ready`.
- Pulsante invio + input chat abilitati solo quando `ready == true`.
- Badge server con 3 stati visuali:
  - inattivo
  - avvio in corso (`running && !ready`)
  - attivo (`ready`).

Output atteso:
- Eliminato il caso "UI dice attiva ma invio fallisce subito".

Acceptance test:
- Avvio server chat: per qualche secondo badge "avvio", input disabilitato.
- Quando endpoint chat risponde, input si abilita.
- Se readiness fallisce, UI mostra errore e resta disabilitata.

---

## Milestone 2 - Cambio sito con restart automatico chat

### Task 2.1 - Tracciare il contesto chat attivo
File:
- `gui/templates/index.html`

Azioni:
- Aggiungere stato frontend esplicito, ad esempio:
  - `chatBoundDomain`
  - `chatBoundUrl`
- Quando chat parte con successo, salvare il dominio/url effettivo usato.

Output atteso:
- La GUI sa se la chat corrente e' legata al sito attuale o a uno precedente.

### Task 2.2 - Detect domain change e orchestrazione stop/start
File:
- `gui/templates/index.html`
- opzionale `gui/routers/pipeline.py` (nuovo endpoint restart atomico)

Azioni:
- Su cambio URL/dominio (`updateAll`, `selectDomain`, completamento step1), se chat pronta e dominio diverso:
  - disabilitare temporaneamente input chat
  - append log informativo
  - fermare server chat
  - riavviarlo con nuovo URL
  - riabilitare input solo dopo readiness.
- Se possibile, introdurre endpoint unico `POST /pipeline/chat-server/restart` per rendere il flusso atomico e ridurre race condition.

Output atteso:
- Nessun mismatch tra sito selezionato e knowledge base interrogata in chat.

Acceptance test:
- Chat attiva su dominio A.
- L'utente passa a dominio B.
- UI mostra restart in corso.
- I messaggi successivi interrogano B (non A).

---

## Milestone 3 - Log chat nella tab Log

### Task 3.1 - Cattura stdout/stderr del server chat
File:
- `gui/services/runner.py`

Azioni:
- Avviare chat server con `stdout=PIPE` e `stderr=STDOUT` (non DEVNULL).
- Creare task async background che legge righe e le inserisce in buffer circolare in memoria (es. ultimi 500-2000 eventi).
- Aggiungere timestamp e sorgente (`chat`).

Output atteso:
- I log chat non vengono persi.

### Task 3.2 - Endpoint log chat
File:
- `gui/routers/pipeline.py`
- `gui/services/runner.py`

Azioni:
- Aggiungere endpoint di lettura log, es. `GET /pipeline/chat-server/logs?cursor=...`.
- Formato risposta consigliato:
  - `lines`: array log
  - `next_cursor`
  - `running` / `ready`.

Output atteso:
- Frontend puo' fare polling incrementale senza rileggere tutto.

### Task 3.3 - UI log unificata
File:
- `gui/templates/index.html`

Azioni:
- Integrare polling log chat nella tab Log (solo quando server chat running/ready o tab visibile, per ridurre rumore).
- Prefissare righe chat (es. `[CHAT] ...`) e mantenere colorazione coerente con `appendLog`.

Output atteso:
- L'utente vede anche errori/startup/log runtime della chat oltre ai log step 1-3.

Acceptance test:
- Avvio chat mostra righe nel pannello log.
- Errore runtime chat appare nel pannello log.
- Stop chat produce evento log coerente.

---

## Milestone 4 - Rendering markdown in chat (sicuro)

### Task 4.1 - Parser markdown + sanitizzazione nella bubble bot
File:
- `gui/templates/index.html`

Azioni:
- In `appendBotMessage`, sostituire `text.replace(/\n/g,'<br>')` con pipeline:
  - `marked.parse(answer)`
  - `DOMPurify.sanitize(html)`
- Evitare HTML non sanitizzato iniettato nel DOM.

Output atteso:
- Risposte con liste, titoli, code block renderizzate correttamente.

### Task 4.2 - Styling markdown per chat bubble
File:
- `gui/templates/index.html`

Azioni:
- Aggiungere CSS scoped su `.chat-bubble` per `p`, `ul`, `ol`, `pre`, `code`, `blockquote`, `table`.
- Gestire overflow orizzontale per code block/tabelle.

Output atteso:
- Markdown leggibile senza rompere layout chat.

Acceptance test:
- Risposta con elenco puntato e blocco codice visualizzata correttamente.
- Nessun warning XSS; script HTML non eseguito.

---

## Task trasversali (hardening)

### Task T.1 - Ridurre race condition frontend
File:
- `gui/templates/index.html`

Azioni:
- Introdurre lock stato per operazioni chat (`chatTransitionInProgress`) per evitare doppi click su start/stop/restart.
- Centralizzare transizioni in una funzione unica (`setChatState(...)` o simile).

### Task T.2 - Contratto API chiaro
File:
- `gui/routers/pipeline.py`
- `doc/CHANGES.md` (se si mantiene changelog operativo)

Azioni:
- Uniformare payload JSON di start/stop/status/readiness/logs.
- Documentare in breve gli stati e i codici semantici.

### Task T.3 - Logging minimo backend GUI
File:
- `gui/services/runner.py`

Azioni:
- Aggiungere logging minimale lato Python per eventi chiave:
  - start richiesto
  - ready raggiunto/non raggiunto
  - stop richiesto
  - cleanup PID stale.

---

## Ordine di implementazione consigliato
1. Milestone 1 (readiness reale).
2. Milestone 2 (switch dominio con restart).
3. Milestone 3 (log chat).
4. Milestone 4 (markdown chat).
5. Task trasversali T.1/T.2/T.3 come rifinitura.

Motivo:
- I problemi 1 e 2 dipendono da uno stato chat affidabile.
- I log aiutano anche il debug delle milestone precedenti.
- Il markdown e' indipendente e puo' chiudere il ciclo UX in coda.

## Checklist finale di validazione manuale
- URL A -> start chat -> invio messaggio OK.
- Cambio a URL B con chat attiva -> restart automatico -> invio messaggio OK su B.
- Durante startup chat, input resta disabilitato.
- In caso errore startup, utente vede stato esplicito e log.
- Pannello log mostra sia step pipeline sia log chat.
- Risposte markdown renderizzate e sanitizzate.

## Rischi noti
- Polling readiness/log troppo frequente puo' caricare GUI e backend.
- Se endpoint health della chat non esiste, va introdotto lato servizio step4 oppure definita una probe alternativa affidabile.
- Riavvio chat durante richieste in corso puo' troncare risposta: gestire UX con messaggio "riavvio in corso".
