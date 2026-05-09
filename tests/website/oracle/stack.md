# 🔧 Stack Tecnologico

TechNova utilizza tecnologie cutting-edge per garantire performance e scalabilità:

## Backend
- Python 3.11+ con FastAPI
- PostgreSQL 15 con pgvector
- Redis per caching
- Celery per task queue

## AI/ML
- PyTorch 2.0
- Transformers (HuggingFace)
- LangChain & LlamaIndex
- OpenAI API / Anthropic Claude

## Infrastruttura
- Kubernetes su AWS EKS
- Docker containers
- Terraform per IaC
- GitHub Actions CI/CD

## Frontend
- React 18 con TypeScript
- Next.js 14 (App Router)
- Tailwind CSS
- WebSocket per real-time

## Architettura RAG

Il nostro sistema RAG (Retrieval Augmented Generation) segue questa architettura:

1. **Document Ingestion:** Parsing di PDF, DOCX, TXT con estrazione strutturata
2. **Chunking:** Suddivisione in blocchi di 512-1024 token con overlap del 20%
3. **Embedding:** Vectorizzazione con text-embedding-3-large (OpenAI) o BGE-large
4. **Vector Store:** Storage in PostgreSQL pgvector con indice HNSW
5. **Retrieval:** Hybrid search (semantico + BM25) con reranking
6. **Generation:** Context injection in GPT-4o o Claude 3.5 Sonnet

**Performance:** Latenza media di 800ms per query complesse su knowledge base di 100k documenti.