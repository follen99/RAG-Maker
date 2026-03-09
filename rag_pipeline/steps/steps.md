# Project Context: steps

> **[LIGHT MODE]** Questo file è stato generato in modalità risparmio token: vengono incluse solo le firme dei metodi/funzioni e i commenti iniziali dei file. Il corpo del codice è omesso. Se hai bisogno di approfondire un file, una classe o un metodo specifico, chiedi all'utente di fornire la porzione di codice completa.

### PROJECT STRUCTURE

> Total Size (raw): 22.96 KB | Est. Tokens (light): ~5,877
📁 steps/
├── 📄 __init__.py (0.3% | ~18t)
├── 📁 step1_crawl/ (163.8% | ~9.6k t)
│   ├── 📄 __init__.py (0.2% | ~15t)
│   ├── 📄 config.py (1.5% | ~89t)
│   ├── 📄 crawler.py (54.5% | ~3.2k t)
│   ├── 📄 discovery.py (54.9% | ~3.2k t)
│   ├── 📄 downloader.py (9.7% | ~572t)
│   ├── 📄 js_scripts.py (30.2% | ~1.8k t)
│   ├── 📄 storage.py (7.6% | ~445t)
│   └── 📄 utils.py (5.1% | ~300t)
├── 📁 step2_extract/ (266.6% | ~15.7k t)
│   ├── 📄 __init__.py (3.0% | ~175t)
│   ├── 📄 chunker.py (18.3% | ~1.1k t)
│   ├── 📄 context_manager.py (11.6% | ~680t)
│   ├── 📄 deduplicator.py (19.1% | ~1.1k t)
│   ├── 📄 extractor.py (38.9% | ~2.3k t)
│   ├── 📄 language_filter.py (28.6% | ~1.7k t)
│   ├── 📄 llm_client.py (12.9% | ~760t)
│   ├── 📄 llm_extractor.py (37.6% | ~2.2k t)
│   ├── 📄 metadata_enricher.py (31.1% | ~1.8k t)
│   ├── 📄 models.py (12.2% | ~716t)
│   ├── 📄 normalizer.py (16.7% | ~982t)
│   ├── 📄 semantic_chunker.py (31.8% | ~1.9k t)
│   └── 📄 token_utils.py (5.0% | ~297t)
├── 📄 step2_extract.py (9.6% | ~565t)
├── 📁 step3_embed/ (23.4% | ~1.4k t)
│   ├── 📄 __init__.py
│   └── 📄 embedder.py (23.4% | ~1.4k t)
└── 📁 step4_retrieve/ (91.7% | ~5.4k t)
    ├── 📄 __init__.py (2.9% | ~172t)
    ├── 📄 chatbot.py (45.3% | ~2.7k t)
    ├── 📄 retriever.py (32.3% | ~1.9k t)
    └── 📄 test_retrieve.py (11.1% | ~654t)


### FILE CONTENTS (LIGHT — signatures only)

> FILE: __init__.py
"""
steps — Esporta tutti gli step pubblici della pipeline RAG.
"""
> FILE: step2_extract.py
class ChunkResult:
    """Risultato del processing di un singolo chunk"""
class SmartChunker:
    """Chunker intelligente che mantiene continuità attraverso:"""
    def __init__(self, max_tokens: int = CHUNK_SIZE_TOKENS, overlap: int = CHUNK_OVERLAP_TOKENS): ...
    def split_into_chunks(self, text: str) -> List[Dict]: ...
        """Divide il testo in chunk con sovrapposizione intelligente."""
    def create_chunk_prompt(self, chunk: Dict, previous_summary: Optional[str] = None) -> str: ...
        """Crea un prompt contestualizzato per il chunk corrente."""
class ContextManager:
    """Gestisce la cache e il contesto tra chiamate al modello."""
    def __init__(self, max_cache_size: int = 3): ...
    def get_cached_summary(self, file_path: str) -> Optional[str]: ...
        """Recupera l'ultimo riassunto per un file in elaborazione"""
    def update_cache(self, file_path: str, chunk_index: int, summary: str, result: str): ...
        """Aggiorna la cache con il risultato dell'ultimo chunk"""
    def get_file_results(self, file_path: str) -> List[Dict]: ...
        """Recupera tutti i risultati processati per un file"""
    def clear_file_cache(self, file_path: str): ...
        """Pulisce la cache per un file completato"""
