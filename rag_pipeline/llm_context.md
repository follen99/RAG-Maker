# Project Context: rag_pipeline

================================================================================
### PROJECT STRUCTURE ###
================================================================================

> Total Size: 43.20 KB | Est. Tokens: ~11,060
📁 rag_pipeline/
├── 📄 config.py (1.5% | ~167t)
├── 📄 main.py (6.7% | ~743t)
├── 📄 requirements.txt (0.2% | ~25t)
├── 📁 steps/ (89.5% | ~9.9k t)
│   ├── 📄 __init__.py
│   ├── 📁 step1_crawl/ (49.0% | ~5.4k t)
│   │   ├── 📄 __init__.py (0.1% | ~15t)
│   │   ├── 📄 config.py (1.7% | ~185t)
│   │   ├── 📄 crawler.py (12.6% | ~1.4k t)
│   │   ├── 📄 discovery.py (15.8% | ~1.7k t)
│   │   ├── 📄 downloader.py (5.2% | ~572t)
│   │   ├── 📄 js_scripts.py (6.9% | ~768t)
│   │   ├── 📄 storage.py (4.0% | ~445t)
│   │   └── 📄 utils.py (2.7% | ~300t)
│   └── 📄 step2_extract.py (40.6% | ~4.5k t)
└── 📄 utils.py (2.0% | ~224t)


================================================================================
### FILE CONTENTS ###
================================================================================

--- START OF FILE: config.py ---

import os

# Base directory per i dati
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

# Struttura cartelle pipeline
RAW_DIR = os.path.join(DATA_DIR, "raw")
PROCESSED_DIR = os.path.join(DATA_DIR, "processed")

# Configurazione LM Studio (Locale)
LM_STUDIO_URL = "http://127.0.0.1:1234/v1"
LM_STUDIO_API_KEY = "lm-studio"
MODEL_NAME = "Qwn/qwen_qwen3.5-0.8b" 

# Configurazione Limiti LLM
CTX_WINDOW = 15000          # Limite fisico del modello caricato
MAX_INPUT_TOKENS = 9000    # Circa la meta' del contesto per lasciare spazio a output e carry-over
RETRY_DELAY = 5            # Secondi di attesa se il server crasha

--- END OF FILE: config.py ---
----------------------------------------

--- START OF FILE: main.py ---

import argparse
import asyncio
import sys
from steps.step1_crawl import CrawlerStep
from steps.step2_extract import ExtractionStep

# Mappa dei siti conosciuti
KNOWN_SITES = {
    "pydantic-ai":           "https://ai.pydantic.dev/sitemap.xml",
    "fastapi":               "https://fastapi.tiangolo.com/sitemap.xml",
    "cagliari-porta-a-porta": "https://cagliariportaaporta.it/wp-sitemap.xml",
}

async def main():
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
        default="1,2",
        help="Step da eseguire, separati da virgola (default: '1,2')\n"
             "  1 = crawl\n"
             "  2 = extraction",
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
        help="Profondità massima per la ricerca BFS se manca la sitemap (default: 3)",
    )

    args = parser.parse_args()

    # Risoluzione URL
    sitemap_url = KNOWN_SITES.get(args.site, args.site)
    if not sitemap_url.startswith("http"):
        print(f"[ERROR] URL non valido: {sitemap_url}")
        sys.exit(1)

    steps_to_run  = [s.strip() for s in args.steps.split(",")]
    download_files = not args.no_files

    print(f"Site       : {sitemap_url}")
    print(f"Steps      : {steps_to_run}")
    print(f"Downloads  : {'disabled (--no-files)' if not download_files else 'enabled'}")
    print(f"Force      : {args.force}")
    if args.test_url:
        print(f"Test URL   : {args.test_url}")
    print()

    # ── Step 1: Crawl ─────────────────────────────────────────────────────────
    if "1" in steps_to_run:
        crawler = CrawlerStep(sitemap_url, download_files=download_files)
        await crawler.run(test_url=args.test_url, force_recrawl=args.force, max_depth=args.max_depth)

    # ── Step 2: Extraction ────────────────────────────────────────────────────
    if "2" in steps_to_run:
        extractor = ExtractionStep(sitemap_url)
        await extractor.run()


