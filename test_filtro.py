# test_url_filter.py
import sys
import asyncio
import json
import tempfile
sys.path.insert(0, 'rag_pipeline')

from steps.step1_crawl.crawler import CrawlerStep

async def test():
    crawler = CrawlerStep(
        "https://ai.pydantic.dev/sitemap.xml",
        download_files=False,
    )
    
    # Fai discover per ottenere tutti gli URL
    urls, _ = await crawler.discover_only(max_depth=2)
    print(f"✅ Discovery trovato {len(urls)} URL")
    
    # Seleziona solo i primi 5
    selected_urls = urls[:5]
    print(f"\n🔽 Selezionati {len(selected_urls)} URL:")
    for url in selected_urls:
        print(f"   - {url}")
    
    # Simula il passaggio del filtro
    print(f"\n✅ Flusso con url_filter simulato:")
    print(f"   (Normalmente verrebbe passato da GUI via env var)")
    
asyncio.run(test())