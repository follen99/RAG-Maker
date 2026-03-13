"""
main.py — Entry point della pipeline RAG.

Uso:
    python main.py pydantic-ai --steps 1,2
    python main.py https://example.com/sitemap.xml --steps 2 --no-files
"""

import argparse
import asyncio
import sys

from steps.step1_crawl import CrawlerStep
from steps.step2_extract import ExtractionStep
from steps.step3_embed.embedder import EmbeddingStep
from steps.step4_retrieve import RetrievalStep
from steps.step3_load.chunk_loader import ChunkLoader

# Mappa dei siti conosciuti (nome breve → URL sitemap)
KNOWN_SITES: dict[str, str] = {
    "pydantic-ai":            "https://ai.pydantic.dev/sitemap.xml",
    "fastapi":                "https://fastapi.tiangolo.com/sitemap.xml",
    "cagliari-porta-a-porta": "https://cagliariportaaporta.it/wp-sitemap.xml",
    "localhost":                "http://localhost:8000",
}


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Pipeline RAG modulare",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "site",
        help="Nome del sito (es. pydantic-ai) o URL della sitemap/homepage",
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
        action="store_true",
        default=False,
        help=(
            "Step 2: ri-processa tutti i file anche se già nel registro.\n"
            "Utile dopo modifiche al prompting o alla pipeline di estrazione."
        ),
    )
    parser.add_argument(
        "--embed-overwrite",
        action="store_true",
        default=False,
        help=(
            "Step 3: re-embeda tutti i chunk anche se già embeddati.\n"
            "Usare dopo aver cambiato modello di embedding o ricreato il vectorstore."
        ),
    )
    parser.add_argument(
        "--test-url",
        default=None,
        metavar="URL",
        help="Modalità test: scansiona solo questo URL (ignora la sitemap)",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=3,
        help="Profondità massima BFS se manca la sitemap (default: 3)",
    )

    args = parser.parse_args()

    # Risoluzione URL
    sitemap_url = KNOWN_SITES.get(args.site, args.site)
    if not sitemap_url.startswith("http"):
        print(f"[ERROR] URL non valido: {sitemap_url}")
        sys.exit(1)

    steps_to_run   = [s.strip() for s in args.steps.split(",")]
    download_files = not args.no_files

    print(f"Site       : {sitemap_url}")
    print(f"Steps      : {steps_to_run}")
    print(f"Downloads  : {'disabilitato (--no-files)' if not download_files else 'abilitato'}")
    print(f"Force      : {args.force}")
    print(f"Overwrite  : {args.overwrite}")
    print(f"EmbedOverwr: {args.embed_overwrite}")
    if args.test_url:
        print(f"Test URL   : {args.test_url}")
    print()

    # ── Step 1: Crawl ─────────────────────────────────────────────────────────
    if "1" in steps_to_run:
        crawler = CrawlerStep(sitemap_url, download_files=download_files)
        await crawler.run(
            test_url=args.test_url,
            force_recrawl=args.force,
            max_depth=args.max_depth,
        )

    # ── Step 2: Extraction ────────────────────────────────────────────────────
    if "2" in steps_to_run:
        extractor = ExtractionStep(sitemap_url, overwrite=args.overwrite, process_pdfs=not args.no_files)
        await extractor.run()

    # -------------- NOTA: da qui in poi verranno integrati gli step di Lorenzo

    # ── Step 3: Embedding ─────────────────────────────────────────────────────
    if "3" in steps_to_run:
        embedder = EmbeddingStep(sitemap_url, overwrite=args.embed_overwrite)
        await embedder.run()

    # ── Step 4: Chatbot RAG ───────────────────────────────────────────────────
    if "4" in steps_to_run:
        chatbot = RetrievalStep(sitemap_url)
        await chatbot.run()

    # ---------- TEMP: test rapido chunk loader (da rimuovere) ----------------
    if "5" in steps_to_run:
        # Stessa convenzione degli altri step: ricava il nome cartella dal netloc
        # di sitemap_url (già risolto sopra), sostituendo ":" con "_"
        from urllib.parse import urlparse
        site_name = urlparse(sitemap_url).netloc.replace(":", "_")
 
        print(f"\n[STEP 5] ChunkLoader test — sito: '{site_name}'")
        loader = ChunkLoader()
        docs   = loader.get_documents(site_name)
        total  = len(docs)
        print(f"  Chunk totali caricati : {total}")
 
        # Stampo solo 3 Documents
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