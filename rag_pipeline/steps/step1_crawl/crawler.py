"""
steps/step1_crawl/crawler.py

Config identica allo script minimale che funziona:
  - word_count_threshold=0
  - excluded_tags=[]
  - remove_overlay_elements=False
  - wait_for_timeout=5000
  - only_text=False

Unica aggiunta: js_code per espandere contenuti dinamici (accordion, tab,
lazy-load, tabelle paginate). Il JS viene iniettato dopo il caricamento e
non interferisce con il parsing HTML/markdown.
"""

import logging
import os
from typing import Optional, List
from urllib.parse import urlparse

from crawl4ai import (
    AsyncWebCrawler,
    BrowserConfig,
    CrawlerRunConfig,
    CacheMode,
    MemoryAdaptiveDispatcher,
    RateLimiter,
)

from .config import CHUNK_SIZE, DOWNLOADABLE_EXTENSIONS
from .utils import get_site_name, canonicalize_url
from .js_scripts import CRAWLER_JS_CODE
from .storage import StorageManager
from .downloader import AsyncDownloader
from .discovery import URLDiscoverer

logger = logging.getLogger(__name__)

_MIN_CONTENT_CHARS = 50
_SITEMAP_MIN_URLS  = 50


class CrawlerStep:
    def __init__(
        self,
        sitemap_url: str,
        download_files: bool = True,
        bfs_start_url: Optional[str] = None,
    ):
        self.sitemap_url    = sitemap_url
        self.bfs_start_url  = bfs_start_url
        self.download_files = download_files
        self.site_name      = get_site_name(sitemap_url)

        parsed = urlparse(sitemap_url)
        self.base_url = f"{parsed.scheme or 'https'}://{parsed.netloc}"

        self.storage    = StorageManager(self.site_name, download_files)
        self.discoverer = URLDiscoverer(self.base_url, self.sitemap_url, self.storage)
        self.downloader = (
            AsyncDownloader(self.base_url, self.storage.downloads_dir)
            if download_files else None
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Config — identica allo script minimale + js_code
    # ──────────────────────────────────────────────────────────────────────────

    def _browser_config(self) -> BrowserConfig:
        return BrowserConfig(headless=True, verbose=False)

    def _run_config(self) -> CrawlerRunConfig:
        return CrawlerRunConfig(
            word_count_threshold=0,
            excluded_tags=[],
            remove_overlay_elements=False,
            page_timeout=30000,
            wait_for_timeout=5000,
            only_text=False,
            js_code=CRAWLER_JS_CODE,
            cache_mode=CacheMode.BYPASS,
        )

    def _dispatcher(self) -> MemoryAdaptiveDispatcher:
        return MemoryAdaptiveDispatcher(
            memory_threshold_percent=85.0,
            max_session_permit=6,
            rate_limiter=RateLimiter(base_delay=(0.5, 1.5), max_retries=2),
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Entry point
    # ──────────────────────────────────────────────────────────────────────────

    async def run(
        self,
        test_url: Optional[str] = None,
        force_recrawl: bool = False,
        max_depth: Optional[int] = None,
    ):
        if max_depth is not None:
            import steps.step1_crawl.config as cfg
            cfg.BFS_MAX_DEPTH = max_depth

        # ── Scoperta URL ──────────────────────────────────────────────────────
        urls: List[str] = []

        if test_url:
            logger.info(f"[CRAWL] Singolo URL: {test_url}")
            urls = [canonicalize_url(test_url)]

        elif self.bfs_start_url:
            logger.info(f"[CRAWL] BFS da: {self.bfs_start_url}")
            urls = await self.discoverer.crawl_links_bfs(self.bfs_start_url)

        else:
            urls = await self.discoverer.get_urls_from_sitemap()
            if len(urls) < _SITEMAP_MIN_URLS:
                logger.info(f"[CRAWL] Sitemap povera ({len(urls)} URL) → BFS...")
                urls += await self.discoverer.crawl_links_bfs(self.base_url)

        if not urls:
            logger.error("[CRAWL] Nessun URL trovato. Abort.")
            return

        urls = sorted(
            dict.fromkeys(canonicalize_url(u) for u in urls),
            key=lambda u: u.count("/"),
        )
        pending = urls if force_recrawl else [
            u for u in urls if not self.storage.is_page_saved(u)
        ]

        logger.info(f"[CRAWL] {len(urls)} URL totali | {len(pending)} da scansionare")
        if not pending:
            logger.info("[CRAWL] Tutto già scansionato.")
            return

        if self.download_files:
            await self.downloader.start()

        run_cfg = self._run_config()
        disp    = self._dispatcher()

        async with AsyncWebCrawler(config=self._browser_config()) as crawler:
            for i in range(0, len(pending), CHUNK_SIZE):
                batch = pending[i : i + CHUNK_SIZE]
                n     = i // CHUNK_SIZE + 1
                tot   = (len(pending) - 1) // CHUNK_SIZE + 1
                logger.info(f"[CRAWL] Batch {n}/{tot} ({len(batch)} URL)")

                try:
                    results = await crawler.arun_many(
                        urls=batch, config=run_cfg, dispatcher=disp
                    )
                except Exception as e:
                    logger.error(f"[CRAWL] Errore batch {n}: {e}")
                    continue

                for result in results:
                    if not result.success:
                        logger.warning(
                            f"[CRAWL] Fallito: {result.url} — "
                            f"{getattr(result, 'error_message', 'N/A')}"
                        )
                        continue

                    md = str(result.markdown or "").strip()
                    logger.info(
                        f"[CRAWL] html={len(result.html or ''):>7}c  "
                        f"md={len(md):>6}c  {result.url}"
                    )

                    if len(md) >= _MIN_CONTENT_CHARS:
                        self._save(result, md)
                    else:
                        logger.warning(f"[CRAWL] Markdown vuoto ({len(md)}c): {result.url}")

                    if os.environ.get("DEBUG_CRAWL") == "1":
                        self._dump_debug(result, md)

        if self.download_files:
            await self.downloader.stop()

        logger.info("[CRAWL] Completato.")

    # ──────────────────────────────────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _save(self, result, markdown: str):
        self.storage.save_markdown(result.url, markdown)
        if self.download_files and isinstance(getattr(result, "links", None), dict):
            for link in result.links.get("internal", []) + result.links.get("external", []):
                href = link.get("href", "")
                if href.lower().endswith(DOWNLOADABLE_EXTENSIONS):
                    self.downloader.enqueue(href)

    def _dump_debug(self, result, markdown: str):
        debug_dir = os.path.join(self.storage.output_dir, "_debug")
        os.makedirs(debug_dir, exist_ok=True)
        slug = result.url.split("//", 1)[-1].replace("/", "_")[:120]
        for ext, content in (("html", result.html or ""), ("md", markdown)):
            with open(os.path.join(debug_dir, f"{slug}.{ext}"), "w", encoding="utf-8") as f:
                f.write(content)