il tuo compito è analizzare i documenti in tests/coverage/localhost/data/oracle ed estrarre delle informazioni in modo da creare delle domande-risposte che verranno usate come oracolo per il testing di un sistema RAG; devi produrre un file json nel seguente formato adattando le domande alla conoscenza di base presente all'interno della cartella (files md, html, etc):

```json
[
  {
    "category": "standard",
    "expected_answer": "IT12345678901",
    "query": "Qual è la Partita IVA di TechNova Solutions?",
    "source_file": "src1.md"
  }
]
```

come source dovrai scrivere il filename del documento che hai usato per generare la domanda.

dovrai generare 20 domande per ciascuna delle seguenti categorie (suddividendo il goal in diversi sotto-step individuali):

- **standard**: domande dirette e chiare basate sui fatti principali del documento. Devono coprire i concetti più importanti e servono da baseline generale.

- **factual**: estrazione di dati esatti: numeri, date, codici, misure, percentuali. La risposta attesa deve essere verificabile oggettivamente (giusta o sbagliata senza ambiguità).

- **multi_hop**: domande che richiedono di combinare informazioni provenienti da almeno due documenti diversi per costruire la risposta. Indica in source_file il documento primario, ma la risposta deve dipendere anche da un secondo file. Esempio: "Qual è il margine operativo del progetto X considerando i costi nel capitolato e i ricavi nel contratto?"

- **negation**: domande su informazioni che NON sono presenti nella knowledge base. La risposta attesa deve essere sempre una variante di "questa informazione non è disponibile nei documenti". Queste domande testano se il modello inventa risposte o ammette correttamente l'assenza di informazioni.

- **reformulation**: domande factual riformulate in modo semanticamente distante rispetto al testo sorgente (usa sinonimi, parafrasi, prospettiva diversa). La risposta attesa è identica alla corrispondente domanda factual, ma la formulazione non deve riprendere le parole chiave del documento originale.

produci un file json separato per ogni categoria nella cartella tests/questions/localhost 
