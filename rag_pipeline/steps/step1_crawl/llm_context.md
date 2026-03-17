# Project Context: step1_crawl

================================================================================
### PROJECT STRUCTURE ###
================================================================================

> Total Size: 41.72 KB | Est. Tokens: ~10,681
📁 step1_crawl/
├── 📄 __init__.py (0.1% | ~15t)
├── 📄 config.py (0.8% | ~89t)
├── 📄 crawler.py (29.8% | ~3.2k t)
├── 📄 discovery.py (31.9% | ~3.4k t)
├── 📄 downloader.py (5.4% | ~572t)
├── 📄 js_scripts.py (25.0% | ~2.7k t)
├── 📄 storage.py (4.2% | ~445t)
└── 📄 utils.py (2.8% | ~300t)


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

import asyncio
import logging
from typing import Optional, List
from urllib.parse import urlparse

from crawl4ai import (
    AsyncWebCrawler,
    BrowserConfig,
    CrawlerRunConfig,
    CacheMode,
    MemoryAdaptiveDispatcher,
    RateLimiter,
    DefaultMarkdownGenerator,
)

from .config import CHUNK_SIZE, DOWNLOADABLE_EXTENSIONS
from .utils import get_site_name, canonicalize_url
from .js_scripts import CRAWLER_JS_CODE
from .storage import StorageManager
from .downloader import AsyncDownloader
from .discovery import URLDiscoverer

logger = logging.getLogger(__name__)

# Soglia minima di contenuto utile (caratteri). Sotto questa soglia
# la pagina viene considerata "povera" e viene ritentata senza JS
_MIN_CONTENT_CHARS = 200

# Soglia URL sitemap sotto cui avviamo anche il BFS in integrazione
_SITEMAP_MIN_URLS = 50


