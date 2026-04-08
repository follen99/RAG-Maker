#!/usr/bin/env python3
"""Build a deterministic ground-truth text index for the local test website.

This script renders site pages with Playwright, triggers dynamic interactions,
extracts text from web pages (including shadow DOM and iframe srcdoc content),
and extracts text from local documents (PDF/MD/TXT).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import socket
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import fitz  # PyMuPDF
from playwright.sync_api import sync_playwright

import http.server
import socketserver


ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = ROOT / "docs"
OUT_DIR = ROOT / "ground_truth_index"
CANONICAL_BASE_URL = "http://localhost:8001"


ROUTES = [
    "/",
    "/pricing",
    "/careers",
    "/case-studies",
    "/tech/stack",
    "/tech/api",
    "/resources/blog",
    "/resources/webinars",
]


class _ReusableTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


class _SiteHandler(http.server.SimpleHTTPRequestHandler):
    routes = {
        "/": "/index.html",
        "/pricing": "/company/pricing.html",
        "/careers": "/company/careers.html",
        "/case-studies": "/company/case-studies.html",
        "/tech/stack": "/tech/stack.html",
        "/tech/api": "/tech/api.html",
        "/resources/blog": "/resources/blog.html",
        "/resources/webinars": "/resources/webinars.html",
    }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self) -> None:
        if self.path in self.routes:
            self.path = self.routes[self.path]
        super().do_GET()

    def log_message(self, fmt: str, *args: Any) -> None:
        # Keep output clean for deterministic test logs.
        return


@dataclass
class PageRecord:
    kind: str
    source: str
    output_base: str
    title: str
    visible_text_sha256: str
    dom_text_sha256: str
    visible_text_len: int
    dom_text_len: int
    discovered_links: list[str]


@dataclass
class DocRecord:
    kind: str
    source: str
    output_text: str
    text_sha256: str
    text_len: int
    page_count: int | None


def _slug_from_url(url: str) -> str:
    parsed = urlparse(url)
    path = parsed.path.strip("/")
    if not path:
        return "index"
    slug = path.replace("/", "_")
    return re.sub(r"[^a-zA-Z0-9._-]", "_", slug)


def _normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _start_server() -> tuple[_ReusableTCPServer, str]:
    port = _find_free_port()
    server = _ReusableTCPServer(("127.0.0.1", port), _SiteHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    return server, base_url


def _collect_dom_text_script() -> str:
        return r"""
