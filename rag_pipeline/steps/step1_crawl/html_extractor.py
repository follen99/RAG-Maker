"""
steps/step1_crawl/html_extractor.py

Estrazione testo da HTML statico + logica per decidere se serve crawl4ai.

Flusso:
  1. HTML grezzo ricevuto (già fetchato da aiohttp)
  2. Rescue accordion/FAQ: estrae manualmente coppie domanda→risposta da
     button/summary con testo significativo, rimuovendo i container dal DOM
     per evitare duplicati nel passaggio successivo.
  3. Estrazione con trafilatura sul DOM residuo (contenuto non-accordion)
  4. Composizione: testo trafilatura + blocchi FAQ in ordine (D→R)
  5. Confronto strutturale sull'HTML originale per decidere se serve crawl4ai
"""

import logging
import re
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

try:
    import trafilatura as _trafilatura
    _HAS_TRAFILATURA = True
except ImportError:
    _HAS_TRAFILATURA = False
    logger.warning("[HtmlExtractor] trafilatura non installato")

try:
    from bs4 import BeautifulSoup as _BS
    _HAS_BS4 = True
except ImportError:
    _HAS_BS4 = False
    logger.warning("[HtmlExtractor] beautifulsoup4 non installato")


# ── Soglie ────────────────────────────────────────────────────────────────────

TABLE_ROW_RATIO_THRESHOLD = 0.6
LIST_ITEM_RATIO_THRESHOLD = 0.5
MIN_WORDS = 40
_INTERACTIVE_MIN_CHARS = 15

_BOILERPLATE_TAGS = ["nav", "header", "footer", "aside", "menu"]

_NOISE_CONTEXTS = re.compile(
    r"cookie|gdpr|chat|popup|modal|newsletter|subscribe|login|signin|search",
    re.IGNORECASE,
)


# ── Output ────────────────────────────────────────────────────────────────────

@dataclass
class ExtractionResult:
    text: Optional[str]
    needs_dynamic: bool
    reason: Optional[str]


# ── Rescue accordion/FAQ ──────────────────────────────────────────────────────

def _is_noise_context(el) -> bool:
    """
    True se l'elemento è in un contesto UI da ignorare (cookie, chat, form, ecc.)
    """
    for ancestor in [el] + list(el.parents):
        for attr in ("id", "class"):
            val = ancestor.get(attr, "")
            if isinstance(val, list):
                val = " ".join(val)
            if val and _NOISE_CONTEXTS.search(val):
                return True
        if ancestor.name == "form":
            if ancestor.find(["input", "select", "textarea"]):
                return True
    return False


def _is_real_ui_button(el) -> bool:
    """
    True se il <button> è un elemento UI senza testo informativo:
    submit/reset, testo troppo corto, o in contesto noise.
    """
    if (el.get("type") or "").lower() in ("submit", "reset"):
        return True
    if len(el.get_text(separator=" ", strip=True)) < _INTERACTIVE_MIN_CHARS:
        return True
    if _is_noise_context(el):
        return True
    return False


def _rescue_accordion_blocks(soup) -> list[tuple[str, str]]:
    """
    Estrae coppie (domanda, risposta) da accordion/FAQ basati su
    button/summary, rimuovendo i container dal soup per evitare
    che trafilatura li duplichi nel passaggio successivo.

    Logica:
    - Trova ogni button/summary con testo >= _INTERACTIVE_MIN_CHARS
    - La "domanda" è il testo del button/summary
    - La "risposta" è il testo dei siblings successivi dentro lo stesso
      container padre (pattern comune: button + div.content dentro div.accordion-item)
    - Rimuove l'intero container padre dal DOM dopo l'estrazione

    Ritorna lista di (domanda, risposta) nell'ordine DOM originale.
    """
    rescued: list[tuple[str, str]] = []

    for tag_name in ("button", "summary"):
        for el in soup.find_all(tag_name):
            try:
                if tag_name == "button" and _is_real_ui_button(el):
                    continue
                if tag_name == "summary" and _is_noise_context(el):
                    continue

                domanda = el.get_text(separator=" ", strip=True)
                if len(domanda) < _INTERACTIVE_MIN_CHARS:
                    continue

                # Cerca la risposta nei siblings successivi dello stesso container
                risposta_parts = []
                for sib in el.find_next_siblings():
                    sib_text = sib.get_text(separator="\n", strip=True)
                    if sib_text and len(sib_text) > 10:
                        risposta_parts.append(sib_text)

                risposta = "\n".join(risposta_parts).strip()
                rescued.append((domanda, risposta))

                # Rimuovi il container padre per evitare duplicati in trafilatura
                parent = el.parent
                if parent and parent.name in ("div", "section", "li", "article"):
                    parent.decompose()
                else:
                    el.decompose()

            except Exception:
                continue

    return rescued


