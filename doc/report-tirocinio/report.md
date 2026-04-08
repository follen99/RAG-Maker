---
author:
- Giuliano Ranauro
title: |
  Report di Avanzamento Progetto Tesi:\
  **Sistema RAG Modulare per l'Analisi di Domini Web**
---

Introduzione e Obiettivi del Progetto
=====================================

Il presente progetto si pone l'obiettivo di ingegnerizzare un sistema di
**Retrieval-Augmented Generation (RAG)** \"end-to-end\", capace di
trasformare un qualsiasi dominio web in una base di conoscenza
interrogabile tramite modelli di linguaggio di grandi dimensioni (LLM).

Il Problema
-----------

L'estrazione di informazioni utili dal Web presenta diverse criticità
tecniche:

-   **Eterogeneità dei dati:** Presenza di contenuti dinamici (Single
    Page Applications), documenti non testuali (PDF) e strutture di
    navigazione complesse.

-   **Rumore informativo:** Header, footer e menu che inquinano la
    qualità del contesto fornito all'IA.

-   **Complessità di setup:** La creazione di un sistema RAG richiede
    solitamente un intervento manuale significativo per le fasi di
    crawling e indicizzazione.

La Soluzione Proposta
---------------------

Il sistema sviluppato automatizza l'intero ciclo di vita della
conoscenza, partendo da un URL sorgente fino alla messa in produzione di
un chatbot specializzato. I punti di forza del progetto sono:

1.  **Modularità:** Una pipeline suddivisa in step indipendenti (Crawl,
    Extraction, Embedding, Retrieval).

2.  **Versatilità di estrazione:** Una strategia ibrida di scraping per
    catturare anche contenuti dinamici e file allegati.

3.  **Efficienza:** Utilizzo di modelli locali tramite Ollama e database
    vettoriali per garantire la privacy e ridurre la latenza.

L'obiettivo finale è fornire uno strumento che permetta, anche a utenti
non tecnici tramite un'interfaccia grafica intuitiva, di generare
assistenti virtuali esperti su domini specifici in pochi minuti.

Architettura del Sistema
========================

Il sistema è progettato con un'architettura modulare e disaccoppiata,
pensata per essere eseguita interamente in locale. Questa scelta
garantisce la massima privacy dei dati e l'abbattimento dei costi di
gestione legati alle API di terze parti.

Moduli Principali: GUI e CORE
-----------------------------

L'applicazione è suddivisa in due componenti logiche distinte:

-   **CORE (rag\_pipeline):** Il motore del sistema. Gestisce le
    operazioni di basso livello: il crawling dinamico, la pulizia dei
    dati tramite algoritmi di similarità e l'indicizzazione vettoriale.
    È progettato per essere richiamato come processo indipendente o
    tramite API.

-   **GUI (Interfaccia Utente):** Un modulo ad alto livello sviluppato
    in Python (FastAPI/Jinja2) che orchestra l'esecuzione della
    pipeline. Permette all'utente di configurare i parametri, monitorare
    l'avanzamento dei task e interagire con il chatbot finale.

![Relazione tra i moduli del sistema e il flusso dei
dati.](assets/diagramma_concettuale_gui_core.png){width="80%"}

Infrastruttura e Dockerizzazione
--------------------------------

Per garantire la portabilità e la facilità di deployment, l'intero
sistema è containerizzato tramite **Docker**. Il file
*docker-compose.yml* orchestra i servizi necessari:

-   **rag-app:** Il container principale che ospita sia la GUI che il
    CORE.

-   **Ollama (Servizio Esterno):** Il sistema comunica con un'istanza di
    Ollama eseguita sull'host o in un container separato. La
    comunicazione avviene tramite il gateway `host.docker.internal`,
    permettendo al CORE di inviare richieste di embedding e generazione
    testuale in modo trasparente.

![Visualizzazione dei servizi attivi e comunicazione tramite rete
virtuale.](assets/diagramma_concettuale_docker.png){width="100%"}

Utilizzo di Small Language Models (SLM)
---------------------------------------