class ExtractionStep:
    def __init__(self, sitemap_url: str): ...
    def extract_summary_from_output(self, output: str) -> str: ...
        """Estrae il riassunto per il prossimo chunk dall'output del modello."""
    async def process_chunk(self, chunk: Dict, file_path: str, previous_summary: Optional[str] = None) -> ChunkResult: ...
        """Processa un singolo chunk con gestione del contesto."""
    async def process_file(self, filename: str): ...
    def _format_output(self, filename: str, original_content: str, processed_parts: List[str]) -> str: ...
        """Formatta l'output per file non chunkati"""
    def _combine_chunk_results(self, filename: str, original_content: str, results: List[ChunkResult]) -> str: ...
        """Combina i risultati dei chunk in un unico documento coerente."""
    async def run(self): ...
def count_tokens(text: str) -> int: ...
def truncate_content(text: str, max_tokens: int) -> str: ...
def check_lm_studio_status(): ...
async def main(sitemap_url: str): ...
> FILE: step4_retrieve/__init__.py
"""
steps/step4_retrieve — Step di retrieval RAG e chatbot interattivo.

Esporta RetrievalStep come punto d'ingresso pubblico, coerentemente
con l'interfaccia degli step precedenti.
"""

class RetrievalStep:
    """Interfaccia step-compatibile per il chatbot RAG."""
    def __init__(self, sitemap_url: str) -> None: ...
    async def run(self) -> None: ...
> FILE: step4_retrieve/chatbot.py
"""
chatbot.py — Step 4: Chatbot RAG interattivo.

Mantiene la cronologia della conversazione e, per ogni turno:
  1. Recupera i chunk rilevanti da ChromaDB (via Retriever)
  2. Assembla il contesto e la history
  3. Chiama l'LLM locale (LM Studio) per generare la risposta
  4. Stampa le sorgenti usate

Eseguito da RetrievalStep.run() (vedi __init__.py).
"""

class RAGChatbot:
    """Chatbot conversazionale con Retrieval-Augmented Generation."""
    def __init__(self, sitemap_url: str) -> None: ...
    def _build_context(self, chunks: list[RetrievedChunk]) -> str: ...
        """Assembla i chunk recuperati in un blocco di contesto leggibile dall'LLM."""
    def _build_messages(self, user_query: str, context: str) -> list[Message]: ...
        """Costruisce la lista di messaggi da inviare all'LLM."""
    def _print_sources(chunks: list[RetrievedChunk]) -> None: ...
        """Stampa le sorgenti usate per generare la risposta."""
    async def answer(self, user_query: str) -> str: ...
        """Risponde a una singola domanda mantenendo aggiornata la history."""
    async def answer_for_ui(self, user_query: str) -> dict: ...
        """Versione per l'interfaccia web. Restituisce sia il testo che le fonti"""
    def reset_history(self) -> None: ...
        """Azzera la cronologia della sessione."""
async def run_chat_loop(sitemap_url: str) -> None: ...
    """Loop interattivo principale del chatbot RAG."""
> FILE: step4_retrieve/retriever.py
"""
retriever.py — Step 4: Retrieval dal database vettoriale ChromaDB.

Genera l'embedding della query via LM Studio e recupera i chunk più
rilevanti dalla collection del sito specificato.
"""

class RetrievedChunk:
    """Un singolo risultato restituito dal retriever."""
    def source_url(self) -> str: ...
    def title(self) -> str: ...
    def doc_type(self) -> str: ...
    def language(self) -> str: ...
class Retriever:
    """Gestisce la connessione a ChromaDB e il retrieval semantico dei chunk."""
    def __init__(self, sitemap_url: str) -> None: ...
    def _get_collection(self) -> chromadb.Collection: ...
        """Apre (o restituisce dalla cache) la collection ChromaDB del sito."""
    async def _embed_query(self, query: str) -> list[float]: ...
        """Genera l'embedding della query tramite LM Studio."""
    async def retrieve(self, query: str, top_k: int | None = None, score_threshold: float | None = None, where: dict[str, Any] | None = None) -> list[RetrievedChunk]: ...
        """Recupera i chunk più rilevanti per la query."""
    def info(self) -> dict[str, Any]: ...
        """Restituisce informazioni diagnostiche sul vector store."""
