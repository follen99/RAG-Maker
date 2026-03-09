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