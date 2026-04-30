# Patch: Includere il testo del chunk nelle fonti della risposta RAG

## Obiettivo
Modificare la risposta JSON del chatbot RAG in modo che ogni elemento della lista `sources` contenga il testo effettivo del chunk usato per generare la risposta. Questo permetterà al sistema di valutazione (LLM as a judge) di calcolare le metriche `context_relevance` e `faithfulness` utilizzando il contesto preciso, anziché ottenere sempre zero.

## Contesto tecnico
- Il retriever restituisce oggetti `RetrievedChunk` (definiti in `retriever.py`), ciascuno con un attributo `.text` che contiene il testo completo del chunk.
- L'assemblaggio della risposta avviene nella funzione `answer_for_ui` del file `chatbot.py`.
- L'API REST (`api.py`) utilizza una classe `ChatResponse` con `sources: list[dict]`; non serve modificare il modello, basta aggiungere la chiave nel dizionario durante la costruzione.

## Istruzioni per l’agente

### 1. Modificare `chatbot.py` – funzione `answer_for_ui`
1. Aprire il file `chatbot.py` e individuare la funzione `answer_for_ui(self, user_query: str) -> dict`.
2. All'interno di questa funzione, cercare la porzione di codice dove viene costruita la lista `sources` (tipicamente iterando sugli oggetti `retrieved_chunks` restituiti dal retriever).
3. Per ciascun chunk, aggiungere un nuovo campo `"text"` al dizionario delle fonti. Esempio di modifica:

   **Prima:**
   ```python
   sources.append({
       "title": chunk.meta.get("title", "Documento"),
       "url": chunk.meta.get("url", ""),
       "score": round(chunk.score, 1)
   })
   ```

   **Dopo:**
   ```python
   sources.append({
       "title": chunk.meta.get("title", "Documento"),
       "url": chunk.meta.get("url", ""),
       "score": round(chunk.score, 1),
       "text": getattr(chunk, "text", "")  # Usa getattr per evitare errori se l'attributo mancasse
   })
   ```
   *Nota:* Se la classe `RetrievedChunk` esponesse il testo con un nome diverso (es. `content`), adeguarsi al nome esatto. Al momento, come indicato, è `.text`.

4. **Importante:** Verificare che la variabile `chunk` sia effettivamente un `RetrievedChunk`. Se il codice usa una struttura diversa (es. tuple o namedtuple), adattare l’accesso al campo testo.
5. Se presenti più percorsi nella funzione (es. fallback senza retrieval), assicurarsi che anche in quei casi il campo `"text"` sia presente (anche con stringa vuota) per mantenere omogenea la risposta.

### 2. (Opzionale) Documentare il nuovo campo in `api.py`
6. Aprire `api.py` e individuare il commento/docstring che descrive la struttura di `ChatResponse` o il formato delle `sources`.
7. Aggiungere una riga che menzioni il nuovo campo `text`:

   ```
   - **text** (string): il testo del chunk utilizzato per il contesto RAG.
   ```

### 3. Verifica funzionale
8. Riavviare il server e inviare una richiesta di test a `POST /api/chat`.
9. Controllare che ogni elemento della lista `sources` contenga la chiave `"text"` con una stringa non vuota (a meno di chunk effettivamente vuoti).
10. Verificare che la lunghezza totale della risposta JSON sia ancora accettabile e che l’UI esistente (se presente) non venga compromessa (i campi aggiuntivi vengono di solito ignorati).

## Impatto sulla valutazione
Dopo questa modifica, il sistema di valutazione (script di benchmark) potrà leggere il campo `"text"` da ciascuna fonte e popolare `retrieved_contexts` con il contenuto testuale. Ciò consentirà il calcolo corretto di `context_relevance` e `faithfulness`. **Non è richiesta alcuna modifica allo script di valutazione in questa patch**; sarà sufficiente aggiornare la logica di estrazione dei contesti in un momento successivo.
