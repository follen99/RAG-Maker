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
import os
import sys
import re
import psutil
import asyncio
import requests
from typing import List
from urllib.parse import urlparse
from xml.etree import ElementTree
from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode, MemoryAdaptiveDispatcher

# Base directory where per-site markdown folders will be created
BASE_OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "md_files")

# ---------------------------------------------------------------------------
# Registry of known sites: map a short name -> sitemap URL
# Add new entries here to make them selectable by name.
# ---------------------------------------------------------------------------
KNOWN_SITES: dict[str, str] = {
    "pydantic-ai":   "https://ai.pydantic.dev/sitemap.xml",
    "pydantic":      "https://docs.pydantic.dev/sitemap.xml",
    "fastapi":       "https://fastapi.tiangolo.com/sitemap.xml",
    "langchain":     "https://python.langchain.com/sitemap.xml",
    "openai":        "https://platform.openai.com/sitemap.xml",
}


def url_to_filename(url: str) -> str:
    """Convert a URL to a safe markdown filename."""
    parsed = urlparse(url)
    path = parsed.path.strip("/")
    if not path:
        path = "index"
    # Replace path separators with underscores
    name = path.replace("/", "_")
    # Remove unsafe characters
    name = re.sub(r'[^\w\-.]', '_', name)
    return f"{name}.md"


def site_output_dir(sitemap_url: str) -> str:
    """Return a per-site output directory derived from the sitemap's hostname."""
    hostname = urlparse(sitemap_url).hostname or "unknown"
    # Strip leading 'www.' for cleaner folder names
    hostname = re.sub(r'^www\.', '', hostname)
    return os.path.join(BASE_OUTPUT_DIR, hostname)


def get_urls_from_sitemap(sitemap_url: str) -> List[str]:
    """
    Fetch all page URLs from a sitemap (or sitemap index) at *sitemap_url*.
    Handles nested sitemap indexes automatically.

    Returns:
        List[str]: deduplicated list of page URLs.
    """
    namespace = {'ns': 'http://www.sitemaps.org/schemas/sitemap/0.9'}

    def fetch_urls(url: str) -> List[str]:
        try:
            response = requests.get(url, timeout=15)
            response.raise_for_status()
            root = ElementTree.fromstring(response.content)
            # Sitemap index: contains <sitemap> children pointing to more sitemaps
            sub_sitemaps = root.findall('.//ns:sitemap/ns:loc', namespace)
            if sub_sitemaps:
                urls: List[str] = []
                for loc in sub_sitemaps:
                    urls.extend(fetch_urls(loc.text))
                return urls
            # Regular sitemap: contains <url> children
            return [loc.text for loc in root.findall('.//ns:url/ns:loc', namespace)]
        except Exception as e:
            print(f"Error fetching sitemap {url}: {e}")
            return []

    all_urls = fetch_urls(sitemap_url)
    # Deduplicate while preserving order
    seen: set[str] = set()
    result: List[str] = []
    for u in all_urls:
        if u not in seen:
            seen.add(u)
            result.append(u)
    return result

