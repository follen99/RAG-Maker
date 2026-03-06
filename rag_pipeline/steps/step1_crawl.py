import os
import asyncio
import requests
import random
import time
from xml.etree import ElementTree
from typing import List, Set
from urllib.parse import urlparse
from fake_useragent import UserAgent

from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode, MemoryAdaptiveDispatcher, RateLimiter
from utils import url_to_filename, get_site_name
from config import RAW_DIR

class CrawlerStep:
    def __init__(self, sitemap_url: str):
        self.sitemap_url = sitemap_url
        self.site_name = get_site_name(sitemap_url)
        self.output_dir = os.path.join(RAW_DIR, self.site_name)
        os.makedirs(self.output_dir, exist_ok=True)
        # Inizializza fake-useragent
        self.ua = UserAgent()

    def _get_human_headers(self) -> dict:
        """Genera headers realistici per sembrare un browser vero."""
        # Seleziona un browser casuale (Chrome, Firefox, Safari)
        user_agent = self.ua.random
        
        return {
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
            "Accept-Language": "it-IT,it;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept-Encoding": "gzip, deflate, br",
            "Referer": "https://www.google.com/",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Cache-Control": "max-age=0",
        }

    def _fetch_xml_content(self, url: str) -> bytes:
        """Esegue la richiesta HTTP con retry e backoff."""
        max_retries = 3
        for attempt in range(max_retries):
            try:
                print(f"Fetching sitemap: {url} (Attempt {attempt+1})")
                
                # Introduce un piccolo delay casuale per sembrare umano
                time.sleep(random.uniform(0.5, 1.5))
                
                response = requests.get(url, headers=self._get_human_headers(), timeout=15)
                response.raise_for_status()
                return response.content
            except requests.exceptions.HTTPError as e:
                if e.response.status_code == 403:
                    print(f" -> 403 Forbidden. Retrying with new User-Agent...")
                    # Al prossimo giro genererà headers nuovi
                    continue
                else:
                    print(f" -> Error: {e}")
                    break
            except Exception as e:
                print(f" -> Generic Error: {e}")
                break
        return b""

    def _parse_sitemap_recursive(self, url: str, collected_urls: Set[str], depth: int = 0):
        """
        Parsa ricorsivamente le sitemap. 
        Gestisce sia 'urlset' (lista di URL) che 'sitemapindex' (lista di altre sitemap).
        """
        # Evita ricorsione infinita
        if depth > 3: 
            return

        content = self._fetch_xml_content(url)
        if not content:
            return

        try:
            root = ElementTree.fromstring(content)
            
            # Namespace XML standard per le sitemap
            # Spesso è http://www.sitemaps.org/schemas/sitemap/0.9
            # Ma XML parser di python è schizzinoso con i namespace, usiamo un trucco o leggiamo il ns
            namespaces = {'ns': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
            
            # 1. Controlla se è un INDEX (contiene altre sitemap)
            # WordPress genera wp-sitemap.xml come indice
            sub_sitemaps = root.findall('.//ns:sitemap/ns:loc', namespaces)
            if sub_sitemaps:
                print(f" -> Found sitemap index with {len(sub_sitemaps)} sub-sitemaps.")
                for loc in sub_sitemaps:
                    sub_url = loc.text.strip()
                    self._parse_sitemap_recursive(sub_url, collected_urls, depth + 1)
                return

            # 2. Altrimenti cerca gli URL (urlset)
            urls = root.findall('.//ns:url/ns:loc', namespaces)
            count_new = 0
            for loc in urls:
                page_url = loc.text.strip()
                # Filtri facoltativi: ignora immagini o json se presenti nella sitemap
                if page_url.endswith(('.jpg', '.png', '.json', '.xml')):
                    continue
                
                if page_url not in collected_urls:
                    collected_urls.add(page_url)
                    count_new += 1
            
            print(f" -> Extracted {count_new} URLs from {url}")

        except ElementTree.ParseError as e:
            print(f" -> XML Parse Error on {url}: {e}")
        except Exception as e:
            print(f" -> Error parsing {url}: {e}")

    def get_urls_from_sitemap(self) -> List[str]:
        collected_urls = set()
        self._parse_sitemap_recursive(self.sitemap_url, collected_urls)
        return list(collected_urls)

    async def run(self, test_url: str = None):
        # Se viene passato un test_url, ignoriamo la sitemap e creiamo una lista con un solo URL
        if test_url:
            print(f"\n[TEST MODE] Ignoro la sitemap. Scansiono esclusivamente l'URL: {test_url}")
            urls = [test_url]
        else:
            urls = self.get_urls_from_sitemap()

        if not urls:
            print("No URLs found. Check connection or sitemap format.")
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

        # Configurazione Crawl4AI
        # Anche qui usiamo un UA realistico (anche se headless)
        browser_config = BrowserConfig(
            headless=True,
            user_agent=self.ua.random, # Passiamo un UA valido al browser
            extra_args=["--disable-gpu", "--no-sandbox", "--disable-blink-features=AutomationControlled"]
        )
        
        crawl_config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            page_timeout=60000, # Aumentato a 60s perché cliccare tutte le pagine richiede tempo
            mean_delay=2.0,
            
            # --- IMPOSTAZIONI PER TABELLE IMPAGINATE CON AJAX/JS ---
            magic=True,
            delay_before_return_html=1.0, 
            js_code="""
            await (async () => {
                // Trova tutte le tabelle dinamiche
                const tables = document.querySelectorAll('table.ninja_footable, table.foo-table');
                
                for (const table of tables) {
                    const tbody = table.querySelector('tbody');
                    if (!tbody) continue;

                    const collectedRows = [];
                    const seenData = new Set();

                    while (true) {
                        // Attende 600ms per permettere il rendering della nuova pagina
                        await new Promise(r => setTimeout(r, 600)); 
                        
                        // Raccoglie le righe della pagina corrente
                        const rows = tbody.querySelectorAll('tr:not(.footable-detail-row)');
                        let addedNew = false;
                        
                        rows.forEach(row => {
                            const rowText = row.innerText.trim();
                            // Evita duplicati se la pagina non è cambiata correttamente
                            if (!seenData.has(rowText) && rowText !== '') {
                                seenData.add(rowText);
                                // Clona la riga per salvarla in memoria
                                collectedRows.push(row.cloneNode(true));
                                addedNew = true;
                            }
                        });

                        // Cerca il bottone "Next" (la freccia per la pagina successiva)
                        const nextBtn = table.querySelector('li.footable-page-nav[data-page="next"]');
                        
                        // Condizioni di uscita: bottone non trovato, disabilitato o invisibile
                        if (!nextBtn || nextBtn.classList.contains('disabled') || nextBtn.style.display === 'none') {
                            break; 
                        }
                        
                        const link = nextBtn.querySelector('a');
                        if (!link) break;

                        // Se siamo bloccati e non carica nuove righe, interrompe il loop di click
                        if (!addedNew && collectedRows.length > 0) {
                            break;
                        }

                        // Clicca per andare alla pagina successiva
                        link.click();
                    }

                    // Finito di scorrere, svuota la tabella originale...
                    tbody.innerHTML = '';
                    // ...e inietta TUTTE le righe salvate per renderle visibili al parser Markdown
                    collectedRows.forEach(r => tbody.appendChild(r));

                    // Pulisce l'header e il footer (barre di ricerca e bottoni di paginazione) per non sporcare l'output
                    const searchForms = table.querySelectorAll('thead form');
                    searchForms.forEach(form => form.remove());
                    const tfoot = table.querySelector('tfoot');
                    if (tfoot) tfoot.remove();
                }
            })();
            """
        )
        
        dispatcher = MemoryAdaptiveDispatcher(
            memory_threshold_percent=80.0,
            max_session_permit=3,
            rate_limiter=RateLimiter(base_delay=(1.0, 3.0), max_retries=2),
        )

        print("Starting AsyncWebCrawler...")
        async with AsyncWebCrawler(config=browser_config) as crawler:
            # Dividiamo in chunk per non sovraccaricare se sono troppi URL
            chunk_size = 10
            for i in range(0, len(pending_urls), chunk_size):
                batch = pending_urls[i:i + chunk_size]
                print(f"Processing batch {i} to {i+len(batch)}...")
                
                results = await crawler.arun_many(urls=batch, config=crawl_config, dispatcher=dispatcher)
                
                for result in results:
                    if result.success:
                        filename = url_to_filename(result.url) + ".md"
                        filepath = os.path.join(self.output_dir, filename)
                        
                        content = result.markdown.raw_markdown if result.markdown else ""
                        with open(filepath, "w", encoding="utf-8") as f:
                            f.write(f"---\nurl: {result.url}\n---\n\n")
                            f.write(content)
                        print(f"[CRAWL] Saved: {filename}")
                    else:
                        print(f"[ERROR] Failed: {result.url} - {result.error_message}")
                
                # Pausa tra i batch per cortesia
                await asyncio.sleep(2)