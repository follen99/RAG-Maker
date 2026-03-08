# Project Context: rag_pipeline

================================================================================
### PROJECT STRUCTURE ###
================================================================================

> Total Size: 51.48 KB | Est. Tokens: ~13,180
📁 rag_pipeline/
├── 📄 config.py (18.1% | ~2.4k t)
├── 📄 main.py (7.6% | ~1.0k t)
├── 📄 requirements.txt (0.5% | ~70t)
├── 📁 steps/ (72.1% | ~9.5k t)
│   ├── 📄 __init__.py (0.4% | ~53t)
│   ├── 📄 step2_extract.py (34.0% | ~4.5k t)
│   └── 📁 step4_retrieve/ (37.6% | ~5.0k t)
│       ├── 📄 __init__.py (1.3% | ~172t)
│       ├── 📄 chatbot.py (17.0% | ~2.2k t)
│       ├── 📄 retriever.py (14.4% | ~1.9k t)
│       └── 📄 test_retrieve.py (5.0% | ~654t)
└── 📄 utils.py (1.7% | ~224t)


================================================================================
### FILE CONTENTS ###
================================================================================

--- START OF FILE: config.py ---

"""
config.py — Configurazione globale della pipeline RAG.

Le costanti qui definite possono essere sovrascritte tramite variabili
d'ambiente o un file .env nella root del progetto.
Installa python-dotenv per abilitare il supporto .env:
    pip install python-dotenv
"""

import os
import logging

# ── Carica .env se disponibile ─────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # python-dotenv non installato: si usano le costanti di default


# ══════════════════════════════════════════════════════════════════════════════
# PATHS
# ══════════════════════════════════════════════════════════════════════════════

BASE_DIR       = os.path.dirname(os.path.abspath(__file__))
DATA_DIR       = os.getenv("DATA_DIR",       os.path.join(BASE_DIR, "data"))
RAW_DIR        = os.getenv("RAW_DIR",        os.path.join(DATA_DIR, "raw"))
PROCESSED_DIR  = os.getenv("PROCESSED_DIR",  os.path.join(DATA_DIR, "processed"))
VECTOR_DB_DIR  = os.getenv("VECTOR_DB_DIR",  os.path.join(DATA_DIR, "vectorstore"))


# ══════════════════════════════════════════════════════════════════════════════
# LOGGING
# ══════════════════════════════════════════════════════════════════════════════

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


# ══════════════════════════════════════════════════════════════════════════════
# LLM — LM Studio (o qualsiasi backend compatibile OpenAI)
# ══════════════════════════════════════════════════════════════════════════════

LM_STUDIO_URL     = os.getenv("LM_STUDIO_URL",     "http://127.0.0.1:1234/v1")
LM_STUDIO_API_KEY = os.getenv("LM_STUDIO_API_KEY", "lm-studio")
MODEL_NAME        = os.getenv("MODEL_NAME",         "Qwn/qwen_qwen3.5-0.8b")

# Limiti modello
CTX_WINDOW      = int(os.getenv("CTX_WINDOW",      15000))   # Contesto fisico del modello
MAX_INPUT_TOKENS = int(os.getenv("MAX_INPUT_TOKENS", 9000))  # Token massimi in input
RETRY_DELAY     = int(os.getenv("RETRY_DELAY",      5))      # Secondi di attesa su crash


# ══════════════════════════════════════════════════════════════════════════════
# STEP 1 — Crawl
# ══════════════════════════════════════════════════════════════════════════════

# Estensioni file da scaricare
DOWNLOADABLE_EXTENSIONS = ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.csv')

# Parametri BFS
BFS_MAX_DEPTH        = int(os.getenv("BFS_MAX_DEPTH",        3))
BFS_MAX_PAGES        = int(os.getenv("BFS_MAX_PAGES",        100))
CONCURRENT_DOWNLOADS = int(os.getenv("CONCURRENT_DOWNLOADS", 5))

# Parametri Crawl4AI
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 10))  # URL per batch


# ══════════════════════════════════════════════════════════════════════════════
# STEP 2 — Extraction / Chunking
# ══════════════════════════════════════════════════════════════════════════════

CHUNK_SIZE_TOKENS    = int(os.getenv("CHUNK_SIZE_TOKENS",    3000))  # Token per chunk
CHUNK_OVERLAP_TOKENS = int(os.getenv("CHUNK_OVERLAP_TOKENS", 200))   # Overlap tra chunk
SUMMARY_TOKENS       = int(os.getenv("SUMMARY_TOKENS",       300))   # Lunghezza carry-over
MIN_TOKENS           = int(os.getenv("MIN_TOKENS",           50))    # Soglia minima per processare

# ── 2.1 Normalizer ────────────────────────────────────────────────────────────
# (nessun parametro aggiuntivo: la normalizzazione è sempre attiva)

# ── 2.2 Deduplicator ─────────────────────────────────────────────────────────
DEDUP_EXACT_HASH        = os.getenv("DEDUP_EXACT_HASH", "true").lower() == "true"
DEDUP_MINHASH_ENABLED   = os.getenv("DEDUP_MINHASH_ENABLED", "true").lower() == "true"
DEDUP_MINHASH_THRESHOLD = float(os.getenv("DEDUP_MINHASH_THRESHOLD", "0.85"))
DEDUP_MINHASH_NUM_PERM  = int(os.getenv("DEDUP_MINHASH_NUM_PERM", "128"))

# ── 2.4 Language Filter ──────────────────────────────────────────────────────
LANG_FILTER_ENABLED        = os.getenv("LANG_FILTER_ENABLED", "true").lower() == "true"
LANG_FILTER_MIN_CONFIDENCE = float(os.getenv("LANG_FILTER_MIN_CONFIDENCE", "0.85"))
LANG_FILTER_MAX_SECONDARY  = float(os.getenv("LANG_FILTER_MAX_SECONDARY", "0.15"))