> FILE: step4_retrieve/test_retrieve.py
"""
Script di test per il retrieve dal database vettoriale (Chroma).

Si connette a LM Studio per generare l'embedding della query.
"""

def test_query(): ...
> FILE: step2_extract/__init__.py
"""
steps/step2_extract — Step di pulizia, deduplicazione e chunking semantico.

Sub-step:
  2.1  normalizer.py       — Normalizzazione UTF-8 e whitespace
  2.2  deduplicator.py     — Deduplicazione esatta e fuzzy (MinHash/LSH)
  2.3  llm_extractor.py    — Pulizia LLM + estrazione metadati strutturati
  2.4  language_filter.py  — Rilevazione lingua sito + filtro paragrafi
  2.5  semantic_chunker.py — Chunking su confini Markdown, fallback token-based
  2.6  metadata_enricher.py — Iniezione metadati + manifest.json per retrieval

Unico punto d'ingresso pubblico: ExtractionStep (coerente con step1_crawl).
"""
> FILE: step2_extract/chunker.py
"""
chunker.py — Suddivisione intelligente del testo in chunk con overlap e
             generazione dei prompt contestualizzati.
"""

class SmartChunker:
    """Chunker intelligente che mantiene continuità attraverso:"""
    def __init__(self, max_tokens: int = CHUNK_SIZE_TOKENS, overlap: int = CHUNK_OVERLAP_TOKENS): ...
    def split_into_chunks(self, text: str) -> List[Dict]: ...
        """Divide il testo in chunk con sovrapposizione intelligente."""
    def create_chunk_prompt(self, chunk: Dict, previous_summary: Optional[str] = None) -> str: ...
        """Crea un prompt contestualizzato per il chunk corrente."""
> FILE: step2_extract/context_manager.py
"""
context_manager.py — Cache e memoria a breve termine tra chiamate al modello.
Implementa un rolling summary per mantenere continuità tra chunk.
"""

class ContextManager:
    """Gestisce la cache e il contesto tra chiamate al modello."""
    def __init__(self, max_cache_size: int = 3): ...
    def get_cached_summary(self, file_path: str) -> Optional[str]: ...
        """Restituisce l'ultimo summary carry-over per un file in elaborazione."""
    def update_cache(self, file_path: str, chunk_index: int, summary: str, result: str) -> None: ...
        """Aggiorna la cache con il risultato dell'ultimo chunk processato."""
    def get_file_results(self, file_path: str) -> List[Dict]: ...
        """Restituisce tutti i risultati processati per un file."""
    def clear_file_cache(self, file_path: str) -> None: ...
        """Rimuove dalla cache i dati di un file completato."""
    def _evict_if_needed(self) -> None: ...
        """Rimuove la entry più vecchia se la cache supera il limite."""
> FILE: step2_extract/deduplicator.py
"""
deduplicator.py — Sub-step 2.2: Deduplicazione documenti intra-sito.

Scenario target: stesso sito, stesso run — una notizia pubblicata in più
categorie, o pagine con contenuto quasi identico (es. versione stampabile).

Strategie:
  1. Hash esatto (SHA-256): documenti identici al 100%.
  2. MinHash + LSH (Jaccard su shingle di 5 parole): near-duplicates.

Lo stato è in-memory per la durata dello step. Non viene persistito su
disco perché la deduplicazione cross-run non è un requisito.
"""

class Deduplicator:
    """Deduplicatore in-memory per un singolo sito / run."""
    def __init__(self, threshold: float = 0.85, num_perm: int = 128, exact_enabled: bool = True, minhash_enabled: bool = True): ...
    def is_duplicate(self, text: str, doc_id: str) -> Tuple[bool, str]: ...
        """Returns:"""
    def register(self, text: str, doc_id: str) -> None: ...
        """Registra il documento nel fingerprint store."""
    def content_hash(self, text: str) -> str: ...
        """SHA-256 del testo normalizzato (usato come metadato del documento)."""
    def _normalize(text: str) -> str: ...
    def _sha256(text: str) -> str: ...
    def _minhash(self, text: str) -> 'MinHash': ...
