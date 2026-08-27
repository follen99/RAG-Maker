"""
steps/step1_crawl/crawler.py

Strategia di estrazione a due livelli:

  1. TRAFILATURA (leggero, veloce)
     Fetch statico via aiohttp + estrazione con trafilatura.
     Confronto strutturale HTML vs output per verificare completezza.
     → Se sufficiente: salva direttamente, nessun browser avviato.

  2. CRAWL4AI (pesante, con browser)
     Attivato solo se trafilatura segnala contenuto incompleto:
     tabelle paginate, accordion, lazy load, output troppo corto.
     → Se crawl4ai produce un risultato peggiore o vuoto,
       viene usato il testo di trafilatura come safety net.

Discovery URL (step 1 — prima del crawl):

  - Sitemap XML → BFS statico (aiohttp) → BFS dinamico (crawl4ai)
  - Il BFS dinamico viene attivato automaticamente se il BFS statico
    restituisce 0 o 1 URL (es. SPA/siti JS-heavy senza sitemap).
"""

import logging
import os
import asyncio
import aiohttp
from typing import Optional, List
from urllib.parse import urlparse

from playwright.async_api import async_playwright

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
from .html_extractor import extract_or_escalate

logger = logging.getLogger(__name__)

_MIN_CONTENT_CHARS = 50
_SITEMAP_MIN_URLS  = 50

# Se il BFS statico trova <= questo numero di URL, si attiva il BFS dinamico.
# Soglia 1 perché il BFS statico restituisce almeno l'URL di partenza stesso.
_BFS_STATIC_MIN_URLS = 1

# Content-Type che identificano file scaricabili (oltre alle estensioni)
_DOWNLOADABLE_MIME_TYPES = {
    "application/pdf",
    "application/zip",
    "application/x-zip-compressed",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/msword",
    "application/vnd.ms-excel",
    "application/vnd.ms-powerpoint",
    "application/octet-stream",  # fallback generico, filtrato per estensione
}

_HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "it-IT,it;q=0.9,en-US;q=0.8,en;q=0.7",
}