# ── 2.5 Semantic Chunker ─────────────────────────────────────────────────────
CHUNKING_STRATEGY         = os.getenv("CHUNKING_STRATEGY", "semantic")  # "semantic" | "token"
SEMANTIC_MIN_CHUNK_TOKENS = int(os.getenv("SEMANTIC_MIN_CHUNK_TOKENS", "100"))
SEMANTIC_MAX_CHUNK_TOKENS = int(os.getenv("SEMANTIC_MAX_CHUNK_TOKENS", "1500"))

# ── 2.6 Metadata Enricher ────────────────────────────────────────────────────
METADATA_INJECT_IN_CHUNK = os.getenv("METADATA_INJECT_IN_CHUNK", "true").lower() == "true"
MANIFEST_FILENAME        = os.getenv("MANIFEST_FILENAME", "manifest.json")


# ══════════════════════════════════════════════════════════════════════════════
# STEP 3 — Embedding
# ══════════════════════════════════════════════════════════════════════════════

EMBEDDING_MODEL      = os.getenv("EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-0.6B")
EMBEDDING_DIM        = int(os.getenv("EMBEDDING_DIM", 1024))
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", 32))


# ══════════════════════════════════════════════════════════════════════════════
# STEP 4 — Retrieval & Chatbot RAG
# ══════════════════════════════════════════════════════════════════════════════

# Retrieval
RAG_TOP_K           = int(os.getenv("RAG_TOP_K",           5))     # Chunk recuperati per query
RAG_SCORE_THRESHOLD = float(os.getenv("RAG_SCORE_THRESHOLD", 0.0)) # Soglia minima di similarità [0,1]
RAG_MAX_CTX_CHUNKS  = int(os.getenv("RAG_MAX_CTX_CHUNKS",   5))    # Chunk max passati all'LLM

# Generazione
RAG_TEMPERATURE     = float(os.getenv("RAG_TEMPERATURE",    0.3))  # Creatività LLM (0 = deterministico)
RAG_MAX_TOKENS      = int(os.getenv("RAG_MAX_TOKENS",       1024)) # Token massimi nella risposta

# Memoria conversazionale
RAG_MAX_HISTORY_TURNS = int(os.getenv("RAG_MAX_HISTORY_TURNS", 6)) # Turni di history da conservare

# System prompt predefinito (override via RAG_SYSTEM_PROMPT nel .env)
_DEFAULT_SYSTEM_PROMPT = (
    "Sei un assistente virtuale esperto e preciso. "
    "Rispondi sempre in modo chiaro, completo e in italiano, a meno che l'utente non scriva in un'altra lingua. "
    "Usa ESCLUSIVAMENTE le informazioni presenti nel contesto fornito per rispondere. "
    "Se la risposta non è ricavabile dal contesto, dillo esplicitamente senza inventare. "
    "Cita le fonti quando è utile (titolo o URL del documento)."
)
RAG_SYSTEM_PROMPT = os.getenv("RAG_SYSTEM_PROMPT", _DEFAULT_SYSTEM_PROMPT)

--- END OF FILE: config.py ---
----------------------------------------

--- START OF FILE: main.py ---

"""
main.py — Entry point della pipeline RAG.

Uso:
    python main.py pydantic-ai --steps 1,2
    python main.py https://example.com/sitemap.xml --steps 2 --no-files
"""

import argparse
import asyncio
import sys

from steps.step1_crawl import CrawlerStep
from steps.step2_extract import ExtractionStep
from steps.step3_embed.embedder import EmbeddingStep
from steps.step4_retrieve import RetrievalStep

# Mappa dei siti conosciuti (nome breve → URL sitemap)
KNOWN_SITES: dict[str, str] = {
    "pydantic-ai":            "https://ai.pydantic.dev/sitemap.xml",
    "fastapi":                "https://fastapi.tiangolo.com/sitemap.xml",
    "cagliari-porta-a-porta": "https://cagliariportaaporta.it/wp-sitemap.xml",
}


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Pipeline RAG modulare",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "site",
        help="Nome del sito (es. pydantic-ai) o URL della sitemap/homepage",
    )
    parser.add_argument(
        "--steps",
        default="1,2,3",
        help=(
            "Step da eseguire, separati da virgola (default: '1,2,3')\n"
            "  1 = crawl\n"
            "  2 = extraction\n"
            "  3 = embedding\n"
            "  4 = chatbot RAG interattivo"
        ),
    )
    parser.add_argument(
        "--no-files",
        action="store_true",
        default=False,
        help="Non scaricare i file allegati (PDF, DOCX, XLSX, …)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        default=False,
        help="Forza il re-crawl anche delle pagine già scaricate",
    )
    parser.add_argument(
        "--test-url",
        default=None,
        metavar="URL",
        help="Modalità test: scansiona solo questo URL (ignora la sitemap)",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=3,
        help="Profondità massima BFS se manca la sitemap (default: 3)",
    )

    args = parser.parse_args()

    # Risoluzione URL
    sitemap_url = KNOWN_SITES.get(args.site, args.site)
    if not sitemap_url.startswith("http"):
        print(f"[ERROR] URL non valido: {sitemap_url}")
        sys.exit(1)

    steps_to_run   = [s.strip() for s in args.steps.split(",")]
    download_files = not args.no_files

    print(f"Site       : {sitemap_url}")
    print(f"Steps      : {steps_to_run}")
    print(f"Downloads  : {'disabilitato (--no-files)' if not download_files else 'abilitato'}")
    print(f"Force      : {args.force}")
    if args.test_url:
        print(f"Test URL   : {args.test_url}")
    print()

    # ── Step 1: Crawl ─────────────────────────────────────────────────────────
    if "1" in steps_to_run:
        crawler = CrawlerStep(sitemap_url, download_files=download_files)
        await crawler.run(
            test_url=args.test_url,
            force_recrawl=args.force,
            max_depth=args.max_depth,
        )

    # ── Step 2: Extraction ────────────────────────────────────────────────────
    if "2" in steps_to_run:
        extractor = ExtractionStep(sitemap_url)
        await extractor.run()

    # ── Step 3: Embedding ─────────────────────────────────────────────────────
    if "3" in steps_to_run:
        embedder = EmbeddingStep(sitemap_url)
        await embedder.run()

    # ── Step 4: Chatbot RAG ───────────────────────────────────────────────────
    if "4" in steps_to_run:
        chatbot = RetrievalStep(sitemap_url)
        await chatbot.run()


