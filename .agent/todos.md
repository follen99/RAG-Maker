## 🔴 **Criticità Critiche (Da risolvere assolutamente)**

### 1. **LLM Usato per la Pulizia dei Documenti (Step 2)**
**Problema:** Stai usando un LLM (Qwen2.5-0.8B) per pulire **ogni singolo documento** del sito. Se il sito ha migliaia di pagine, questo diventa:
- **Estremamente lento:** minuti/ore per siti medi
- **Costoso in termini computazionali:** anche in locale, consuma molta energia e tempo CPU/GPU
- **Ridondante:** La maggior parte delle pagine ha struttura simile (stessi menu, stesso footer)

**Soluzione:**
```python
# In step2_extract.py, sostituisci l'approccio attuale con:
class ExtractionStep:
    async def process_file(self, filename: str):
        # 1. Prima prova con regole euristiche (beautifulsoup-like ma su markdown)
        cleaned = self._clean_with_rules(raw_content)
        
        # 2. Solo se la qualità è bassa, usa LLM
        if self._needs_llm_cleaning(cleaned):
            cleaned = await self._clean_with_llm(cleaned)
        
        # 3. Template matching: se la pagina segue un pattern noto (es. docs),
        #    applica una trasformazione specifica
        if template := self._detect_template(raw_content):
            cleaned = template.apply(cleaned)
```

### 2. **Mancanza di Gestione degli Errori Robusta nel Chunking LLM**
**Problema:** In `step2_extract.py`, se l'LLM fallisce per un chunk, il file viene processato parzialmente o con fallback debole. Non c'è un meccanismo di retry intelligente o di fallback strutturato.

**Soluzione:**
```python
async def process_chunk(self, chunk: Dict, ...):
    for attempt in range(3):  # max 3 tentativi
        try:
            result = await extractor_agent.run(prompt)
            # ... processing ...
            return ChunkResult(...)
        except (ConnectionError, TimeoutError) as e:
            if attempt == 2:
                # Fallback: chunking token-based invece di LLM
                return self._token_based_fallback(chunk)
            await asyncio.sleep(2 ** attempt)  # exponential backoff
        except Exception as e:
            # Log error e continua con fallback
            logger.error(f"Permanent error on chunk {chunk['index']}: {e}")
            return self._token_based_fallback(chunk)
```

## 🟠 **Problemi di Architettura e Design**

### 3. **Accoppiamento tra Step tramite Filesystem**
**Problema:** Gli step comunicano solo via filesystem. Questo è voluto per riprendibilità, ma crea:
- **Duplicazione di I/O:** Step 2 legge tutti i file, Step 3 li rilegge tutti
- **Inconsistenze:** Se lo Step 2 fallisce a metà, lo Step 3 potrebbe vedere uno stato parziale

**Soluzione:** Introduci un **strato di metadati condiviso**:

```python
# data/catalog.py
class SiteCatalog:
    """Catalogo centralizzato dello stato del sito."""
    
    def __init__(self, site_name: str):
        self.db_path = f"data/catalog/{site_name}.db"
        self._init_db()
    
    def mark_document_processed(self, doc_id: str, step: int, metadata: dict):
        """Traccia quali documenti hanno completato quali step."""
        
    def get_pending_documents(self, step: int) -> List[str]:
        """Recupera documenti che devono ancora essere processati da uno step."""
```

### 4. **Configurazione Troppo Dispersa**
**Problema:** I parametri in `config.py` sono tanti e alcuni sono duplicati o incoerenti tra loro (es. `CHUNK_SIZE_TOKENS` vs `SEMANTIC_MAX_CHUNK_TOKENS`).

**Soluzione:**
```python
# config.py - Usa dataclasses per raggruppare configurazioni correlate
from dataclasses import dataclass

@dataclass
class ChunkingConfig:
    strategy: str = "semantic"
    size_tokens: int = 2048
    overlap_tokens: int = 200
    min_tokens: int = 100
    semantic_max_tokens: int = 1500

@dataclass
class RAGConfig:
    top_k: int = 8
    score_threshold: float = 0.25
    max_ctx_chunks: int = 4
    temperature: float = 0.6
    max_tokens: int = 512
    max_history_turns: int = 3

# Poi usa queste classi in tutto il codice
CHUNKING = ChunkingConfig()
RAG = RAGConfig()
```

### 5. **Manifest.json Diventa un Collo di Bottiglia**
**Problema:** Per siti grandi (>10,000 chunk), leggere e scrivere un singolo file JSON enorme diventa lento e memory-intensive.

**Soluzione:** Usa un database leggero per i metadati:

```python
# steps/step2_extract/metadata_store.py
import sqlite3
import json

class MetadataStore:
    def __init__(self, site_name: str):
        self.conn = sqlite3.connect(f"data/metadata/{site_name}.db")
        self._create_tables()
    
    def add_chunk(self, chunk_id: str, metadata: dict, text: str):
        self.conn.execute(
            "INSERT INTO chunks VALUES (?, ?, ?)",
            (chunk_id, json.dumps(metadata), text)
        )
    
    def query_by_metadata(self, filters: dict) -> List[str]:
        # Query SQL flessibile sui metadati JSON
        ...
```

**La priorità assoluta** dovrebbe essere il punto 1 (ridurre l'uso dell'LLM nello Step 2) perché è l'unico che può rendere la pipeline inutilizzabile su siti di dimensioni reali. Gli altri problemi sono importanti ma non bloccanti.