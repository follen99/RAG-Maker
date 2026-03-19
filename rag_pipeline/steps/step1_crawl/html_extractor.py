"""
steps/step1_crawl/html_extractor.py

Estrazione testo da HTML statico + logica per decidere se serve crawl4ai.

Flusso:
  1. HTML grezzo ricevuto (già fetchato da aiohttp)
  2. Estrazione con trafilatura
  3. Confronto strutturale: elementi di CONTENUTO nell'HTML vs elementi estratti
     (nav/header/footer esclusi dal conteggio per evitare falsi positivi)
  4. Se il ratio è basso → segnala che serve crawl4ai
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

# Selettori boilerplate da escludere dal conteggio strutturale
_BOILERPLATE_TAGS = ["nav", "header", "footer", "aside", "menu"]


# ── Output ────────────────────────────────────────────────────────────────────

@dataclass
class ExtractionResult:
    text: Optional[str]      # testo estratto da trafilatura (None se fallisce)
    needs_dynamic: bool      # True → serve crawl4ai
    reason: Optional[str]    # motivo per cui serve crawl4ai (per i log)


# ── Analisi strutturale HTML ──────────────────────────────────────────────────

def _remove_boilerplate(soup) -> None:
    """Rimuove in-place nav/header/footer/aside dal soup."""
    for tag in soup(_BOILERPLATE_TAGS):
        tag.decompose()


def _count_table_rows(html: str) -> int:
    """
    Conta le righe <tr> nell'HTML grezzo escludendo boilerplate.
    Evita falsi positivi da tabelle di layout in nav/header/footer.
    """
    if not _HAS_BS4:
        return 0
    soup = _BS(html, "html.parser")
    _remove_boilerplate(soup)
    return len(soup.find_all("tr"))


def _count_list_items(html: str) -> int:
    """Conta i <li> nell'HTML grezzo escludendo boilerplate."""
    if not _HAS_BS4:
        return 0
    soup = _BS(html, "html.parser")
    _remove_boilerplate(soup)
    return len(soup.find_all("li"))


def _count_table_rows_in_text(text: str) -> int:
    """Conta le righe tabella markdown (righe con |) nel testo estratto."""
    if not text:
        return 0
    return sum(1 for line in text.splitlines() if "|" in line and line.strip().startswith("|"))


def _count_list_items_in_text(text: str) -> int:
    """Conta i bullet/item lista nel testo estratto."""
    if not text:
        return 0
    return sum(1 for line in text.splitlines() if re.match(r"^\s*[-*•]\s+\S", line))


def _has_dynamic_signals(html: str) -> bool:
    """Segnali HTML che indicano contenuto caricato via JS."""
    if not html:
        return False
    signals = [
        r'class=["\'][^"\']*(?:datatable|footable|ninja_footable|dataTable)[^"\']*["\']',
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
    Tenta l'estrazione con trafilatura sull'HTML statico.
    Confronta strutturalmente l'HTML (senza boilerplate) con l'output
    per decidere se il contenuto dinamico richiede crawl4ai.

    Ritorna sempre un ExtractionResult con .text popolato se trafilatura
    ha trovato qualcosa — anche quando needs_dynamic=True, così il crawler
    può usarlo come safety net se crawl4ai fallisce.
    """
    if not html:
        return ExtractionResult(text=None, needs_dynamic=True, reason="html vuoto")

    text = _extract_trafilatura(html)
    word_count = len(text.split()) if text else 0

    # ── Caso 1: trafilatura non ha estratto nulla di utile ────────────────────
    if not text or word_count < MIN_WORDS:
        reason = f"trafilatura output insufficiente ({word_count} words)"
        logger.info(f"[HtmlExtractor] needs_dynamic=True — {reason} — {url}")
        return ExtractionResult(text=text, needs_dynamic=True, reason=reason)

    # ── Caso 2: confronto strutturale tabelle (solo contenuto, no boilerplate) ─
    html_rows = _count_table_rows(html)   # già escluso nav/header/footer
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

    # ── Caso 3: confronto strutturale liste (solo contenuto, no boilerplate) ───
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

    # ── Tutto ok: trafilatura sufficiente ─────────────────────────────────────
    logger.info(f"[HtmlExtractor] trafilatura OK ({word_count} words) — {url}")
    return ExtractionResult(text=text, needs_dynamic=False, reason=None)