> FILE: step2_extract/extractor.py
"""
extractor.py — Orchestratore Step 2: Extraction & Cleaning.

Sub-step in sequenza per ogni file .md prodotto da step1:

  2.1  Normalizer         — UTF-8, unicode NFC, whitespace, caratteri tipografici
  2.2  Deduplicator       — SHA-256 esatto + MinHash/LSH (in-memory, intra-sito)
  2.3  LLMExtractor       — Pulizia boilerplate LLM + metadati deterministici
  2.4  LanguageFilter     — Lingua sito pre-impostata o auto-rilevata;
                            parti EN in sito IT vengono conservate
  2.5  SemanticChunker    — Split su heading/paragrafi, fallback token-based
  2.6  MetadataEnricher   — Iniezione metadati nei chunk + manifest.json

Output:
  data/processed/<sito>/chunks/       — Un .md per chunk con YAML header
  data/processed/<sito>/manifest.json — Indice filtrabile per retrieval
"""

def _build_language_filter(enabled: bool) -> 'LanguageFilter | None': ...
    """Costruisce il LanguageFilter con le impostazioni appropriate per un sito"""
class ExtractionStep:
    """Step 2 della pipeline RAG."""
    def __init__(self, sitemap_url: str): ...
    async def run(self) -> None: ...
    async def _process_file(self, filename: str) -> str: ...
    def _already_processed(self, filename: str) -> bool: ...
> FILE: step2_extract/language_filter.py
"""
language_filter.py — Sub-step 2.4: Rilevazione e filtro lingua.

Strategia per siti principalmente italiani con parti in inglese:
  - La lingua dominante del sito può essere pre-impostata via config
    (LANG_SITE_LANGUAGE, es. "it") oppure auto-rilevata dai primi N doc.
  - I documenti interamente in lingua diversa da quella del sito vengono
    scartati (es. una pagina accidentalmente in tedesco).
  - I paragrafi in lingua secondaria ATTESA (es. EN in un sito IT) vengono
    CONSERVATI: sono contenuto legittimo (documentazione tecnica, citazioni).
  - Solo i paragrafi in lingue del tutto inattese vengono rimossi.
"""

class LanguageFilter:
    """Rileva la lingua di un documento e filtra contenuti in lingue non pertinenti."""
    def __init__(self, site_language: Optional[str] = None, accepted_secondary: Optional[Set[str]] = None, min_confidence: float = 0.85, calibration_docs: int = 5, min_text_length: int = 80): ...
    def site_language(self) -> Optional[str]: ...
    def detect(self, text: str) -> Tuple[str, float]: ...
        """Rileva la lingua del testo."""
    def should_filter(self, text: str, detected_lang: str, confidence: float) -> Tuple[bool, str]: ...
        """Decide se il documento deve essere scartato nella sua interezza."""
    def filter_paragraphs(self, text: str) -> str: ...
        """Rimuove i singoli paragrafi in lingue NON accettate."""
    def _calibrate(self, lang: str, confidence: float) -> None: ...
        """Determina la lingua del sito dai primi N documenti con alta confidenza."""
> FILE: step2_extract/llm_client.py
"""
llm_client.py — Factory dell'agente LLM e health-check verso LM Studio.

Centralizza la creazione del modello/agente in modo che ogni step futuro
possa importare build_agent() senza conoscere i dettagli del provider.
"""

def build_agent(system_prompt: str = _EXTRACTOR_SYSTEM_PROMPT, retries: int = 2) -> Agent: ...
    """Costruisce e restituisce un Agent pydantic-ai configurato per LM Studio."""
def check_lm_studio_status() -> tuple[bool, str]: ...
    """Verifica che LM Studio sia raggiungibile e abbia un modello caricato."""
> FILE: step2_extract/llm_extractor.py
"""
llm_extractor.py — Sub-step 2.3: Pulizia boilerplate via LLM + estrazione
                   metadati deterministica da Markdown.

Divisione delle responsabilità:
  - LLM  → riscrive il testo rimuovendo rumore residuo (menu, footer, banner,
            link isolati, disclaimer). NON viene usato per estrarre metadati.
  - Regex/euristica → estrae titolo, data e tipo documento dal Markdown pulito,
            senza costi aggiuntivi di inferenza.

Per documenti lunghi viene applicato lo stesso meccanismo di chunking con
rolling summary già presente nel progetto.
"""

