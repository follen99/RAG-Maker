# Project Context: test-scraperv2

> **[LIGHT MODE]** Questo file è stato generato in modalità risparmio token: vengono incluse solo le firme dei metodi/funzioni e i commenti iniziali dei file. Il corpo del codice è omesso. Se hai bisogno di approfondire un file, una classe o un metodo specifico, chiedi all'utente di fornire la porzione di codice completa.

### PROJECT STRUCTURE

> Total Size (raw): 1.31 KB | Est. Tokens (light): ~336
📁 test-scraperv2/
├── 📄 .gitignore (1.2% | ~4t)
├── 📄 requirements.txt (1.8% | ~6t)
└── 📁 scraper/ (689.6% | ~2.3k t)
    └── 📄 3-crawl_sitemap_in_parallel.py (689.6% | ~2.3k t)


### FILE CONTENTS (LIGHT — signatures only)

> FILE: .gitignore
.venv/
md_files/
> FILE: requirements.txt
psutil
requests
crawl4ai
> FILE: scraper/3-crawl_sitemap_in_parallel.py
"""
3-crawl_sitemap_in_parallel.py
------------------------------
Batch-crawls any website in parallel using Crawl4AI's arun_many and a memory-adaptive dispatcher.
Supports resuming interrupted runs and saving output as .md files organised per-site.

Usage:
  python3 3-crawl_sitemap_in_parallel.py                       # interactive site selection
  python3 3-crawl_sitemap_in_parallel.py <name>               # pick a known site by name
  python3 3-crawl_sitemap_in_parallel.py <sitemap_url>        # use any sitemap URL directly

Known site names can be listed by running the script with no arguments.
"""

def url_to_filename(url: str) -> str: ...
    """Convert a URL to a safe markdown filename."""
def site_output_dir(sitemap_url: str) -> str: ...
    """Return a per-site output directory derived from the sitemap's hostname."""
def get_urls_from_sitemap(sitemap_url: str) -> List[str]: ...
    """Fetch all page URLs from a sitemap (or sitemap index) at *sitemap_url*."""
async def crawl_parallel(urls: List[str], output_dir: str, max_concurrent: int = 10): ...
def resolve_sitemap(arg: str) -> str: ...
    """Return a sitemap URL from either a known site name or a direct URL."""
def interactive_select() -> str: ...
    """Ask the user to pick a site interactively."""
async def main(): ...