if __name__ == "__main__":
    asyncio.run(main())

--- END OF FILE: main.py ---
----------------------------------------

--- START OF FILE: requirements.txt ---

# Web crawling
crawl4ai

# LLM
openai
pydantic-ai

# Data validation
pydantic

# HTTP
requests
aiohttp

# Token counting
tiktoken

# Deduplication (MinHash/LSH)
datasketch

# Language detection
langdetect

# Utils
fake-useragent
python-dotenv

# Vector DB & Embeddings
chromadb

--- END OF FILE: requirements.txt ---
----------------------------------------

--- START OF FILE: utils.py ---

import re
from urllib.parse import urlparse, urlunparse, urlencode, parse_qs, urldefrag

def get_site_name(url: str) -> str:
    netloc = urlparse(url).netloc.replace("www.", "")
    return netloc.replace(":", "_") # Gestisce le porte come localhost:8000

def url_to_filename(url: str) -> str:
    clean = re.sub(r'[^a-zA-Z0-9]', '_', url)
    return clean[:150]

def canonicalize_url(url: str) -> str:
    url, _ = urldefrag(url)
    p = urlparse(url)
    TRACKING_PARAMS = {'utm_source', 'utm_medium', 'utm_campaign', 'utm_term',
                       'utm_content', 'fbclid', 'gclid', 'ref', 'source'}
    qs = {k: v for k, v in parse_qs(p.query).items() if k not in TRACKING_PARAMS}
    query = urlencode({k: v[0] for k, v in qs.items()}, quote_via=lambda s, *_: s)
    path = p.path.rstrip('/') or '/'
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, p.params, query, ''))

--- END OF FILE: utils.py ---
----------------------------------------

--- START OF FILE: steps/__init__.py ---

"""
steps — Esporta tutti gli step pubblici della pipeline RAG.
"""

from .step2_extract.extractor import ExtractionStep
from .step4_retrieve import RetrievalStep

__all__ = ["ExtractionStep", "RetrievalStep"]

--- END OF FILE: steps/__init__.py ---
----------------------------------------

--- START OF FILE: steps/step2_extract.py ---

from config import RAW_DIR, PROCESSED_DIR, LM_STUDIO_URL, LM_STUDIO_API_KEY, MODEL_NAME, MAX_INPUT_TOKENS, RETRY_DELAY
import os
import asyncio
import time
import requests
import tiktoken
from typing import List, Dict, Optional
from dataclasses import dataclass
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider


from utils import get_site_name
# --- Configurazione Chunking ---
CHUNK_SIZE_TOKENS = 3000        # Dimensione di ogni chunk (lascia spazio per context + output)
CHUNK_OVERLAP_TOKENS = 200      # Sovrapposizione per mantenere continuità
SUMMARY_TOKENS = 300            # Dimensione massima riassunto "carry-over"
MIN_TOKENS = 50                # Soglia minima per processare un file (evita file troppo piccoli)

@dataclass
class ChunkResult:
    """Risultato del processing di un singolo chunk"""
    chunk_index: int
    processed_text: str
    summary: str  # Riassunto da passare al chunk successivo
    metadata: Dict

class SmartChunker:
    """
    Chunker intelligente che mantiene continuità attraverso:
    1. Sovrapposizione di contesto (overlap)
    2. Riassunto progressivo (rolling summary)
    3. Header contestuali automatici
    """
    
    def __init__(self, max_tokens: int = CHUNK_SIZE_TOKENS, overlap: int = CHUNK_OVERLAP_TOKENS):
        self.max_tokens = max_tokens
        self.overlap = overlap
        self.encoding = tiktoken.get_encoding("cl100k_base")
    
    def split_into_chunks(self, text: str) -> List[Dict]:
        """
        Divide il testo in chunk con sovrapposizione intelligente.
        Cerca di spezzare ai confini dei paragrafi quando possibile.
        """
        tokens = self.encoding.encode(text)
        chunks = []
        
        start = 0
        chunk_index = 0
        
        while start < len(tokens):
            end = min(start + self.max_tokens, len(tokens))
            
            # Se non siamo alla fine, cerca un punto di spezzatura naturale
            if end < len(tokens):
                # Decodifica la fine del chunk per cercare \n\n
                window_end = min(end + 200, len(tokens))
                window_text = self.encoding.decode(tokens[end:window_end])
                
                # Cerca fine paragrafo nei prossimi 200 token
                paragraph_break = window_text.find('\n\n')
                if paragraph_break != -1 and paragraph_break < 100:
                    end += paragraph_break + 2
            
            chunk_tokens = tokens[start:end]
            chunk_text = self.encoding.decode(chunk_tokens)
            
            # Calcola l'overlap per il prossimo chunk
            overlap_start = max(0, end - self.overlap)
            overlap_tokens = tokens[overlap_start:end] if end < len(tokens) else []
            
            chunks.append({
                'index': chunk_index,
                'text': chunk_text,
                'start_token': start,
                'end_token': end,
                'overlap_text': self.encoding.decode(overlap_tokens) if overlap_tokens else "",
                'is_first': chunk_index == 0,
                'is_last': end >= len(tokens)
            })
            
            # Avanza con sovrapposizione
            start = end - self.overlap if not chunks[-1]['is_last'] else end
            chunk_index += 1
        
        return chunks
    
    def create_chunk_prompt(self, chunk: Dict, previous_summary: Optional[str] = None) -> str:
        """
        Crea un prompt contestualizzato per il chunk corrente.
        Include il riassunto del chunk precedente se disponibile.
        """
        context_parts = []
        
        # Header con posizione
        position_info = f"[Parte {chunk['index'] + 1}"
        if not chunk['is_last']:
            position_info += " - continua]"
        else:
            position_info += " - finale]"
        context_parts.append(position_info)
        
        # Riassunto dal chunk precedente (continuità)
        if previous_summary:
            context_parts.append(f"\n[CONTEXTO PRECEDENTE]\n{previous_summary}\n")
        elif not chunk['is_first']:
            context_parts.append("\n[NOTA: Questo è un segmento intermedio del documento]\n")
        
        # Istruzioni specifiche per il modello
        instructions = """
[ISTRUZIONI]
- Elabora SOLO il contenuto fornito sotto [CONTENUTO]
- Mantieni riferimenti a concetti introdotti nel contesto precedente
- Se trovi riferimenti ambigui (es. "come detto sopra"), risolvili usando il contesto
- Genera un riassunto di 2-3 frasi per il prossimo segmento
- Output formato:
  ### [Titolo Contestualizzato]
  [Contenuto pulito]
  
  [KEYWORDS: keyword1, keyword2, ...]
  
  [SUMMARY_FOR_NEXT: riassunto per continuità]
"""
        
        full_prompt = f"{' | '.join(context_parts)}\n{instructions}\n\n[CONTENUTO]\n{chunk['text']}"
        return full_prompt