Una scelta tecnica caratterizzante del progetto è l'ottimizzazione per
gli **Small Language Models (SLM)**. Il sistema è testato con modelli di
dimensioni contenute (da 0.8B a 8B parametri, come Qwen o Llama 3),
rendendo possibile l'esecuzione su hardware consumer. Questa
impostazione apre un'importante linea di ricerca per la tesi: valutare
quanto l'accuratezza della pipeline RAG possa compensare le minori
capacità di ragionamento di un modello \"piccolo\" rispetto a giganti
del settore (come GPT-4).

Il CORE: Pipeline RAG Multi-Stadio
==================================

Il modulo di basso livello rappresenta il motore computazionale del
progetto. È strutturato come una pipeline sequenziale in quattro step,
ognuno progettato per risolvere una specifica criticità legata al
trattamento dei dati non strutturati.

Step 1: Smart Crawling (Discovery & Extraction)
-----------------------------------------------

Il problema principale dello scraping è la perdita di dati in siti
moderni (SPA) o documenti allegati.

-   **Soluzione:** Una strategia a due livelli. Il sistema utilizza
    *Trafilatura* per la velocità su pagine statiche, ma effettua
    un'**escalation automatica** a *Crawl4AI* (basato su Playwright) se
    rileva contenuti dinamici o tabelle complesse.

-   **Intercettazione File:** Un modulo dedicato scarica e processa file
    PDF, DOCX e XLSX, integrandoli nella base di conoscenza.

![Logica di decisione per l'attivazione del browser
headless.](assets/logic_escalation.png){width="90%"}

Step 2: Estrazione Semantica e Deduplicazione
---------------------------------------------

Il testo grezzo è spesso sporco di boilerplate (menu, header). Inoltre,
dividere il testo in modo casuale spezza il contesto.

-   **Chunking Semantico:** Il testo viene suddiviso seguendo la
    gerarchia del documento (Titoli $\to$ Paragrafi $\to$ Q&A),
    garantendo che ogni frammento sia autosufficiente.

-   **Deduplicazione:** Algoritmi basati su *Jaccard Similarity*
    rimuovono chunk duplicati o quasi identici, riducendo il rumore e i
    costi computazionali.

Step 3: Embedding e Hybrid Search
---------------------------------

Il semplice recupero vettoriale può fallire su termini tecnici o keyword
specifiche.

-   **Qdrant Hybrid Search:** Il sistema indicizza i dati su *Qdrant*
    utilizzando un approccio ibrido. Combina il **Dense Embedding** (per
    il significato semantico) con lo **Sparse Embedding** (BM25, per la
    corrispondenza esatta dei termini).

-   **Pipeline Registry:** Uno stato persistente in SQLite traccia ogni
    file, permettendo l'aggiornamento incrementale del database senza
    dover riprocessare l'intero sito.

Step 4: Retrieval e Interfaccia Chatbot
---------------------------------------

L'ultimo stadio trasforma i frammenti recuperati in risposte coerenti.

-   **Prompt Engineering:** Un sistema di istruzioni rigorose obbliga il
    modello a rispondere *esclusivamente* sulla base del contesto
    fornito, citando le fonti (URL e titoli).

-   **Thinking Mode:** Supporto per modelli che espongono il processo di
    ragionamento (Chain of Thought), migliorando la qualità delle
    risposte su query complesse.

![Esempio di interazione RAG con citazione automatica dei documenti
sorgente.](assets/scraped_sources.png){width="70%"}

Interfaccia Grafica e Orchestrazione
====================================

L'interfaccia grafica (GUI) funge da strato di astrazione sopra il
modulo CORE, permettendo la gestione completa del ciclo di vita dei dati
senza la necessità di interagire direttamente con la riga di comando.

Stack Tecnologico e Design
--------------------------

Sviluppata utilizzando il framework **FastAPI** per il backend e
**Jinja2** con **Tailwind CSS** per il frontend, la GUI adotta un design
moderno e reattivo. L'obiettivo è fornire un'esperienza utente fluida,
con aggiornamenti in tempo reale sullo stato dei task di indicizzazione.

Funzionalità di Orchestrazione
------------------------------

La GUI non è un semplice visualizzatore, ma un vero e proprio
orchestratore di processi:

-   **Configurazione Siti:** Permette di definire l'URL sorgente
    (Sitemap o URL singolo) e i parametri di crawling (profondità BFS,
    download file).

-   **Esecuzione Task:** Gestisce l'avvio sequenziale degli step della
    pipeline, catturando i log del CORE e mostrandoli all'utente.

