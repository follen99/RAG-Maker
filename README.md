# Guida all'uso — `main.py`

## Sintassi

```bash
python3 main.py <site> [opzioni]
```

`<site>` è un argomento **obbligatorio**: può essere un alias predefinito oppure l'URL diretto della sitemap.

---

## Alias predefiniti

| Alias | Sitemap |
|---|---|
| `pydantic-ai` | https://ai.pydantic.dev/sitemap.xml |
| `fastapi` | https://fastapi.tiangolo.com/sitemap.xml |
| `cagliari-porta-a-porta` | https://cagliariportaaporta.it/wp-sitemap.xml |

Per aggiungerne uno nuovo, modifica il dizionario `KNOWN_SITES` in `main.py`.

---

## Opzioni

| Flag | Default | Descrizione |
|---|---|---|
| `--steps` | `1,2` | Step da eseguire: `1` = crawl, `2` = extraction |
| `--no-files` | off | Non scaricare PDF/DOCX/XLSX trovati nelle pagine |
| `--force` | off | Ri-scarica anche le pagine già salvate su disco |
| `--test-url URL` | — | Scansiona solo questo URL (ignora la sitemap) |

---

## Esempi

```bash
# Crawl completo + estrazione (tutti gli step)
python3 main.py cagliari-porta-a-porta

# Solo crawl, senza scaricare file allegati
python3 main.py cagliari-porta-a-porta --steps 1 --no-files

# Solo estrazione (il crawl è già stato fatto)
python3 main.py cagliari-porta-a-porta --steps 2

# Forza il re-crawl completo sovrascrivendo i file esistenti
python3 main.py cagliari-porta-a-porta --steps 1 --force

# Test su una singola pagina (utile per debug)
python3 main.py cagliari-porta-a-porta --steps 1 --test-url https://cagliariportaaporta.it/modulistica/

# Sito non in lista: passa direttamente l'URL della sitemap
python3 main.py https://esempio.it/sitemap.xml --steps 1

# Sito non in lista e senza sitemap:
python3 main.py https://cagliariportaaporta.it/wp-sitemap.xml --steps 1 --test-url https://cagliariportaaporta.it/faq/
```



# Pipeline steps
## Step 1 - Crawl
Abbiamo trasformato lo script iniziale in uno strumento **production-ready**, modulare, scalabile e completamente asincrono. L'obiettivo principale è stato massimizzare la velocità di estrazione, eludere i blocchi server e garantire che nessun progresso vada perso in caso di crash.

I miglioramenti principali includono:
* **Architettura Modulare 100% Asincrona:** Sostituito il codice monolitico sincrono (`requests` + `threading`) con moduli dedicati (`storage`, `downloader`, `discovery`, `crawler`) basati su `aiohttp` e `asyncio`. I file allegati (PDF, Excel) vengono ora scaricati in parallelo tramite code asincrone, abbattendo drasticamente i tempi.
* **Resumability (Ripresa dello Stato):** Implementato il salvataggio automatico dello stato del BFS (coda e URL visitati) e dei file scaricati. Se il processo si interrompe, riparte esattamente da dove si era fermato, senza ri-processare i file `.md` già generati.
* **Scoperta Ibrida e Anti-Bot:** Creato un sistema intelligente che legge la sitemap XML ma avvia un'integrazione BFS automatica se trova poche pagine (risolvendo i problemi di sitemap frammentate di WordPress). L'uso di *User-Agent* fissi e l'estrazione XML tramite *Regex* permette di aggirare efficacemente blocchi di sicurezza come Cloudflare e Wordfence.
* **Ottimizzazione JS e Prestazioni:** Abbiamo messo un "freno" agli script JavaScript iniettati nelle pagine (limitando gli scroll infiniti e le paginazioni delle tabelle) evitando loop infiniti e blocchi di Crawl4AI su slider e componenti dinamici ambigui.
* **Flessibilità di Test:** Supporto nativo per test su singoli URL (`--test-url`) e piena compatibilità sia con domini in produzione (`https`) sia con ambienti di sviluppo locale (`http://localhost:8000`). 

Il risultato è un estrattore estremamente solido, pronto a fornire i dati raw al prossimo step di pulizia con PydanticAI. 3