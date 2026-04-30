## Piano 1 — Pipeline (`steps/step1_crawl/` + `main.py`)

### Obiettivo
Introdurre la modalità interattiva (`--interactive-crawl`) che separa la fase di *discovery* degli URL dal *download/crawl* effettivo, consentendo all'utente di filtrare le pagine da visitare prima che il crawler parta.

---

### Nuovi file da creare

**`steps/step1_crawl/site_map.py`**

Questo modulo è responsabile di tutto ciò che riguarda la mappa del sito: costruzione dell'albero, serializzazione/deserializzazione XML, e gestione della selezione.

Definisci una dataclass `SiteNode`:
```python
@dataclass
class SiteNode:
    url: str
    depth: int
    children: List['SiteNode']
    selected: bool = True  # default: incluso nel crawl
```

Implementa la funzione `build_tree(urls: List[str], base_url: str) -> SiteNode` che prende la lista flat di URL (già ordinati per depth come fa `crawler.py` riga 186-189) e costruisce un albero gerarchico. L'algoritmo deve:
- Creare un nodo root con `url = base_url`
- Per ogni URL, determinare il nodo padre cercando il prefisso di path più lungo tra gli URL già inseriti
- Assegnare `depth` come `url.count('/') - base_url.count('/')` oppure ricavarlo dalla posizione nell'albero

Implementa `save_site_map(root: SiteNode, path: str)` che serializza l'albero in XML. Il formato deve essere:
```xml
<site-map base-url="https://example.com" generated="2024-01-01T12:00:00">
  <page url="https://example.com/about" depth="1" selected="true">
    <page url="https://example.com/about/team" depth="2" selected="true"/>
  </page>
</site-map>
```

Implementa `load_site_map(path: str) -> SiteNode` che deserializza l'XML in un `SiteNode`.

Implementa `get_selected_urls(root: SiteNode) -> List[str]` che visita l'albero in DFS e raccoglie tutti gli URL con `selected=True`.

Nota: la selezione (`selected`) **non viene salvata nell'XML** — il file XML contiene solo la struttura del sito (tutte le pagine, sempre con `selected="true" `di default). Il campo `selected` vive solo in memoria durante l'esecuzione. Questo rende triviale aggiungere la persistenza della selezione in futuro: basterà aggiungere un secondo file JSON con la mappa `url → selected`.

---

### Modifiche a file esistenti

**`steps/step1_crawl/storage.py`**

Aggiungi alla classe `StorageManager`:

```python
@property
def site_map_path(self) -> str:
    """Path del file XML della mappa del sito."""
    return os.path.join(self.output_dir, "site_map.xml")

def save_site_map(self, root: 'SiteNode') -> str:
    """Delega a site_map.save_site_map e ritorna il path."""
    from .site_map import save_site_map
    save_site_map(root, self.site_map_path)
    return self.site_map_path

def load_site_map(self) -> Optional['SiteNode']:
    """Carica la mappa del sito se esiste."""
    from .site_map import load_site_map
    if os.path.exists(self.site_map_path):
        return load_site_map(self.site_map_path)
    return None
```

**`steps/step1_crawl/crawler.py`**

Modifica il costruttore `__init__` aggiungendo il parametro:
```python
interactive: bool = False
```
Salvalo come `self.interactive = interactive`.

Modifica il metodo `run()` aggiungendo il parametro:
```python
url_filter: Optional[List[str]] = None
```

La logica di `run()` deve essere ristrutturata in due fasi distinte:

**Fase 1 — Discovery** (sempre eseguita): tutto il blocco di scoperta URL (righe 147-189 del file attuale) rimane invariato e produce `urls: List[str]`.

Dopo la discovery, aggiunge sempre questo blocco (indipendentemente da `interactive`):
```python
# Costruisci e salva la mappa del sito
from .site_map import build_tree, save_site_map
root = build_tree(urls, self.base_url)
map_path = self.storage.save_site_map(root)
logger.info(f"[CRAWL] Mappa del sito salvata in: {map_path}")
logger.info(f"[CRAWL] {len(urls)} URL trovati")
```