-   **Gestione Documentale:** Consente di visualizzare i file estratti,
    i chunk generati e lo stato del database vettoriale.

![Interfaccia di avvio dei task con feedback visivo sullo stato di
avanzamento.](assets/crawl_step.png){width="80%"}

Interfaccia di Chat RAG
-----------------------

Una volta completata l'indicizzazione, la GUI espone una chat
interattiva. Questa componente comunica con il backend del CORE via
HTTP, inviando le query dell'utente e visualizzando le risposte
dell'assistente.

-   **Trasparenza delle fonti:** Per ogni risposta generata, la GUI
    visualizza i documenti sorgente utilizzati dal RAG, permettendo
    all'utente di verificare l'affidabilità delle informazioni.

-   **Persistenza della sessione:** Gestione della cronologia locale per
    mantenere il contesto della conversazione.

![Dettaglio della UI di chat: integrazione tra risposta generativa e
riferimenti web.](assets/inference_step.png){width="100%"}

Analisi Proposta e Sviluppi per la Tesi
=======================================

Il sistema sviluppato costituisce una solida base ingegneristica per
l'esplorazione di tematiche di ricerca avanzate nel campo
dell'Intelligenza Artificiale Generativa locale. Di seguito vengono
delineati i tre pilastri su cui si concentrerà l'attività di tesi.

Efficacia degli Small Language Models (SLM)
-------------------------------------------

Una delle sfide centrali della ricerca attuale è l'impiego di modelli
con un numero ridotto di parametri (da 0.5B a 8B) in scenari di
produzione.

-   **Obiettivo:** Analizzare quanto una pipeline RAG di alta qualità
    (contesto preciso e pulito) possa compensare le limitate capacità di
    ragionamento intrinseco degli SLM rispetto ai Large Language Models
    (LLM).

-   **Metodologia:** Verrà effettuato un confronto prestazionale tra
    diversi modelli (es. Qwen 1.5B, Llama 3 8B, Phi-3) misurando
    l'accuratezza delle risposte e la latenza di generazione su hardware
    consumer.

Sicurezza del RAG e Protezione dai Dati Malevoli
------------------------------------------------

L'indicizzazione automatica di contenuti web espone il sistema a
vulnerabilità di sicurezza critiche, spesso trascurate nei framework
standard.

-   **Indirect Prompt Injection:** Investigare il rischio di attacchi in
    cui istruzioni malevole vengono nascoste nelle pagine web (es.
    tramite testo invisibile o metadati HTML) per deviare il
    comportamento dell'assistente durante la fase di retrieval.

-   **Sanitizzazione del Contesto:** Sviluppo di moduli di filtraggio
    che analizzino i chunk recuperati prima che vengano inseriti nel
    prompt del modello, garantendo l'integrità del sistema.

Valutazione e Bilanciamento della Retrieval Ibrida
--------------------------------------------------

Il sistema integra attualmente una strategia di ricerca ibrida che
combina vettori semantici e indici testuali. Uno degli obiettivi della
tesi sarà l'analisi critica di questo connubio.

-   **Ottimizzazione dei Pesi:** Investigare come il bilanciamento tra
    ricerca semantica (Dense) e ricerca per parole chiave (Sparse)
    influenzi la qualità del recupero in base alla tipologia di sito web
    (es. documentazione tecnica vs. blog informativo).

-   **Definizione di Metriche di Qualità:** Identificare e applicare
    metriche oggettive per misurare la pertinenza dei frammenti
    recuperati e la loro effettiva utilità per la generazione della
    risposta da parte del modello SLM.

-   **Riduzione delle Allucinazioni:** Valutare come un recupero più
    preciso possa minimizzare la tendenza dei modelli di piccola taglia
    a generare informazioni non presenti nel contesto originale.

Conclusioni
===========

Al momento, il sistema ha completato con successo la fase di
implementazione del CORE e della GUI. I test preliminari confermano la
validità dell'approccio modulare e della strategia di crawling dinamico.
I prossimi mesi saranno dedicati alla fase sperimentale di analisi dei
modelli SLM e alla messa in sicurezza della pipeline, con l'obiettivo di
produrre uno studio comparativo dettagliato sull'affidabilità dei
sistemi RAG locali in ambito accademico e professionale.
