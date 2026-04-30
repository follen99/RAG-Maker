#!/usr/bin/env python3
"""
Test della site map in ambiente Docker.
Questo script verifica che il salvataggio della mappa del sito funzioni
sia localmente che in Docker.
"""

import sys
import os
import asyncio
import json
from pathlib import Path

sys.path.insert(0, 'rag_pipeline')

from steps.step1_crawl.crawler import CrawlerStep
from steps.step1_crawl.site_map import load_site_map, get_selected_urls
from config import DATA_DIR, RAW_DIR


def print_env_info():
    """Stampa le variabili d'ambiente rilevanti."""
    print("=" * 70)
    print("📋 CONFIGURAZIONE PATH")
    print("=" * 70)
    
    print(f"DATA_DIR (env var):     {os.getenv('DATA_DIR', 'NOT SET')}")
    print(f"RAW_DIR (env var):      {os.getenv('RAW_DIR', 'NOT SET')}")
    print(f"DATA_DIR (config.py):   {DATA_DIR}")
    print(f"RAW_DIR (config.py):    {RAW_DIR}")
    print(f"CWD:                    {os.getcwd()}")
    print(f"Running in Docker:      {os.path.exists('/.dockerenv')}")
    print()


async def test_sitemap_creation():
    """Test della creazione della mappa del sito."""
    print("=" * 70)
    print("🧪 TEST: CREAZIONE MAPPA DEL SITO")
    print("=" * 70)
    
    crawler = CrawlerStep(
        "https://ai.pydantic.dev/sitemap.xml",
        download_files=False,
        interactive=False
    )
    
    print("\n▶️  Esecuzione discover_only()...")
    urls, map_path = await crawler.discover_only(max_depth=2)
    
    print(f"✅ Discovery completata!")
    print(f"   URLs trovati:     {len(urls)}")
    print(f"   Map path:         {map_path}")
    
    # Verifica che il file esista
    map_exists = os.path.exists(map_path)
    print(f"   Map esiste:       {map_exists}")
    
    if not map_exists:
        print(f"\n❌ ERRORE: File non trovato a {map_path}")
        return False
    
    # Verifica la dimensione
    file_size = os.path.getsize(map_path)
    print(f"   Dimensione:       {file_size} bytes")
    
    if file_size == 0:
        print(f"\n❌ ERRORE: File vuoto!")
        return False
    
    # Verifica il percorso sia corretto
    expected_parent = os.path.join(RAW_DIR, "ai.pydantic.dev")
    actual_parent = os.path.dirname(map_path)
    
    print(f"\n🔍 Verifica percorso:")
    print(f"   Expected parent:  {expected_parent}")
    print(f"   Actual parent:    {actual_parent}")
    print(f"   Path correct:     {expected_parent == actual_parent}")
    
    if expected_parent != actual_parent:
        print(f"\n❌ ERRORE: Percorso diverso da quello atteso!")
        return False
    
    # Verifica il contenuto
    print(f"\n📝 Contenuto file:")
    with open(map_path, 'r') as f:
        content = f.read()
        
    # Parse XML
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(content)
        page_count = len(root.findall('.//page'))
        base_url = root.get('base-url')
        generated = root.get('generated')
        
        print(f"   XML valido:       ✓")
        print(f"   Base URL:         {base_url}")
        print(f"   Generated:        {generated}")
        print(f"   Pages nel XML:    {page_count}")
    except ET.ParseError as e:
        print(f"   XML valido:       ❌ {e}")
        return False
    
    # Carica e verifica con la funzione
    print(f"\n🔄 Test load_site_map():")
    loaded_root = load_site_map(map_path)
    if loaded_root is None:
        print(f"   ❌ Errore nel caricamento")
        return False
    
    print(f"   OK - Root URL:    {loaded_root.url}")
    print(f"   OK - Children:    {len(loaded_root.children)}")
    
    # Estrai URL selezionati
    selected = get_selected_urls(loaded_root)
    print(f"   OK - Selected:    {len(selected)} URL")
    
    return True


def test_docker_volume_mapping():
    """Verifica che il volume mapping funzioni correttamente."""
    print("\n" + "=" * 70)
    print("🐳 TEST: VOLUME MAPPING DOCKER")
    print("=" * 70)
    
    in_docker = os.path.exists('/.dockerenv')
    print(f"\nIn Docker:          {in_docker}")
    
    # Verifica che la cartella sia scrivibile
    print(f"\n🔒 Permessi:")
    print(f"   DATA_DIR exists:  {os.path.exists(DATA_DIR)}")
    print(f"   DATA_DIR writable: {os.access(DATA_DIR, os.W_OK)}")
    print(f"   RAW_DIR exists:   {os.path.exists(RAW_DIR)}")
    
    if not os.access(DATA_DIR, os.W_OK):
        print(f"\n⚠️  ATTENZIONE: DATA_DIR non è scrivibile!")
        return False
    
    # Test di scrittura
    test_file = os.path.join(DATA_DIR, ".write_test")
    try:
        with open(test_file, 'w') as f:
            f.write("test")
        os.remove(test_file)
        print(f"   Write test:       ✓ OK")
    except Exception as e:
        print(f"   Write test:       ❌ {e}")
        return False
    
    return True


def main():
    """Esegui tutti i test."""
    print("\n")
    print("╔" + "=" * 68 + "╗")
    print("║" + " TEST SITE MAP - LOCALE vs DOCKER ".center(68) + "║")
    print("╚" + "=" * 68 + "╝")
    print()
    
    # Stampa info ambiente
    print_env_info()
    
    # Test volume mapping
    success_docker = test_docker_volume_mapping()
    
    # Test creazione mappa
    try:
        success_sitemap = asyncio.run(test_sitemap_creation())
    except Exception as e:
        print(f"\n❌ ERRORE durante test: {e}")
        import traceback
        traceback.print_exc()
        success_sitemap = False
    
    # Riassunto
    print("\n" + "=" * 70)
    print("📊 RISULTATI")
    print("=" * 70)
    print(f"✓ Volume mapping:    {'PASS' if success_docker else 'FAIL'}")
    print(f"✓ Site map creation: {'PASS' if success_sitemap else 'FAIL'}")
    
    all_pass = success_docker and success_sitemap
    print(f"\n{'🎉 TUTTI I TEST PASSATI!' if all_pass else '❌ ALCUNI TEST FALLITI'}")
    print()
    
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