class ContextManager:
    """
    Gestisce la cache e il contesto tra chiamate al modello.
    Implementa una memoria a breve termine con rolling summary.
    """
    
    def __init__(self, max_cache_size: int = 3):
        self.cache: Dict[str, Dict] = {}  # file_path -> {last_summary, chunk_results, metadata}
        self.max_cache_size = max_cache_size
    
    def get_cached_summary(self, file_path: str) -> Optional[str]:
        """Recupera l'ultimo riassunto per un file in elaborazione"""
        if file_path in self.cache:
            return self.cache[file_path].get('last_summary')
        return None
    
    def update_cache(self, file_path: str, chunk_index: int, summary: str, result: str):
        """Aggiorna la cache con il risultato dell'ultimo chunk"""
        if file_path not in self.cache:
            self.cache[file_path] = {
                'results': [],
                'metadata': {}
            }
        
        entry = self.cache[file_path]
        entry['last_summary'] = summary
        entry['current_chunk'] = chunk_index
        entry['results'].append({
            'index': chunk_index,
            'content': result,
            'summary': summary
        })
        
        # Pulisci cache se troppo grande
        if len(self.cache) > self.max_cache_size:
            oldest = min(self.cache.keys(), key=lambda k: self.cache[k].get('timestamp', 0))
            del self.cache[oldest]
    
    def get_file_results(self, file_path: str) -> List[Dict]:
        """Recupera tutti i risultati processati per un file"""
        return self.cache.get(file_path, {}).get('results', [])
    
    def clear_file_cache(self, file_path: str):
        """Pulisce la cache per un file completato"""
        if file_path in self.cache:
            del self.cache[file_path]

# --- Configurazione Agente ---

model = OpenAIChatModel(
    model_name=MODEL_NAME,
    provider=OpenAIProvider(
        base_url=LM_STUDIO_URL,
        api_key=LM_STUDIO_API_KEY,
    )
)

# Agente ottimizzato per chunk processing
extractor_agent = Agent(
    model,
    retries=2,
    system_prompt=(
            "Sei un estrattore dati per RAG. Il tuo compito è estrarre SOLO le informazioni utili dal Markdown, ignorando menu, link, file scaricabili (immagini, pdf) e footer.\n\n"
            "REGOLE TASSATIVE:\n"
            "1. FORMATO BLOCCO: Inizia ogni blocco con '### [Titolo]'.\n"
            "2. KEYWORDS: Inserisci 'Keywords: parola1, parola2' sotto il titolo.\n"
            "3. SINTESI: Scrivi il testo pulito.\n"
            "4. STOP: NON RIPETERE MAI lo stesso testo. Estrai l'informazione una sola volta.\n"
            "5. FINE: Quando hai estratto le info utili, scrivi ESATTAMENTE '[SUMMARY_FOR_NEXT: <breve riassunto>]' e FERMATI IMMEDIATAMENTE.\n\n"
            "Se il testo non contiene informazioni utili, rispondi SOLO con '[SUMMARY_FOR_NEXT: Nessuna informazione utile]'. Non inventare testo."
    )
)

# --- Classe Principale di Estrazione ---