**Fase 2 — Filtraggio** (solo se `interactive=True` o `url_filter` è fornito):
```python
if url_filter is not None:
    # Filtraggio esterno (GUI o test): usa la lista passata direttamente
    urls = [u for u in urls if u in set(url_filter)]
    logger.info(f"[CRAWL] Filtro applicato: {len(urls)} URL selezionati")
elif self.interactive:
    # Modalità CLI interattiva: pausa e attendi input utente
    logger.info("[CRAWL] Modalità interattiva: la mappa del sito è stata salvata.")
    logger.info(f"[CRAWL] Modifica la selezione e riavvia con --steps 1 (il crawler riprenderà dalla mappa)")
    # In modalità CLI pura, stampa gli URL e chiedi conferma
    print(f"\n[INTERACTIVE] Trovati {len(urls)} URL. Vuoi procedere con tutti? [Y/n] ", end="")
    resp = input().strip().lower()
    if resp == 'n':
        print("[INTERACTIVE] Crawl annullato. Modifica il file XML e riavvia.")
        return
```

**Fase 3 — Crawl effettivo** (invariata rispetto ad ora): tutto il codice da riga 190 in poi rimane identico.

Aggiungi anche un metodo pubblico per la discovery-only, che la GUI userà per la modalità a due fasi:

```python
async def discover_only(
    self,
    test_url: Optional[str] = None,
    max_depth: Optional[int] = None,
) -> Tuple[List[str], str]:
    """
    Esegue solo la fase di discovery, salva la mappa del sito e
    ritorna (urls, site_map_path) senza avviare il crawl.
    Usato dalla GUI in modalità --interactive-crawl.
    """
    # Stesso codice della Fase 1 di run()
    # Ritorna (urls, self.storage.site_map_path)
```

**`main.py`**

Aggiungi il nuovo argomento al parser:
```python
parser.add_argument(
    "--interactive-crawl",
    action="store_true",
    default=False,
    help=(
        "Modalità interattiva: esegue prima la discovery degli URL, "
        "mostra la mappa del sito e attende conferma prima di procedere col crawl."
    ),
)
```

Nel blocco Step 1, passa il nuovo flag al costruttore:
```python
crawler = CrawlerStep(
    sitemap_url,
    download_files=download_files,
    bfs_start_url=bfs_start,
    interactive=args.interactive_crawl,
)
```

---

### `config.py` (root)

Aggiungi la variabile:
```python
INTERACTIVE_CRAWL = os.getenv("INTERACTIVE_CRAWL", "false").lower() == "true"
```

---

## Piano 2 — GUI (`gui/`)

### Obiettivo
Aggiungere il toggle `--interactive-crawl` nell'interfaccia, un nuovo tab "Mappa sito" tra "Log" e "File scraped", con visualizzazione ad albero interattiva (zoom/pan, checkbox gerarchici), e la logica di conferma per proseguire il crawl.

---

### Nuovi file da creare

**`gui/services/site_map_service.py`**

Questo servizio legge il file `site_map.xml` generato dalla pipeline e lo converte in una struttura JSON che la GUI può consumare.

```python
def load_site_map_json(rag_pipeline_path: str, domain: str) -> Optional[dict]:
    """
    Legge site_map.xml da data/raw/<domain>/site_map.xml
    e ritorna un dict con struttura:
    {
      "base_url": "https://...",
      "generated": "2024-01-01T12:00:00",
      "root": {  # ricorsivo
        "url": "...",
        "depth": 0,
        "selected": true,
        "children": [...]
      },
      "total": 42
    }
    """

def get_site_map_path(rag_pipeline_path: str, domain: str) -> Optional[str]:
    """Ritorna il path del file site_map.xml se esiste."""
```

**`gui/routers/site_map.py`**

Router FastAPI con questi endpoint:

```python
GET /api/site-map?url={url}
# Risposta: la struttura JSON della mappa del sito (load_site_map_json)
# 404 se non esiste ancora

GET /api/site-map/status?url={url}  
# Risposta: { "ready": bool, "url_count": int, "path": str }
# Usato dal frontend per polling dopo discover_only

POST /api/site-map/confirm
# Body: { "url": str, "selected_urls": List[str] }
# Risposta: { "ok": true, "count": int }
# Salva la selezione in memoria (dizionario globale keyed per domain)
# e sblocca il crawl in attesa

GET /api/site-map/selection?url={url}
# Risposta: { "selected_urls": List[str] } oppure null se non ancora confermata
```

Nota sul dizionario globale delle selezioni: dichiara a livello di modulo `_pending_selections: dict[str, List[str]] = {}`. La chiave è il domain (come lo calcola `get_site_name`). Questo dizionario è thread-safe per lettura, e le scritture avvengono solo dal POST. È sufficiente per MVP.

---

### Modifiche a file esistenti

**`gui/services/runner.py`**

