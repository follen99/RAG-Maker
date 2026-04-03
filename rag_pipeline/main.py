"""
main.py — Entry point della pipeline RAG.

Uso:
    python main.py pydantic-ai --steps 1,2
    python main.py https://example.com/sitemap.xml --steps 2 --no-files
    python main.py https://www.arera.it/area-operatori/rifiuti --steps 1
    python main.py https://www.arera.it/area-operatori/rifiuti --single-page
"""

import argparse
import asyncio
import sys
from urllib.parse import urlparse

from steps.step1_crawl import CrawlerStep
from steps.step2_extract import ExtractionStep
from steps.step3_embed.embedder import EmbeddingStep
from steps.step4_retrieve import RetrievalStep
from utils.chunk_loader import ChunkLoader

# Mappa dei siti conosciuti (nome breve → URL sitemap)
KNOWN_SITES: dict[str, str] = {
    "pydantic-ai":            "https://ai.pydantic.dev/sitemap.xml",
    "fastapi":                "https://fastapi.tiangolo.com/sitemap.xml",
    "cagliari-porta-a-porta": "https://cagliariportaaporta.it/wp-sitemap.xml",
    "arera":                  "https://www.arera.it/sitemap.xml",
    "localhost":                "http://localhost:8001",
    "personal-website":"https://follen99.github.io/ranauro.giuliano/",
}


def _is_subpage_url(url: str) -> bool:
    """
    Restituisce True se l'URL punta a una sotto-pagina del sito
    (path non vuoto e non è una sitemap XML).
    Es: https://www.arera.it/area-operatori/rifiuti → True
        https://www.arera.it/                       → False
        https://www.arera.it/sitemap.xml            → False
    """
    parsed = urlparse(url)
    path = parsed.path.rstrip("/")
    return bool(path) and not path.lower().endswith(".xml")


