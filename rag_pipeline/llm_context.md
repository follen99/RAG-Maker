# Project Context: rag_pipeline

================================================================================
### PROJECT STRUCTURE ###
================================================================================

> Total Size: 9.88 KB | Est. Tokens: ~2,529
📁 rag_pipeline/
├── 📄 config.py (5.3% | ~133t)
├── 📄 main.py (12.4% | ~313t)
├── 📄 requirements.txt (0.6% | ~15t)
├── 📁 steps/ (75.7% | ~1.9k t)
│   ├── 📄 __init__.py
│   ├── 📄 step1_crawl.py (37.5% | ~949t)
│   └── 📄 step2_extract.py (38.2% | ~966t)
└── 📄 utils.py (6.1% | ~154t)


================================================================================
### FILE CONTENTS ###
================================================================================

--- START OF FILE: config.py ---

import os

# Base directory per i dati
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

# Struttura cartelle pipeline
RAW_DIR = os.path.join(DATA_DIR, "01_raw_markdown")
PROCESSED_DIR = os.path.join(DATA_DIR, "02_structured_json")

# Configurazione LM Studio (Locale)
# Assicurati di caricare Qwen/Qwen2.5-... in LM Studio
LM_STUDIO_URL = "http://127.0.0.1:1234/v1"
LM_STUDIO_API_KEY = "lm-studio" # Placeholder
MODEL_NAME = "Qwen/Qwen3.5-0.8B" # ID del modello caricato in LM Studio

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
    "pydantic-ai": "https://ai.pydantic.dev/sitemap.xml",
    "fastapi": "https://fastapi.tiangolo.com/sitemap.xml",
    "cagliari-porta-a-porta": "https://cagliariportaaporta.it/wp-sitemap.xml",
}

async def main():
    parser = argparse.ArgumentParser(description="Pipeline RAG modulare")
    parser.add_argument("site", help="Nome del sito (es. pydantic-ai) o URL della sitemap")
    parser.add_argument("--steps", default="1,2", help="Step da eseguire (es. '1' o '1,2' o '2')")
    
    args = parser.parse_args()

    # Risoluzione URL
    sitemap_url = KNOWN_SITES.get(args.site, args.site)
    if not sitemap_url.startswith("http"):
        print(f"URL non valido: {sitemap_url}")
        sys.exit(1)

    steps_to_run = args.steps.split(",")

    # --- Step 1: Scaricamento ---
    if "1" in steps_to_run:
        crawler = CrawlerStep(sitemap_url)
        await crawler.run()

    # --- Step 2: Estrazione ---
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

--- END OF FILE: requirements.txt ---
----------------------------------------

--- START OF FILE: utils.py ---

import re
from urllib.parse import urlparse

def url_to_filename(url: str) -> str:
    """Converte un URL in un nome file sicuro."""
    parsed = urlparse(url)
    path = parsed.path.strip("/")
    if not path:
        path = "index"
    # Sostituisce i separatori path con underscore
    name = path.replace("/", "_")
    # Rimuove caratteri non sicuri
    name = re.sub(r'[^\w\-.]', '_', name)
    return name

def get_site_name(url: str) -> str:
    """Estrae il nome del sito (hostname) per creare sottocartelle."""
    hostname = urlparse(url).hostname or "unknown"
    return re.sub(r'^www\.', '', hostname)

--- END OF FILE: utils.py ---
----------------------------------------

--- START OF FILE: steps/__init__.py ---



--- END OF FILE: steps/__init__.py ---
----------------------------------------

--- START OF FILE: steps/step1_crawl.py ---

import os
import asyncio
import requests
from xml.etree import ElementTree
from typing import List
from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode, MemoryAdaptiveDispatcher, RateLimiter
from utils import url_to_filename, get_site_name
from config import RAW_DIR

