# Project Context: step1_crawl

> **[LIGHT MODE]** Questo file è stato generato in modalità risparmio token: vengono incluse solo le firme dei metodi/funzioni e i commenti iniziali dei file. Il corpo del codice è omesso. Se hai bisogno di approfondire un file, una classe o un metodo specifico, chiedi all'utente di fornire la porzione di codice completa.

### PROJECT STRUCTURE

> Total Size (raw): 3.64 KB | Est. Tokens (light): ~933
📁 step1_crawl/
├── 📄 __init__.py (1.2% | ~12t)
├── 📄 config.py (4.8% | ~45t)
├── 📄 crawler.py (32.6% | ~305t)
├── 📄 discovery.py (29.7% | ~278t)
├── 📄 downloader.py (7.4% | ~69t)
├── 📄 js_scripts.py (6.9% | ~65t)
├── 📄 storage.py (9.8% | ~92t)
└── 📄 utils.py (7.6% | ~71t)


### FILE CONTENTS (LIGHT — signatures only)

> FILE: __init__.py
(No functions or classes found in __init__.py)
> FILE: config.py
"""
steps/step1_crawl/config.py

Re-esporta dal config root le costanti usate dallo step di crawl.
NON definire valori qui: modificare sempre config.py nella root del progetto.
"""
> FILE: crawler.py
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

class CrawlerStep:
    def __init__(self, sitemap_url: str, download_files: bool = True): ...
    def _browser_config(self) -> BrowserConfig: ...
    def _crawl_config_full(self) -> CrawlerRunConfig: ...
        """Configurazione completa: JS injection + attesa dinamica."""
    def _crawl_config_lite(self) -> CrawlerRunConfig: ...
        """Configurazione leggera: senza JS injection, per siti statici o fallback."""
    def _dispatcher(self) -> MemoryAdaptiveDispatcher: ...
    async def run(self, test_url: Optional[str] = None, force_recrawl: bool = False, max_depth: int = None): ...
    def _save_result(self, result): ...
        """Salva markdown ed eventualmente accoda file scaricabili."""
> FILE: discovery.py
"""
steps/step1_crawl/discovery.py

Scoperta URL tramite:
  1. Sitemap XML (con supporto sitemap-index, gzip, news/video sitemap)
  2. BFS asincrono su link HTML statici (fallback o integrazione)
  3. Heuristica: se nessuna sitemap trovata, parte direttamente dal BFS
"""

class URLDiscoverer:
    def __init__(self, base_url: str, sitemap_url: str, storage: StorageManager): ...
    def _get_headers(self) -> dict: ...
    async def _fetch(self, session: aiohttp.ClientSession, url: str, timeout: int = 20) -> str: ...
        """Fetch robusto. aiohttp gestisce gzip/deflate automaticamente."""
    async def _head_exists(self, session: aiohttp.ClientSession, url: str) -> bool: ...
        """Verifica rapida se un URL esiste (HEAD request)."""
    async def get_urls_from_sitemap(self) -> List[str]: ...
        """Prova a raccogliere URL da sitemap XML."""
    async def _parse_sitemap_recursive(self, session: aiohttp.ClientSession, url: str, collected: Set[str], tried: Set[str], depth: int = 0): ...
    async def crawl_links_bfs(self, start_url: str) -> List[str]: ...
        """BFS asincrono con:"""
> FILE: downloader.py
class AsyncDownloader:
    def __init__(self, base_url: str, downloads_dir: str): ...
    async def start(self): ...
    async def _worker(self): ...
    async def _download_file(self, file_url: str): ...
    def enqueue(self, file_url: str): ...
    async def stop(self): ...
> FILE: js_scripts.py
"""
steps/step1_crawl/js_scripts.py

Script JS iniettato da crawl4ai in ogni pagina prima della cattura.
Obiettivo: massimizzare il contenuto visibile espandendo menu, accordion,
tab, lazy-load, infinite scroll, ecc., rimanendo il più veloce possibile.
"""
> FILE: storage.py
class StorageManager:
    def __init__(self, site_name: str, download_files: bool): ...
    def is_page_saved(self, url: str) -> bool: ...
    def save_markdown(self, url: str, content: str): ...
    def save_bfs_state(self, queue: List[Tuple[str, int]], visited: Set[str]): ...
    def load_bfs_state(self) -> Dict[str, Any]: ...
    def clear_bfs_state(self): ...
> FILE: utils.py
# utils.py
# Utility functions for step1_crawl

def normalize_url(url): ...
def get_site_name(url: str) -> str: ...
def url_to_filename(url: str) -> str: ...
def canonicalize_url(url: str) -> str: ...
    """Rimuove frammenti, normalizza host e rimuove parametri di tracciamento."""