Aggiungi la funzione `build_step1_command` (o modifica quella esistente) per accettare `interactive_crawl: bool = False`:
```python
def build_step1_command(
    url: str,
    single_page: bool = False,
    no_files: bool = False,
    overwrite: bool = False,
    max_depth: int = 3,
    interactive_crawl: bool = False,
) -> list[str]:
    cmd = [...]  # come adesso
    if interactive_crawl:
        cmd.append("--interactive-crawl")
    return cmd
```

Aggiungi una funzione separata per la modalità a due fasi, che la GUI usa quando `interactive_crawl=True`:

```python
async def run_discovery_only(url: str, max_depth: int = 3) -> AsyncIterator[str]:
    """
    Esegue main.py --steps 1 con discover_only=True (via env var o flag dedicato).
    Streama stdout/stderr finché il processo non termina.
    La GUI usa questo per la Fase 1, poi mostra la mappa e poi chiama run_crawl_with_filter().
    """

async def run_crawl_with_filter(
    url: str,
    selected_urls: List[str],
    no_files: bool = False,
    overwrite: bool = False,
) -> AsyncIterator[str]:
    """
    Esegue main.py --steps 1 passando i selected_urls via un file temporaneo JSON
    (path passato come env var CRAWL_URL_FILTER_FILE=<path>).
    main.py / CrawlerStep.run() legge quel file se presente e lo usa come url_filter.
    """
```

Nota implementativa su `run_crawl_with_filter`: crea un file temporaneo JSON con la lista di URL selezionati, passane il path tramite variabile d'ambiente `CRAWL_URL_FILTER_FILE`. In `crawler.py`, all'inizio di `run()`, controlla se questa env var è impostata e carica la lista da file. Questo evita problemi con argomenti CLI troppo lunghi.

**`gui/routers/pipeline.py`**

Aggiungi i nuovi endpoint SSE per la modalità interattiva:

```python
@router.get("/api/step1/discover")
async def stream_step1_discover(url: str, max_depth: int = 3):
    """
    SSE: esegue solo la discovery (Fase 1).
    Alla fine, emette un evento speciale: data: __DISCOVERY_COMPLETE__
    La GUI usa questo segnale per attivare il tab "Mappa sito".
    """

@router.get("/api/step1/crawl-filtered")  
async def stream_step1_crawl_filtered(url: str, no_files: bool = False, overwrite: bool = False):
    """
    SSE: esegue il crawl usando la selezione confermata via POST /api/site-map/confirm.
    Se la selezione non è ancora disponibile, risponde 409 Conflict.
    """
```

Modifica `stream_step1` esistente per accettare il nuovo parametro:
```python
async def stream_step1(
    url: str,
    single_page: bool = False,
    no_files: bool = False,
    overwrite: bool = False,
    max_depth: int = 3,
    interactive_crawl: bool = False,
):
    if interactive_crawl:
        # Redirect alla logica a due fasi
        async for line in stream_step1_discover(url, max_depth):
            yield line
        return
    # ... comportamento invariato
```

**`gui/server.py`**

Registra il nuovo router:
```python
from .routers import site_map as site_map_router
app.include_router(site_map_router.router)
```

**`gui/templates/index.html`**

Questa è la modifica più estesa. Si articola in tre parti.

**Parte A — Nuovo tab**

Nell'HTML dei tab, aggiungi tra "Log" e "File scraped":
```html
<button class="tab-btn" data-tab="site-map" id="tab-site-map" disabled>
  Mappa sito
  <span id="site-map-badge" class="badge" style="display:none">0</span>
</button>
```
Il tab è disabilitato all'avvio e viene abilitato (e selezionato automaticamente) quando arriva l'evento `__DISCOVERY_COMPLETE__` dall'SSE di discover.

