# Setup Ambiente di Test RAG

## 📌 Stato di Avanzamento Lavori

Il sistema di test automatizzato per la validazione della pipeline RAG è stato impostato con successo. Le fasi completate sono:

- [x] **Fase 1: Creazione Golden Dataset**
  - Utilizzo del sito *TestSite Pro* come ambiente controllato.
  - Estrazione automatica della *Ground Truth* e generazione tramite LLM di un dataset di **42 Q&A** suddivise per complessità strutturale (30 Standard, 10 Table, 1 Accordion, 1 Tab).
- [x] **Fase 2: Automazione Test (Test Runner)**
  - Sviluppo di uno script client che interroga il modulo CORE (RAG) sequenzialmente con le 42 domande.
  - Tracciamento della risposta generata, dei frammenti recuperati (context) e dei tempi di latenza.
- [x] **Fase 3: Sistema di Valutazione (LLM-as-a-Judge)**
  - Implementazione di un valutatore automatico che analizza i risultati del Test Runner senza intervento umano, assegnando punteggi matematici alle performance.

---

## 📊 Metriche di Valutazione

Per garantire rigore scientifico ai test empirici per la tesi, il sistema utilizza il paradigma **LLM-as-a-Judge**. A ogni risposta il valutatore assegna un punteggio da **1 a 100** su quattro metriche distinte, derivate dai framework standard del settore (es. RAGAS):

### 1. Metriche di Retrieval (Qualità dell'Indicizzazione)
*   **Context Relevance (Pertinenza del Contesto):** Misura su scala 1-100 quanto i frammenti di testo recuperati dal database vettoriale contengano effettivamente le informazioni necessarie per rispondere alla domanda.
    - 100: Tutti i contesti sono altamente rilevanti e sufficienti per una risposta perfetta
    - 50: Mix equilibrato di contesti rilevanti e irrilevanti
    - 0: Contesti completamente irrilevanti o assenti
    
    *Se il punteggio è basso, il problema risiede nello step di embedding o nella ricerca ibrida di Qdrant.*

### 2. Metriche di Generazione (Qualità del Modello LLM)
*   **Answer Correctness (Accuratezza):** Scala 1-100, valuta la corrispondenza fattuale tra la risposta generata dal RAG e la `expected_answer` del Golden Dataset.
    - 100: Risposta IDENTICA o sostanzialmente identica alla risposta di controllo (tutte le informazioni corrette)
    - 80: Molto accurata, informazioni principali corrette
    - 50: Parzialmente corretta con errori/lacune significative
    - 20: Principalmente inaccurata ma contiene qualche elemento corretto
    - 0: COMPLETAMENTE INACCURATA, contraddice direttamente la risposta attesa

*   **Faithfulness (Fedeltà / Anti-Allucinazione):** Scala 1-100, verifica che la risposta generata si basi *esclusivamente* sui contesti recuperati. Penalizza severamente le "allucinazioni" (informazioni inventate o prese dal pre-addestramento del modello non presenti nei documenti).
    - 100: Completamente fedele, 0% allucinazioni, tutto deriva DIRETTAMENTE dai contesti
    - 80: Molto fedele, basata primarily sui contesti con piccole ricostruzioni logiche
    - 50: Mix equilibrato di contenuti dai contesti e allucinazioni
    - 20: Prevalentemente inventato, poco ancorato ai testi forniti
    - 0: Pura invenzione, contraddice i contesti forniti

*   **Answer Relevance (Pertinenza della Risposta):** Scala 1-100, valuta quanto la risposta sia diretta e focalizzata sulla domanda posta dall'utente, penalizzando risposte inutilmente prolisse o evasive.
    - 100: Perfettamente diretta, concisa e COMPLETAMENTE focalizzata sulla domanda
    - 80: Pertinente con qualche informazione aggiuntiva non richiesta
    - 50: Mix di contenuti pertinenti e tangenziali
    - 20: Poco rilevante, difficile cogliere la risposta tra le digressioni
    - 0: Completamente fuori tema, non risponde alla domanda

---

## ⚙️ Metodologia di Calcolo

Il calcolo avviene inviando al LLM "Giudice" un prompt strutturato contenente:
1. La `query` originale.
2. La `expected_answer` (la verità assoluta).
3. I `retrieved_contexts` (i documenti estratti dallo scraper).
4. La `generated_answer` (l'output del modello in test).

Il Giudice analizza questi 4 elementi usando una scala 1-100 **rigorosa e critica** per ciascuna metrica (100 solo per risposte IDENTICHE/PERFETTE, 0 per COMPLETAMENTE SBAGLIATE), e restituisce rigorosamente un oggetto JSON con i 4 punteggi. 

Lo script calcola poi le **medie complessivi** e le **medie segmentate per categoria** (es. performance sulle tabelle vs documenti testuali PDF), fornendo dati quantitativi pronti per la visualizzazione grafica.
