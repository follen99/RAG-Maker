# test_sitemap.py
import sys
import asyncio
sys.path.insert(0, 'rag_pipeline')

from steps.step1_crawl.crawler import CrawlerStep
from steps.step1_crawl.site_map import load_site_map, get_selected_urls
import os

async def test():
    # Crea crawler per pydantic-ai
    crawler = CrawlerStep(
        "https://ai.pydantic.dev/sitemap.xml",
        download_files=False,
        interactive=False
    )
    
    print("🔍 Esecuzione discover_only()...")
    urls, map_path = await crawler.discover_only(max_depth=2)
    
    print(f"\n✅ Discovery completata!")
    print(f"   URLs trovati: {len(urls)}")
    print(f"   Map path: {map_path}")
    print(f"   Map esiste: {os.path.exists(map_path)}")
    
    # Carica la mappa
    root = load_site_map(map_path)
    if root:
        print(f"\n📊 Mappa del sito:")
        print(f"   Base URL: {root.url}")
        print(f"   Root children: {len(root.children)}")
        
        # Mostra i primi URL selezionati
        selected = get_selected_urls(root)
        print(f"\n📄 URL selezionati ({len(selected)} totali):")
        for url in selected[:10]:
            print(f"   - {url}")
        if len(selected) > 10:
            print(f"   ... e {len(selected) - 10} altri")
    
    # Verifica contenuto file
    print(f"\n📝 Contenuto file XML:")
    with open(map_path, 'r') as f:
        content = f.read()
        print(f"   {len(content)} bytes")
        print(f"   Prima riga: {content.split(chr(10))[0][:100]}...")

asyncio.run(test())