() => {
  function collapse(s) {
        return (s || '').replace(/\u00a0/g, ' ').replace(/\s+/g, ' ').trim();
  }

  function pushText(lines, raw) {
    const t = collapse(raw);
    if (t) lines.push(t);
  }

  function collectFromNode(root, lines) {
    if (!root) return;

    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = walker.nextNode())) {
      const p = n.parentElement;
      if (!p) continue;
      const tag = p.tagName ? p.tagName.toLowerCase() : '';
      if (['script', 'style', 'noscript'].includes(tag)) continue;
      pushText(lines, n.nodeValue);
    }

    const elements = root.querySelectorAll ? root.querySelectorAll('*') : [];
    elements.forEach((el) => {
      if (el.shadowRoot) {
        collectFromNode(el.shadowRoot, lines);
      }
    });
  }

  const lines = [];
  collectFromNode(document, lines);

  // iframe srcdoc / same-origin iframe
  document.querySelectorAll('iframe').forEach((f) => {
    try {
      const d = f.contentDocument;
      if (d) collectFromNode(d, lines);
    } catch (e) {
      // ignore cross-origin frames
    }
  });

    return lines.join('\n');
}
"""


def _canonicalize_url(url: str, runtime_base: str, canonical_base: str) -> str:
    parsed = urlparse(url)
    runtime = urlparse(runtime_base)
    canonical = urlparse(canonical_base)

    if parsed.scheme in {"http", "https"} and parsed.netloc == runtime.netloc:
        path = parsed.path or "/"
        out = f"{canonical.scheme}://{canonical.netloc}{path}"
        if parsed.query:
            out += f"?{parsed.query}"
        if parsed.fragment:
            out += f"#{parsed.fragment}"
        return out
    return url


def _extract_page(
    page,
    url: str,
    runtime_base: str,
    canonical_base: str,
) -> tuple[str, str, str, list[str]]:
    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(2500)

    # Trigger known dynamic controls.
    for selector in [
        ".accordion-header",
        ".tab-btn",
        ".load-more-btn",
        ".modal-trigger",
        "details > summary",
    ]:
        count = page.locator(selector).count()
        for i in range(count):
            locator = page.locator(selector).nth(i)
            try:
                locator.click(timeout=800)
                page.wait_for_timeout(100)
            except Exception:
                continue

    page.wait_for_timeout(1200)

    title = page.title().strip()
    visible_text = _normalize_text(page.locator("body").inner_text())
    dom_text = _normalize_text(page.evaluate(_collect_dom_text_script()))

    links = page.eval_on_selector_all(
        "a[href]",
        "els => els.map(e => e.href).filter(Boolean)",
    )
    links = sorted(
        {
            _canonicalize_url(link.strip(), runtime_base, canonical_base)
            for link in links
            if link and link.strip()
        }
    )
    return title, visible_text, dom_text, links


def _extract_pdf_text(path: Path) -> tuple[str, int]:
    doc = fitz.open(path)
    try:
        chunks: list[str] = []
        for page in doc:
            text = page.get_text("text")
            if text:
                chunks.append(text)
        return _normalize_text("\n\n".join(chunks)), len(doc)
    finally:
        doc.close()


def _extract_text_doc(path: Path) -> str:
    return _normalize_text(path.read_text(encoding="utf-8", errors="ignore"))


def build() -> None:
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)

    pages_dir = OUT_DIR / "pages"
    docs_dir = OUT_DIR / "documents"
    pages_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)

    server, base_url = _start_server()
    started = datetime.now(timezone.utc).isoformat()

    page_records: list[PageRecord] = []
    doc_records: list[DocRecord] = []

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context()
            page = context.new_page()

            for route in ROUTES:
                runtime_url = urljoin(base_url, route)
                canonical_url = urljoin(CANONICAL_BASE_URL, route)
                slug = _slug_from_url(canonical_url)
                title, visible_text, dom_text, links = _extract_page(
                    page,
                    runtime_url,
                    base_url,
                    CANONICAL_BASE_URL,
                )

                visible_path = pages_dir / f"{slug}.visible.txt"
                dom_path = pages_dir / f"{slug}.dom.txt"
                meta_path = pages_dir / f"{slug}.meta.json"

                visible_path.write_text(visible_text + "\n", encoding="utf-8")
                dom_path.write_text(dom_text + "\n", encoding="utf-8")

                record = PageRecord(
                    kind="page",
                    source=canonical_url,
                    output_base=str((pages_dir / slug).relative_to(OUT_DIR)),
                    title=title,
                    visible_text_sha256=_sha256(visible_text),
                    dom_text_sha256=_sha256(dom_text),
                    visible_text_len=len(visible_text),
                    dom_text_len=len(dom_text),
                    discovered_links=links,
                )
                meta_path.write_text(json.dumps(asdict(record), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                page_records.append(record)

            context.close()
            browser.close()

        # Include all local documents in /docs that could be extracted by scraper.
        for path in sorted(DOCS_DIR.glob("*")):
            if path.is_dir():
                continue
            suffix = path.suffix.lower()
            out_name = f"{path.stem}.txt"
            out_path = docs_dir / out_name

            if suffix == ".pdf":
                text, page_count = _extract_pdf_text(path)
            elif suffix in {".md", ".txt", ".html", ".htm"}:
                text, page_count = _extract_text_doc(path), None
            else:
                continue

            out_path.write_text(text + "\n", encoding="utf-8")
            rel_out = str(out_path.relative_to(OUT_DIR))
            source_rel = str(path.relative_to(ROOT))
            doc_records.append(
                DocRecord(
                    kind="document",
                    source=source_rel,
                    output_text=rel_out,
                    text_sha256=_sha256(text),
                    text_len=len(text),
                    page_count=page_count,
                )
            )

    finally:
        server.shutdown()
        server.server_close()

    canonical_parts: list[str] = []
    for rec in sorted(page_records, key=lambda r: r.source):
        slug = _slug_from_url(rec.source)
        dom_path = pages_dir / f"{slug}.dom.txt"
        canonical_parts.append(f"=== PAGE: {rec.source} ===")
        canonical_parts.append(dom_path.read_text(encoding="utf-8").strip())

    for rec in sorted(doc_records, key=lambda r: r.source):
        canonical_parts.append(f"=== DOCUMENT: {rec.source} ===")
        canonical_parts.append((OUT_DIR / rec.output_text).read_text(encoding="utf-8").strip())

    canonical_text = _normalize_text("\n\n".join(canonical_parts))
    canonical_path = OUT_DIR / "all_text_canonical.txt"
    canonical_path.write_text(canonical_text + "\n", encoding="utf-8")

    manifest = {
        "generated_at_utc": started,
        "source_root": str(ROOT),
        "output_root": str(OUT_DIR),
        "routes": ROUTES,
        "page_count": len(page_records),
        "document_count": len(doc_records),
        "page_records": [asdict(r) for r in page_records],
        "document_records": [asdict(r) for r in doc_records],
        "all_text_canonical": {
            "path": str(canonical_path.relative_to(OUT_DIR)),
            "sha256": _sha256(canonical_text),
            "length": len(canonical_text),
        },
    }
    (OUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    t0 = time.time()
    build()
    elapsed = time.time() - t0
    print(f"[OK] Ground truth index generated in {OUT_DIR} ({elapsed:.2f}s)")