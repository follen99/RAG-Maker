# Project Context: step1_crawl

================================================================================
### PROJECT STRUCTURE ###
================================================================================

> Total Size: 20.78 KB | Est. Tokens: ~5,320
📁 step1_crawl/
├── 📄 __init__.py (0.3% | ~15t)
├── 📄 config.py (1.7% | ~89t)
├── 📄 crawler.py (26.1% | ~1.4k t)
├── 📄 discovery.py (32.8% | ~1.7k t)
├── 📄 downloader.py (10.7% | ~572t)
├── 📄 js_scripts.py (14.4% | ~768t)
├── 📄 storage.py (8.4% | ~445t)
└── 📄 utils.py (5.6% | ~300t)


================================================================================
### FILE CONTENTS ###
================================================================================

--- START OF FILE: __init__.py ---

from .crawler import CrawlerStep
__all__ = ["CrawlerStep"]

--- END OF FILE: __init__.py ---
----------------------------------------

--- START OF FILE: config.py ---

"""
steps/step1_crawl/config.py

Re-esporta dal config root le costanti usate dallo step di crawl.
NON definire valori qui: modificare sempre config.py nella root del progetto.
"""

from config import (  # noqa: F401  (re-export)
    RAW_DIR,
    DOWNLOADABLE_EXTENSIONS,
    BFS_MAX_DEPTH,
    BFS_MAX_PAGES,
    CONCURRENT_DOWNLOADS,
    CHUNK_SIZE,
)

--- END OF FILE: config.py ---
----------------------------------------

--- START OF FILE: crawler.py ---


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

--- END OF FILE: crawler.py ---
----------------------------------------

--- START OF FILE: discovery.py ---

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

--- END OF FILE: discovery.py ---
----------------------------------------

--- START OF FILE: downloader.py ---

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

--- END OF FILE: downloader.py ---
----------------------------------------

--- START OF FILE: js_scripts.py ---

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

--- END OF FILE: js_scripts.py ---
----------------------------------------

--- START OF FILE: storage.py ---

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

--- END OF FILE: storage.py ---
----------------------------------------

--- START OF FILE: utils.py ---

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

--- END OF FILE: utils.py ---
----------------------------------------