if __name__ == "__main__":
    asyncio.run(main())

--- END OF FILE: main.py ---
----------------------------------------

--- START OF FILE: requirements.txt ---

openai
crawl4ai
pydantic_ai
requests
pydantic
asyncio
typing
fake-useragent
tiktoken
ExtractionStep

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

--- START OF FILE: steps/step1_crawl/__init__.py ---

from .crawler import CrawlerStep
__all__ = ["CrawlerStep"]

--- END OF FILE: steps/step1_crawl/__init__.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/config.py ---

import os
import logging

# Configurazione Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

# Costanti di directory (Adattalo in base al tuo file utils/config originale)
RAW_DIR = os.getenv("RAW_DIR", "data/raw")

# Estensioni file da scaricare
DOWNLOADABLE_EXTENSIONS = ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.csv')

# Parametri BFS
BFS_MAX_DEPTH = 1        # Profondità massima per la ricerca BFS
BFS_MAX_PAGES = 100     # Numero massimo di pagine da scoprire tramite BFS
CONCURRENT_DOWNLOADS = 5 # Numero di worker paralleli per i download

# Parametri Crawl4AI
CHUNK_SIZE = 10          # Numero di URL da processare in batch

--- END OF FILE: steps/step1_crawl/config.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/crawler.py ---


import asyncio
import logging
from typing import Optional
from urllib.parse import urlparse # Importante per parsare HTTP/HTTPS

from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode, MemoryAdaptiveDispatcher, RateLimiter, DefaultMarkdownGenerator

from .config import CHUNK_SIZE, DOWNLOADABLE_EXTENSIONS
from .utils import get_site_name, canonicalize_url # Qui viene importato get_site_name
from .js_scripts import CRAWLER_JS_CODE
from .storage import StorageManager
from .downloader import AsyncDownloader
from .discovery import URLDiscoverer

logger = logging.getLogger(__name__)

class CrawlerStep:
    def __init__(self, sitemap_url: str, download_files: bool = True):
        self.sitemap_url = sitemap_url
        self.download_files = download_files
        self.site_name = get_site_name(sitemap_url)
        
        scheme = urlparse(sitemap_url).scheme or "https"
        self.base_url = f"{scheme}://{urlparse(sitemap_url).netloc}"
        
        self.storage = StorageManager(self.site_name, download_files)
        self.discoverer = URLDiscoverer(self.base_url, self.sitemap_url, self.storage)
        self.downloader = AsyncDownloader(self.base_url, self.storage.downloads_dir) if download_files else None
        
        self.fixed_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

    async def run(self, test_url: Optional[str] = None, force_recrawl: bool = False, max_depth: int = None):
        if max_depth is not None:
            import steps.step1_crawl.config as cfg
            cfg.BFS_MAX_DEPTH = max_depth

        urls = []
        if test_url:
            logger.info(f"Modalità TEST su singolo URL: {test_url}")
            urls = [canonicalize_url(test_url)]
        else:
            # SCOPERTA IBRIDA
            sitemap_urls = await self.discoverer.get_urls_from_sitemap()
            urls.extend(sitemap_urls)
            
            # Se la sitemap ha poche pagine (spesso incomplete su WP), lanciamo ANCHE il BFS
            if len(sitemap_urls) < 50:
                logger.info(f"Sitemap povera ({len(sitemap_urls)} URL). Avvio integrazione BFS...")
                bfs_urls = await self.discoverer.crawl_links_bfs(self.base_url)
                urls.extend(bfs_urls)

        if not urls:
            logger.error("Nessun URL trovato. Abort.")
            return

        urls = list(dict.fromkeys(canonicalize_url(u) for u in urls)) # Deduplicazione
        
        if force_recrawl:
            pending = urls
        else:
            pending = [u for u in urls if not self.storage.is_page_saved(u)]
        
        logger.info(f"Totale URL unici: {len(urls)} | Da scansionare: {len(pending)}")
        if not pending:
            return

        if self.download_files:
            await self.downloader.start()

        browser_config = BrowserConfig(
            headless=True,
            user_agent=self.fixed_ua,
            extra_args=["--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage"]
        )

        crawl_config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            page_timeout=25000,  # ABBASSATO DA 60s a 25s: Se non carica in 25s, passiamo oltre!
            excluded_tags=['nav', 'footer', 'header', 'aside', 'form', 'button', 'script', 'style', 'noscript', 'iframe', 'svg'],
            remove_overlay_elements=True,
            markdown_generator=DefaultMarkdownGenerator(options={"ignore_links": True, "ignore_images": True}),
            magic=True,
            simulate_user=True,
            delay_before_return_html=1.5, # Abbassato per velocizzare
            js_code=CRAWLER_JS_CODE,
        )

        # Permette più sessioni in parallelo se il PC ha memoria
        dispatcher = MemoryAdaptiveDispatcher(
            memory_threshold_percent=85.0,
            max_session_permit=5, # AUMENTATO per andare più veloce
            rate_limiter=RateLimiter(base_delay=(0.5, 1.5), max_retries=2)
        )

        async with AsyncWebCrawler(config=browser_config) as crawler:
            for i in range(0, len(pending), CHUNK_SIZE):
                batch = pending[i:i + CHUNK_SIZE]
                logger.info(f"Processing Batch {i//CHUNK_SIZE + 1}/{(len(pending)//CHUNK_SIZE)+1} ({len(batch)} URLs)")
                
                try:
                    results = await crawler.arun_many(urls=batch, config=crawl_config, dispatcher=dispatcher)
                except Exception as e:
                    logger.error(f"Errore critico nel batch: {e}")
                    continue

                for result in results:
                    if result.success and result.markdown and result.markdown.raw_markdown.strip():
                        self.storage.save_markdown(result.url, result.markdown.raw_markdown)
                        
                        if self.download_files and hasattr(result, 'links') and isinstance(result.links, dict):
                            all_links = result.links.get("internal", []) + result.links.get("external", [])
                            for link in all_links:
                                href = link.get("href", "")
                                if href.lower().endswith(DOWNLOADABLE_EXTENSIONS):
                                    self.downloader.enqueue(href)
                    else:
                        logger.warning(f"Skip {result.url} (Timeout o Errore)")

        if self.download_files:
            await self.downloader.stop()

        logger.info("Crawl completato con successo.")

