# 📝 Blog Tecnico

## Come ottimizzare un sistema RAG: lezioni apprese da 50+ deployment

*15 Gennaio 2024*

Dopo aver implementato sistemi RAG per decine di clienti, abbiamo identificato pattern ricorrenti di successo e fallimento. Ecco i 7 principi fondamentali:

1. **Chunking intelligente:** Non usare sempre la stessa dimensione. Adatta lo splitter al tipo di documento.
2. **Hybrid search è obbligatoria:** La ricerca semantica da sola non basta. Combina con BM25.
3. **Reranking:** Usa un modello cross-encoder per riordinare i top-k risultati.
4. **Query expansion:** Genera sinonimi e varianti della query per migliorare il recall.
5. **Metadata filtering:** Permetti filtri pre-retrieval per ridurre lo spazio di ricerca.
6. **Context compression:** Rimuovi informazioni ridondanti prima di inviare al LLM.
7. **Evaluation continua:** Monitora faithfulness e answer relevance in produzione.

## Confronto tra Vector DB: Pinecone vs Weaviate vs pgvector

*3 Dicembre 2023*

Abbiamo stress-testato le principali soluzioni di vector database con 1M di vettori 1536-dimensionali:

| Database            | Latency p99 | Throughput | Costo/Mese |
|---------------------|-------------|------------|------------|
| Pinecone (Serverless)| 45ms        | 2k QPS     | $70        |
| Weaviate Cloud      | 62ms        | 1.5k QPS   | $120       |
| pgvector (RDS)      | 28ms        | 3k QPS     | $45        |

Per workload enterprise consigliamo pgvector con indice HNSW (m=16, ef_construction=128).