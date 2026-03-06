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