class CrawlerStep:
    def __init__(self, sitemap_url: str, download_files: bool = True):
        self.sitemap_url = sitemap_url
        self.download_files = download_files
        self.site_name = get_site_name(sitemap_url)

        parsed = urlparse(sitemap_url)
        scheme = parsed.scheme or "https"
        self.base_url = f"{scheme}://{parsed.netloc}"

        self.storage = StorageManager(self.site_name, download_files)
        self.discoverer = URLDiscoverer(self.base_url, self.sitemap_url, self.storage)
        self.downloader = (
            AsyncDownloader(self.base_url, self.storage.downloads_dir)
            if download_files
            else None
        )

        self._ua = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Configurazioni crawler (una "pesante" con JS, una leggera senza)
    # ──────────────────────────────────────────────────────────────────────────

    def _browser_config(self) -> BrowserConfig:
        return BrowserConfig(
            headless=True,
            user_agent=self._ua,
            viewport_width=1280,
            viewport_height=800,
            extra_args=[
                "--disable-gpu",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-blink-features=AutomationControlled",  # anti-bot
                "--lang=it-IT,it",
            ],
        )

    def _crawl_config_full(self) -> CrawlerRunConfig:
        """Configurazione completa: JS injection + attesa dinamica."""
        return CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            page_timeout=35000,
            # Non escludiamo header/nav qui perché il JS li usa per espandere menu;
            # la rimozione avviene DENTRO il JS stesso (step 7)
            excluded_tags=['script', 'style', 'noscript', 'iframe', 'svg', 'form'],
            remove_overlay_elements=True,
            markdown_generator=DefaultMarkdownGenerator(
                options={
                    "ignore_links": False,   # mantieni link per il downloader
                    "ignore_images": True,
                    "body_width": 0,         # nessun wrap artificiale delle righe
                }
            ),
            magic=True,
            simulate_user=True,
            delay_before_return_html=2.0,
            js_code=CRAWLER_JS_CODE,
        )

    def _crawl_config_lite(self) -> CrawlerRunConfig:
        """Configurazione leggera: senza JS injection, per siti statici o fallback."""
        return CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            page_timeout=25000,
            excluded_tags=['script', 'style', 'noscript', 'iframe', 'svg', 'form'],
            remove_overlay_elements=True,
            markdown_generator=DefaultMarkdownGenerator(
                options={
                    "ignore_links": False,
                    "ignore_images": True,
                    "body_width": 0,
                }
            ),
            magic=True,
            simulate_user=True,
            delay_before_return_html=1.0,
        )

    def _dispatcher(self) -> MemoryAdaptiveDispatcher:
        return MemoryAdaptiveDispatcher(
            memory_threshold_percent=85.0,
            max_session_permit=6,
            rate_limiter=RateLimiter(
                base_delay=(0.5, 1.5),
                max_retries=3,
            ),
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Entry point
    # ──────────────────────────────────────────────────────────────────────────

    async def run(
        self,
        test_url: Optional[str] = None,
        force_recrawl: bool = False,
        max_depth: int = None,
    ):
        if max_depth is not None:
            import steps.step1_crawl.config as cfg
            cfg.BFS_MAX_DEPTH = max_depth

        # ── Scoperta URL ──────────────────────────────────────────────────────
        urls: List[str] = []

        if test_url:
            logger.info(f"[CRAWL] Modalità TEST su singolo URL: {test_url}")
            urls = [canonicalize_url(test_url)]
        else:
            sitemap_urls = await self.discoverer.get_urls_from_sitemap()
            urls.extend(sitemap_urls)

            if len(sitemap_urls) < _SITEMAP_MIN_URLS:
                logger.info(
                    f"[CRAWL] Sitemap povera ({len(sitemap_urls)} URL). "
                    f"Avvio integrazione BFS..."
                )
                bfs_urls = await self.discoverer.crawl_links_bfs(self.base_url)
                urls.extend(bfs_urls)

        if not urls:
            logger.error("[CRAWL] Nessun URL trovato. Abort.")
            return

        # Deduplicazione e ordinamento (pagine radice prima)
        urls = sorted(
            dict.fromkeys(canonicalize_url(u) for u in urls),
            key=lambda u: u.count("/"),
        )

        pending = urls if force_recrawl else [
            u for u in urls if not self.storage.is_page_saved(u)
        ]

        logger.info(
            f"[CRAWL] Totale URL unici: {len(urls)} | "
            f"Da scansionare: {len(pending)}"
        )
        if not pending:
            logger.info("[CRAWL] Tutto già scansionato.")
            return

        # ── Avvia downloader file ─────────────────────────────────────────────
        if self.download_files:
            await self.downloader.start()

        # ── Crawl principale ──────────────────────────────────────────────────
        browser_cfg = self._browser_config()
        config_full = self._crawl_config_full()
        config_lite = self._crawl_config_lite()
        dispatcher = self._dispatcher()

        failed_urls: List[str] = []   # URL falliti → retry con config lite
        poor_content: List[str] = []  # Contenuto troppo scarso → retry lite

        async with AsyncWebCrawler(config=browser_cfg) as crawler:
            # ── Fase 1: crawl con JS injection ───────────────────────────────
            for i in range(0, len(pending), CHUNK_SIZE):
                batch = pending[i : i + CHUNK_SIZE]
                batch_num = i // CHUNK_SIZE + 1
                total_batches = (len(pending) - 1) // CHUNK_SIZE + 1
                logger.info(
                    f"[CRAWL] Batch {batch_num}/{total_batches} "
                    f"({len(batch)} URL) — JS injection"
                )

                try:
                    results = await crawler.arun_many(
                        urls=batch, config=config_full, dispatcher=dispatcher
                    )
                except Exception as e:
                    logger.error(f"[CRAWL] Errore critico nel batch {batch_num}: {e}")
                    failed_urls.extend(batch)
                    continue

                for result in results:
                    if result.success and result.markdown:
                        md = result.markdown.raw_markdown.strip()
                        if len(md) >= _MIN_CONTENT_CHARS:
                            self._save_result(result)
                        else:
                            logger.debug(
                                f"[CRAWL] Contenuto scarso ({len(md)} chars) → retry: {result.url}"
                            )
                            poor_content.append(result.url)
                    else:
                        reason = getattr(result, 'error_message', 'N/A')
                        logger.warning(f"[CRAWL] Fallito: {result.url} — {reason}")
                        failed_urls.append(result.url)

            # ── Fase 2: retry URL falliti/poveri con config lite ──────────────
            retry_urls = list(dict.fromkeys(failed_urls + poor_content))
            if retry_urls:
                logger.info(
                    f"[CRAWL] Retry (config lite) su {len(retry_urls)} URL..."
                )
                for i in range(0, len(retry_urls), CHUNK_SIZE):
                    batch = retry_urls[i : i + CHUNK_SIZE]
                    try:
                        results = await crawler.arun_many(
                            urls=batch, config=config_lite, dispatcher=dispatcher
                        )
                    except Exception as e:
                        logger.error(f"[CRAWL] Errore nel retry batch: {e}")
                        continue

                    for result in results:
                        if result.success and result.markdown:
                            md = result.markdown.raw_markdown.strip()
                            if md:
                                self._save_result(result)
                            else:
                                logger.warning(f"[CRAWL] Contenuto vuoto anche nel retry: {result.url}")
                        else:
                            logger.warning(f"[CRAWL] Fallito anche nel retry: {result.url}")

        # ── Stop downloader ───────────────────────────────────────────────────
        if self.download_files:
            await self.downloader.stop()

        logger.info("[CRAWL] ✓ Crawl completato con successo.")

    # ──────────────────────────────────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _save_result(self, result):
        """Salva markdown ed eventualmente accoda file scaricabili."""
        self.storage.save_markdown(result.url, result.markdown.raw_markdown)

        if self.download_files and hasattr(result, "links") and isinstance(result.links, dict):
            all_links = result.links.get("internal", []) + result.links.get("external", [])
            for link in all_links:
                href = link.get("href", "")
                if href.lower().endswith(DOWNLOADABLE_EXTENSIONS):
                    self.downloader.enqueue(href)

--- END OF FILE: crawler.py ---
----------------------------------------

--- START OF FILE: discovery.py ---

"""
steps/step1_crawl/discovery.py

Scoperta URL tramite:
  1. Sitemap XML (con supporto sitemap-index, gzip, news/video sitemap)
  2. BFS asincrono su link HTML statici (fallback o integrazione)
  3. Heuristica: se nessuna sitemap trovata, parte direttamente dal BFS
"""

import asyncio
import gzip
import aiohttp
import logging
import re
from io import BytesIO
from typing import List, Set
from urllib.parse import urljoin, urlparse
from collections import deque

from .utils import canonicalize_url
from .config import BFS_MAX_DEPTH, BFS_MAX_PAGES
from .storage import StorageManager

logger = logging.getLogger(__name__)

# Estensioni da escludere dalla coda BFS (non sono pagine HTML)
_MEDIA_EXT = (
    '.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg', '.ico',
    '.pdf', '.zip', '.gz', '.tar', '.rar',
    '.mp4', '.mp3', '.avi', '.mov', '.wmv', '.flv', '.webm',
    '.woff', '.woff2', '.ttf', '.eot',
    '.css', '.js', '.map',
    '.json', '.xml',
)

# Percorsi di sitemap standard da provare (in ordine di priorità)
_SITEMAP_CANDIDATES = [
    "/sitemap.xml",
    "/sitemap_index.xml",
    "/wp-sitemap.xml",          # WordPress 5.5+
    "/sitemap-index.xml",
    "/sitemaps/sitemap.xml",
    "/sitemap/sitemap.xml",
    "/news-sitemap.xml",
    "/product-sitemap.xml",
    "/page-sitemap.xml",
    "/post-sitemap.xml",
]


class URLDiscoverer:
    def __init__(self, base_url: str, sitemap_url: str, storage: StorageManager):
        self.base_url = base_url.rstrip("/")
        self.sitemap_url = sitemap_url
        self.storage = storage

    # ──────────────────────────────────────────────────────────────────────────
    # HTTP helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _get_headers(self) -> dict:
        return {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;"
                "q=0.9,image/avif,image/webp,*/*;q=0.8"
            ),
            "Accept-Language": "it-IT,it;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
        }

    async def _fetch(self, session: aiohttp.ClientSession, url: str, timeout: int = 20) -> str:
        """Fetch robusto. aiohttp gestisce gzip/deflate automaticamente.
        Per URL .gz (sitemap compresse) decomprime manualmente i byte grezzi."""
        try:
            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=timeout),
                ssl=False,
                allow_redirects=True,
                max_redirects=5,
            ) as resp:
                if resp.status >= 400:
                    logger.debug(f"[FETCH] {resp.status} -> {url}")
                    return ""
                # Sitemap compressa: leggi bytes e decomprimi manualmente
                if url.endswith(".gz"):
                    raw = await resp.read()
                    try:
                        raw = gzip.decompress(raw)
                    except Exception:
                        pass
                    for enc in ("utf-8", "latin-1"):
                        try:
                            return raw.decode(enc)
                        except UnicodeDecodeError:
                            continue
                    return raw.decode("utf-8", errors="replace")
                # Caso normale: aiohttp decodifica automaticamente (gzip, deflate, br)
                return await resp.text(errors="replace")
        except asyncio.TimeoutError:
            logger.debug(f"[FETCH] Timeout -> {url}")
        except Exception as e:
            logger.debug(f"[FETCH] Errore -> {url}: {e}")
        return ""

    async def _head_exists(self, session: aiohttp.ClientSession, url: str) -> bool:
        """Verifica rapida se un URL esiste (HEAD request)."""
        try:
            async with session.head(
                url,
                timeout=aiohttp.ClientTimeout(total=8),
                ssl=False,
                allow_redirects=True,
            ) as resp:
                return resp.status < 400
        except Exception:
            return False

    # ──────────────────────────────────────────────────────────────────────────
    # Sitemap discovery
    # ──────────────────────────────────────────────────────────────────────────

    async def get_urls_from_sitemap(self) -> List[str]:
        """
        Prova a raccogliere URL da sitemap XML.
        Ordine:
          1. robots.txt (Sitemap: direttiva)
          2. URL di sitemap passato esplicitamente
          3. Percorsi standard (_SITEMAP_CANDIDATES)
        Ritorna lista vuota se nessuna sitemap trovata/valida.
        """
        collected: Set[str] = set()
        tried: Set[str] = set()

        connector = aiohttp.TCPConnector(limit=10, ssl=False)
        async with aiohttp.ClientSession(
            headers=self._get_headers(), connector=connector
        ) as session:

            sitemap_seeds: List[str] = []

            # 1. robots.txt
            robots_txt = await self._fetch(session, f"{self.base_url}/robots.txt")
            if robots_txt:
                for line in robots_txt.splitlines():
                    if line.strip().lower().startswith("sitemap:"):
                        sm = line.split(":", 1)[1].strip()
                        if sm:
                            sitemap_seeds.append(sm)

            # 2. URL esplicito
            if self.sitemap_url not in sitemap_seeds:
                sitemap_seeds.append(self.sitemap_url)

            # 3. Candidati standard (solo quelli non già inclusi)
            for path in _SITEMAP_CANDIDATES:
                candidate = self.base_url + path
                if candidate not in sitemap_seeds:
                    sitemap_seeds.append(candidate)

            seen_seeds: Set[str] = set()  # solo per deduplicare i seeds
            for sm in sitemap_seeds:
                if sm in seen_seeds:
                    continue
                seen_seeds.add(sm)
                logger.debug(f"[SITEMAP] Provo: {sm}")
                before = len(collected)
                visited: Set[str] = set()  # anti-loop per questa sitemap
                await self._parse_sitemap_recursive(session, sm, collected, visited)
                after = len(collected)
                if after > before:
                    logger.info(f"[SITEMAP] +{after-before} URL da {sm}")

        logger.info(f"[SITEMAP] Totale URL raccolti: {len(collected)}")
        return list(collected)

    async def _parse_sitemap_recursive(
        self,
        session: aiohttp.ClientSession,
        url: str,
        collected: Set[str],
        tried: Set[str],
        depth: int = 0,
    ):
        if depth > 5 or url in tried:
            return
        tried.add(url)

        content = await self._fetch(session, url)
        if not content:
            logger.debug(f"[SITEMAP] Fetch vuoto o fallito per: {url}")
            return
        logger.debug(f"[SITEMAP] Fetch OK per {url} ({len(content)} chars)")

        # Regex tollerante ai namespace (xmlns, xsi, ecc.) - stessa dell'originale
        locs = re.findall(r'<loc>\s*(.*?)\s*</loc>', content, re.IGNORECASE)

        if locs:
            logger.info(f'Sitemap {url} letta. Trovati {len(locs)} nodi.')
        else:
            # Potrebbe essere una sitemap HTML (rara, ma esiste)
            locs = re.findall(r'href=["\'](https?://[^"\']+)["\']', content)
            if locs:
                logger.info(f'Sitemap HTML {url} letta. Trovati {len(locs)} link.')
            else:
                logger.debug(f'Nessun URL trovato in: {url} (primi 200 char: {content[:200]!r})')

        for loc in locs:
            loc = loc.strip()
            if not loc:
                continue
            # Sitemap index o sub-sitemap
            if loc.lower().endswith(('.xml', '.xml.gz')):
                await self._parse_sitemap_recursive(session, loc, collected, tried, depth + 1)
            else:
                if not loc.lower().endswith(_MEDIA_EXT):
                    collected.add(canonicalize_url(loc))

    # ──────────────────────────────────────────────────────────────────────────
    # BFS discovery
    # ──────────────────────────────────────────────────────────────────────────

    async def crawl_links_bfs(self, start_url: str) -> List[str]:
        """
        BFS asincrono con:
        - Rispetto robots.txt (Disallow)
        - Ripresa da stato precedente (resumability)
        - Concorrenza controllata (semaforo)
        - Deduplicazione robusta
        """
        logger.info(f"[BFS] Avvio da {start_url} (Max depth: {BFS_MAX_DEPTH}, Max pages: {BFS_MAX_PAGES})")
        base_netloc = urlparse(start_url).netloc

        # Carica stato precedente se disponibile
        state = self.storage.load_bfs_state()
        if state:
            logger.info("[BFS] Ripresa dallo stato precedente.")
            bfs_queue: deque = deque(tuple(item) for item in state["queue"])
            visited: Set[str] = set(state["visited"])
        else:
            bfs_queue = deque([(canonicalize_url(start_url), 0)])
            visited: Set[str] = set()

        connector = aiohttp.TCPConnector(limit=15, ssl=False)
        async with aiohttp.ClientSession(
            headers=self._get_headers(), connector=connector
        ) as session:

            # Leggi robots.txt per i path disallowed
            disallowed: Set[str] = set()
            robots = await self._fetch(session, f"{self.base_url}/robots.txt")
            if robots:
                for line in robots.splitlines():
                    line = line.strip()
                    if line.lower().startswith("disallow:"):
                        path = line.split(":", 1)[1].strip()
                        if path and path != "/":
                            disallowed.add(path)

            sem = asyncio.Semaphore(8)  # Max 8 fetch HTML paralleli

            async def fetch_links(url: str) -> List[str]:
                async with sem:
                    html = await self._fetch(session, url, timeout=15)
                if not html:
                    return []
                links = []
                # Cattura href e src (per es. lazy-loaded)
                for href in re.findall(r'(?:href|src)=["\']((?:https?://|/)[^"\'#\s]+)["\']', html):
                    href = href.split('#')[0].strip()
                    if not href or href.startswith(('mailto:', 'tel:', 'javascript:', 'data:')):
                        continue
                    absolute = urljoin(url, href)
                    parsed = urlparse(absolute)
                    if parsed.netloc != base_netloc:
                        continue
                    if parsed.scheme not in ('http', 'https'):
                        continue
                    if absolute.lower().endswith(_MEDIA_EXT):
                        continue
                    links.append(canonicalize_url(absolute))
                return links

            while bfs_queue and len(visited) < BFS_MAX_PAGES:
                # Processa un batch di URL alla volta (concorrenza)
                batch_size = min(8, len(bfs_queue))
                batch = []
                for _ in range(batch_size):
                    if not bfs_queue:
                        break
                    url, depth = bfs_queue.popleft()
                    if url in visited:
                        continue
                    if any(url.startswith(self.base_url + d) for d in disallowed):
                        continue
                    visited.add(url)
                    if depth < BFS_MAX_DEPTH:
                        batch.append((url, depth))

                if not batch:
                    continue

                # Fetch parallelo
                results = await asyncio.gather(*[fetch_links(u) for u, _ in batch])

                for (url, depth), new_links in zip(batch, results):
                    for link in new_links:
                        if link not in visited:
                            bfs_queue.append((link, depth + 1))

                # Salva stato ogni 50 URL visitati
                if len(visited) % 50 == 0:
                    self.storage.save_bfs_state(list(bfs_queue), visited)

                # Piccola pausa per non martellare il server
                await asyncio.sleep(0.2)

        self.storage.clear_bfs_state()
        logger.info(f"[BFS] Completato. URL unici trovati: {len(visited)}")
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