# ── Analisi strutturale HTML ──────────────────────────────────────────────────

def _remove_boilerplate(soup) -> None:
    for tag in soup(_BOILERPLATE_TAGS):
        tag.decompose()


def _count_table_rows(html: str) -> int:
    if not _HAS_BS4:
        return 0
    soup = _BS(html, "html.parser")
    _remove_boilerplate(soup)
    return len(soup.find_all("tr"))


def _count_list_items(html: str) -> int:
    if not _HAS_BS4:
        return 0
    soup = _BS(html, "html.parser")
    _remove_boilerplate(soup)
    return len(soup.find_all("li"))


def _count_table_rows_in_text(text: str) -> int:
    if not text:
        return 0
    return sum(1 for line in text.splitlines() if "|" in line and line.strip().startswith("|"))


def _count_list_items_in_text(text: str) -> int:
    if not text:
        return 0
    return sum(1 for line in text.splitlines() if re.match(r"^\s*[-*•]\s+\S", line))


def _has_dynamic_signals(html: str) -> bool:
    if not html:
        return False
    signals = [
        r'class=["\'][^\"\']*(datatable|footable|ninja_footable|dataTable)[^\"\'"]*["\']',
        r'\bdata-src\b',
        r'\bdata-lazy\b',
        r'(?:load.more|carica.altri|next.page)',
        r'aria-expanded=["\']false["\']',
        r'(?:alpine\.js|x-show|x-if|v-if|v-show|ng-if)',
    ]
    html_lower = html.lower()
    return any(re.search(sig, html_lower) for sig in signals)


# ── Estrazione trafilatura ────────────────────────────────────────────────────

def _extract_trafilatura(html: str) -> Optional[str]:
    if not _HAS_TRAFILATURA:
        return None
    try:
        return _trafilatura.extract(
            html,
            include_comments=False,
            include_tables=True,
            no_fallback=False,
            output_format="txt",
        )
    except Exception as e:
        logger.debug(f"[HtmlExtractor] trafilatura error: {e}")
        return None


# ── API pubblica ──────────────────────────────────────────────────────────────