--- END OF FILE: steps/step1_crawl/crawler.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/discovery.py ---

import asyncio
import aiohttp
import logging
import re
from typing import List, Set
from urllib.parse import urljoin, urlparse
from collections import deque
from .utils import canonicalize_url
from .config import BFS_MAX_DEPTH, BFS_MAX_PAGES
from .storage import StorageManager

logger = logging.getLogger(__name__)

class URLDiscoverer:
    def __init__(self, base_url: str, sitemap_url: str, storage: StorageManager):
        self.base_url = base_url
        self.sitemap_url = sitemap_url
        self.storage = storage

    def _get_headers(self) -> dict:
        """Simula un browser reale per evitare blocchi 403/406 da Cloudflare o Wordfence."""
        return {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "it-IT,it;q=0.9,en-US;q=0.8,en;q=0.7",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
        }

    async def fetch_text(self, session: aiohttp.ClientSession, url: str) -> str:
        try:
            # Aggiunto ssl=False per bypassare problemi di certificati su siti vecchi
            async with session.get(url, timeout=15, ssl=False) as response:
                if response.status in (200, 301, 302):
                    return await response.text()
                else:
                    logger.debug(f"Fetch ignorato per {url} - Status: {response.status}")
        except Exception as e:
            logger.debug(f"Fetch fallito per {url}: {e}")
        return ""

    async def get_urls_from_sitemap(self) -> List[str]:
        collected: Set[str] = set()
        
        # Inizializza la sessione con gli header anti-bot
        async with aiohttp.ClientSession(headers=self._get_headers()) as session:
            # 1. Controlla robots.txt
            robots_txt = await self.fetch_text(session, f"{self.base_url}/robots.txt")
            sitemaps = [
                line.split(':', 1)[1].strip() 
                for line in robots_txt.splitlines() 
                if line.strip().lower().startswith('sitemap:')
            ]
            
            # Se robots non ha sitemap, prova i percorsi standard
            if not sitemaps:
                sitemaps = [
                    self.sitemap_url, 
                    f"{self.base_url}/sitemap.xml", 
                    f"{self.base_url}/sitemap_index.xml",
                    f"{self.base_url}/wp-sitemap.xml" # Aggiunto wp-sitemap
                ]

            for sm in set(sitemaps):
                await self._parse_sitemap_recursive(session, sm, collected)

        return list(collected)

    async def _parse_sitemap_recursive(self, session: aiohttp.ClientSession, url: str, collected: Set[str], depth: int = 0):
        if depth > 4: return
        
        xml_content = await self.fetch_text(session, url)
        if not xml_content: return

        # Usiamo le Regex al posto di ElementTree per ignorare i namespace e parser errors.
        # Estraiamo tutti i tag <loc>...</loc>
        locs = re.findall(r'<loc>\s*(.*?)\s*</loc>', xml_content, re.IGNORECASE)
        
        if locs:
            logger.info(f"Sitemap {url} letta. Trovati {len(locs)} nodi.")

        skip_ext = ('.jpg', '.jpeg', '.png', '.gif', '.pdf', '.json', '.xml', '.css', '.js', '.webp')

        for loc_url in locs:
            # Se è un'altra sitemap (es. wp-sitemap-posts-page-1.xml), fai ricorsione
            if loc_url.lower().endswith('.xml'):
                await self._parse_sitemap_recursive(session, loc_url, collected, depth + 1)
            else:
                # Se è una pagina normale, aggiungila
                if not loc_url.lower().endswith(skip_ext):
                    collected.add(canonicalize_url(loc_url))

    async def crawl_links_bfs(self, start_url: str) -> List[str]:
        """BFS asincrono con profondità e ripresa da stato precedente."""
        logger.info(f"[BFS] Avvio da {start_url} (Max Depth: {BFS_MAX_DEPTH})")
        base_netloc = urlparse(start_url).netloc
        
        state = self.storage.load_bfs_state()
        if state:
            logger.info("[BFS] Ripresa dallo stato precedente (resumability).")
            bfs_queue = deque(state["queue"])
            visited = set(state["visited"])
        else:
            bfs_queue = deque([(canonicalize_url(start_url), 0)])
            visited = set()

        async with aiohttp.ClientSession(headers=self._get_headers()) as session:
            robots = await self.fetch_text(session, f"{self.base_url}/robots.txt")
            disallowed = {
                line.split(':', 1)[1].strip() 
                for line in robots.splitlines() 
                if line.strip().lower().startswith('disallow:') and line.split(':', 1)[1].strip()
            }

            while bfs_queue and len(visited) < BFS_MAX_PAGES:
                url, depth = bfs_queue.popleft()
                if url in visited: continue
                
                # Controllo base robots.txt
                if any(url.startswith(self.base_url + d) for d in disallowed if d != '/'): continue

                visited.add(url)
                
                if len(visited) % 50 == 0:
                    self.storage.save_bfs_state(list(bfs_queue), visited)

                if depth >= BFS_MAX_DEPTH:
                    continue

                html = await self.fetch_text(session, url)
                if not html: continue

                # Regex migliorata: cattura sia href="/relativi" che href="https://assoluti"
                for href in set(re.findall(r'href=["\']([^"\']+)["\']', html)):
                    # Rimuove ancore e pulisce
                    href = href.split('#')[0].strip()
                    if not href or href.startswith(('mailto:', 'tel:', 'javascript:')):
                        continue
                        
                    absolute = urljoin(url, href)
                    parsed = urlparse(absolute)
                    
                    # Salta link esterni
                    if parsed.netloc != base_netloc or parsed.scheme not in ('http', 'https'): 
                        continue
                    
                    # Salta file multimediali per non inquinare la coda BFS
                    if absolute.lower().endswith(('.jpg', '.png', '.pdf', '.zip', '.mp4')):
                        continue
                    
                    canon = canonicalize_url(absolute)
                    if canon not in visited:
                        bfs_queue.append((canon, depth + 1))
                
                # Cortesia verso il server (previene ban da rate-limit)
                await asyncio.sleep(0.3) 

        self.storage.clear_bfs_state()
        logger.info(f"[BFS] Ricerca terminata. Trovati {len(visited)} URL unici.")
        return list(visited)

