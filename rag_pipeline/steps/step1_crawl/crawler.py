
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