class LLMExtractor:
    """Coordina pulizia LLM + estrazione metadati deterministica."""
    async def process(self, text: str, source_file: str, source_url: str = '') -> Tuple[str, DocumentMetadata]: ...
        """Returns:"""
    async def _clean(self, text: str) -> str: ...
    async def _clean_single(self, text: str) -> str: ...
    async def _clean_chunked(self, text: str) -> str: ...
def _extract_metadata(text: str, source_file: str, source_url: str) -> DocumentMetadata: ...
def _extract_title(text: str) -> str: ...
    """Primo H1/H2 del documento come titolo, troncato a 120 caratteri."""
def _extract_date(text: str) -> str: ...
    """Cerca la prima data riconoscibile nel testo e la normalizza in ISO 8601."""
def _extract_doc_type(text: str) -> str: ...
    """Euristica basata su parole chiave per classificare il tipo di documento."""
def _split_summary_tag(output: str) -> Tuple[str, str]: ...
    """Estrae [SUMMARY_FOR_NEXT: ...] dall'output LLM."""
> FILE: step2_extract/metadata_enricher.py
"""
metadata_enricher.py — Sub-step 2.6: Arricchimento chunk e scrittura manifest.

Responsabilità:
  1. Assegna a ogni chunk i metadati del documento padre (lingua, topic, ecc.)
     completandoli con informazioni locali (heading, posizione, token count).
  2. Costruisce l'enriched_text: testo del chunk preceduto da un prefisso
     strutturato con i metadati chiave. Questo prefisso migliora la qualità
     dell'embedding contestualizzando il chunk per il retrieval.
  3. Aggiorna il manifest.json del sito: un indice piatto di tutti i chunk
     con i metadati filtrabili (lingua, topic, doc_type, date, source_url...).
     Il manifest è pensato per essere caricato dal vector store del prossimo
     step e usato per il retrieval con filtri (es. "solo articoli in italiano
     pubblicati nel 2024 sul topic X").

Formato enriched_text (iniettato prima del testo del chunk):
    [Documento: <titolo>]
    [Fonte: <url>]
    [Lingua: <lang>] [Tipo: <doc_type>] [Topic: <topic1>, <topic2>]
    [Sezione: <heading>] [Chunk: <N>/<TOT>]
    ---
    <testo del chunk>
"""

class MetadataEnricher:
    """Arricchisce i chunk con metadati e gestisce il manifest del sito."""
    def __init__(self, output_dir: str): ...
    def enrich(self, raw_chunks: List[tuple], metadata: DocumentMetadata) -> List[SemanticChunk]: ...
        """Converte i chunk grezzi in SemanticChunk arricchiti."""
    def save_chunks(self, chunks: List[SemanticChunk]) -> None: ...
        """Salva ogni chunk come file .md individuale nella dir chunks/"""
    def _build_enriched_text(text: str, meta: DocumentMetadata, heading: str, chunk_index: int, total_chunks: int) -> str: ...
        """Costruisce il testo arricchito con prefisso metadati."""
    def _save_chunk_file(self, chunk: SemanticChunk) -> None: ...
        """Salva il chunk come file Markdown con header YAML."""
    def _load_manifest(self) -> List[dict]: ...
    def _save_manifest(self) -> None: ...
> FILE: step2_extract/models.py
"""
models.py — Dataclass e tipi condivisi per lo step di estrazione.
"""

class ChunkResult:
    """Risultato del processing LLM di un singolo chunk di testo grezzo."""
class DocumentMetadata:
    """Metadati estratti dall'LLM per un intero documento."""
    def to_dict(self) -> Dict: ...
class SemanticChunk:
    """Chunk semantico: unità minima destinata all'embedding."""
    def to_manifest_entry(self) -> Dict: ...
        """Serializzazione piatta per manifest.json."""