async def crawl_parallel(urls: List[str], output_dir: str, max_concurrent: int = 10):
    print("\n=== Parallel Crawling with arun_many + Dispatcher ===")

    os.makedirs(output_dir, exist_ok=True)

    # Skip URLs already crawled in a previous run
    pending_urls = [u for u in urls if not os.path.exists(os.path.join(output_dir, url_to_filename(u)))]
    skipped = len(urls) - len(pending_urls)
    if skipped:
        print(f"Resuming: skipping {skipped} already-crawled URL(s), {len(pending_urls)} remaining.")

    if not pending_urls:
        print("All URLs already crawled. Nothing to do.")
        return

    # Track the peak memory usage for observability
    peak_memory = 0
    process = psutil.Process(os.getpid())
    def log_memory(prefix: str = ""):
        nonlocal peak_memory
        current_mem = process.memory_info().rss  # in bytes
        if current_mem > peak_memory:
            peak_memory = current_mem
        print(f"{prefix} Current Memory: {current_mem // (1024 * 1024)} MB, Peak: {peak_memory // (1024 * 1024)} MB")

    # Configure the browser for headless operation and resource limits
    browser_config = BrowserConfig(
        headless=True,
        verbose=False,
        extra_args=["--disable-gpu", "--disable-dev-shm-usage", "--no-sandbox"],
    )
    # stream=True: results are yielded as soon as each page finishes, so each file
    # is written to disk immediately and progress is never lost on interruption.
    crawl_config = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, stream=True)
    dispatcher = MemoryAdaptiveDispatcher(
        memory_threshold_percent=70.0,  # Don't exceed 70% memory usage
        check_interval=1.0,             # Check memory every second
        max_session_permit=max_concurrent  # Max parallel browser sessions
    )

    success_count = 0
    fail_count = 0

    try:
        async with AsyncWebCrawler(config=browser_config) as crawler:
            log_memory("Before crawl: ")
            # With stream=True, arun_many returns an async generator — each result
            # is available immediately after its page finishes crawling.
            async for result in await crawler.arun_many(
                urls=pending_urls,
                config=crawl_config,
                dispatcher=dispatcher
            ):
                if result.success:
                    success_count += 1
                    filename = url_to_filename(result.url)
                    filepath = os.path.join(output_dir, filename)
                    with open(filepath, "w", encoding="utf-8") as f:
                        f.write(
                            result.markdown_v2.raw_markdown
                            if hasattr(result, 'markdown_v2') and result.markdown_v2
                            else result.markdown
                        )
                    print(f"[{success_count + fail_count}/{len(pending_urls)}] Saved: {filepath}")
                else:
                    fail_count += 1
                    print(f"[{success_count + fail_count}/{len(pending_urls)}] Error crawling {result.url}: {result.error_message}")

            log_memory("After crawl: ")
            print(f"\nPeak memory usage (MB): {peak_memory // (1024 * 1024)}")
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\n[Interrupted] Crawl stopped by user.")
    finally:
        print(f"\nSummary:")
        print(f"  - Successfully crawled: {success_count}")
        print(f"  - Failed: {fail_count}")
        print(f"  - Files saved to: {output_dir}")
        if skipped:
            print(f"  - Previously completed (skipped): {skipped}")

def resolve_sitemap(arg: str) -> str:
    """Return a sitemap URL from either a known site name or a direct URL."""
    if arg in KNOWN_SITES:
        return KNOWN_SITES[arg]
    if arg.startswith("http"):
        return arg
    raise ValueError(f"Unknown site '{arg}'. Use a full sitemap URL or one of: {', '.join(KNOWN_SITES)}.")


def interactive_select() -> str:
    """Ask the user to pick a site interactively."""
    print("\nAvailable known sites:")
    names = list(KNOWN_SITES.keys())
    for i, name in enumerate(names, 1):
        print(f"  [{i}] {name:<20} {KNOWN_SITES[name]}")
    print(f"  [0] Enter a custom sitemap URL")
    while True:
        choice = input("\nSelect a site (number or name): ").strip()
        if choice.isdigit():
            idx = int(choice)
            if idx == 0:
                return input("Enter sitemap URL: ").strip()
            if 1 <= idx <= len(names):
                return KNOWN_SITES[names[idx - 1]]
        elif choice in KNOWN_SITES:
            return KNOWN_SITES[choice]
        elif choice.startswith("http"):
            return choice
        print("Invalid choice, try again.")


async def main():
    if len(sys.argv) > 1:
        try:
            sitemap_url = resolve_sitemap(sys.argv[1])
        except ValueError as e:
            print(e)
            sys.exit(1)
    else:
        sitemap_url = interactive_select()

    print(f"\nFetching URLs from sitemap: {sitemap_url}")
    urls = get_urls_from_sitemap(sitemap_url)
    if not urls:
        print("No URLs found. Check the sitemap URL and try again.")
        sys.exit(1)

    output_dir = site_output_dir(sitemap_url)
    print(f"Found {len(urls)} URLs to crawl -> saving to: {output_dir}")
    await crawl_parallel(urls, output_dir=output_dir, max_concurrent=10)


if __name__ == "__main__":
    asyncio.run(main())