--- END OF FILE: steps/step1_crawl/discovery.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/downloader.py ---

import os
import asyncio
import aiohttp
import logging
from urllib.parse import urljoin, urlparse
from .config import CONCURRENT_DOWNLOADS

logger = logging.getLogger(__name__)

class AsyncDownloader:
    def __init__(self, base_url: str, downloads_dir: str):
        self.base_url = base_url
        self.downloads_dir = downloads_dir
        self.queue = asyncio.Queue()
        self.workers = []
        self._session = None

    async def start(self):
        self._session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False))
        # Spawna N worker paralleli per scaricare file
        for _ in range(CONCURRENT_DOWNLOADS):
            task = asyncio.create_task(self._worker())
            self.workers.append(task)

    async def _worker(self):
        while True:
            file_url = await self.queue.get()
            try:
                await self._download_file(file_url)
            except Exception as e:
                logger.error(f"Errore download {file_url}: {e}")
            finally:
                self.queue.task_done()

    async def _download_file(self, file_url: str):
        full_url = urljoin(self.base_url, file_url)
        filename = os.path.basename(urlparse(full_url).path)
        if not filename:
            return

        filepath = os.path.join(self.downloads_dir, filename)
        if os.path.exists(filepath):
            logger.debug(f"File già presente, skip: {filename}")
            return

        logger.info(f"[DOWNLOAD] ↓ {filename}")
        async with self._session.get(full_url, timeout=60) as response:
            if response.status == 200:
                with open(filepath, 'wb') as f:
                    async for chunk in response.content.iter_chunked(8192):
                        f.write(chunk)
                logger.info(f"[DOWNLOAD] ✓ Completato: {filename}")
            else:
                logger.warning(f"[DOWNLOAD] ✗ Errore {response.status} per {filename}")

    def enqueue(self, file_url: str):
        self.queue.put_nowait(file_url)

    async def stop(self):
        # Attende che la coda sia vuota
        await self.queue.join()
        # Cancella i worker
        for w in self.workers:
            w.cancel()
        if self._session:
            await self._session.close()

