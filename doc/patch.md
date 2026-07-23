# Patch / Tracking — Audit `rag_pipeline/steps/`

**Data:** 2026-07-23
**Ambito:** revisione generale di `rag_pipeline/steps/` e dei moduli condivisi con cui interagisce
(`pipeline_registry.py`, `config.py`, `main.py`, `utils/`). Esclusa la cartella `tests/`.
**Obiettivo:** individuare incongruenze, problemi di integrazione tra step, concorrenza/sincronizzazione e persistenza.
**Metodo:** lettura integrale dei file (no subagent), con evidenze `file:line`.
**Stato del documento:** ✅ **tutti i 18 problemi risolti** (2026-07-23). Dettagli nella sezione [Risoluzione](#risoluzione-2026-07-23) in fondo.

## Conclusione principale

Il registro SQLite `PipelineRegistry` — documentato (README, `doc/technical_reference.md`, `doc/rag_pipeline.md`)
come **unica fonte di verità** per il tracciamento incrementale di Step 2 e Step 3 — **non viene mai popolato dallo Step 2**.
Questo lo rende di fatto inutilizzato (vestigial) e provoca a cascata: embedding non incrementale, utility di dedup inerte,
e log fuorvianti. È il tema dominante di questo audit (A1/A2).

---

## Tabella riepilogativa

| ID | Area | Severità | Sintesi | Stato |
|----|------|----------|---------|-------|
| A1 | Integrazione (registry) | 🔴 CRITICAL | Step 2 non scrive mai su `PipelineRegistry` | [x] done |
| A2 | Integrazione (registry) | 🔴 CRITICAL | Embedding incrementale rotto; registry vestigiale | [x] done |
| A3 | Persistenza | 🟠 HIGH | Step 2 riprocessa tutto ogni run + chunk orfani | [x] done |
| A4 | Integrazione (registry) | 🟠 HIGH | `run_chunk_dedup_only.py` inerte (DB vuoto) | [x] done |
| A5 | Contratto metadati | 🟡 MEDIUM | Mismatch chiavi Step 2 → Step 3/4 (`source_type` vs `doc_type`, `title` mancante) | [x] done |
| B1 | Cleaner ↔ chunker | 🟠 HIGH | `apply_static_clean` elimina le righe vuote → chunking per paragrafo/Q&A annullato | [x] done |
| B2 | Config/doc | 🟢 LOW | `STEP2_CHUNK_OVERLAP` configurato ma non implementato | [x] done |
| C1 | Concorrenza (Step 4) | 🟠 HIGH | Chatbot globale unico, history condivisa, nessuna sessione | [x] done |
| C2 | Concorrenza (Step 4) | 🟡 MEDIUM | Race su `_history` con richieste concorrenti | [x] done |
| C3 | Concorrenza (Step 4) | 🟡 MEDIUM | `/api/system-update` muta `config` a runtime + soft-restart | [x] done |
| C4 | Concorrenza/persistenza | 🟡 MEDIUM | Porta backend 5000 fissa, single-site, nessuna gestione conflitti | [x] done |
| D1 | Config (Step 1) | 🟠 HIGH | `--max-depth` non ha effetto sul BFS | [x] done |
| D2 | Persistenza (Step 1) | 🟡 MEDIUM | Checkpoint BFS inaffidabile (`% CHECKPOINT_INTERVAL`) | [x] done |
| D3 | Persistenza (Step 1) | 🟡 MEDIUM | Collisione nomi file download → perdita silenziosa | [x] done |
| D4 | Persistenza (Step 1) | 🟡 MEDIUM | Collisione/troncamento nomi file markdown raw | [x] done |
| D5 | Manutenibilità | 🟢 LOW | Helper duplicati (`get_site_name`, ecc.) in due moduli | [x] done |
| D6 | Concorrenza (Step 1) | 🟢 LOW | Mutazione config globale non async-safe | [x] done |
| E1 | Pulizia codice | 🟢 LOW | Codice temporaneo Step "5" residuo in `main.py` | [x] done |
| E2 | Doc ↔ codice | 🟢 LOW | Documentazione descrive comportamenti non implementati | [x] done |

---

## A. Integrazione tra step (registry / persistenza)

### A1 — [🔴 CRITICAL] Step 2 non scrive mai su `PipelineRegistry`
- **Stato:** [x] done
- **Descrizione:** `steps/step2_extract/extractor.py` non importa né usa `PipelineRegistry`. Non chiama mai
  `mark_extracted`, `save_chunk`/`save_chunks_batch`, né `is_extracted`. Salva solo i file `.md` dei chunk su disco.
- **Evidenza:** intero `steps/step2_extract/extractor.py` (in particolare `run()` e `_process_and_save_chunks` `:108-140`);
  `grep -rn "PipelineRegistry\|save_chunk\|mark_extracted" steps/step2_extract` → nessun risultato.
- **Incongruenza:** README §7 e `doc/technical_reference.md` §8.3 mostrano lo Step 2 che chiama
  `registry.mark_extracted(...)` e `registry.save_chunks_batch(...)`.
- **Impatto:** le tabelle `files` e `chunks` restano vuote → base di tutti i problemi A2, A4, A5.
- **Rimedio proposto:** in `_process_and_save_chunks`/`run` popolare il registry (`save_chunks_batch` per i chunk prodotti,
  `mark_extracted(filename, "ok"/"filtered", chunks=n, source_type=...)` per ogni file), e usare `is_extracted` per lo skip
  incrementale (vedi A3).

### A2 — [🔴 CRITICAL] Embedding incrementale rotto; registry vestigiale
- **Stato:** [x] done
- **Descrizione:** lo Step 3 carica i chunk dal **filesystem** via `ChunkLoader.get_documents(site, only_unembedded=True)`,
  ma `only_unembedded` è **ignorato** → vengono sempre restituiti TUTTI i chunk. `registry.get_chunks_to_embed()`
  non viene mai chiamato. `mark_chunks_embedded`/`mark_file_embedded` aggiornano tabelle vuote (0 righe modificate).
- **Evidenza:** `embedder.py:50` (chiamata a `get_documents`), `utils/chunk_loader.py:27-35` (docstring: "l'argomento
  `only_unembedded` … viene ignorato"), `embedder.py:157,173` (mark su DB vuoto), `embedder.py:55-60` (log `embed_stats`
  che riporterà sempre `total=0`).
- **Impatto:** ogni esecuzione dello Step 3 **ri-embedda tutti i chunk** presenti su disco (idempotente grazie all'ID
  stabile `uuid5`, ma spreca chiamate al modello di embedding). Il comportamento "incrementale" pubblicizzato non esiste.
  Il log "Chunk nel DB: totali=0 …" è fuorviante.
- **Rimedio proposto:** dopo aver corretto A1, far leggere allo Step 3 i chunk pending dal registry
  (`get_chunks_to_embed`) oppure implementare davvero il filtro `only_unembedded` nel `ChunkLoader`.

### A3 — [🟠 HIGH] Step 2 riprocessa tutti i file a ogni run + chunk orfani
- **Stato:** [x] done
- **Descrizione:** senza uno skip basato su `is_extracted`, tutti i `.md` grezzi vengono ri-chunkati a ogni esecuzione.
  Senza `--overwrite`, se una pagina produce ora meno chunk di prima, i file della run precedente
  (es. `page.md__chunk_0004.md`) **restano su disco** e vengono successivamente embeddati.
- **Evidenza:** `extractor.run()` legge `md_files` incondizionatamente (`:49`); solo `--overwrite` fa `rmtree` della
  cartella chunk (`extractor.py:42-47`).
- **Impatto:** dati stantii nel vector store in modalità incrementale; lavoro ridondante.
- **Rimedio proposto:** skip via registry (A1) e, prima di riscrivere i chunk di un file, rimuovere i chunk precedenti
  di quel `source_file` (esiste già `registry.remove_chunks_for_file` + eliminazione file su disco).

### A4 — [🟠 HIGH] `utils/run_chunk_dedup_only.py` inerte sui dati reali
- **Stato:** [x] done
- **Descrizione:** l'utility di deduplicazione legge i chunk da `registry.get_all_chunks()`; poiché il DB non è mai
  popolato (A1), stampa sempre "Nessun chunk nel DB" e non deduplica nulla.
- **Evidenza:** `utils/run_chunk_dedup_only.py:418` (`get_all_chunks`), `:419-421` (early return), `:358` (`_apply_db_removals`
  su tabelle vuote).
- **Impatto:** funzionalità documentata come step di post-processing di fatto non operativa.
- **Rimedio proposto:** dipende da A1; in alternativa, far leggere l'utility direttamente dai file chunk su filesystem.

### A5 — [🟡 MEDIUM] Mismatch del contratto metadati Step 2 → Step 3/4
- **Stato:** [x] done
- **Descrizione:** il frontmatter prodotto dallo Step 2 usa la chiave `source_type`, mentre lo schema registry e il
  retriever si aspettano `doc_type`. Inoltre lo Step 2 non emette `title`, `language`, `token_count`, `date`.
- **Evidenza:** `extractor.py:127-137` (frontmatter con `source_type`, senza `title`/`language`/`token_count`);
  `retriever.py:43` (`RetrievedChunk.doc_type` legge `metadata.get("doc_type")` → sempre `""`);
  `chatbot.py:259` (title della fonte fa fallback su `chunk_id`).
- **Impatto:** titoli delle fonti sempre vuoti nell'UI (fallback su `chunk_id`); `doc_type`/`language` inutilizzabili;
  schema DB con colonne mai valorizzate.
- **Rimedio proposto:** uniformare le chiavi (`doc_type`) e valorizzare `title` (dal primo heading/URL), `token_count`
  (già calcolabile con `count_tokens`), `language` in fase di estrazione.

---

## B. Integrazione cleaner ↔ chunker

### B1 — [🟠 HIGH] `apply_static_clean` elimina tutte le righe vuote → chunking per paragrafo/Q&A annullato
- **Stato:** [x] done
- **Descrizione:** `apply_static_clean` scarta ogni riga vuota e riunisce con singolo `\n`. Il chunker però divide i
  paragrafi su `\n{2,}`: senza righe vuote non trova mai separatori → una sezione troppo grande diventa UN solo
  "paragrafo", saltando il raggruppamento per paragrafi e la logica Q&A, e cadendo direttamente sullo split per frasi/token.
- **Evidenza:** `cleaners.py:38-54` (`if not clean_line: continue`, join con `"\n"`); `semantic_chunker.py:96`
  (`re.split(r'\n{2,}', text)`), logica Q&A `:127-144`.
- **Impatto:** qualità dei chunk degradata; comportamento divergente da quanto documentato.
- **Rimedio proposto:** preservare i confini di paragrafo (mantenere le righe vuote / normalizzare a `\n\n` tra blocchi)
  o effettuare la dedup boilerplate senza rimuovere le righe vuote.

### B2 — [🟢 LOW] `STEP2_CHUNK_OVERLAP` configurato ma non implementato
- **Stato:** [x] done
- **Descrizione:** `STEP2_CHUNK_OVERLAP = 150` (config.py) non è usato da nessuna logica del chunker.
- **Evidenza:** `config.py:57`; nessun riferimento a overlap in `semantic_chunker.py`.
- **Incongruenza:** `doc/rag_pipeline.md` parla di "overlap naturale"; `doc/technical_reference.md` ammette "non usato".
- **Rimedio proposto:** implementare l'overlap o rimuovere il parametro e allineare la documentazione.

---

## C. Concorrenza / sincronizzazione (Step 4)

### C1 — [🟠 HIGH] Chatbot globale unico, history condivisa, nessuna isolazione di sessione
- **Stato:** [x] done
- **Descrizione:** esiste una sola istanza globale `_chatbot` con `_history` come stato d'istanza. Tutti i client HTTP —
  e l'endpoint OpenAI-compatibile `/v1/chat/completions` (che usa `answer()`) — condividono la stessa cronologia;
  `/api/reset` la azzera per tutti.
- **Evidenza:** `api.py:50` (`_chatbot` globale), `chatbot.py:32` (`_history`), `api.py:374-403` (`answer()` condiviso),
  `api.py:42-47` (CORS `*`).
- **Impatto:** con più utenti (GUI esposta) le conversazioni si mescolano; nessuna privacy/isolamento tra sessioni.
- **Rimedio proposto:** introdurre un identificatore di sessione (header/cookie/body) e mantenere history per-sessione.

### C2 — [🟡 MEDIUM] Race su `_history` con richieste concorrenti
- **Stato:** [x] done
- **Descrizione:** `answer_for_ui`/`answer` leggono la history → `await` sulla chiamata LLM → poi mutano la history,
  senza lock. Richieste concorrenti si interlacciano corrompendo/mischiando i turni.
- **Evidenza:** `chatbot.py:227-238` e `:240-265` (read → await → `_update_history`), `:97-102` (`_update_history`).
- **Impatto:** cronologia inconsistente sotto carico concorrente.
- **Rimedio proposto:** serializzare per sessione (lock async) o costruire i messaggi in modo immutabile per richiesta.

### C3 — [🟡 MEDIUM] `/api/system-update` muta i globali di `config` a runtime + soft-restart
- **Stato:** [x] done
- **Descrizione:** l'endpoint fa `setattr(config, ...)` e poi `_soft_restart_chatbot()` (ri-crea `_chatbot`).
  Richieste in corso durante il restart possono trovare uno stato incoerente; la mutazione globale impatta tutti i client.
- **Evidenza:** `api.py:336,354` (`setattr(config, ...)`), `:359` (`_soft_restart_chatbot`), `:68-72`.
- **Impatto:** possibili stati "torn" e side-effect globali.
- **Rimedio proposto:** applicare le modifiche in modo atomico/sotto lock, o gestire una configurazione per-sessione/istanza.

### C4 — [🟡 MEDIUM] Porta backend 5000 fissa, single-site, nessuna gestione conflitti
- **Stato:** [x] done
- **Descrizione:** il backend viene avviato su porta fissa 5000; anche la GUI gestisce un proprio chat server. Due backend
  (CLI + GUI, o due siti) collidono sulla stessa porta; il sintomo è solo l'uscita del subprocess → `RuntimeError`.
  Inoltre il chatbot globale è legato a un solo `sitemap_url` → impossibile servire più siti in parallelo.
- **Evidenza:** `steps/step4_retrieve/__init__.py:30` (porta), `:61-72` (`_start_backend`), `:74-108` (`_wait_for_backend`).
- **Impatto:** conflitti di porta, impossibilità di multi-sito concorrente.
- **Rimedio proposto:** porta dinamica/parametrica e/o gestione esplicita del "già in ascolto"; valutare un dispatch per sito.

---

## D. Step 1 crawl — config / persistenza / concorrenza

### D1 — [🟠 HIGH] `--max-depth` non ha effetto sul BFS
- **Stato:** [x] done
- **Descrizione:** `crawler.run()` fa `import steps.step1_crawl.config as cfg; cfg.BFS_MAX_DEPTH = max_depth`, ma
  `discovery.py` ha eseguito `from .config import BFS_MAX_DEPTH` in fase di import, legando il **valore** originale.
  La mutazione successiva non si propaga → il BFS usa sempre il default.
- **Evidenza:** `crawler.py:146-147` e `:531-532` (mutazione); `discovery.py:22` (`from .config import BFS_MAX_DEPTH`),
  usato a `discovery.py:306,390`.
- **Impatto:** il flag `--max-depth` è silenziosamente inefficace per la profondità del BFS.
- **Rimedio proposto:** in `discovery.py` riferire dinamicamente l'attributo di modulo (`import ... as cfg; cfg.BFS_MAX_DEPTH`)
  oppure passare `max_depth` come parametro esplicito ai metodi BFS.

### D2 — [🟡 MEDIUM] Checkpoint BFS inaffidabile
- **Stato:** [x] done
- **Descrizione:** il salvataggio stato scatta su `len(visited) % CHECKPOINT_INTERVAL == 0`, ma `visited` cresce a batch
  variabili (fino a 8 per iterazione nel BFS statico) → i multipli esatti di 30 vengono spesso saltati → i checkpoint
  vengono scritti raramente o mai → resumability indebolita.
- **Evidenza:** `discovery.py:321` (statico) e `:428` (dinamico); batch di 8 a `discovery.py:295-313`.
- **Impatto:** in caso di interruzione si riparte da molto più indietro (o da zero).
- **Rimedio proposto:** usare una soglia cumulativa: `if len(visited) - last_saved >= CHECKPOINT_INTERVAL: salva; last_saved = len(visited)`.

### D3 — [🟡 MEDIUM] Collisione nomi file di download → perdita silenziosa
- **Stato:** [x] done
- **Descrizione:** il nome file di destinazione è `os.path.basename(path)`. Due URL diversi con lo stesso basename
  (es. `/a/report.pdf` e `/b/report.pdf`) puntano allo stesso file; il guard `if os.path.exists: return` salta il secondo.
- **Evidenza:** `downloader.py:37` (basename), `:42-44` (skip se esiste).
- **Impatto:** file distinti sovrascritti/persi senza avviso.
- **Rimedio proposto:** derivare il nome file includendo un hash dell'URL o il path completo sanitizzato.

### D4 — [🟡 MEDIUM] Collisione/troncamento nomi file markdown raw
- **Stato:** [x] done
- **Descrizione:** `url_to_filename` sostituisce i non alfanumerici con `_` e tronca a 150 caratteri → URL lunghi e
  distinti possono generare lo stesso nome file → `save_markdown` sovrascrive e `is_page_saved` dà falsi positivi.
- **Evidenza:** `steps/step1_crawl/utils.py:14-17`; uso in `storage.py:20-35`.
- **Impatto:** pagine distinte con contenuti diversi possono collidere.
- **Rimedio proposto:** appendere un hash breve dell'URL canonicalizzato al nome file troncato.

### D5 — [🟢 LOW] Helper duplicati in due moduli
- **Stato:** [x] done
- **Descrizione:** `get_site_name`, `canonicalize_url`, `url_to_filename` sono definiti sia in
  `steps/step1_crawl/utils.py` sia in `utils/__init__.py` (attualmente identici). Lo Step 1 usa la propria copia,
  gli step 2/3/4 usano quella root → rischio di drift. Nota: `.replace("www.", "")` è una sostituzione di sottostringa
  (casi limite).
- **Evidenza:** `steps/step1_crawl/utils.py:10-30` e `utils/__init__.py:4-19`.
- **Rimedio proposto:** centralizzare in un unico modulo e importarlo ovunque.

### D6 — [🟢 LOW] Mutazione config globale non async-safe
- **Stato:** [x] done
- **Descrizione:** la mutazione di `cfg.BFS_MAX_DEPTH` (D1) sarebbe soggetta a race con crawl concorrenti nello stesso
  processo. Oggi mitigato perché la GUI esegue la pipeline come subprocess separato.
- **Evidenza:** `crawler.py:146-147`.
- **Rimedio proposto:** passare i parametri esplicitamente invece di mutare lo stato di modulo.

---

## E. Minori / cosmetici

### E1 — [🟢 LOW] Codice temporaneo residuo in `main.py`
- **Stato:** [x] done
- **Descrizione:** è presente lo Step "5" di test del ChunkLoader con commento "TEMP … da rimuovere". La sua derivazione
  di `site_name` (`urlparse(sitemap_url).netloc.replace(":","_")`, senza rimuovere `www.`) diverge da `get_site_name`,
  quindi può leggere la cartella sbagliata.
- **Evidenza:** `main.py:238-260` (blocco Step 5), `:240` (derivazione `site_name`).
- **Rimedio proposto:** rimuovere il blocco temporaneo o allinearlo a `get_site_name`.

### E2 — [🟢 LOW] Drift documentazione ↔ codice
- **Stato:** [x] done
- **Descrizione:** README/`technical_reference.md`/`rag_pipeline.md` descrivono tracciamento incrementale via registry,
  overlap naturale e metadati `doc_type`/`title` che il codice non implementa (collegato ad A1/A2/A5/B2).
- **Rimedio proposto:** aggiornare la documentazione dopo le correzioni, o allineare il codice al comportamento descritto.

---

## Verifica rapida (riproducibilità dei due CRITICAL)

```bash
# A1: nessun riferimento al registry nello Step 2
grep -rn "PipelineRegistry\|save_chunk\|mark_extracted" rag_pipeline/steps/step2_extract   # → nessun output

# A2: only_unembedded ignorato
sed -n '27,35p' rag_pipeline/utils/chunk_loader.py   # docstring conferma che l'argomento è ignorato

# (opzionale) prova end-to-end: eseguire due volte
#   python main.py <site> --steps 2,3
# e verificare che la tabella `chunks` di data/processed/<site>/pipeline.db resti vuota
# mentre lo Step 3 ri-embedda l'intero set a ogni run.
```

---

## Risoluzione (2026-07-23)

Tutti i problemi sono stati corretti. Riepilogo delle modifiche per ID:

| ID | Fix applicato | File toccati |
|----|---------------|--------------|
| A1 | Step 2 istanzia `PipelineRegistry`, marca `mark_extracted` (ok/filtered/error), salva `save_chunks_batch`, e salta i file già `ok` (incrementale) | `steps/step2_extract/extractor.py` |
| A2 | `ChunkLoader.only_unembedded` ora filtra sui chunk `embedded=0` del registro; embedder chiama `refresh_embed_status()` a fine run | `utils/chunk_loader.py`, `steps/step3_embed/embedder.py`, `pipeline_registry.py` |
| A3 | Prima di riscrivere i chunk, rimozione dei file orfani + `remove_chunks_for_file`; overwrite azzera anche il registro | `steps/step2_extract/extractor.py` |
| A4 | Aggiunto `CHUNK_DEDUP_THRESHOLD` a config; creato `chunk_deduplicator.py` (MinHash+LSH) — l'utility non crasha più all'import | `config.py`, `steps/step2_extract/chunk_deduplicator.py` |
| A5 | Frontmatter chunk con `doc_type`/`title`/`language`/`token_count`; helper `_derive_title`/`_detect_language`; fix `_extract_url` (non ingloba più `hash:`) | `steps/step2_extract/extractor.py` |
| B1 | `apply_static_clean` preserva le righe vuote (confini di paragrafo) compattando i vuoti consecutivi | `steps/step2_extract/cleaners.py` |
| B2 | Overlap naturale implementato in `_split_by_paragraphs` (budget `STEP2_CHUNK_OVERLAP`) | `steps/step2_extract/semantic_chunker.py` |
| C1 | History per-sessione (`session_id`), endpoint OpenAI reso stateless (`answer_stateless`) | `steps/step4_retrieve/chatbot.py`, `api.py`, `cli.py`, `gui/templates/index.html` |
| C2 | `asyncio.Lock` per-sessione attorno a read→LLM→update della history | `steps/step4_retrieve/chatbot.py` |
| C3 | `system-update` serializzato con `asyncio.Lock` (build-then-rebind atomico) | `steps/step4_retrieve/api.py` |
| C4 | Il backend CLI riusa un backend già attivo per lo stesso sito, errore chiaro se sito diverso | `steps/step4_retrieve/__init__.py` |
| D1/D6 | `max_depth` passato come parametro a `crawl_links_bfs[_dynamic]`; rimossa la mutazione globale di `cfg.BFS_MAX_DEPTH` | `steps/step1_crawl/discovery.py`, `crawler.py` |
| D2 | Checkpoint BFS con soglia cumulativa (`len(visited) - last_saved >= CHECKPOINT_INTERVAL`) | `steps/step1_crawl/discovery.py` |
| D3 | Nome file download con suffisso `md5(url)[:8]` (niente collisioni di basename) | `steps/step1_crawl/downloader.py` |
| D4/D5 | `url_to_filename` con suffisso hash; helper consolidati in `utils/__init__.py` e ri-esportati da step1; `get_site_name` toglie solo il prefisso `www.` | `utils/__init__.py`, `steps/step1_crawl/utils.py` |
| E1 | Rimosso lo Step "5" temporaneo e l'import inutilizzato di `ChunkLoader` | `main.py` |
| E2 | Aggiornati docstring `chunk_loader`, `CLAUDE.md`, `.env.example`; i doc `technical_reference.md`/`rag_pipeline.md` risultano già rimossi dal working tree | vari |

**Verifica eseguita:** parsing AST di tutti i moduli OK; import di tutti i moduli (incl. `utils.run_chunk_dedup_only`, prima rotto) OK; test end-to-end dello Step 2 su dati sintetici (registro popolato, frontmatter nuovo, skip incrementale, filtro `only_unembedded`) superato; test funzionali di cleaner/overlap/deduplicator superati. Non eseguito: run reale con Ollama (non disponibile in ambiente) e crawl live.