> FILE: step2_extract/normalizer.py
"""
normalizer.py — Sub-step 2.1: Normalizzazione del testo grezzo.

Responsabilità:
- Conversione / verifica encoding UTF-8
- Normalizzazione Unicode (NFC) per caratteri composti
- Pulizia whitespace (spazi multipli, tab, ritorni a capo eccessivi)
- Rimozione caratteri di controllo non stampabili
- Normalizzazione punteggiatura tipografica (smart quotes → ASCII, ecc.)
- Estrazione dell'URL sorgente dall'header YAML del file di step1
"""

class Normalizer:
    """Applica una sequenza deterministica di normalizzazioni al testo grezzo."""
    def normalize(self, raw_text: str) -> Tuple[str, str]: ...
        """Normalizza il testo grezzo proveniente da step1."""
    def _strip_yaml_header(self, text: str) -> Tuple[str, str]: ...
        """Rimuove l'header YAML inserito da step1 ed estrae l'URL sorgente."""
> FILE: step2_extract/semantic_chunker.py
"""
semantic_chunker.py — Sub-step 2.5: Chunking semantico del testo pulito.

Strategia principale: split su confini strutturali Markdown (H1/H2/H3,
poi paragrafi doppi) rispettando limiti di token min/max.

Fallback automatico: se il chunking semantico non produce chunk validi
(documento privo di heading, o chunk troppo grandi/piccoli), viene
applicato il chunking token-based con overlap (comportamento pre-esistente).

Ogni chunk eredita il titolo della sezione di appartenenza (heading),
che viene usato nell'arricchimento metadati (sub-step 2.6).
"""

def _token_count(text: str) -> int: ...
class SemanticChunkerImpl:
    """Chunker semantico basato sulla struttura Markdown del documento."""
    def __init__(self, min_tokens: int = SEMANTIC_MIN_CHUNK_TOKENS, max_tokens: int = SEMANTIC_MAX_CHUNK_TOKENS): ...
    def split(self, text: str) -> List[Tuple[str, str]]: ...
        """Divide il testo in chunk semantici."""
    def is_valid(self, chunks: List[Tuple[str, str]]) -> bool: ...
        """Verifica che il chunking semantico abbia prodotto risultati sensati."""
    def _split_by_headings(self, text: str) -> List[Tuple[str, str]]: ...
        """Divide il documento alle intestazioni Markdown."""
    def _split_section(self, heading: str, body: str) -> List[Tuple[str, str]]: ...
        """Suddivide una singola sezione per paragrafo se supera max_tokens."""
    def _merge_small_chunks(self, chunks: List[Tuple[str, str]]) -> List[Tuple[str, str]]: ...
        """Unisce chunk troppo piccoli al successivo (stesso heading preferito)."""
class TokenChunkerFallback:
    """Chunker token-based con overlap (comportamento originale)."""
    def __init__(self, max_tokens: int = CHUNK_SIZE_TOKENS, overlap: int = CHUNK_OVERLAP_TOKENS): ...
    def split(self, text: str) -> List[Tuple[str, str]]: ...
        """Restituisce lista di ("", testo_chunk)."""
def chunk_document(text: str) -> List[Tuple[str, str]]: ...
    """Funzione principale: seleziona la strategia in base alla config e"""
> FILE: step2_extract/token_utils.py
"""
token_utils.py — Funzioni di utilità per il conteggio e la troncatura dei token.
"""

def get_encoding() -> tiktoken.Encoding: ...
    """Restituisce l'encoding tiktoken condiviso."""
def count_tokens(text: str) -> int: ...
    """Conta i token nel testo."""
def truncate_content(text: str, max_tokens: int = MAX_INPUT_TOKENS) -> str: ...
    """Tronca il testo al numero massimo di token specificato."""
> FILE: step3_embed/__init__.py
(No functions or classes found in __init__.py)
> FILE: step3_embed/embedder.py
class EmbeddingStep:
    def __init__(self, sitemap_url: str): ...
    async def run(self) -> None: ...
    def _strip_yaml_header(self, text: str) -> str: ...
        """Rimuove l'header YAML che inizia e finisce con '---'."""