class ExtractionStep:
    def __init__(self, sitemap_url: str):
        self.site_name = get_site_name(sitemap_url)
        self.input_dir = os.path.join(RAW_DIR, self.site_name)
        self.output_dir = os.path.join(PROCESSED_DIR, self.site_name)
        os.makedirs(self.output_dir, exist_ok=True)
        
        self.chunker = SmartChunker()
        self.context_manager = ContextManager()
    
    def extract_summary_from_output(self, output: str) -> str:
        """
        Estrae il riassunto per il prossimo chunk dall'output del modello.
        Se non trova il tag, genera un riassunto semplice.
        """
        import re
        
        # Cerca il tag SUMMARY_FOR_NEXT
        match = re.search(r'\[SUMMARY_FOR_NEXT:\s*(.*?)\s*\](?:\s*$|\s*\n)', output, re.DOTALL | re.IGNORECASE)
        if match:
            summary = match.group(1).strip()
            # Rimuovi il tag dall'output finale
            clean_output = re.sub(r'\[SUMMARY_FOR_NEXT:.*?\]\s*$', '', output, flags=re.DOTALL | re.IGNORECASE).strip()
            return summary, clean_output
        
        # Fallback: prendi le prime 3 frasi come riassunto
        sentences = output.split('.')[:3]
        fallback_summary = '. '.join(sentences) + '.' if sentences else "Continuazione del documento..."
        
        return fallback_summary[:500], output  # Limita lunghezza
    
    async def process_chunk(self, chunk: Dict, file_path: str, previous_summary: Optional[str] = None) -> ChunkResult:
        """
        Processa un singolo chunk con gestione del contesto.
        """
        prompt = self.chunker.create_chunk_prompt(chunk, previous_summary)
        
        try:
            result = await extractor_agent.run(prompt)
            raw_output = result.output
            
            # Estrai riassunto e output pulito
            summary, clean_output = self.extract_summary_from_output(raw_output)
            
            # Tronca il riassunto se troppo lungo
            if len(summary) > SUMMARY_TOKENS * 4:  # stima caratteri
                summary = summary[:SUMMARY_TOKENS * 4] + "..."
            
            return ChunkResult(
                chunk_index=chunk['index'],
                processed_text=clean_output,
                summary=summary,
                metadata={
                    'is_first': chunk['is_first'],
                    'is_last': chunk['is_last'],
                    'original_position': f"{chunk['start_token']}-{chunk['end_token']}"
                }
            )
            
        except Exception as e:
            print(f"    -> Error on chunk {chunk['index']}: {e}")
            # Fallback: restituisci il testo originale con warning
            return ChunkResult(
                chunk_index=chunk['index'],
                processed_text=f"<!-- PROCESSING ERROR: {e} -->\n{chunk['text'][:500]}...",
                summary="Errore nel processing del chunk precedente",
                metadata={'error': str(e)}
            )
    
    async def process_file(self, filename: str):
        input_path = os.path.join(self.input_dir, filename)
        output_filename = filename.replace(".md", "_cleaned.md")
        output_path = os.path.join(self.output_dir, output_filename)
        
        if os.path.exists(output_path):
            print(f"  [SKIP] {filename} already processed")
            return
        
        print(f"\nProcessing: {filename}")
        
        # Health Check
        is_ready, msg = check_lm_studio_status()
        if not is_ready:
            print(f" -> [ERROR] LM Studio not ready: {msg}")
            await asyncio.sleep(RETRY_DELAY)
            return
        
        try:
            with open(input_path, "r", encoding="utf-8") as f:
                raw_content = f.read()

            if not raw_content.strip():
                print(f" -> [EMPTY] {filename}")
                return

            # Calcola i token
            total_tokens = count_tokens(raw_content)
            print(f"  [INFO] Total tokens: {total_tokens}")

            # Filtro: ignora file troppo piccoli
            if total_tokens < MIN_TOKENS:
                print(f"  [SKIP] {filename} ignored (tokens < {MIN_TOKENS})")
                return

            if total_tokens <= CHUNK_SIZE_TOKENS:
                # File piccolo: processa direttamente (comportamento originale)
                print(f"  [MODE] Single-shot processing")
                safe_content = truncate_content(raw_content, MAX_INPUT_TOKENS)
                result = await extractor_agent.run(f"Input Markdown:\n\n{safe_content}")

                final_output = self._format_output(filename, raw_content, [result.output])

            else:
                # File grande: chunking intelligente
                print(f"  [MODE] Chunked processing ({(total_tokens // CHUNK_SIZE_TOKENS) + 1} chunks)")

                chunks = self.chunker.split_into_chunks(raw_content)
                chunk_results = []
                previous_summary = None

                for i, chunk in enumerate(chunks):
                    print(f"    -> Processing chunk {i+1}/{len(chunks)}...")

                    result = await self.process_chunk(chunk, input_path, previous_summary)
                    chunk_results.append(result)

                    # Aggiorna il riassunto per il prossimo chunk
                    previous_summary = result.summary

                    # Piccola pausa tra chunk per non sovraccaricare LM Studio
                    if not chunk['is_last']:
                        await asyncio.sleep(0.3)

                # Combina i risultati
                final_output = self._combine_chunk_results(filename, raw_content, chunk_results)

            # Salva output
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(final_output)

            print(f"  [DONE] Saved to {output_filename}")
            await asyncio.sleep(0.5)

        except Exception as e:
            print(f" -> [FAILED] {filename}: {str(e)}")
            if "Connection refused" in str(e):
                await asyncio.sleep(10)
    
    def _format_output(self, filename: str, original_content: str, processed_parts: List[str]) -> str:
        """Formatta l'output per file non chunkati"""
        combined = "\n\n---\n\n".join(processed_parts)
        return f"""---
source_file: {filename}
original_length: {len(original_content)}
processing_mode: single-shot
chunks: 1
---

{combined}"""
    
    def _combine_chunk_results(self, filename: str, original_content: str, results: List[ChunkResult]) -> str:
        """
        Combina i risultati dei chunk in un unico documento coerente.
        Rimuove duplicazioni e gestisce i metadati.
        """
        # Rimuovi eventuali duplicazioni nelle sovrapposizioni
        processed_sections = []
        for i, result in enumerate(results):
            text = result.processed_text
            
            # Se non è il primo chunk, rimuovi potenziali ripetizioni dell'header
            if i > 0:
                lines = text.split('\n')
                # Se inizia con lo stesso titolo del precedente, salta le prime righe
                if lines and lines[0].strip() == processed_sections[-1].split('\n')[0].strip():
                    text = '\n'.join(lines[1:]).strip()
            
            processed_sections.append(text)
        
        combined_content = "\n\n".join(processed_sections)
        
        # Genera metadati di mapping
        chunk_map = "\n".join([
            f"  chunk_{r.chunk_index}: tokens {r.metadata.get('original_position', 'N/A')}"
            for r in results
        ])
        
        return f"""---
source_file: {filename}
original_length: {len(original_content)}
processing_mode: chunked
chunks: {len(results)}
chunk_map:
{chunk_map}
---

{combined_content}"""
    
    async def run(self):
        print(f"\n{'='*60}")
        print(f"STEP 2: SMART CLEANING & REWRITING [{self.site_name}]")
        print(f"{'='*60}")
        print(f"Config: chunk_size={CHUNK_SIZE_TOKENS}, overlap={CHUNK_OVERLAP_TOKENS}")
        
        if not os.path.exists(self.input_dir):
            print(f"[ERROR] Directory not found: {self.input_dir}")
            return
        
        files = [f for f in os.listdir(self.input_dir) if f.endswith(".md")]
        files.sort()
        
        if not files:
            print("[WARN] No .md files found.")
            return
        
        print(f"[INFO] Found {len(files)} files to process\n")
        
        for f in files:
            await self.process_file(f)
        
        print(f"\n{'='*60}")
        print(f"Completed processing {len(files)} files")
        print(f"{'='*60}")

