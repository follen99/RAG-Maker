import os
import asyncio
import threading
import queue
import requests
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
import random
import time
import hashlib
import re
from xml.etree import ElementTree
from typing import List, Set, Optional
from urllib.parse import urlparse, urljoin, urlunparse, urlencode, parse_qs, urldefrag
from fake_useragent import UserAgent
from collections import deque

from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode, MemoryAdaptiveDispatcher, RateLimiter, DefaultMarkdownGenerator
from utils import url_to_filename, get_site_name
from config import RAW_DIR


# ---------------------------------------------------------------------------
# JS injected into every page to:
#  1. Expand ALL paginated tables (ninja_footable, DataTables, ag-Grid, generic)
#  2. Trigger lazy-load / infinite-scroll until no new content appears
#  3. Remove UI noise (buttons, nav, cookie banners, etc.) BEFORE markdown conversion
# ---------------------------------------------------------------------------
_JS_CODE = """
await (async () => {

    const sleep = ms => new Promise(r => setTimeout(r, ms));

    // ── 1. INFINITE SCROLL / LAZY LOAD ──────────────────────────────────────
    // Wait for the initial paint before scrolling
    await new Promise(resolve => {
        if (document.readyState === 'complete') { resolve(); return; }
        window.addEventListener('load', resolve, { once: true });
        setTimeout(resolve, 5000);  // safety cap
    });

    let lastHeight = 0;
    let stableCount = 0;
    for (let i = 0; i < 15; i++) {
        window.scrollTo(0, document.body.scrollHeight);
        await sleep(500);
        const newHeight = document.body.scrollHeight;
        if (newHeight === lastHeight) {
            stableCount++;
            if (stableCount >= 2) break;
        } else {
            stableCount = 0;
        }
        lastHeight = newHeight;
    }
    window.scrollTo(0, 0);

    // ── 2. PAGINATED TABLES ─────────────────────────────────────────────────
    const paginatedTables = new Set();
    document.querySelectorAll('table.ninja_footable, table.foo-table, table[data-footable-id]')
        .forEach(t => paginatedTables.add(t));
    document.querySelectorAll('.dataTables_wrapper table, table.dataTable')
        .forEach(t => paginatedTables.add(t));
    document.querySelectorAll('table').forEach(t => {
        const parent = t.parentElement;
        if (!parent) return;
        const hasPager = parent.querySelector(
            '[class*="paginat"], [class*="page-nav"], [aria-label*="page"], ' +
            'li[data-page], .next, .pagination'
        );
        if (hasPager) paginatedTables.add(t);
    });

    for (const table of paginatedTables) {
        const tbody = table.querySelector('tbody');
        if (!tbody) continue;

        const collectedRows = [];
        const seenData = new Set();

        const collectRows = () => {
            let addedNew = false;
            tbody.querySelectorAll('tr:not(.footable-detail-row):not([style*="display: none"])')
                .forEach(row => {
                    const text = row.innerText.trim();
                    if (text && !seenData.has(text)) {
                        seenData.add(text);
                        collectedRows.push(row.cloneNode(true));
                        addedNew = true;
                    }
                });
            return addedNew;
        };

        collectRows();  // first page

        for (let page = 0; page < 500; page++) {
            let nextBtn =
                table.querySelector('li.footable-page-nav[data-page="next"]:not(.disabled)') ||
                table.closest('.dataTables_wrapper')
                    ?.querySelector('.paginate_button.next:not(.disabled)') ||
                table.parentElement?.querySelector(
                    '.pagination .next:not(.disabled), ' +
                    '[aria-label="Next"]:not([disabled]), ' +
                    'li[data-page="next"]:not(.disabled)'
                );

            if (!nextBtn) break;
            const clickTarget = nextBtn.tagName === 'A' ? nextBtn : (nextBtn.querySelector('a') || nextBtn);
            clickTarget.click();
            await sleep(800);
            const added = collectRows();
            if (!added) break;
        }

        tbody.innerHTML = '';
        collectedRows.forEach(r => tbody.appendChild(r));
        table.querySelectorAll('thead form, tfoot, .dataTables_paginate, .footable-pagination')
            .forEach(el => el.remove());
    }

    // ── 3. EXPAND COLLAPSED SECTIONS ────────────────────────────────────────
    // Click every toggle/accordion button that is currently collapsed so the
    // hidden content becomes part of the DOM before markdown conversion.
    //
    // Covered patterns:
    //   • aria-expanded="false"  (standard ARIA – covers w-tabs, Bootstrap, etc.)
    //   • details/summary        (native HTML5 collapsible)
    //   • [data-toggle], [data-bs-toggle]  (Bootstrap 4/5 collapse)
    //   • .accordion-button.collapsed  (Bootstrap 5 accordion)
    //   • [class*="toggle"]:not([aria-expanded="true"])
    const expandSelectors = [
        'button[aria-expanded="false"]',
        '[role="button"][aria-expanded="false"]',
        '[aria-expanded="false"][aria-controls]',
        '.accordion-button.collapsed',
        '[data-toggle="collapse"]:not(.collapsed)',   // Bootstrap 4
        '[data-bs-toggle="collapse"]',                 // Bootstrap 5
        'summary',                                     // <details><summary>
        '[class*="toggle"]:not([aria-expanded="true"])',
        '[class*="accordion"]:not([aria-expanded="true"]) > [class*="header"]',
        '[class*="accordion"]:not([aria-expanded="true"]) > [class*="title"]',
    ];

    for (const sel of expandSelectors) {
        const triggers = Array.from(document.querySelectorAll(sel));
        for (const trigger of triggers) {
            try {
                // Skip if it's inside a nav/cookie/chat widget – those get
                // removed in the next step anyway and we don't want to open
                // login modals or cookie preference panels.
                const skipParent = trigger.closest(
                    'nav, [id*="cookie"], [class*="cookie"], [id*="consent"], ' +
                    '[class*="consent"], [id*="gdpr"], [id*="chat"], [id*="intercom"]'
                );
                if (skipParent) continue;

                // For <details>, just set the open attribute directly.
                if (trigger.tagName === 'SUMMARY') {
                    trigger.parentElement.setAttribute('open', '');
                    continue;
                }

                trigger.click();
                // Small yield so CSS transitions / JS callbacks can fire.
                await sleep(120);
            } catch (_) { /* ignore individual failures */ }
        }
    }

    // One final wait for any async content triggered by the clicks above.
    await sleep(400);

    // ── 4. REMOVE UI NOISE ──────────────────────────────────────────────────
    // NOTE: 'button' is intentionally NOT in this list. Buttons that were
    // content-expanders have already done their job above; removing all
    // <button> elements here would also strip legitimate inline CTA text
    // (e.g. "Scarica PDF") that appears inside accordion panels.
    const noiseSelectors = [
        'nav', 'footer', 'header', 'aside', 'form',
        '[role="navigation"]', '[role="banner"]', '[role="complementary"]', '[role="search"]',
        '[type="submit"]',
        '[id*="cookie"]', '[class*="cookie"]',
        '[id*="consent"]', '[class*="consent"]',
        '[id*="gdpr"]',   '[class*="gdpr"]',
        '[id*="chat"]',   '[class*="chat-widget"]',
        '[id*="intercom"]', '[class*="drift"]',
        '[class*="share"]', '[class*="social"]',
        '[class*="sticky"]', '[class*="announcement"]',
        '[class*="topbar"]', '[class*="top-bar"]',
        '[class*="spacer"]', '[aria-hidden="true"]',
    ];
    noiseSelectors.forEach(sel => {
        document.querySelectorAll(sel).forEach(el => el.remove());
    });

})();
"""