def extract_or_escalate(html: str, url: str = "") -> ExtractionResult:
    """
    Estrazione da HTML statico con rescue accordion/FAQ.

    Perché non convertiamo semplicemente button→<p> e basta:
    Trafilatura usa euristiche di "main content detection" che ignorano
    i <p> fuori da blocchi semantici riconosciuti (article, main, ecc.).
    Convertire button→<p> preserva i figli annidati (div interni) che
    trafilatura ignora, oppure produce ordine errato (risposta prima della
    domanda) perché trafilatura processa i nodi in base al peso del blocco.

    Approccio corretto:
    1. BS4 individua i container accordion (button/summary + siblings-risposta)
    2. Estrae manualmente la coppia (domanda, risposta) nell'ordine DOM
    3. Rimuove il container dal DOM (evita duplicati)
    4. Trafilatura processa il DOM residuo (contenuto non-accordion)
    5. Il risultato finale è: testo_trafilatura + blocchi_faq in coda
       — ma le FAQ erano già state rimosse dal DOM, quindi non ci sono
       duplicati e l'ordine D→R è garantito per ogni blocco FAQ.

    Il confronto strutturale (tabelle, liste) usa sempre l'HTML originale.
    """
    if not html:
        return ExtractionResult(text=None, needs_dynamic=True, reason="html vuoto")

    if _HAS_BS4:
        try:
            soup = _BS(html, "html.parser")

            # 1. Estrai i blocchi accordion/FAQ e rimuovili dal DOM
            accordion_blocks = _rescue_accordion_blocks(soup)
            if accordion_blocks:
                logger.debug(
                    f"[HtmlExtractor] rescued {len(accordion_blocks)} blocchi accordion — {url}"
                )

            # 2. Trafilatura sul DOM residuo (senza i container accordion)
            base_text = _extract_trafilatura(str(soup)) or ""

            # 3. Componi: testo base + blocchi FAQ (domanda\nrisposta)
            faq_parts = []
            for domanda, risposta in accordion_blocks:
                if risposta:
                    faq_parts.append(f"{domanda}\n{risposta}")
                else:
                    faq_parts.append(domanda)

            text = "\n\n".join(filter(None, [base_text] + faq_parts)).strip() or None

        except Exception as e:
            logger.debug(f"[HtmlExtractor] BS4 rescue failed: {e}, fallback a trafilatura pura")
            text = _extract_trafilatura(html)
    else:
        text = _extract_trafilatura(html)

    word_count = len(text.split()) if text else 0

    # ── Caso 1: output insufficiente ─────────────────────────────────────────
    if not text or word_count < MIN_WORDS:
        reason = f"trafilatura output insufficiente ({word_count} words)"
        logger.info(f"[HtmlExtractor] needs_dynamic=True — {reason} — {url}")
        return ExtractionResult(text=text, needs_dynamic=True, reason=reason)

    # ── Caso 2: tabelle incomplete ────────────────────────────────────────────
    html_rows = _count_table_rows(html)
    text_rows = _count_table_rows_in_text(text)
    if html_rows > 3:
        ratio = text_rows / html_rows
        if ratio < TABLE_ROW_RATIO_THRESHOLD:
            reason = (
                f"tabella incompleta: {text_rows}/{html_rows} righe estratte "
                f"(ratio={ratio:.2f} < {TABLE_ROW_RATIO_THRESHOLD})"
            )
            logger.info(f"[HtmlExtractor] needs_dynamic=True — {reason} — {url}")
            return ExtractionResult(text=text, needs_dynamic=True, reason=reason)

    # ── Caso 3: liste incomplete ──────────────────────────────────────────────
    html_items = _count_list_items(html)
    text_items = _count_list_items_in_text(text)
    if html_items > 5:
        ratio = text_items / html_items
        if ratio < LIST_ITEM_RATIO_THRESHOLD:
            reason = (
                f"lista incompleta: {text_items}/{html_items} item estratti "
                f"(ratio={ratio:.2f} < {LIST_ITEM_RATIO_THRESHOLD})"
            )
            logger.info(f"[HtmlExtractor] needs_dynamic=True — {reason} — {url}")
            return ExtractionResult(text=text, needs_dynamic=True, reason=reason)

    # ── Caso 4: segnali JS dinamici + output borderline ───────────────────────
    if _has_dynamic_signals(html) and word_count < MIN_WORDS * 2:
        reason = f"segnali JS dinamici rilevati + output borderline ({word_count} words)"
        logger.info(f"[HtmlExtractor] needs_dynamic=True — {reason} — {url}")
        return ExtractionResult(text=text, needs_dynamic=True, reason=reason)

    # ── Caso 5: link scaricabili presenti ────────────────────────────────────
    # Se la pagina contiene almeno un <a href> che punta a un file scaricabile,
    # forza crawl4ai per permettere al JS di iniettare i link inline nel DOM
    # prima della cattura markdown.
    if _HAS_BS4:
        try:
            _DOWNLOADABLE_EXTS = (
                '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
                '.zip', '.rar', '.gz', '.tar', '.7z', '.odt', '.ods',
                '.odp', '.csv',
            )
            _soup_dl = _BS(html, "html.parser")
            has_download_link = any(
                (a.get("href") or "").split("?")[0].lower().endswith(_DOWNLOADABLE_EXTS)
                for a in _soup_dl.find_all("a", href=True)
            )
            if has_download_link:
                reason = "link scaricabili rilevati — escalation per JS injection"
                logger.info(f"[HtmlExtractor] needs_dynamic=True — {reason} — {url}")
                return ExtractionResult(text=text, needs_dynamic=True, reason=reason)
        except Exception:
            pass

    # ── Tutto ok ──────────────────────────────────────────────────────────────
    logger.info(f"[HtmlExtractor] trafilatura OK ({word_count} words) — {url}")
    return ExtractionResult(text=text, needs_dynamic=False, reason=None)