class CrawlerStep:
    def __init__(
        self,
        sitemap_url: str,
        download_files: bool = True,
        bfs_start_url: Optional[str] = None,
        interactive: bool = False,
    ):
        self.sitemap_url    = sitemap_url
        self.bfs_start_url  = bfs_start_url
        self.download_files = download_files
        self.interactive    = interactive
        self.site_name      = get_site_name(sitemap_url)

        parsed = urlparse(sitemap_url)
        self.base_url = f"{parsed.scheme or 'https'}://{parsed.netloc}"

        # Se il crawl parte da una sotto-pagina, la discovery resta confinata al suo
        # sottoalbero di path (solo pagine "più in basso", mai risalire verso la home).
        self.subpath_prefix: Optional[str] = None
        if bfs_start_url:
            _sub_path = urlparse(bfs_start_url).path.rstrip("/")
            if _sub_path:
                self.subpath_prefix = _sub_path

        self.storage    = StorageManager(self.site_name, download_files)
        self.discoverer = URLDiscoverer(self.base_url, self.sitemap_url, self.storage)
        self.downloader = (
            AsyncDownloader(self.base_url, self.storage.downloads_dir)
            if download_files else None
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Config crawl4ai
    # ──────────────────────────────────────────────────────────────────────────

    def _browser_config(self) -> BrowserConfig:
        return BrowserConfig(headless=True, verbose=False)

    def _run_config(self) -> CrawlerRunConfig:
        return CrawlerRunConfig(
            word_count_threshold=0,
            excluded_tags=["nav", "header", "footer", "aside"],  # ← aggiungi questo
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
        url_filter: Optional[List[str]] = None,
    ):
        # ── Scoperta URL ──────────────────────────────────────────────────────
        urls: List[str] = []

        if url_filter is not None:
            # Se il filtro e' gia' noto (es. selezione GUI), evita una nuova discovery.
            urls = sorted(
                dict.fromkeys(canonicalize_url(u) for u in url_filter if u),
                key=lambda u: u.count("/"),
            )
            logger.info(
                f"[CRAWL] Discovery saltata: uso filtro URL gia' disponibile "
                f"({len(urls)} URL)."
            )
        else:
            if test_url:
                logger.info(f"[CRAWL] Singolo URL: {test_url}")
                urls = [canonicalize_url(test_url)]

            elif self.bfs_start_url:
                logger.info(f"[CRAWL] BFS da: {self.bfs_start_url}")
                urls = await self.discoverer.crawl_links_bfs(self.bfs_start_url, max_depth=max_depth, path_prefix=self.subpath_prefix)

                # Se il BFS statico non ha trovato nulla di utile (SPA/JS-heavy),
                # ri-tenta con il BFS dinamico (crawl4ai).
                if len(urls) <= _BFS_STATIC_MIN_URLS:
                    logger.info(
                        f"[CRAWL] BFS statico ha trovato solo {len(urls)} URL — "
                        f"attivo BFS dinamico (crawl4ai) per siti JS-heavy."
                    )
                    urls = await self.discoverer.crawl_links_bfs_dynamic(self.bfs_start_url, max_depth=max_depth, path_prefix=self.subpath_prefix)

                # Integra con la sitemap: URL sotto il sottopercorso non raggiunti dal BFS.
                urls += await self._discover_subpath_from_sitemap()

            else:
                urls = await self.discoverer.get_urls_from_sitemap()
                if len(urls) < _SITEMAP_MIN_URLS:
                    logger.info(f"[CRAWL] Sitemap povera ({len(urls)} URL) → BFS statico...")
                    bfs_urls = await self.discoverer.crawl_links_bfs(self.base_url, max_depth=max_depth)

                    # Se anche il BFS statico è deludente, prova quello dinamico
                    if len(bfs_urls) <= _BFS_STATIC_MIN_URLS:
                        logger.info(
                            f"[CRAWL] BFS statico ha trovato solo {len(bfs_urls)} URL — "
                            f"attivo BFS dinamico (crawl4ai)."
                        )
                        bfs_urls = await self.discoverer.crawl_links_bfs_dynamic(self.base_url, max_depth=max_depth)

                    urls += bfs_urls

            if not urls:
                logger.error("[CRAWL] Nessun URL trovato. Abort.")
                return

            urls = sorted(
                dict.fromkeys(canonicalize_url(u) for u in urls),
                key=lambda u: u.count("/"),
            )

            # ── Costruisci e salva la mappa del sito ──────────────────────────
            from .site_map import build_tree
            root = build_tree(urls, self.base_url)
            map_path = self.storage.save_site_map(root)
            logger.info(f"[CRAWL] Mappa del sito salvata in: {map_path}")
            logger.info(f"[CRAWL] {len(urls)} URL trovati")

        if not urls:
            logger.error("[CRAWL] Nessun URL selezionato. Abort.")
            return

        # ── Fase 2 — Filtraggio interattivo ──────────────────────────────────
        if self.interactive:
            # Modalità interattiva: la mappa è stata salvata, non continuare il crawl
            # (l'utente dovrà interagire con la mappa sito e poi riavviare con il filtro)
            logger.info("[CRAWL] Modalità interattiva: mappa del sito salvata.")
            logger.info("[CRAWL] Seleziona gli URL nella GUI e conferma per proseguire il crawl.")
            logger.info("[CRAWL] Oppure esegui manualmente: --steps 1 (seguira il file mappa salvato)")
            return  # Return senza continuare il crawl

        pending = urls if force_recrawl else [
            u for u in urls if not self.storage.is_page_saved(u)
        ]

        logger.info(f"[CRAWL] {len(urls)} URL totali | {len(pending)} da scansionare")
        if not pending:
            logger.info("[CRAWL] Tutto già scansionato.")
            return

        if self.download_files:
            await self.downloader.start()

        # ── Fase 1: trafilatura su tutti gli URL (aiohttp, leggero) ───────────
        trafilatura_cache: dict[str, Optional[str]] = {}
        dynamic_urls: List[str] = []

        async with aiohttp.ClientSession(headers=_HTTP_HEADERS) as session:
            tasks = [self._try_trafilatura(session, url) for url in pending]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        for url, result in zip(pending, results):
            if isinstance(result, Exception):
                logger.warning(f"[CRAWL] aiohttp error per {url}: {result} → escalation")
                trafilatura_cache[url] = None
                dynamic_urls.append(url)
                continue

            text, needs_dynamic = result
            trafilatura_cache[url] = text

            if needs_dynamic:
                dynamic_urls.append(url)
            elif text and len(text) >= _MIN_CONTENT_CHARS:
                self.storage.save_markdown(url, text)
                logger.info(f"[CRAWL] ✓ trafilatura  {url}")
                if self.download_files:
                    dl_urls = await self._intercept_downloads_playwright(url)
                    for dl_url in dl_urls:
                        self.downloader.enqueue(dl_url)
            else:
                logger.warning(f"[CRAWL] trafilatura insufficiente, escalation → {url}")
                dynamic_urls.append(url)

        logger.info(
            f"[CRAWL] Fase 1 completata — "
            f"{len(pending) - len(dynamic_urls)} pagine da trafilatura, "
            f"{len(dynamic_urls)} escalation a crawl4ai"
        )

        # ── Fase 2: crawl4ai solo per gli URL che lo richiedono ───────────────
        if dynamic_urls:
            await self._run_crawl4ai(dynamic_urls, trafilatura_cache)

        if self.download_files:
            await self.downloader.stop()

        logger.info("[CRAWL] Completato.")

    # ──────────────────────────────────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────────────────────────────────

    async def _discover_subpath_from_sitemap(self) -> List[str]:
        """
        In modalità sotto-pagina, integra il BFS con gli URL della sitemap del
        dominio che ricadono sotto il prefisso di path (mai sopra la root fornita).
        Utile per trovare pagine non raggiungibili via link dalla pagina di partenza.
        """
        if not self.subpath_prefix:
            return []
        try:
            sub = await self.discoverer.get_sitemap_urls_under(self.subpath_prefix)
        except Exception as e:
            logger.warning(f"[CRAWL] Sitemap non disponibile: {e}")
            return []
        if sub:
            logger.info(f"[CRAWL] Sitemap: +{len(sub)} URL sotto '{self.subpath_prefix}'.")
        else:
            logger.info(f"[CRAWL] Sitemap: nessun URL sotto '{self.subpath_prefix}'.")
        return sub

    async def _fetch_html(self, session: aiohttp.ClientSession, url: str) -> Optional[str]:
        """Fetch leggero HTML statico via aiohttp."""
        try:
            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=20),
                ssl=False,
                allow_redirects=True,
            ) as resp:
                if resp.status >= 400:
                    logger.debug(f"[CRAWL] HTTP {resp.status} → {url}")
                    return None
                return await resp.text(errors="replace")
        except Exception as e:
            logger.debug(f"[CRAWL] fetch error → {url}: {e}")
            return None

    async def _try_trafilatura(
        self, session: aiohttp.ClientSession, url: str
    ) -> tuple[Optional[str], bool]:
        """
        Fetcha l'HTML statico e tenta l'estrazione con trafilatura.
        Ritorna (testo, needs_dynamic).
        """
        html = await self._fetch_html(session, url)
        if not html:
            return None, True

        result = extract_or_escalate(html, url=url)
        return result.text, result.needs_dynamic

    def _word_count(self, text: Optional[str]) -> int:
        return len(text.split()) if text else 0

    async def _run_crawl4ai(
        self,
        urls: List[str],
        trafilatura_cache: dict[str, Optional[str]],
    ):
        """
        Esegue crawl4ai sugli URL che richiedono rendering dinamico.
        Se crawl4ai produce un risultato peggiore del testo già trovato
        da trafilatura, usa quest'ultimo come safety net.
        """
        logger.info(f"[CRAWL] crawl4ai su {len(urls)} URL dinamici")

        run_cfg = self._run_config()
        disp    = self._dispatcher()

        async with AsyncWebCrawler(config=self._browser_config()) as crawler:
            for i in range(0, len(urls), CHUNK_SIZE):
                batch = urls[i : i + CHUNK_SIZE]
                n     = i // CHUNK_SIZE + 1
                tot   = (len(urls) - 1) // CHUNK_SIZE + 1
                logger.info(f"[CRAWL] crawl4ai batch {n}/{tot} ({len(batch)} URL)")

                try:
                    results = await crawler.arun_many(
                        urls=batch, config=run_cfg, dispatcher=disp
                    )
                except Exception as e:
                    logger.error(f"[CRAWL] Errore batch crawl4ai {n}: {e}")
                    for url in batch:
                        self._save_best(url, None, trafilatura_cache.get(url))
                    continue

                for result in results:
                    url = result.url
                    trafilatura_text = trafilatura_cache.get(url)

                    if not result.success:
                        logger.warning(
                            f"[CRAWL] crawl4ai fallito: {url} — "
                            f"{getattr(result, 'error_message', 'N/A')}"
                        )
                        self._save_best(url, None, trafilatura_text)
                        continue

                    md = str(result.markdown or "").strip()
                    logger.info(
                        f"[CRAWL] crawl4ai html={len(result.html or ''):>7}c  "
                        f"md={len(md):>6}c  {url}"
                    )

                    saved = self._save_best(url, md, trafilatura_text, result=result)
                    logger.info(f"[CRAWL] ✓ crawl4ai ({saved})  {url}")

                    # ── Intercettazione download Playwright ───────────────────
                    if self.download_files:
                        dl_urls = await self._intercept_downloads_playwright(url)
                        for dl_url in dl_urls:
                            self.downloader.enqueue(dl_url)

                    if os.environ.get("DEBUG_CRAWL") == "1":
                        self._dump_debug(result, md)

    def _save_best(
        self,
        url: str,
        crawl4ai_md: Optional[str],
        trafilatura_text: Optional[str],
        result=None,
    ) -> str:
        """
        Salva il testo migliore tra crawl4ai e trafilatura.
        Criterio: word count. Ritorna una stringa descrittiva per il log.
        """
        wc_crawl = self._word_count(crawl4ai_md)
        wc_traf  = self._word_count(trafilatura_text)

        if crawl4ai_md and len(crawl4ai_md) >= _MIN_CONTENT_CHARS and wc_crawl >= wc_traf:
            self.storage.save_markdown(url, crawl4ai_md)
            if result and self.download_files and isinstance(getattr(result, "links", None), dict):
                for link in result.links.get("internal", []) + result.links.get("external", []):
                    href = link.get("href", "")
                    if href.lower().endswith(DOWNLOADABLE_EXTENSIONS):
                        self.downloader.enqueue(href)
            return f"crawl4ai {wc_crawl}w"

        if trafilatura_text and len(trafilatura_text) >= _MIN_CONTENT_CHARS:
            self.storage.save_markdown(url, trafilatura_text)
            logger.info(
                f"[CRAWL] safety net trafilatura ({wc_traf}w > crawl4ai {wc_crawl}w) — {url}"
            )
            return f"trafilatura safety net {wc_traf}w"

        logger.warning(f"[CRAWL] Nessun contenuto valido per: {url}")
        return "nessun contenuto"

    def _dump_debug(self, result, markdown: str):
        debug_dir = os.path.join(self.storage.output_dir, "_debug")
        os.makedirs(debug_dir, exist_ok=True)
        slug = result.url.split("//", 1)[-1].replace("/", "_")[:120]
        for ext, content in (("html", result.html or ""), ("md", markdown)):
            with open(os.path.join(debug_dir, f"{slug}.{ext}"), "w", encoding="utf-8") as f:
                f.write(content)

    async def _intercept_downloads_playwright(self, url: str) -> list[str]:
        """
        Apre la pagina con Playwright puro, esegue il JS di espansione,
        intercetta tutte le response HTTP e ritorna gli URL dei file scaricabili
        trovati (stesso dominio base o estensione scaricabile).
        """
        found: list[str] = []
        base_netloc = urlparse(self.base_url).netloc

        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True)
                context = await browser.new_context(
                    ignore_https_errors=True,
                    user_agent=_HTTP_HEADERS["User-Agent"],
                )
                page = await context.new_page()

                def on_response(response):
                    try:
                        resp_url = response.url
                        parsed = urlparse(resp_url)

                        # Stesso dominio base
                        same_domain = parsed.netloc == base_netloc

                        # Controlla estensione
                        has_ext = resp_url.lower().split("?")[0].endswith(
                            tuple(DOWNLOADABLE_EXTENSIONS)
                        )

                        # Controlla Content-Type
                        ct = response.headers.get("content-type", "").split(";")[0].strip()
                        has_mime = ct in _DOWNLOADABLE_MIME_TYPES

                        # Esclude octet-stream senza estensione scaricabile (troppo generico)
                        if ct == "application/octet-stream" and not has_ext:
                            return

                        if (same_domain or has_ext) and (has_ext or has_mime):
                            # Esclude la pagina stessa
                            if canonicalize_url(resp_url) != canonicalize_url(url):
                                found.append(resp_url)
                                logger.info(f"[INTERCEPT] file rilevato: {resp_url}")
                    except Exception:
                        pass

                page.on("response", on_response)

                # Naviga e attendi il caricamento completo
                await page.goto(url, wait_until="networkidle", timeout=30000)

                # Inietta il JS di espansione (stesso usato da crawl4ai)
                from .js_scripts import CRAWLER_JS_CODE
                # CRAWLER_JS_CODE è una IIFE async — lo wrappa in una chiamata diretta
                try:
                    await page.add_script_tag(content=CRAWLER_JS_CODE.strip())
                    await page.wait_for_timeout(1000)
                except Exception as e:
                    logger.debug(f"[INTERCEPT] JS injection warning: {e}")

                # Attendi che eventuali richieste tardive si completino
                await page.wait_for_timeout(2000)

                # Clicca tutti i link/button che puntano a file scaricabili
                # (intercetta anche quelli che non generano navigazione ma solo download)
                elements = await page.query_selector_all("a, button")
                for el in elements:
                    try:
                        href = await el.get_attribute("href") or ""
                        text = (await el.inner_text()).strip()

                        # Clicca se: href con estensione scaricabile, o nessun href
                        # ma il button potrebbe triggerare un download JS
                        should_click = href.lower().split("?")[0].endswith(
                            tuple(DOWNLOADABLE_EXTENSIONS)
                        ) or (not href and len(text) > 0)

                        if should_click:
                            try:
                                async with context.expect_event(
                                    "response", timeout=3000
                                ):
                                    await el.click(timeout=2000)
                            except Exception:
                                pass  # timeout o navigazione: già intercettato da on_response
                    except Exception:
                        pass

                await browser.close()

        except Exception as e:
            logger.warning(f"[INTERCEPT] Playwright error per {url}: {e}")

        return list(dict.fromkeys(found))  # deduplica mantenendo ordine

    async def discover_only(
        self,
        test_url: Optional[str] = None,
        max_depth: Optional[int] = None,
    ) -> tuple[List[str], str]:
        """
        Esegue solo la fase di discovery, salva la mappa del sito e
        ritorna (urls, site_map_path) senza avviare il crawl.
        Usato dalla GUI in modalità --interactive-crawl.
        """
        # ── Scoperta URL (identica a run()) ──────────────────────────────────
        urls: List[str] = []

        if test_url:
            logger.info(f"[CRAWL] Singolo URL: {test_url}")
            urls = [canonicalize_url(test_url)]

        elif self.bfs_start_url:
            logger.info(f"[CRAWL] BFS da: {self.bfs_start_url}")
            urls = await self.discoverer.crawl_links_bfs(self.bfs_start_url, max_depth=max_depth, path_prefix=self.subpath_prefix)

            # Se il BFS statico non ha trovato nulla di utile (SPA/JS-heavy),
            # ri-tenta con il BFS dinamico (crawl4ai).
            if len(urls) <= _BFS_STATIC_MIN_URLS:
                logger.info(
                    f"[CRAWL] BFS statico ha trovato solo {len(urls)} URL — "
                    f"attivo BFS dinamico (crawl4ai) per siti JS-heavy."
                )
                urls = await self.discoverer.crawl_links_bfs_dynamic(self.bfs_start_url, max_depth=max_depth, path_prefix=self.subpath_prefix)

            # Integra con la sitemap: URL sotto il sottopercorso non raggiunti dal BFS.
            urls += await self._discover_subpath_from_sitemap()

        else:
            urls = await self.discoverer.get_urls_from_sitemap()
            if len(urls) < _SITEMAP_MIN_URLS:
                logger.info(f"[CRAWL] Sitemap povera ({len(urls)} URL) → BFS statico...")
                bfs_urls = await self.discoverer.crawl_links_bfs(self.base_url, max_depth=max_depth)

                # Se anche il BFS statico è deludente, prova quello dinamico
                if len(bfs_urls) <= _BFS_STATIC_MIN_URLS:
                    logger.info(
                        f"[CRAWL] BFS statico ha trovato solo {len(bfs_urls)} URL — "
                        f"attivo BFS dinamico (crawl4ai)."
                    )
                    bfs_urls = await self.discoverer.crawl_links_bfs_dynamic(self.base_url, max_depth=max_depth)

                urls += bfs_urls

        if not urls:
            logger.error("[CRAWL] Nessun URL trovato. Abort.")
            return [], ""

        urls = sorted(
            dict.fromkeys(canonicalize_url(u) for u in urls),
            key=lambda u: u.count("/"),
        )

        # ── Costruisci e salva la mappa del sito ──────────────────────────────
        from .site_map import build_tree
        root = build_tree(urls, self.base_url)
        map_path = self.storage.save_site_map(root)
        logger.info(f"[CRAWL] Mappa del sito salvata in: {map_path}")
        logger.info(f"[CRAWL] {len(urls)} URL trovati")

        return urls, map_path