# Sentinel used to signal the download worker thread to shut down
_DOWNLOAD_STOP = object()

_DOWNLOADABLE_EXTENSIONS = ('.pdf', '.doc', '.docx', '.xls', '.xlsx', '.csv')


# ---------------------------------------------------------------------------
# Canonical URL normalisation
# ---------------------------------------------------------------------------
def _canonical(url: str) -> str:
    """Strip fragments, lowercase host, remove tracking params, normalise trailing slash."""
    url, _ = urldefrag(url)
    p = urlparse(url)
    _TRACKING = {'utm_source', 'utm_medium', 'utm_campaign', 'utm_term',
                 'utm_content', 'fbclid', 'gclid', 'ref', 'source'}
    qs    = {k: v for k, v in parse_qs(p.query).items() if k not in _TRACKING}
    query = urlencode({k: v[0] for k, v in qs.items()}, quote_via=lambda s, *_: s)
    path  = p.path.rstrip('/') or '/'
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, p.params, query, ''))


# ---------------------------------------------------------------------------
# CrawlerStep
# ---------------------------------------------------------------------------
class CrawlerStep:
    def __init__(self, sitemap_url: str, download_files: bool = True):
        """
        Parameters
        ----------
        sitemap_url    : URL of the sitemap (or homepage – BFS fallback will kick in).
        download_files : When False, linked PDFs / DOCX / XLSX are never downloaded.
        """
        self.sitemap_url    = sitemap_url
        self.download_files = download_files
        self.site_name      = get_site_name(sitemap_url)
        self.base_url       = f"{urlparse(sitemap_url).scheme}://{urlparse(sitemap_url).netloc}"
        self.output_dir     = os.path.join(RAW_DIR, self.site_name)
        os.makedirs(self.output_dir, exist_ok=True)

        self.downloads_dir = os.path.join(self.output_dir, "downloads")
        if self.download_files:
            os.makedirs(self.downloads_dir, exist_ok=True)

        self.ua = UserAgent()

        # Thread-safe queue consumed by the dedicated download worker thread.
        # Items are file URL strings; _DOWNLOAD_STOP signals shutdown.
        self._dl_queue: queue.Queue               = queue.Queue()
        self._dl_thread: Optional[threading.Thread] = None

    # =========================================================================
    # Background download worker
    # =========================================================================

    def _download_worker(self):
        """
        Blocking loop that drains self._dl_queue.
        Runs in its own daemon thread so it never stalls the async crawler.
        """
        print("[DOWNLOAD WORKER] Thread started")
        while True:
            item = self._dl_queue.get()
            if item is _DOWNLOAD_STOP:
                print("[DOWNLOAD WORKER] Shutdown signal received – exiting")
                self._dl_queue.task_done()
                break
            file_url: str = item
            try:
                file_url = urljoin(self.base_url, file_url)
                filename = os.path.basename(urlparse(file_url).path)
                if not filename:
                    continue

                filepath = os.path.join(self.downloads_dir, filename)

                # Idempotency: skip files already on disk
                if os.path.exists(filepath):
                    print(f"[DOWNLOAD] Already exists, skipping: {filename}")
                    continue

                print(f"[DOWNLOAD] ↓ {filename}")
                r = self._fetch(file_url, timeout=60, stream=True, verify_ssl=False)
                if not r:
                    print(f"[DOWNLOAD] ✗ No response for: {filename}")
                    continue
                with open(filepath, 'wb') as f:
                    for chunk in r.iter_content(8192):
                        f.write(chunk)
                print(f"[DOWNLOAD] ✓ Saved: {filename}")
            except Exception as e:
                print(f"[DOWNLOAD ERROR] {file_url}: {e}")
            finally:
                self._dl_queue.task_done()

    def _start_download_worker(self):
        """Spin up the download thread (safe to call multiple times)."""
        if not self.download_files:
            return
        if self._dl_thread and self._dl_thread.is_alive():
            return
        self._dl_thread = threading.Thread(
            target=self._download_worker,
            name="file-download-worker",
            daemon=True,  # auto-killed if the main process exits unexpectedly
        )
        self._dl_thread.start()

    def _stop_download_worker(self):
        """Signal the worker to stop and block until all queued downloads finish."""
        if not self.download_files or self._dl_thread is None:
            return
        remaining = self._dl_queue.qsize()
        if remaining:
            print(f"[DOWNLOAD WORKER] Waiting for {remaining} pending download(s) …")
        self._dl_queue.put(_DOWNLOAD_STOP)
        self._dl_thread.join()

    def _enqueue_file(self, href: str):
        """Push a file URL onto the download queue. No-op when downloads are disabled."""
        if self.download_files:
            self._dl_queue.put(href)

    # =========================================================================
    # HTTP helpers
    # =========================================================================

    def _get_human_headers(self) -> dict:
        return {
            "User-Agent": self.ua.random,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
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

    def _fetch(self, url: str, timeout: int = 15,
               stream: bool = False, verify_ssl: bool = True) -> Optional[requests.Response]:
        """GET with retry + exponential back-off."""
        for attempt in range(3):
            try:
                time.sleep(random.uniform(0.5, 1.5) * (attempt + 1))
                r = requests.get(url, headers=self._get_human_headers(),
                                 timeout=timeout, stream=stream, verify=verify_ssl)
                r.raise_for_status()
                return r
            except requests.exceptions.HTTPError as e:
                code = e.response.status_code if e.response else 0
                print(f"  [{code}] {url}  attempt {attempt+1}/3")
                if code not in (403, 429, 503):
                    return None
            except Exception as e:
                print(f"  [ERR] {url}: {e}  attempt {attempt+1}/3")
        return None

    # =========================================================================
    # Sitemap discovery & parsing
    # =========================================================================

    def _parse_sitemap_recursive(self, url: str, collected: Set[str], depth: int = 0):
        if depth > 4:
            return
        r = self._fetch(url)
        if not r:
            return
        try:
            root = ElementTree.fromstring(r.content)
            ns   = {'ns': 'http://www.sitemaps.org/schemas/sitemap/0.9'}

            sub_sitemaps = root.findall('.//ns:sitemap/ns:loc', ns)
            if sub_sitemaps:
                print(f"  → Sitemap index: {len(sub_sitemaps)} children")
                for loc in sub_sitemaps:
                    self._parse_sitemap_recursive(loc.text.strip(), collected, depth + 1)
                return

            skip_ext = ('.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg',
                        '.json', '.xml', '.css', '.js')
            added = 0
            for loc in root.findall('.//ns:url/ns:loc', ns):
                u = loc.text.strip()
                if not u.lower().endswith(skip_ext):
                    canon = _canonical(u)
                    if canon not in collected:
                        collected.add(canon)
                        added += 1
            print(f"  → {added} URLs from {url}")
        except ElementTree.ParseError as e:
            print(f"  [XML ERROR] {url}: {e}")

    def _get_sitemap_urls_from_robots(self) -> List[str]:
        r = self._fetch(f"{self.base_url}/robots.txt")
        if not r:
            return []
        found = [line.split(':', 1)[1].strip()
                 for line in r.text.splitlines()
                 if line.strip().lower().startswith('sitemap:')]
        print(f"  [robots.txt] {len(found)} sitemap directive(s)")
        return found

    def _discover_sitemap_candidates(self) -> List[str]:
        base = self.base_url
        return [
            self.sitemap_url,
            f"{base}/sitemap.xml",
            f"{base}/sitemap_index.xml",
            f"{base}/wp-sitemap.xml",
            f"{base}/sitemap/sitemap.xml",
            f"{base}/page-sitemap.xml",
            f"{base}/post-sitemap.xml",
        ]

    def get_urls_from_sitemap(self) -> List[str]:
        collected: Set[str] = set()

        for sm in self._get_sitemap_urls_from_robots():
            self._parse_sitemap_recursive(sm, collected)

        if not collected:
            for candidate in self._discover_sitemap_candidates():
                r = self._fetch(candidate)
                if r and b'<' in r.content[:50]:
                    print(f"[SITEMAP] Using: {candidate}")
                    self._parse_sitemap_recursive(candidate, collected)
                    break

        return list(collected)

    # =========================================================================
    # BFS link-crawler fallback (when no sitemap is available)
    # =========================================================================

    def _crawl_links_bfs(self, start_url: str, max_pages: int = 500) -> List[str]:
        print(f"[FALLBACK] No sitemap found – BFS crawl from {start_url}")
        base_netloc  = urlparse(start_url).netloc
        visited: Set[str] = set()
        bfs_queue: deque  = deque([_canonical(start_url)])

        disallowed: Set[str] = set()
        r = self._fetch(f"{self.base_url}/robots.txt")
        if r:
            for line in r.text.splitlines():
                if line.strip().lower().startswith('disallow:'):
                    p = line.split(':', 1)[1].strip()
                    if p:
                        disallowed.add(p)

        while bfs_queue and len(visited) < max_pages:
            url = bfs_queue.popleft()
            if url in visited:
                continue
            if any(url.startswith(self.base_url + d) for d in disallowed if d != '/'):
                continue

            visited.add(url)
            time.sleep(random.uniform(0.3, 0.8))
            resp = self._fetch(url)
            if not resp or 'text/html' not in resp.headers.get('Content-Type', ''):
                continue

            for href in re.findall(r'href=["\']([^"\'#?\s]+)', resp.text):
                absolute = urljoin(url, href)
                parsed   = urlparse(absolute)
                if parsed.netloc != base_netloc or parsed.scheme not in ('http', 'https'):
                    continue
                canon = _canonical(absolute)
                if canon not in visited:
                    bfs_queue.append(canon)

        print(f"[FALLBACK] BFS discovered {len(visited)} pages")
        return list(visited)

    # =========================================================================
    # Main entry point
    # =========================================================================

    async def run(self, test_url: Optional[str] = None, force_recrawl: bool = False):
        """
        Parameters
        ----------
        test_url      : If set, crawl only this single URL (sitemap is ignored).
        force_recrawl : If True, re-crawl and overwrite pages that were already saved.
        """
        if test_url:
            print(f"\n[TEST MODE] Single URL: {test_url}")
            urls = [_canonical(test_url)]
        else:
            urls = self.get_urls_from_sitemap()
            if not urls:
                urls = self._crawl_links_bfs(self.base_url)

        if not urls:
            print("[ABORT] No URLs found.")
            return

        # Deduplication via canonical form
        urls = list(dict.fromkeys(_canonical(u) for u in urls))

        # ── Skip pages that are already on disk ───────────────────────────────
        if force_recrawl:
            pending = urls
            print(f"Total: {len(urls)} | force_recrawl=True → processing all")
        else:
            pending, skipped = [], 0
            for u in urls:
                if os.path.exists(os.path.join(self.output_dir, url_to_filename(u) + ".md")):
                    skipped += 1
                else:
                    pending.append(u)
            print(f"Total: {len(urls)} | Already saved: {skipped} | To crawl: {len(pending)}")

        if not pending:
            print("Nothing new to crawl.")
            return

        # ── Start background download thread BEFORE the crawl loop ───────────
        self._start_download_worker()
        status = "enabled (background thread)" if self.download_files else "disabled"
        print(f"[FILES] File downloads: {status}")

        # ── Crawl4AI setup ────────────────────────────────────────────────────
        browser_config = BrowserConfig(
            headless=True,
            user_agent=self.ua.random,
            extra_args=[
                "--disable-gpu",
                "--no-sandbox",
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
            ]
        )

        crawl_config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            # Total budget per page. Our JS can take up to ~30 s on heavily
            # paginated tables; networkidle is NOT used so this is purely a
            # safety cap against truly hung pages.
            page_timeout=60000,
            mean_delay=2.0,
            excluded_tags=[
                'nav', 'footer', 'header', 'aside',
                'form', 'button', 'script', 'style',
                'noscript', 'iframe', 'svg', 'canvas',
            ],
            remove_overlay_elements=True,
            markdown_generator=DefaultMarkdownGenerator(
                options={
                    "ignore_links":  True,
                    "ignore_images": True,
                    "body_width":    0,
                }
            ),
            magic=True,
            simulate_user=True,
            # Give the JS injection time to finish its work (scroll + table
            # pagination) before we read the DOM. This replaces wait_for=
            # "networkidle" which times out on sites with persistent XHR
            # polling (analytics, chat widgets, etc.).
            delay_before_return_html=3.0,
            js_code=_JS_CODE,
            # wait_for is intentionally omitted: we rely on delay_before_return_html
            # instead of a network-idle gate that never fires on real-world sites.
        )

        dispatcher = MemoryAdaptiveDispatcher(
            memory_threshold_percent=80.0,
            max_session_permit=3,
            rate_limiter=RateLimiter(base_delay=(1.5, 3.5), max_retries=3),
        )

        print("Starting AsyncWebCrawler …")
        async with AsyncWebCrawler(config=browser_config) as crawler:
            chunk_size = 10
            for i in range(0, len(pending), chunk_size):
                batch = pending[i:i + chunk_size]
                print(f"\nBatch {i // chunk_size + 1}: URLs {i+1}–{i+len(batch)}")

                try:
                    results = await crawler.arun_many(
                        urls=batch, config=crawl_config, dispatcher=dispatcher
                    )
                except Exception as e:
                    print(f"[BATCH ERROR] {e} – skipping batch")
                    continue

                for result in results:
                    if result.success:
                        content = result.markdown.raw_markdown if result.markdown else ""
                        if not content.strip():
                            print(f"[SKIP] Empty content: {result.url}")
                            continue

                        content_hash = hashlib.md5(content.encode()).hexdigest()
                        filename     = url_to_filename(result.url) + ".md"
                        filepath     = os.path.join(self.output_dir, filename)

                        with open(filepath, "w", encoding="utf-8") as f:
                            f.write(f"---\nurl: {result.url}\nhash: {content_hash}\n---\n\n")
                            f.write(content)
                        print(f"[CRAWL] ✓ {filename}")

                        # Push downloadable links onto the background queue –
                        # the crawler loop is NOT blocked by this.
                        if hasattr(result, 'links') and isinstance(result.links, dict):
                            all_links = (result.links.get("internal", []) +
                                         result.links.get("external", []))
                            for link_obj in all_links:
                                href = link_obj.get("href", "")
                                if href.lower().endswith(_DOWNLOADABLE_EXTENSIONS):
                                    self._enqueue_file(href)
                    else:
                        print(f"[ERROR] {result.url}: {result.error_message}")

                await asyncio.sleep(2)  # polite pause between batches

        # Crawl finished – signal the download worker and wait for it to drain
        self._stop_download_worker()
        print("[DONE] Crawl complete.")