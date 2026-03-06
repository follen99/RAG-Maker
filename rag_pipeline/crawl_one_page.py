from steps.step1_crawl import CrawlerStep
import asyncio


if __name__ == "__main__":
    # --- MODALITÀ TEST SINGOLA PAGINA ---
    # Inserisci qui il link della pagina con la tabella che vuoi testare
    URL_DA_TESTARE = "https://cagliariportaaporta.it/ecobolario/"
    
    # Inizializza la classe (passiamo un URL fittizio per soddisfare l'__init__)
    # Il nome della cartella di output sarà basato su questo dominio fittizio (es. dummy.com)
    step = CrawlerStep(sitemap_url="https://dummy.com/sitemap.xml")
    
    # Avvia lo script passando il link specifico al metodo run
    asyncio.run(step.run(test_url=URL_DA_TESTARE))