Il contenuto del tab `site-map` deve contenere:
- Una toolbar in cima con: pulsante "Seleziona tutto", pulsante "Deseleziona tutto", un contatore "N / M selezionate", e un pulsante primario "Conferma e avvia crawl" (inizialmente disabilitato, diventa attivo quando l'utente interagisce almeno una volta)
- Un contenitore `<div id="site-map-canvas">` che occupa tutto lo spazio rimanente (almeno 500px di altezza) e ospita il grafo D3

**Parte B — Nuovo toggle nella sezione Step 1**

Nella sezione dove sono già presenti i toggle per Step 1 (cerca il blocco con `single-page`, `no-files`, `force`), aggiungi:
```html
<label class="toggle-row">
  <span class="toggle-label">Interactive crawl</span>
  <input type="checkbox" id="toggle-interactive-crawl">
  <span class="toggle-hint">Mostra la mappa del sito prima di avviare il crawl</span>
</label>
```

**Parte C — Logica JavaScript**

Aggiungi (o integra nel JS esistente) la seguente logica:

**Gestione del flusso interattivo**: quando si avvia Step 1 con `interactive-crawl` attivo, il JS deve:
1. Chiamare `/api/step1/discover` invece del normale SSE
2. Ascoltare il log in arrivo (mostrandolo nel tab Log come al solito)
3. Quando riceve la riga `__DISCOVERY_COMPLETE__`, eseguire `fetchAndRenderSiteMap()`
4. Abilitare e selezionare automaticamente il tab "Mappa sito"

**Funzione `fetchAndRenderSiteMap()`**: chiama `GET /api/site-map?url=...`, riceve il JSON dell'albero, e invoca `renderTree(data.root)`.

**Funzione `renderTree(root)`**: usa D3.js (già disponibile o caricato da CDN `cdnjs.cloudflare.com`) per disegnare un albero collassabile con le seguenti caratteristiche:
- Layout: `d3.tree()` orizzontale (radice a sinistra, foglie a destra) oppure verticale dall'alto — scegliere in base alla profondità tipica (se `max_depth <= 3` verticale è più leggibile, altrimenti orizzontale)
- Ogni nodo ha una checkbox (input HTML sovrapposto al nodo SVG via `foreignObject` oppure simulata con un cerchio SVG cliccabile che cambia fill)
- Zoom e pan: `d3.zoom()` applicato all'SVG container
- Click su un nodo: seleziona/deseleziona il nodo e ricorsivamente tutti i suoi discendenti (DFS). Se un nodo padre viene deselezionato, tutti i figli diventano deselezionati; se viene riselezionato, tutti i figli tornano selezionati. Se un singolo figlio viene riselezionato in un ramo deselezionato, solo quel nodo torna selezionato (i fratelli restano deselezionati), e il padre passa a stato "parzialmente selezionato" (terzo stato, visivamente distinto, es. cerchio tratteggiato)
- Colori dei nodi: nodo selezionato = `c-teal` (o il colore primario della GUI esistente), deselezionato = `c-gray` con opacity ridotta, parzialmente selezionato = colore intermedio (es. `c-amber`)
- Label: mostra solo il path relativo (es. `/area-operatori/rifiuti`) non l'URL completo, per leggibilità. Tooltip al hover mostra l'URL completo
- Il contatore "N / M selezionate" si aggiorna in tempo reale ad ogni click

**Funzione `confirmSelection()`**: chiamata dal pulsante "Conferma e avvia crawl":
1. Raccoglie tutti gli URL selezionati dall'albero D3 (DFS, solo nodi con `selected=True`)
2. Chiama `POST /api/site-map/confirm` con `{ url, selected_urls }`
3. Poi chiama `/api/step1/crawl-filtered` via SSE
4. Mostra il log nel tab Log e seleziona quel tab automaticamente

**Gestione stato UI**: 
- Mentre la discovery è in corso, il pulsante "Avvia Step 1" deve mostrare "Discovery in corso..."
- Una volta completata la discovery e mostrata la mappa, il pulsante deve diventare "In attesa selezione..." e il bottone "Conferma" nella toolbar della mappa deve essere l'unico modo per procedere
- Se `interactive-crawl` è disattivo, il comportamento è identico a prima (nessuna variazione)

**Caricamento D3**: verifica se D3 è già presente nel progetto (il file `index.html` esistente fa 1000+ righe ed è possibile che sia già incluso). Se non è incluso, aggiungilo prima della chiusura `</body>`:
```html
<script src="https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js"></script>
```

---

### Ordine di implementazione raccomandato per l'agent

1. `steps/step1_crawl/site_map.py` (nuovo)
2. `steps/step1_crawl/storage.py` (aggiunta metodi)
3. `steps/step1_crawl/crawler.py` (aggiunta `interactive`, `discover_only`, `url_filter`)
4. `main.py` (aggiunta `--interactive-crawl`, lettura env `CRAWL_URL_FILTER_FILE`)
5. `config.py` root (aggiunta `INTERACTIVE_CRAWL`)
6. `gui/services/site_map_service.py` (nuovo)
7. `gui/routers/site_map.py` (nuovo)
8. `gui/services/runner.py` (aggiunta funzioni)
9. `gui/routers/pipeline.py` (aggiunta endpoint e parametro)
10. `gui/server.py` (registrazione router)
11. `gui/templates/index.html` (tab, toggle, JS D3)