> FILE: step1_crawl/__init__.py
(No functions or classes found in __init__.py)
> FILE: step1_crawl/config.py
"""
steps/step1_crawl/config.py

Re-esporta dal config root le costanti usate dallo step di crawl.
NON definire valori qui: modificare sempre config.py nella root del progetto.
"""
> FILE: step1_crawl/crawler.py
"""
steps/step1_crawl/crawler.py

Orchestratore principale del crawl.
Miglioramenti rispetto alla versione precedente:
  - Retry automatico su pagine fallite (fino a 2 tentativi con config ridotta)
  - Rilevamento contenuto scarso: se il markdown è troppo breve, riprova
    senza JS injection (utile per SPA che non necessitano espansione)
  - Soglia ibrida sitemap/BFS più intelligente
  - BrowserConfig con viewport realistico per trigger corretto dei media query
  - Logging dettagliato per debug veloce
"""

class CrawlerStep:
    def __init__(self, sitemap_url: str, download_files: bool = True): ...
    def _browser_config(self) -> BrowserConfig: ...
    def _crawl_config_full(self) -> CrawlerRunConfig: ...
        """Configurazione completa: JS injection + attesa dinamica."""
    def _crawl_config_lite(self) -> CrawlerRunConfig: ...
        """Configurazione leggera: senza JS injection, per siti statici o fallback."""
    def _dispatcher(self) -> MemoryAdaptiveDispatcher: ...
    async def run(self, test_url: Optional[str] = None, force_recrawl: bool = False, max_depth: int = None): ...
    def _save_result(self, result): ...
        """Salva markdown ed eventualmente accoda file scaricabili."""
> FILE: step1_crawl/discovery.py
"""
steps/step1_crawl/discovery.py

Scoperta URL tramite:
  1. Sitemap XML (con supporto sitemap-index, gzip, news/video sitemap)
  2. BFS asincrono su link HTML statici (fallback o integrazione)
  3. Heuristica: se nessuna sitemap trovata, parte direttamente dal BFS
"""

class URLDiscoverer:
    def __init__(self, base_url: str, sitemap_url: str, storage: StorageManager): ...
    def _get_headers(self) -> dict: ...
    async def _fetch(self, session: aiohttp.ClientSession, url: str, timeout: int = 20, allow_gzip: bool = True) -> str: ...
        """Fetch robusto: gestisce redirect, gzip, encoding non-UTF-8."""
    async def _head_exists(self, session: aiohttp.ClientSession, url: str) -> bool: ...
        """Verifica rapida se un URL esiste (HEAD request)."""
    async def get_urls_from_sitemap(self) -> List[str]: ...
        """Prova a raccogliere URL da sitemap XML."""
    async def _parse_sitemap_recursive(self, session: aiohttp.ClientSession, url: str, collected: Set[str], tried: Set[str], depth: int = 0): ...
    async def crawl_links_bfs(self, start_url: str) -> List[str]: ...
        """BFS asincrono con:"""
> FILE: step1_crawl/downloader.py
class AsyncDownloader:
    def __init__(self, base_url: str, downloads_dir: str): ...
    async def start(self): ...
    async def _worker(self): ...
    async def _download_file(self, file_url: str): ...
    def enqueue(self, file_url: str): ...
    async def stop(self): ...
> FILE: step1_crawl/js_scripts.py
"""
steps/step1_crawl/js_scripts.py

Script JS iniettato da crawl4ai in ogni pagina prima della cattura.
Obiettivo: massimizzare il contenuto visibile espandendo menu, accordion,
tab, lazy-load, infinite scroll, ecc., rimanendo il più veloce possibile.
"""
> FILE: step1_crawl/storage.py
class StorageManager:
    def __init__(self, site_name: str, download_files: bool): ...
    def is_page_saved(self, url: str) -> bool: ...
    def save_markdown(self, url: str, content: str): ...
    def save_bfs_state(self, queue: List[Tuple[str, int]], visited: Set[str]): ...
    def load_bfs_state(self) -> Dict[str, Any]: ...
    def clear_bfs_state(self): ...
> FILE: step1_crawl/utils.py
# utils.py
# Utility functions for step1_crawl

def normalize_url(url): ...
def get_site_name(url: str) -> str: ...
def url_to_filename(url: str) -> str: ...
def canonicalize_url(url: str) -> str: ...
    """Rimuove frammenti, normalizza host e rimuove parametri di tracciamento."""
