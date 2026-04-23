# RAG-MAKER
### 1. Architettura del Sistema: Pipeline Modulare Idempotente
Il sistema è progettato come una pipeline a stadi sequenziali disaccoppiati. L'elemento distintivo è il **Shared Registry Paradigm** basato su SQLite (WAL mode), che garantisce l'atomicità delle transazioni e la resilienza del sistema.
*   **Concetti chiave per letteratura:** *Software Pipeline Architecture*, *Idempotency in Data Processing*, *Transactional Consistency in ETL*.

### 2. Ingestion: Strategia di Crawling Ibrida e Multi-Tier
Il tool implementa un sistema di discovery e scaricamento dati che distingue tra contenuti statici e dinamici (SPA - Single Page Applications).
*   **Tecnologia:** Integrazione di **Trafilatura** (estrazione basata su euristiche) e **Crawl4AI/Playwright** (Headless Browser Automation).
*   **Innovazione tecnica:** Escalation automatica dal Tier-1 (statico) al Tier-2 (dinamico) basata sulla qualità del contenuto estratto. Uso di script JS iniettati per la manipolazione del DOM (espansione di elementi collassabili).
*   **Concetti chiave per letteratura:** *Focused Crawling*, *Deep Web Harvesting*, *DOM Sanitization*, *Content Extraction from Dynamic Web Pages*.

### 3. Pre-processing: Semantic Chunking e Multimodalità
La fase di estrazione trasforma il rumore web in conoscenza strutturata.
*   **Semantic Chunking:** Invece di split a dimensione fissa, il tool usa una segmentazione basata sulla gerarchia Markdown e sulla coerenza logica delle coppie FAQ.
*   **PDF Extraction (Vision-to-Text):** Implementazione di una strategia di fallback che utilizza modelli multimodali (Ollama Vision) per il processamento di documenti non-searchable (scansioni).
*   **Concetti chiave per letteratura:** *Document Layout Analysis (DLA)*, *Semantic Text Segmentation*, *Multimodal Information Extraction*, *Boilerplate Removal*.

### 4. Storage: Hybrid Search Paradigm
Il sistema non si affida esclusivamente alla similarità vettoriale, ma adotta una ricerca ibrida per mitigare i limiti della ricerca semantica "densa".
*   **Tecnologia:** **Qdrant** come Vector Database locale.
*   **Meccanismo:** Combinazione di **Dense Embeddings** (vettori latenti) e **Sparse Embeddings (BM25)**. Questo permette di gestire sia la ricerca per concetto che la ricerca per keyword esatte.
*   **Concetti chiave per letteratura:** *Hybrid Information Retrieval*, *Dense vs. Sparse Vector Representations*, *Vector Database Indexing (HNSW)*.

### 5. Reasoning: RAG con Supporto Chain-of-Thought
L'interfaccia conversazionale finale integra il contesto recuperato nel prompt dell'LLM.
*   **Thinking Support:** Architettura predisposta per gestire l'output di "ragionamento" (Chain-of-Thought) dei modelli di nuova generazione tramite API nativa.
*   **Context Window Management:** Algoritmo di selezione dei Top-K chunk basato su soglie di confidenza (`RAG_SCORE_THRESHOLD`) per ottimizzare il rapporto segnale/rumore nel prompt.
*   **Concetti chiave per letteratura:** *Retrieval-Augmented Generation (RAG)*, *Prompt Engineering*, *In-Context Learning (ICL)*, *Chain-of-Thought (CoT) Prompting*.

---

### Riferimenti suggeriti per la bibliografia della tesi:
1.  **RAG:** Lewis, P., et al. (2020). *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*.
2.  **Hybrid Search:** Robertson, S., & Zaragoza, H. (2009). *The Probabilistic Relevance Framework: BM25 and Beyond*.
3.  **Content Extraction:** Kohlschütter, C., et al. (2010). *Boilerplate detection using shallow text features*.
4.  **Vector DBs:** Pan, J. J., et al. (2023). *Survey of Vector Database Management Systems*.