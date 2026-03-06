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