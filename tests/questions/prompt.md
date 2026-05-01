il tuo compito è analizzare la codebase in [CARTELLA-KNOWLEDGE-BASE] ed estrarre delle informazioni in modo da creare delle domande-risposte che verranno usate come oracolo per il testing di un sistema RAG; devi produrre un file json nel seguente formato adattando le domande alla conoscenza di base presente all'interno della cartella (files md, html, etc):

[
  {
    "category": "standard",
    "expected_answer": "IT12345678901",
    "query": "Qual è la Partita IVA di TechNova Solutions?",
    "source_file": "src1.md"
  },
  {
    "category": "standard",
    "expected_answer": "Il totale dei progetti completati da TechNova dal 2020 al 2024 è 178.",
    "query": "Qual è il totale dei progetti completati da TechNova dal 2020 al 2024?",
    "source_file": "src2.html"
  }
]

come source dovrai scrivere il filename del documento che hai usato per generare la domanda.

dovrai generare 20 domande per ciascuna categoria (suddividendo il goal in diversi sotto-step individuali):

- standard Domande dirette e chiare basate sui fatti principali.
- edge_case Domande su dettagli minori o casi limite.
- adversarial Domande trabocchetto o che richiedono deduzione logica.
- factual Estrazione di dati esatti, numeri o date.

produci un json diverso per ogni categoria in tests/questions/localhost