--- END OF FILE: steps/step1_crawl/downloader.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/js_scripts.py ---

CRAWLER_JS_CODE = """
await (async () => {
    const sleep = ms => new Promise(r => setTimeout(r, ms));

    // ── 1. INFINITE SCROLL (Freno a mano: max 3 scroll) ─────────────────────
    await new Promise(resolve => {
        if (document.readyState === 'complete') { resolve(); return; }
        window.addEventListener('load', resolve, { once: true });
        setTimeout(resolve, 3000);  // safety cap ridotto
    });

    let lastHeight = 0;
    for (let i = 0; i < 3; i++) { // RIDOTTO DA 15 a 3
        window.scrollTo(0, document.body.scrollHeight);
        await sleep(300);
        const newHeight = document.body.scrollHeight;
        if (newHeight === lastHeight) break;
        lastHeight = newHeight;
    }
    window.scrollTo(0, 0);

    // ── 2. PAGINATED TABLES (Freno a mano: max 5 pagine) ────────────────────
    const paginatedTables = new Set();
    document.querySelectorAll('table.ninja_footable, .dataTables_wrapper table, table.dataTable').forEach(t => paginatedTables.add(t));

    for (const table of paginatedTables) {
        const tbody = table.querySelector('tbody');
        if (!tbody) continue;

        let pageCount = 0;
        // RIDOTTO DA 500 a 5 per evitare loop infiniti su slider/caroselli
        for (let page = 0; page < 5; page++) { 
            let nextBtn = table.querySelector('.paginate_button.next:not(.disabled), .pagination .next:not(.disabled)');
            if (!nextBtn) break;
            
            nextBtn.click();
            await sleep(500);
            pageCount++;
        }
    }

    // ── 3. EXPAND COLLAPSED SECTIONS ────────────────────────────────────────
    const expandSelectors = [
        'button[aria-expanded="false"]',
        '.accordion-button.collapsed',
        '[data-bs-toggle="collapse"]',
        'summary'
    ];

    for (const sel of expandSelectors) {
        document.querySelectorAll(sel).forEach(trigger => {
            try {
                const skipParent = trigger.closest('nav, [id*="cookie"], [id*="chat"]');
                if (skipParent) return;

                if (trigger.tagName === 'SUMMARY') {
                    trigger.parentElement.setAttribute('open', '');
                } else {
                    trigger.click();
                }
            } catch (_) {}
        });
    }
    await sleep(300);

    // ── 4. REMOVE UI NOISE ──────────────────────────────────────────────────
    const noiseSelectors = [
        'nav', 'footer', 'header', 'aside', 'form',
        '[role="navigation"]', '[role="banner"]', '[type="submit"]',
        '[id*="cookie"]', '[class*="cookie"]', '[id*="chat"]',
        '[class*="share"]', '[class*="social"]'
    ];
    noiseSelectors.forEach(sel => {
        document.querySelectorAll(sel).forEach(el => el.remove());
    });
})();
"""