class CrawlerStep:
    def __init__(self, sitemap_url: str):
        self.sitemap_url = sitemap_url
        self.site_name = get_site_name(sitemap_url)
        self.output_dir = os.path.join(RAW_DIR, self.site_name)
        os.makedirs(self.output_dir, exist_ok=True)

    def get_urls_from_sitemap(self) -> List[str]:
        # (Logica identica al tuo script originale per parsing sitemap)
        namespace = {'ns': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
        try:
            print(f"Fetching sitemap: {self.sitemap_url}")
            response = requests.get(self.sitemap_url, timeout=15)
            response.raise_for_status()
            root = ElementTree.fromstring(response.content)
            # Gestione sitemap index o urlset semplice
            sub_sitemaps = root.findall('.//ns:sitemap/ns:loc', namespace)
            if sub_sitemaps:
                urls = []
                for loc in sub_sitemaps:
                    # Semplificazione ricorsiva (in produzione meglio fare una classe dedicata)
                    # Qui assumiamo sitemap piatte per brevità o aggiungi la logica ricorsiva
                    pass 
                return [] # Placeholder per brevità, usa la tua logica originale
            
            urls = [loc.text for loc in root.findall('.//ns:url/ns:loc', namespace)]
            return list(set(urls)) # Deduplica
        except Exception as e:
            print(f"Error fetching sitemap: {e}")
            return []

    async def run(self):
        urls = self.get_urls_from_sitemap()
        if not urls:
            print("No URLs found.")
            return

        # Filtro URLs già scaricati (IDEMPOTENZA)
        pending_urls = []
        for url in urls:
            filename = url_to_filename(url) + ".md"
            if not os.path.exists(os.path.join(self.output_dir, filename)):
                pending_urls.append(url)
        
        print(f"Found {len(urls)} total URLs. {len(pending_urls)} new to crawl.")
        
        if not pending_urls:
            return

        browser_config = BrowserConfig(headless=True, extra_args=["--disable-gpu", "--no-sandbox"])
        crawl_config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            page_timeout=30000,   # 30s max per page
            mean_delay=1.0,       # ~1s between requests per session
        )
        dispatcher = MemoryAdaptiveDispatcher(
            memory_threshold_percent=80.0,
            max_session_permit=3,  # low concurrency to avoid browser context crashes
            rate_limiter=RateLimiter(base_delay=(1.0, 2.0), max_retries=3),
        )

        async with AsyncWebCrawler(config=browser_config) as crawler:
            results = await crawler.arun_many(urls=pending_urls, config=crawl_config, dispatcher=dispatcher)
            for result in results:
                if result.success:
                    filename = url_to_filename(result.url) + ".md"
                    filepath = os.path.join(self.output_dir, filename)
                    
                    # Salva Raw Markdown
                    content = result.markdown.raw_markdown if result.markdown else ""
                    with open(filepath, "w", encoding="utf-8") as f:
                        f.write(f"---\nurl: {result.url}\n---\n\n") # Salviamo l'URL nell'header
                        f.write(content)
                    print(f"[CRAWL] Saved: {filename}")
                else:
                    print(f"[ERROR] Failed: {result.url}")

--- END OF FILE: steps/step1_crawl.py ---
----------------------------------------

--- START OF FILE: steps/step2_extract.py ---

import os
import asyncio
from typing import List
from pydantic import BaseModel, Field

from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from config import RAW_DIR, PROCESSED_DIR, LM_STUDIO_URL, LM_STUDIO_API_KEY, MODEL_NAME
from utils import get_site_name

# --- 1. Definizione del Modello Dati (Output Strutturato) ---
class RagDocument(BaseModel):
    title: str = Field(description="The main title of the page")
    summary: str = Field(description="A concise summary (3-4 sentences) of the content")
    keywords: List[str] = Field(description="List of 5-10 relevant technical keywords")
    clean_content: str = Field(description="The main content in Markdown, stripped of navigation/footer")

# --- 2. Configurazione Client e Modello ---

# OpenAIProvider gestisce la connessione al server locale (LM Studio)
model = OpenAIChatModel(
    model_name=MODEL_NAME,
    provider=OpenAIProvider(
        base_url=LM_STUDIO_URL,
        api_key=LM_STUDIO_API_KEY,
    )
)

# Creazione dell'Agente
extractor_agent = Agent(
    model,
    output_type=RagDocument,
    system_prompt=(
        "You are an expert content extractor. "
        "Analyze the provided raw markdown and extract the structured data requested. "
        "Ignore navigation menus, footers, and sidebars."
    )
)

# --- 3. Logica dello Step ---
class ExtractionStep:
    def __init__(self, sitemap_url: str):
        self.site_name = get_site_name(sitemap_url)
        self.input_dir = os.path.join(RAW_DIR, self.site_name)
        self.output_dir = os.path.join(PROCESSED_DIR, self.site_name)
        os.makedirs(self.output_dir, exist_ok=True)

    async def process_file(self, filename: str):
        input_path = os.path.join(self.input_dir, filename)
        output_filename = filename.replace(".md", ".json")
        output_path = os.path.join(self.output_dir, output_filename)

        # Skip se il file esiste già (idempotenza)
        if os.path.exists(output_path):
            return

        print(f"Processing: {filename}...")
        
        try:
            with open(input_path, "r", encoding="utf-8") as f:
                raw_content = f.read()

            if not raw_content.strip():
                print(f" -> Skipping empty file: {filename}")
                return

            # Tronchiamo il contenuto se eccessivo per il modello locale
            # Qwen 0.5B/1.5B ha contesti limitati, 15k char è una stima sicura per iniziare
            truncated_content = raw_content[:15000]

            # Eseguiamo l'agente
            result = await extractor_agent.run(f"Extract data from:\n\n{truncated_content}")
            
            # Salviamo il risultato strutturato
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(result.output.model_dump_json(indent=2))
            
            print(f" -> Done: {output_filename}")
            
        except Exception as e:
            # Se fallisce, logghiamo l'errore ma non fermiamo l'intera pipeline
            print(f" -> Failed {filename}: {e}")

    async def run(self):
        print(f"\n--- STEP 2: EXTRACTION [{self.site_name}] ---")
        
        if not os.path.exists(self.input_dir):
            print(f"Directory not found: {self.input_dir}")
            print("Run Step 1 (crawling) first.")
            return

        files = [f for f in os.listdir(self.input_dir) if f.endswith(".md")]
        files.sort() # Ordine alfabetico per coerenza
        
        if not files:
            print("No .md files found to process.")
            return

        print(f"Found {len(files)} raw files. Starting extraction with local model...")

        # Elaborazione sequenziale (per non sovraccaricare la GPU locale)
        for f in files:
            await self.process_file(f)

--- END OF FILE: steps/step2_extract.py ---
----------------------------------------

