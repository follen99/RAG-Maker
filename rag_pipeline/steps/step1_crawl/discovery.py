"""
steps/step1_crawl/discovery.py

Scoperta URL tramite:
  1. Sitemap XML (con supporto sitemap-index, gzip, news/video sitemap)
  2. BFS asincrono su link HTML statici (fallback o integrazione)
  3. BFS dinamico via crawl4ai (per SPA e siti JS-heavy, senza sitemap)
  4. Heuristica: se nessuna sitemap trovata, parte direttamente dal BFS
"""

import asyncio
import gzip
import os
import time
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
from config import CHECKPOINT_INTERVAL

logger = logging.getLogger(__name__)


def path_within_prefix(url: str, prefix: str | None) -> bool:
    """
    True se il path dell'URL è il prefisso stesso o un suo discendente.
    Usa il confronto con '/' finale per non includere fratelli con prefisso
    comune (es. '/a/leonessa-la' non include '/a/leonessa-land').
    """
    if not prefix:
        return True
    p = urlparse(url).path.rstrip("/")
    return p == prefix or p.startswith(prefix + "/")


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

    async def get_sitemap_urls_under(
        self,
        prefix: str,
        max_docs: int | None = None,
        time_budget: float | None = None,
    ) -> List[str]:
        """
        Raccoglie SOLO gli URL della sitemap che ricadono sotto `prefix`, filtrando
        durante la discesa. Limitato da `max_docs` (n° di documenti sitemap scaricati)
        e `time_budget` (secondi) per non scaricare interi indici enormi.
        Non segue le "sitemap HTML" (evita di trattare la home come sitemap).
        """
        if not prefix:
            return []
        max_docs = max_docs or int(os.getenv("SITEMAP_MAX_DOCS", "40"))
        time_budget = time_budget or float(os.getenv("SITEMAP_TIME_BUDGET", "20"))

        collected: Set[str] = set()
        tried: Set[str] = set()
        state = {"docs": 0}
        deadline = time.monotonic() + time_budget

        connector = aiohttp.TCPConnector(limit=10, ssl=False)
        async with aiohttp.ClientSession(headers=self._get_headers(), connector=connector) as session:
            seeds: List[str] = []
            robots = await self._fetch(session, f"{self.base_url}/robots.txt")
            if robots:
                for line in robots.splitlines():
                    if line.strip().lower().startswith("sitemap:"):
                        sm = line.split(":", 1)[1].strip()
                        if sm:
                            seeds.append(sm)
            # sitemap esplicita solo se è davvero XML (in subpage mode è la root HTML → skip)
            if self.sitemap_url.lower().endswith((".xml", ".xml.gz")):
                seeds.insert(0, self.sitemap_url)
            for path in _SITEMAP_CANDIDATES:
                seeds.append(self.base_url + path)

            seen: Set[str] = set()
            for sm in seeds:
                if sm in seen:
                    continue
                seen.add(sm)
                if state["docs"] >= max_docs or time.monotonic() > deadline:
                    break
                await self._parse_sitemap_prefix(
                    session, sm, prefix, collected, tried, state, deadline, max_docs
                )

        if state["docs"] >= max_docs or time.monotonic() > deadline:
            logger.info(
                f"[SITEMAP] Scansione limitata (docs={state['docs']}, budget/limite raggiunto): "
                f"{len(collected)} URL sotto '{prefix}'."
            )
        return list(collected)

    async def _parse_sitemap_prefix(
        self,
        session: aiohttp.ClientSession,
        url: str,
        prefix: str,
        collected: Set[str],
        tried: Set[str],
        state: dict,
        deadline: float,
        max_docs: int,
        depth: int = 0,
    ):
        if depth > 5 or url in tried:
            return
        if state["docs"] >= max_docs or time.monotonic() > deadline:
            return
        tried.add(url)

        content = await self._fetch(session, url)
        state["docs"] += 1
        if not content:
            return

        locs = re.findall(r'<loc>\s*(.*?)\s*</loc>', content, re.IGNORECASE)
        if not locs:
            return  # niente fallback HTML: non trattiamo pagine come sitemap

        base_netloc = urlparse(self.base_url).netloc
        for loc in locs:
            loc = loc.strip()
            if not loc:
                continue
            if loc.lower().endswith(('.xml', '.xml.gz')):
                if state["docs"] >= max_docs or time.monotonic() > deadline:
                    return
                await self._parse_sitemap_prefix(
                    session, loc, prefix, collected, tried, state, deadline, max_docs, depth + 1
                )
            elif (
                urlparse(loc).netloc == base_netloc
                and not loc.lower().endswith(_MEDIA_EXT)
                and path_within_prefix(loc, prefix)
            ):
                collected.add(canonicalize_url(loc))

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
    # BFS statico (aiohttp) — per siti con HTML server-side rendering
    # ──────────────────────────────────────────────────────────────────────────

    async def crawl_links_bfs(
        self, start_url: str, max_depth: int | None = None, path_prefix: str | None = None
    ) -> List[str]:
        """
        BFS asincrono con:
        - Rispetto robots.txt (Disallow)
        - Ripresa da stato precedente (resumability)
        - Concorrenza controllata (semaforo)
        - Deduplicazione robusta
        - Confinamento opzionale al sottoalbero di path (path_prefix): solo pagine
          "più in basso" del punto di partenza, mai risalire.
        """
        local_max_depth = BFS_MAX_DEPTH if max_depth is None else max_depth
        logger.info(f"[BFS] Avvio da {start_url} (Max depth: {local_max_depth}, Max pages: {BFS_MAX_PAGES})")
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

        last_saved = len(visited)  # checkpoint cumulativo affidabile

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
                    if not path_within_prefix(absolute, path_prefix):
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
                    if depth < local_max_depth:
                        batch.append((url, depth))

                if not batch:
                    continue

                # Fetch parallelo
                results = await asyncio.gather(*[fetch_links(u) for u, _ in batch])

                for (url, depth), new_links in zip(batch, results):
                    for link in new_links:
                        if link not in visited:
                            bfs_queue.append((link, depth + 1))

                # Salva stato ogni CHECKPOINT_INTERVAL URL visitati (soglia cumulativa)
                if len(visited) - last_saved >= CHECKPOINT_INTERVAL:
                    self.storage.save_bfs_state(list(bfs_queue), visited)
                    last_saved = len(visited)

                # Piccola pausa per non martellare il server
                await asyncio.sleep(0.2)

        self.storage.clear_bfs_state()
        logger.info(f"[BFS] Completato. URL unici trovati: {len(visited)}")
        return list(visited)

    # ──────────────────────────────────────────────────────────────────────────
    # BFS dinamico (crawl4ai) — per SPA e siti JS-heavy senza sitemap
    # ──────────────────────────────────────────────────────────────────────────

    async def crawl_links_bfs_dynamic(
        self, start_url: str, max_depth: int | None = None, path_prefix: str | None = None
    ) -> List[str]:
        """
        BFS tramite crawl4ai per siti che usano JavaScript per la navigazione
        (SPA, React, Vue, Next.js, ecc.) e non hanno sitemap.

        Usa crawl4ai per eseguire il JS e raccogliere i link interni reali
        da ogni pagina, poi esplora ricorsivamente fino a max_depth /
        BFS_MAX_PAGES. Il testo estratto NON viene salvato qui: è compito
        del CrawlerStep nel passaggio successivo.

        Compatibile con la resumability: usa lo stesso storage BFS statico.
        path_prefix: se impostato, confina l'esplorazione al sottoalbero di path.
        """
        from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode

        local_max_depth = BFS_MAX_DEPTH if max_depth is None else max_depth
        logger.info(
            f"[BFS-DYN] Avvio BFS dinamico da {start_url} "
            f"(Max depth: {local_max_depth}, Max pages: {BFS_MAX_PAGES})"
        )

        base_netloc = urlparse(start_url).netloc

        # Riprende stato precedente se disponibile (stesso meccanismo del BFS statico)
        state = self.storage.load_bfs_state()
        if state:
            logger.info("[BFS-DYN] Ripresa dallo stato precedente.")
            bfs_queue: deque = deque(tuple(item) for item in state["queue"])
            visited: Set[str] = set(state["visited"])
        else:
            bfs_queue = deque([(canonicalize_url(start_url), 0)])
            visited: Set[str] = set()

        last_saved = len(visited)  # checkpoint cumulativo affidabile

        browser_cfg = BrowserConfig(headless=True, verbose=False)
        # Configurazione leggera: vogliamo solo i link, non il testo completo
        run_cfg = CrawlerRunConfig(
            word_count_threshold=0,
            excluded_tags=[],
            only_text=False,
            cache_mode=CacheMode.BYPASS,
            page_timeout=20000,
            wait_for_timeout=2000,
        )

        collected: Set[str] = set(visited)  # tutti gli URL incontrati

        async with AsyncWebCrawler(config=browser_cfg) as crawler:
            while bfs_queue and len(visited) < BFS_MAX_PAGES:
                url, depth = bfs_queue.popleft()

                if url in visited:
                    continue
                visited.add(url)
                collected.add(url)

                logger.info(f"[BFS-DYN] ({len(visited)}/{BFS_MAX_PAGES}) depth={depth} {url}")

                if depth >= local_max_depth:
                    continue

                try:
                    result = await crawler.arun(url, config=run_cfg)
                except Exception as exc:
                    logger.warning(f"[BFS-DYN] Errore crawl4ai su {url}: {exc}")
                    continue

                if not result.success:
                    logger.warning(f"[BFS-DYN] Fallito: {url}")
                    continue

                # Raccoglie i link interni trovati da crawl4ai dopo esecuzione JS
                raw_links: List[str] = []
                if isinstance(getattr(result, "links", None), dict):
                    for link in result.links.get("internal", []):
                        href = link.get("href", "")
                        if href:
                            raw_links.append(href)

                for href in raw_links:
                    href = href.split('#')[0].strip()
                    if not href:
                        continue
                    absolute = urljoin(url, href)
                    parsed = urlparse(absolute)
                    if parsed.netloc != base_netloc:
                        continue
                    if parsed.scheme not in ('http', 'https'):
                        continue
                    if absolute.lower().endswith(_MEDIA_EXT):
                        continue
                    if not path_within_prefix(absolute, path_prefix):
                        continue
                    canon = canonicalize_url(absolute)
                    if canon not in visited:
                        bfs_queue.append((canon, depth + 1))

                # Checkpoint ogni CHECKPOINT_INTERVAL URL visitati (soglia cumulativa)
                if len(visited) - last_saved >= CHECKPOINT_INTERVAL:
                    self.storage.save_bfs_state(list(bfs_queue), visited)
                    last_saved = len(visited)

                # Pausa cortese
                await asyncio.sleep(0.3)

        self.storage.clear_bfs_state()
        logger.info(f"[BFS-DYN] Completato. URL unici trovati: {len(collected)}")
        return list(collected)