# modifiche da applicare
- fare in modo che il processo di "refresh data 2-3 possa essere interrotto da gui: appena si clicca sul button, a dx compare un tasto "stop" che permette di fermare il prcoesso in maniera graceful, non si devono perdere i dati prodotti fino a quel momento.
- il meccanismo che utilizza la cartella "ignored" per evitare di eseguire gli step 2-3 su tutti i files ma solo su quelli selezionati non funziona:
anche se ci gran parte dei documenti della conoscenza di base si trovano nella cartella "ignored" questi lo stesso passano attraverso lo step 2 e quindi vengono embeddati. voglio che gli elementi nella cartella ignored relativa ad ogni dominio venga ignorata (esempio: data/raw/unisannio.it/ignored).

come puoi vedere le info sono sbagliate:

2026-04-14 09:24:21 [INFO] steps.step2_extract.extractor: === STEP 2 COMPLETATO ===
2026-04-14 09:24:21 [INFO] steps.step3_embed.embedder: --- STEP 3: Embedding & Vector DB (Qdrant Hybrid) ---
2026-04-14 09:24:21 [INFO] steps.step3_embed.embedder: Chunk nel DB: totali=0 già embeddati=0 da embeddare=0

- non vengono tracciati i files già processati, ogni volta è necessario eseguire il processo su tutti i files presenti. questo meccanismo era già stato implementato (almeno parzialmente) ma non sta funzionando. il comportamento corretto sarebbe: clicco su run step 2-3 --> si leggono i documenti raw (ignorando quelli nella cartella ignored) e li si processa. durante lo step 2 si devono tracciare i documenti già processati, in modo da non doverli riprocessare (evitando sia step 2 che 3 su quei documenti).