def _get_domain_root(url: str) -> str:
    """Ritorna la root del dominio (schema + netloc) dato un qualsiasi URL."""
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Pipeline RAG modulare",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "site",
        help="Nome del sito (es. pydantic-ai), URL della sitemap/homepage, o URL di una sotto-pagina",
    )
    parser.add_argument(
        "--steps",
        default="1,2,3",
        help=(
            "Step da eseguire, separati da virgola (default: '1,2,3')\n"
            "  1 = crawl\n"
            "  2 = extraction\n"
            "  3 = embedding\n"
            "  4 = chatbot RAG interattivo"
        ),
    )
    parser.add_argument(
        "--no-files",
        action="store_true",
        default=False,
        help="Non scaricare i file allegati (PDF, DOCX, XLSX, …)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        default=False,
        help="Forza il re-crawl anche delle pagine già scaricate (step 1)",
    )
    parser.add_argument(
        "--overwrite",
        "--embed-overwrite",
        action="store_true",
        default=False,
        help=(
            "Forza la sovrascrittura in tutti gli step.\n"
            "- Step 1: implica --force (re-crawl delle pagine)\n"
            "- Step 2: ri-processa tutti i file già estratti\n"
            "- Step 3: re-embeda tutti i chunk già embeddati\n"
            "Nota: '--embed-overwrite' è un alias di '--overwrite' (deprecato)."
        ),
    )
    parser.add_argument(
        "--test-url",
        default=None,
        metavar="URL",
        help="Modalità test: scansiona solo questo URL (ignora la sitemap)",
    )
    parser.add_argument(
        "--single-page",
        action="store_true",
        default=False,
        help=(
            "Scrapa solo la pagina passata come argomento 'site', "
            "senza alcuna discovery (né sitemap né BFS).\n"
            "Compatibile con URL di sotto-pagine e con la modalità normale."
        ),
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=3,
        help="Profondità massima BFS (default: 3)",
    )
    parser.add_argument(
        "--interactive-crawl",
        action="store_true",
        default=False,
        help=(
            "Modalità interattiva: esegue prima la discovery degli URL, "
            "mostra la mappa del sito e attende conferma prima di procedere col crawl."
        ),
    )

    args = parser.parse_args()

    # ── Risoluzione URL ────────────────────────────────────────────────────────
    raw_url = KNOWN_SITES.get(args.site, args.site)
    if not raw_url.startswith("http"):
        print(f"[ERROR] URL non valido: {raw_url}")
        sys.exit(1)

    # ── Determinazione modalità crawl ─────────────────────────────────────────
    #
    #  A) --single-page          → scrapa solo raw_url, zero discovery
    #  B) sotto-pagina (no flag) → BFS da raw_url, limitato al dominio radice
    #  C) root / sitemap         → comportamento normale (sitemap + BFS eventuale)
    #
    subpage_mode = _is_subpage_url(raw_url)
    single_page  = args.single_page

    if single_page:
        # Per naming/storage usiamo la root del dominio anche con sotto-pagine
        sitemap_url = _get_domain_root(raw_url) if subpage_mode else raw_url
        bfs_start   = None
        single_url  = raw_url   # passeremo questo come test_url al crawler
    elif subpage_mode:
        sitemap_url = _get_domain_root(raw_url)
        bfs_start   = raw_url
        single_url  = None
    else:
        sitemap_url = raw_url
        bfs_start   = None
        single_url  = None

    steps_to_run   = [s.strip() for s in args.steps.split(",")]
    download_files = not args.no_files

    # Etichetta modalità per il log
    if single_page:
        mode_label = "singola pagina (nessuna discovery)"
    elif subpage_mode:
        mode_label = "BFS da sotto-pagina (nessuna sitemap)"
    else:
        mode_label = "normale (sitemap + BFS)"

    print(f"Site       : {raw_url}")
    print(f"Modalità   : {mode_label}")
    if subpage_mode or single_page:
        print(f"Dominio    : {sitemap_url}")
    print(f"Steps      : {steps_to_run}")
    print(f"Downloads  : {'disabilitato (--no-files)' if not download_files else 'abilitato'}")
    print(f"Force      : {args.force or args.overwrite} (via --force o --overwrite)")
    print(f"Overwrite  : {args.overwrite}")
    if args.test_url:
        print(f"Test URL   : {args.test_url}")
    print()

    # ── Step 1: Crawl ─────────────────────────────────────────────────────────
    if "1" in steps_to_run:
        import os
        import logging
        import json
        
        logger = logging.getLogger(__name__)
        
        crawler = CrawlerStep(
            sitemap_url,
            download_files=download_files,
            bfs_start_url=bfs_start,
            interactive=args.interactive_crawl,
        )
        # --single-page imposta effective_test_url = raw_url (crawl di un solo URL).
        # --test-url resta disponibile per debug indipendente da --single-page.
        effective_test_url = single_url or args.test_url
        
        # Leggi il file di filtro URL se fornito via env var
        url_filter = None
        filter_file = os.environ.get("CRAWL_URL_FILTER_FILE")
        if filter_file and os.path.exists(filter_file):
            try:
                with open(filter_file, 'r') as f:
                    data = json.load(f)
                    # Estrai la lista di URL dalla struttura {"urls": [...]}
                    url_filter = data.get("urls", []) if isinstance(data, dict) else data
                logger.info(f"[CRAWL] URL filter caricato da {filter_file}: {len(url_filter)} URL")
            except Exception as e:
                logger.warning(f"[CRAWL] Errore caricamento filter file: {e}")
        
        await crawler.run(
            test_url=effective_test_url,
            force_recrawl=args.force or args.overwrite,
            max_depth=args.max_depth,
            url_filter=url_filter,
        )

    # ── Step 2: Extraction ────────────────────────────────────────────────────
    if "2" in steps_to_run:
        extractor = ExtractionStep(sitemap_url, overwrite=args.overwrite, process_pdfs=not args.no_files)
        await extractor.run()

    # -------------- NOTA: da qui in poi verranno integrati gli step di Lorenzo

    # ── Step 3: Embedding ─────────────────────────────────────────────────────
    if "3" in steps_to_run:
        embedder = EmbeddingStep(sitemap_url, overwrite=args.overwrite)
        await embedder.run()

    # ── Step 4: Chatbot RAG ───────────────────────────────────────────────────
    if "4" in steps_to_run:
        chatbot = RetrievalStep(sitemap_url)
        await chatbot.run()

    # ---------- TEMP: test rapido chunk loader (da rimuovere) ----------------
    if "5" in steps_to_run:
        site_name = urlparse(sitemap_url).netloc.replace(":", "_")

        print(f"\n[STEP 5] ChunkLoader test — sito: '{site_name}'")
        loader = ChunkLoader()
        docs   = loader.get_documents(site_name)
        total  = len(docs)
        print(f"  Chunk totali caricati : {total}")

        preview_count = min(3, total)
        for i, doc in enumerate(docs[:preview_count], 1):
            m = doc.metadata
            print(f"\n  ── Document {i}/{total} ──────────────────────────────")
            print(f"  chunk_id   : {m.get('chunk_id')}")
            print(f"  source_url : {m.get('source_url')}")
            print(f"  title      : {m.get('title')}")
            print(f"  language   : {m.get('language')}  |  doc_type: {m.get('doc_type')}")
            print(f"  tokens     : {m.get('token_count')}  |  chunk {m.get('chunk_index')}/{m.get('total_chunks')}")
            snippet = doc.page_content[:200].replace("\n", " ")
            print(f"  content    : {snippet}{'…' if len(doc.page_content) > 200 else ''}")
        print()
    # -------------------------------------------------------------------------


if __name__ == "__main__":
    asyncio.run(main())