--- END OF FILE: steps/step1_crawl/js_scripts.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/storage.py ---

import os
import json
import hashlib
from typing import Dict, Any, List, Set, Tuple
from .config import RAW_DIR
from .utils import url_to_filename

class StorageManager:
    def __init__(self, site_name: str, download_files: bool):
        self.site_name = site_name
        self.output_dir = os.path.join(RAW_DIR, self.site_name)
        self.downloads_dir = os.path.join(self.output_dir, "downloads")
        self.state_file = os.path.join(self.output_dir, "bfs_state.json")
        
        os.makedirs(self.output_dir, exist_ok=True)
        if download_files:
            os.makedirs(self.downloads_dir, exist_ok=True)

    def is_page_saved(self, url: str) -> bool:
        filename = url_to_filename(url) + ".md"
        return os.path.exists(os.path.join(self.output_dir, filename))

    def save_markdown(self, url: str, content: str):
        content_hash = hashlib.md5(content.encode()).hexdigest()
        filename = url_to_filename(url) + ".md"
        filepath = os.path.join(self.output_dir, filename)

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(f"---\nurl: {url}\nhash: {content_hash}\n---\n\n")
            f.write(content)

    # --- Resumability per il BFS ---
    def save_bfs_state(self, queue: List[Tuple[str, int]], visited: Set[str]):
        state = {
            "queue": queue,
            "visited": list(visited)
        }
        with open(self.state_file, "w") as f:
            json.dump(state, f)

    def load_bfs_state(self) -> Dict[str, Any]:
        if os.path.exists(self.state_file):
            with open(self.state_file, "r") as f:
                return json.load(f)
        return None

    def clear_bfs_state(self):
        if os.path.exists(self.state_file):
            os.remove(self.state_file)

--- END OF FILE: steps/step1_crawl/storage.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl/utils.py ---

# utils.py
# Utility functions for step1_crawl

def normalize_url(url):
    return url.strip().lower()

import re
from urllib.parse import urlparse, urlunparse, urlencode, parse_qs, urldefrag

def get_site_name(url: str) -> str:
    netloc = urlparse(url).netloc.replace("www.", "")
    return netloc.replace(":", "_") # Converte localhost:8000 in localhost_8000

def url_to_filename(url: str) -> str:
    # Sanitizzazione semplice dell'URL per renderlo un nome file valido
    clean = re.sub(r'[^a-zA-Z0-9]', '_', url)
    return clean[:150] # Limite lunghezza nome file

def canonicalize_url(url: str) -> str:
    """Rimuove frammenti, normalizza host e rimuove parametri di tracciamento."""
    url, _ = urldefrag(url)
    p = urlparse(url)
    
    TRACKING_PARAMS = {'utm_source', 'utm_medium', 'utm_campaign', 'utm_term',
                       'utm_content', 'fbclid', 'gclid', 'ref', 'source'}
    
    qs = {k: v for k, v in parse_qs(p.query).items() if k not in TRACKING_PARAMS}
    query = urlencode({k: v[0] for k, v in qs.items()}, quote_via=lambda s, *_: s)
    path = p.path.rstrip('/') or '/'
    
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, p.params, query, ''))

--- END OF FILE: steps/step1_crawl/utils.py ---
----------------------------------------