# --- Funzioni di utilità originali (mantenute) ---

def count_tokens(text: str) -> int:
    try:
        encoding = tiktoken.get_encoding("cl100k_base")
        return len(encoding.encode(text))
    except Exception:
        return len(text) // 4

def truncate_content(text: str, max_tokens: int) -> str:
    encoding = tiktoken.get_encoding("cl100k_base")
    tokens = encoding.encode(text)
    
    if len(tokens) <= max_tokens:
        return text
    
    print(f"   [TRUNCATE] Input too long ({len(tokens)} tokens). Truncating to {max_tokens}...")
    return encoding.decode(tokens[:max_tokens])

def check_lm_studio_status():
    try:
        resp = requests.get(f"{LM_STUDIO_URL}/models", timeout=2)
        if resp.status_code == 200:
            data = resp.json()
            if not data.get('data'):
                return False, "LM Studio running but NO MODEL LOADED."
            return True, "OK"
        return False, f"Status Code: {resp.status_code}"
    except Exception as e:
        return False, str(e)

# --- Entry point ---
async def main(sitemap_url: str):
    step = ExtractionStep(sitemap_url)
    await step.run()

if __name__ == "__main__":
    # Esempio di utilizzo
    import sys
    sitemap_url = sys.argv[1] if len(sys.argv) > 1 else "https://example.com/sitemap.xml"
    asyncio.run(main(sitemap_url))

--- END OF FILE: steps/step2_extract.py ---
----------------------------------------

--- START OF FILE: steps/step4_retrieve/__init__.py ---

"""
steps/step4_retrieve — Step di retrieval RAG e chatbot interattivo.

Esporta RetrievalStep come punto d'ingresso pubblico, coerentemente
con l'interfaccia degli step precedenti.
"""

from .chatbot import run_chat_loop
from .retriever import Retriever, RetrievedChunk


class RetrievalStep:
    """
    Interfaccia step-compatibile per il chatbot RAG.

    Uso (da main.py):
        step = RetrievalStep(sitemap_url)
        await step.run()
    """

    def __init__(self, sitemap_url: str) -> None:
        self.sitemap_url = sitemap_url

    async def run(self) -> None:
        await run_chat_loop(self.sitemap_url)


__all__ = ["RetrievalStep", "Retriever", "RetrievedChunk"]


--- END OF FILE: steps/step4_retrieve/__init__.py ---
----------------------------------------

--- START OF FILE: steps/step4_retrieve/chatbot.py ---

"""
chatbot.py — Step 4: Chatbot RAG interattivo.

Mantiene la cronologia della conversazione e, per ogni turno:
  1. Recupera i chunk rilevanti da ChromaDB (via Retriever)
  2. Assembla il contesto e la history
  3. Chiama l'LLM locale (LM Studio) per generare la risposta
  4. Stampa le sorgenti usate

Eseguito da RetrievalStep.run() (vedi __init__.py).
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys

from openai import AsyncOpenAI

# Aggiunge la root della pipeline al path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from .retriever import Retriever, RetrievedChunk

logger = logging.getLogger(__name__)

# ── Tipi ──────────────────────────────────────────────────────────────────────
Message = dict[str, str]   # {"role": "...", "content": "..."}

# ── Costanti ──────────────────────────────────────────────────────────────────
EXIT_COMMANDS = frozenset({"quit", "exit", "q", ":q", "esci"})

SEPARATOR = "─" * 60


class RAGChatbot:
    """
    Chatbot conversazionale con Retrieval-Augmented Generation.

    Mantiene la history della sessione e usa il Retriever per arricchire
    ogni domanda con il contesto recuperato dal vector store.
    """

    def __init__(self, sitemap_url: str) -> None:
        self.retriever = Retriever(sitemap_url)
        self._openai   = AsyncOpenAI(
            base_url=config.LM_STUDIO_URL,
            api_key=config.LM_STUDIO_API_KEY,
        )
        self._history: list[Message] = []

    # ──────────────────────────────────────────────────────────────────────────
    # Private helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _build_context(self, chunks: list[RetrievedChunk]) -> str:
        """Assembla i chunk recuperati in un blocco di contesto leggibile dall'LLM."""
        if not chunks:
            return ""
        parts = []
        for i, chunk in enumerate(chunks, 1):
            header = f"[Fonte {i}]"
            if chunk.title:
                header += f" {chunk.title}"
            if chunk.source_url:
                header += f" — {chunk.source_url}"
            parts.append(f"{header}\n{chunk.text.strip()}")
        return "\n\n".join(parts)

    def _build_messages(self, user_query: str, context: str) -> list[Message]:
        """Costruisce la lista di messaggi da inviare all'LLM."""
        messages: list[Message] = [
            {"role": "system", "content": config.RAG_SYSTEM_PROMPT},
        ]

        # Cronologia precedente (senza il system prompt)
        messages.extend(self._history)

        # Messaggio utente arricchito con il contesto
        if context:
            user_content = (
                f"Usa il seguente contesto per rispondere alla domanda.\n\n"
                f"=== CONTESTO ===\n{context}\n=== FINE CONTESTO ===\n\n"
                f"Domanda: {user_query}"
            )
        else:
            user_content = user_query

        messages.append({"role": "user", "content": user_content})
        return messages

    @staticmethod
    def _print_sources(chunks: list[RetrievedChunk]) -> None:
        """Stampa le sorgenti usate per generare la risposta."""
        if not chunks:
            print("\n⚠  Nessun documento rilevante trovato nel vector store.")
            return

        print(f"\n📚 Sorgenti usate ({len(chunks)}):")
        seen_urls: set[str] = set()
        for i, chunk in enumerate(chunks, 1):
            url = chunk.source_url or "URL sconosciuto"
            if url in seen_urls:
                continue
            seen_urls.add(url)
            title = chunk.title or "—"
            score_pct = f"{chunk.score * 100:.1f}%"
            print(f"  {i}. [{score_pct}] {title}")
            print(f"      {url}")

    # ──────────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────────

    async def answer(self, user_query: str) -> str:
        """
        Risponde a una singola domanda mantenendo aggiornata la history.

        Stampa le sorgenti su stdout prima di restituire la risposta.
        """
        # 1. Recupera i chunk rilevanti
        chunks = await self.retriever.retrieve(
            query=user_query,
            top_k=config.RAG_TOP_K,
            score_threshold=config.RAG_SCORE_THRESHOLD,
        )

        # Limita il numero di chunk da passare nel contesto
        ctx_chunks = chunks[: config.RAG_MAX_CTX_CHUNKS]

        # 2. Stampa le sorgenti
        self._print_sources(ctx_chunks)
        print()

        # 3. Assembla i messaggi
        context  = self._build_context(ctx_chunks)
        messages = self._build_messages(user_query, context)

        # 4. Chiama l'LLM
        response = await self._openai.chat.completions.create(
            model=config.MODEL_NAME,
            messages=messages,        # type: ignore[arg-type]
            temperature=config.RAG_TEMPERATURE,
            max_tokens=config.RAG_MAX_TOKENS,
        )

        answer_text = response.choices[0].message.content or ""

        # 5. Aggiorna la history (conserva solo la domanda originale, non quella arricchita)
        self._history.append({"role": "user",      "content": user_query})
        self._history.append({"role": "assistant", "content": answer_text})

        # Tronca la history per non sforare il contesto
        max_turns = config.RAG_MAX_HISTORY_TURNS * 2   # *2 perché ogni turno = 2 messaggi
        if len(self._history) > max_turns:
            self._history = self._history[-max_turns:]

        return answer_text

    def reset_history(self) -> None:
        """Azzera la cronologia della sessione."""
        self._history.clear()
        logger.info("History azzerata.")


