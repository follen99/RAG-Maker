import argparse
import asyncio
import sys
from steps.step1_crawl import CrawlerStep
from steps.step2_extract import ExtractionStep

# Mappa dei siti conosciuti
KNOWN_SITES = {
    "pydantic-ai": "https://ai.pydantic.dev/sitemap.xml",
    "fastapi": "https://fastapi.tiangolo.com/sitemap.xml",
    "cagliari-porta-a-porta": "https://cagliariportaaporta.it/wp-sitemap.xml",
}

async def main():
    parser = argparse.ArgumentParser(description="Pipeline RAG modulare")
    parser.add_argument("site", help="Nome del sito (es. pydantic-ai) o URL della sitemap")
    parser.add_argument("--steps", default="1,2", help="Step da eseguire (es. '1' o '1,2' o '2')")
    
    args = parser.parse_args()

    # Risoluzione URL
    sitemap_url = KNOWN_SITES.get(args.site, args.site)
    if not sitemap_url.startswith("http"):
        print(f"URL non valido: {sitemap_url}")
        sys.exit(1)

    steps_to_run = args.steps.split(",")

    # --- Step 1: Scaricamento ---
    if "1" in steps_to_run:
        crawler = CrawlerStep(sitemap_url)
        await crawler.run()

    # --- Step 2: Estrazione ---
    if "2" in steps_to_run:
        extractor = ExtractionStep(sitemap_url)
        await extractor.run()

if __name__ == "__main__":
    asyncio.run(main())