"""
steps/step1_crawl/js_scripts.py

Script JS iniettato da crawl4ai in ogni pagina prima della cattura.
Obiettivo: massimizzare il contenuto visibile espandendo menu, accordion,
tab, lazy-load, infinite scroll, ecc., rimanendo il più veloce possibile.
"""

CRAWLER_JS_CODE = """
await (async () => {
    const sleep = ms => new Promise(r => setTimeout(r, ms));

    // ── 0. ATTENDI IL DOM ────────────────────────────────────────────────────
    await new Promise(resolve => {
        if (document.readyState === 'complete') { resolve(); return; }
        window.addEventListener('load', resolve, { once: true });
        setTimeout(resolve, 4000);
    });

    // ── 1. INFINITE SCROLL (max 5 scroll, early-exit se altezza stabile) ────
    let lastHeight = 0;
    for (let i = 0; i < 5; i++) {
        window.scrollTo(0, document.body.scrollHeight);
        await sleep(400);
        const h = document.body.scrollHeight;
        if (h === lastHeight) break;
        lastHeight = h;
    }
    window.scrollTo(0, 0);

    // ── 2. EXPAND COLLAPSED SECTIONS ────────────────────────────────────────
    // Selettori generici che coprono Bootstrap, Foundation, Tailwind,
    // Material UI, custom accordion, <details>/<summary>, submenu nav, ecc.
    const EXPAND_SELECTORS = [
        // WAI-ARIA collapsed
        '[aria-expanded="false"]',
        // Bootstrap 4/5
        '.accordion-button.collapsed',
        '[data-bs-toggle="collapse"]',
        '[data-toggle="collapse"]',
        // Tabs (seleziona solo quelle non attive)
        '[role="tab"]:not([aria-selected="true"])',
        '[data-bs-toggle="tab"]',
        '[data-toggle="tab"]',
        // Details/Summary HTML nativo
        'details:not([open]) > summary',
        // Generici "show more / leggi di più"
        '[class*="show-more"]',
        '[class*="read-more"]',
        '[class*="expand"]',
        // Submenu nav items con figli nascosti
        'nav li.has-children > a',
        'nav li.menu-item-has-children > a',
        '.nav-item.dropdown > .nav-link',
        // Materialize / Foundation
        '.collapsible-header',
        '[data-accordion-item]',
    ];

    // Helper: salta elementi che NON vogliamo aprire (cookie banner, chat, ecc.)
    const shouldSkip = el => !!el.closest(
        '[id*="cookie"], [class*="cookie"], [id*="chat"], [class*="chat-widget"], ' +
        '[id*="gdpr"], [class*="gdpr"], [id*="popup"], [class*="popup"]'
    );

    // Prima passata: tutti i trigger visibili (non cookie/chat)
    for (const sel of EXPAND_SELECTORS) {
        document.querySelectorAll(sel).forEach(trigger => {
            try {
                if (shouldSkip(trigger)) return;
                if (trigger.tagName === 'SUMMARY') {
                    // Apre il <details> direttamente senza click (più affidabile)
                    trigger.parentElement.setAttribute('open', '');
                } else {
                    trigger.click();
                }
            } catch (_) {}
        });
    }
    await sleep(500);

    // Seconda passata: alcuni framework animano l'apertura,
    // riapri quelli che risultano ancora chiusi
    document.querySelectorAll('[aria-expanded="false"]').forEach(trigger => {
        try {
            if (shouldSkip(trigger)) return;
            trigger.click();
        } catch (_) {}
    });
    await sleep(300);

    // ── 3. LAZY-LOAD IMMAGINI / CONTENUTI (Intersection Observer trick) ──────
    // Forza il trigger degli IntersectionObserver scorrendo l'intera pagina
    const totalHeight = document.body.scrollHeight;
    const step = Math.max(300, Math.floor(totalHeight / 10));
    for (let pos = 0; pos <= totalHeight; pos += step) {
        window.scrollTo(0, pos);
        await sleep(80);
    }
    window.scrollTo(0, 0);
    await sleep(300);

    // ── 4. PAGINATED TABLES ───────────────────────────────────────────────────

    // 4a. FooTable / NinjaTable (AJAX pagination) ─────────────────────────────
    // FooTable carica le righe via AJAX: ogni click su "next" sostituisce il
    // contenuto del <tbody> con le righe della pagina successiva. Quindi alla
    // fine del giro dei click, nel DOM c'è SOLO l'ultima pagina visitata.
    //
    // Strategia: per ogni pagina visitata, copiamo le righe in una <table>
    // sostitutiva che accumuliamo fuori dal DOM. Alla fine sostituiamo il
    // <tbody> originale con tutte le righe raccolte e rimuoviamo la UI di
    // paginazione, così il markdown generator vede una tabella piatta completa.
    for (const table of document.querySelectorAll('table.ninja_footable, table.foo-table, table.footable')) {
        const tbody = table.querySelector('tbody');
        const tfoot = table.querySelector('tfoot');
        if (!tbody || !tfoot) continue;

        // Verifica che ci sia davvero paginazione attiva
        const firstNext = tfoot.querySelector('li[data-page="next"]:not(.disabled)');
        if (!firstNext) continue; // tabella a pagina unica, niente da fare

        const allRows = []; // accumulatore righe di tutte le pagine

        const MAX_PAGES = 200; // sicurezza anti-loop
        for (let page = 0; page < MAX_PAGES; page++) {
            // Cattura le righe della pagina corrente (quelle visibili nel tbody)
            tbody.querySelectorAll('tr[data-row_id]').forEach(row => {
                allRows.push(row.cloneNode(true));
            });

            // Controlla se esiste un "next" non disabilitato
            const nextLi = tfoot.querySelector('li[data-page="next"]:not(.disabled)');
            if (!nextLi) break; // siamo all'ultima pagina, usciamo

            const nextLink = nextLi.querySelector('a.footable-page-link');
            if (!nextLink) break;

            nextLink.click();
            await sleep(400); // attende il re-render AJAX di FooTable
        }

        // Sostituisce il tbody con tutte le righe accumulate
        tbody.innerHTML = '';
        allRows.forEach(row => tbody.appendChild(row));

        // Rimuove la UI di paginazione per non inquinare il markdown
        tfoot.remove();
    }

    // 4b. DataTables ──────────────────────────────────────────────────────────
    document.querySelectorAll('.dataTables_wrapper table, table.dataTable').forEach(async table => {
        const wrapper = table.closest('.dataTables_wrapper') || table.parentElement;
        const MAX_PAGES = 50;
        for (let page = 0; page < MAX_PAGES; page++) {
            const nextBtn = wrapper.querySelector(
                '.paginate_button.next:not(.disabled):not([disabled])'
            );
            if (!nextBtn) break;
            nextBtn.click();
            await sleep(400);
        }
    });

    // 4c. Paginazione generica (aria-label / data-page) ───────────────────────
    // Cattura altri sistemi di paginazione personalizzati che usano convenzioni
    // standard (es. [data-page="next"], [aria-label="Next page"])
    const genericNextSelectors = [
        '[data-paginate] [data-page="next"]:not(.disabled)',
        '[aria-label="Next page"]:not([disabled]):not(.disabled)',
        '[aria-label="next"]:not([disabled]):not(.disabled)',
        'button[class*="next"]:not([disabled]):not(.disabled)',
    ];
    // Per evitare di ri-cliccare tabelle già gestite sopra, operiamo solo su
    // elementi NON figli di tabelle già processate
    const alreadyHandled = new Set(
        [...document.querySelectorAll('table.ninja_footable, table.foo-table, table.footable, .dataTables_wrapper')]
    );
    for (const sel of genericNextSelectors) {
        const MAX_PAGES = 30;
        for (let page = 0; page < MAX_PAGES; page++) {
            const btn = [...document.querySelectorAll(sel)].find(
                el => ![...alreadyHandled].some(handled => handled.contains(el))
            );
            if (!btn) break;
            btn.click();
            await sleep(400);
        }
    }

    // ── 5. CARICAMENTO CONTENUTI "LOAD MORE" ────────────────────────────────
    // Alcuni siti hanno un pulsante "Carica altri" che non è paginazione
    const LOAD_MORE_SELECTORS = [
        '[class*="load-more"]',
        '[class*="loadmore"]',
        '[id*="load-more"]',
        'button[class*="more"]',
    ];
    for (const sel of LOAD_MORE_SELECTORS) {
        const btn = document.querySelector(sel);
        if (btn && !shouldSkip(btn)) {
            // Max 3 click per evitare loop
            for (let i = 0; i < 3; i++) {
                btn.click();
                await sleep(600);
            }
        }
    }

    // ── 6. TABS: ATTIVA OGNI TAB E ATTENDI IL RENDER ─────────────────────────
    // Clicca ogni tab non attiva in sequenza per assicurarsi che il
    // contenuto di ciascuna sia nel DOM prima della cattura
    const tabLists = document.querySelectorAll('[role="tablist"]');
    for (const tabList of tabLists) {
        const tabs = tabList.querySelectorAll('[role="tab"]');
        for (const tab of tabs) {
            if (shouldSkip(tab)) continue;
            try {
                tab.click();
                await sleep(300);
            } catch (_) {}
        }
    }

    // ── 7. RIMUOVI RUMORE UI ─────────────────────────────────────────────────
    // ATTENZIONE: rimuoviamo DOPO aver espanso tutto per non interferire
    // con accordion / menu che usano header/nav come trigger
    const NOISE_SELECTORS = [
        'nav[role="navigation"]',
        'footer',
        '[role="banner"]',
        '[type="submit"]',
        '[id*="cookie"]', '[class*="cookie"]',
        '[id*="chat"]',   '[class*="chat-widget"]',
        '[class*="share-bar"]',
        '[class*="social-share"]',
        '.wp-block-social-links',
        'iframe[src*="ads"]',
        'iframe[src*="doubleclick"]',
    ];
    NOISE_SELECTORS.forEach(sel => {
        document.querySelectorAll(sel).forEach(el => {
            try { el.remove(); } catch (_) {}
        });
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