# ── Loop interattivo ───────────────────────────────────────────────────────────

async def run_chat_loop(sitemap_url: str) -> None:
    """
    Loop interattivo principale del chatbot RAG.

    Lancia il chatbot su terminale, turno per turno, fino a che l'utente
    digita un comando di uscita o preme Ctrl+C.
    """
    chatbot = RAGChatbot(sitemap_url)

    # Mostra informazioni diagnostiche sul vector store
    info = chatbot.retriever.info()
    if "error" in info:
        print(f"\n❌  {info['error']}")
        return

    print()
    print(SEPARATOR)
    print("🤖  RAG Chatbot")
    print(SEPARATOR)
    print(f"  Sito         : {info['site_name']}")
    print(f"  Collection   : {info['collection']}")
    print(f"  Documenti    : {info['document_count']}")
    print(f"  Modello LLM  : {config.MODEL_NAME}")
    print(f"  Embedding    : {config.EMBEDDING_MODEL}")
    print(f"  Top-K        : {config.RAG_TOP_K}")
    print(SEPARATOR)
    print("  Digita la tua domanda, oppure 'quit' per uscire.")
    print(SEPARATOR)

    turn = 0
    while True:
        print()
        try:
            user_input = input("🧑 Tu: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\n👋  Chatbot terminato.")
            break

        if not user_input:
            continue

        if user_input.lower() in EXIT_COMMANDS:
            print("👋  Chatbot terminato.")
            break

        if user_input.lower() in {"reset", "clear", "/reset"}:
            chatbot.reset_history()
            print("🔄  History azzerata. Puoi iniziare una nuova conversazione.")
            continue

        turn += 1
        print(f"\n{SEPARATOR}")
        print(f"Turno {turn} — recupero dei chunk rilevanti...")

        try:
            answer_text = await chatbot.answer(user_input)
        except Exception as exc:
            logger.exception("Errore durante la generazione della risposta")
            print(f"\n❌  Errore: {exc}")
            continue

        print(f"🤖 Risposta:\n")
        print(answer_text)
        print(f"\n{SEPARATOR}")


--- END OF FILE: steps/step4_retrieve/chatbot.py ---
----------------------------------------

--- START OF FILE: steps/step4_retrieve/retriever.py ---

"""
retriever.py — Step 4: Retrieval dal database vettoriale ChromaDB.

Genera l'embedding della query via LM Studio e recupera i chunk più
rilevanti dalla collection del sito specificato.
"""

from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass, field
from typing import Any

import chromadb
from openai import AsyncOpenAI

# Aggiunge la root della pipeline al path per importare config e utils
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import config
from utils import get_site_name

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    """Un singolo risultato restituito dal retriever."""
    chunk_id: str
    text: str
    score: float          # similarità coseno [0, 1] — più alto = più rilevante
    distance: float       # distanza coseno (1 - score)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def source_url(self) -> str:
        return self.metadata.get("source_url", "")

    @property
    def title(self) -> str:
        return self.metadata.get("title", "")

    @property
    def doc_type(self) -> str:
        return self.metadata.get("doc_type", "")

    @property
    def language(self) -> str:
        return self.metadata.get("language", "")


class Retriever:
    """
    Gestisce la connessione a ChromaDB e il retrieval semantico dei chunk.

    Uso:
        retriever = Retriever(sitemap_url)
        chunks = await retriever.retrieve("Come funziona la raccolta differenziata?")
    """

    def __init__(self, sitemap_url: str) -> None:
        self.site_name      = get_site_name(sitemap_url)
        self.vector_db_path = os.path.join(config.VECTOR_DB_DIR, self.site_name)

        # Client LM Studio per la generazione degli embedding delle query
        self._openai = AsyncOpenAI(
            base_url=config.LM_STUDIO_URL,
            api_key=config.LM_STUDIO_API_KEY,
        )

        # Lazy-init: la collection viene aperta al primo retrieve
        self._collection: chromadb.Collection | None = None

    # ──────────────────────────────────────────────────────────────────────────
    # Private helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _get_collection(self) -> chromadb.Collection:
        """Apre (o restituisce dalla cache) la collection ChromaDB del sito."""
        if self._collection is not None:
            return self._collection

        if not os.path.exists(self.vector_db_path):
            raise FileNotFoundError(
                f"Vector store non trovato in: {self.vector_db_path}\n"
                "Esegui prima gli step 1-3 per indicizzare il sito."
            )

        chroma_client = chromadb.PersistentClient(path=self.vector_db_path)
        collections = chroma_client.list_collections()

        if not collections:
            raise ValueError(
                f"Nessuna collection trovata in: {self.vector_db_path}\n"
                "Esegui prima lo step 3 (embedding) per popolare il vector store."
            )

        # Usa la prima collection disponibile (coerente con come step3 la crea)
        self._collection = chroma_client.get_collection(name=collections[0].name)
        logger.info(
            "Collection '%s' aperta (%d documenti)",
            collections[0].name,
            self._collection.count(),
        )
        return self._collection

    async def _embed_query(self, query: str) -> list[float]:
        """Genera l'embedding della query tramite LM Studio."""
        response = await self._openai.embeddings.create(
            input=[query],
            model=config.EMBEDDING_MODEL,
        )
        return response.data[0].embedding

    # ──────────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────────

    async def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        score_threshold: float | None = None,
        where: dict[str, Any] | None = None,
    ) -> list[RetrievedChunk]:
        """
        Recupera i chunk più rilevanti per la query.

        Args:
            query:            Testo della domanda dell'utente.
            top_k:            Numero massimo di risultati (default: config.RAG_TOP_K).
            score_threshold:  Filtra risultati con score < threshold (default: config.RAG_SCORE_THRESHOLD).
            where:            Filtri opzionali sui metadati ChromaDB
                              (es. {"doc_type": "faq"} o {"language": "it"}).

        Returns:
            Lista di RetrievedChunk ordinata per score decrescente.
        """
        top_k            = top_k            if top_k            is not None else config.RAG_TOP_K
        score_threshold  = score_threshold  if score_threshold  is not None else config.RAG_SCORE_THRESHOLD

        logger.debug("Generazione embedding per la query: %r", query)
        query_embedding = await self._embed_query(query)

        collection = self._get_collection()

        query_kwargs: dict[str, Any] = {
            "query_embeddings": [query_embedding],
            "n_results":        min(top_k, collection.count()) if collection.count() > 0 else top_k,
            "include":          ["documents", "metadatas", "distances"],
        }
        if where:
            query_kwargs["where"] = where

        logger.debug("Esecuzione query ChromaDB (top_k=%d)...", top_k)
        results = collection.query(**query_kwargs)

        chunks: list[RetrievedChunk] = []
        ids       = results.get("ids",       [[]])[0]
        docs      = results.get("documents", [[]])[0]
        metas     = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]

        for chunk_id, doc, meta, dist in zip(ids, docs, metas, distances):
            score = 1.0 - float(dist)   # distanza coseno → similarità
            if score < score_threshold:
                continue
            chunks.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    text=doc,
                    score=score,
                    distance=float(dist),
                    metadata=meta or {},
                )
            )

        logger.info(
            "Retrieval completato: %d/%d chunk sopra la soglia (query=%r)",
            len(chunks), len(ids), query[:60],
        )
        return chunks

    def info(self) -> dict[str, Any]:
        """Restituisce informazioni diagnostiche sul vector store."""
        try:
            col = self._get_collection()
            return {
                "site_name":      self.site_name,
                "vector_db_path": self.vector_db_path,
                "collection":     col.name,
                "document_count": col.count(),
            }
        except (FileNotFoundError, ValueError) as exc:
            return {"error": str(exc)}


--- END OF FILE: steps/step4_retrieve/retriever.py ---
----------------------------------------

--- START OF FILE: steps/step4_retrieve/test_retrieve.py ---

"""
Script di test per il retrieve dal database vettoriale (Chroma).

Si connette a LM Studio per generare l'embedding della query.
"""

import os
import sys
import asyncio
import chromadb
from openai import OpenAI

# Aggiunge root al path per importare config e utils
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))

import config
from utils import get_site_name

# Configurazione
SITE_URL = "https://cagliariportaaporta.it/" 
SITE_NAME = get_site_name(SITE_URL)
CHROMA_PATH = os.path.join(config.VECTOR_DB_DIR, SITE_NAME)

print(f"Puntando al DB in: {CHROMA_PATH}")

def test_query():
    # Inizializza client Chroma moderno
    if not os.path.exists(CHROMA_PATH):
        print(f"[ERROR] Directory non trovata: {CHROMA_PATH}")
        return

    client = chromadb.PersistentClient(path=CHROMA_PATH)
    
    # Recupera la lista dei collection disponibili
    collections = client.list_collections()
    print("Collections disponibili:", [c.name for c in collections])
    
    if not collections:
        print("Nessuna collection trovata nel DB vettoriale.")
        return

    collection = client.get_collection(name=collections[0].name)
    
    ################## QUERY NEL DB ######################
    query_text = "raccolta differenziata cagliari corso vittorio emanuele"
    print(f"\nQuery: '{query_text}'")
    
    # Per interrogare, dobbiamo generare l'embedding della query tramite LM Studio
    print(f"Generazione embedding via LM Studio ({config.LM_STUDIO_URL})...")
    openai_client = OpenAI(base_url=config.LM_STUDIO_URL, api_key=config.LM_STUDIO_API_KEY)
    
    response = openai_client.embeddings.create(
        input=[query_text],
        model=config.EMBEDDING_MODEL
    )
    query_embedding = response.data[0].embedding

    # Esegui la query usando l'embedding generato
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=3,
        include=["documents", "metadatas", "distances"]
    )

    print("\nRisultati della query:")
    for i in range(len(results["ids"][0])):
        doc = results["documents"][0][i]
        meta = results["metadatas"][0][i]
        dist = results["distances"][0][i]
        print(f"\n[{i+1}] Score: {1-dist:.4f} (Dist: {dist:.4f})")
        print(f"ID: {results['ids'][0][i]}")
        print(f"URL: {meta.get('source_url')}")
        print(f"Titolo: {meta.get('title')}")
        print("-" * 20)
        print(f"Content: {doc[:2000]}...")

if __name__ == "__main__":
    test_query()


--- END OF FILE: steps/step4_retrieve/test_retrieve.py ---
----------------------------------------

