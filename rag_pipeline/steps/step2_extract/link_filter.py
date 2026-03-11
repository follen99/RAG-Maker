"""
link_filter.py — Sub-step 2.1b: Filtro deterministico per file a basso contenuto.

Scarta i file che non contengono informazioni utili per il RAG:
  - File composti quasi interamente da link Markdown (menu, indici di navigazione,
    paginatori numerici, liste di download senza testo descrittivo)
  - File con troppo poco testo informativo dopo la rimozione dei link

Soglie configurabili in config.py:
  LINK_FILTER_MAX_LINK_RATIO    — frazione massima di righe-link (default 0.5)
  LINK_FILTER_MIN_USEFUL_TOKENS — token minimi di testo non-link (default 40)

Una "riga-link" è qualsiasi riga il cui contenuto visibile (dopo aver rimosso
marker di lista, heading e whitespace) è composto esclusivamente da uno o più
link Markdown. Questo copre:
  - [testo](url)
  - * [testo](url)       ← voci di lista di navigazione
  - #### [testo](url)    ← heading-link
  - [](url)              ← link senza testo (icone, immagini cliccabili)

Nessun LLM: tutto deterministico su regex, O(n) sul testo.
"""

import logging
import re
from typing import Tuple

from config import LINK_FILTER_MAX_LINK_RATIO, LINK_FILTER_MIN_USEFUL_TOKENS

logger = logging.getLogger(__name__)

# ── Pattern ───────────────────────────────────────────────────────────────────

# Rimuove prefissi di lista Markdown e heading, lasciando il contenuto puro.
# Esempi:  "* testo" → "testo"   "- testo" → "testo"   "## testo" → "testo"
_LIST_OR_HEADING_PREFIX = re.compile(r"^\s*(?:[-*+]|\d+\.|#{1,6})\s+")

# Contenuto riga composto esclusivamente da uno o più link Markdown.
# Esempi:  [testo](url)   [](url)   [testo](url) [altro](url2)
_ALL_LINKS = re.compile(r"^(?:\[(?:[^\]]*)\]\([^)]+\)\s*)+$")

# Rimuove tutti i link Markdown lasciando solo il testo visibile.
# [testo](url) → testo     [](url) → ""
_STRIP_LINKS = re.compile(r"\[([^\]]*)\]\([^)]+\)")

# Stima token: ~4 char/token (cl100k_base media IT/EN)
_CHARS_PER_TOKEN = 4


class LinkFilter:
    """
    Analizza un documento normalizzato e decide se è troppo povero di contenuto.

    Uso:
        lf = LinkFilter()
        should_drop, reason = lf.should_filter(text)
    """

    def __init__(
        self,
        max_link_ratio: float = LINK_FILTER_MAX_LINK_RATIO,
        min_useful_tokens: int = LINK_FILTER_MIN_USEFUL_TOKENS,
    ):
        self.max_link_ratio    = max_link_ratio
        self.min_useful_tokens = min_useful_tokens

    def should_filter(self, text: str) -> Tuple[bool, str]:
        """
        Ritorna (True, motivo) se il file va scartato, (False, "") altrimenti.
        """
        lines = [l for l in text.splitlines() if l.strip()]
        if not lines:
            return True, "file vuoto"

        # ── Ratio righe-link ──────────────────────────────────────────────────
        link_lines = sum(1 for l in lines if self._is_link_only(l))
        ratio = link_lines / len(lines)

        if ratio >= self.max_link_ratio:
            return (
                True,
                f"troppi link ({link_lines}/{len(lines)} righe = {ratio:.0%})",
            )

        # ── Testo utile residuo ───────────────────────────────────────────────
        text_no_links = _STRIP_LINKS.sub(r"\1", text)
        useful_chars  = len(text_no_links.replace(" ", "").replace("\n", ""))
        useful_tokens = useful_chars // _CHARS_PER_TOKEN

        if useful_tokens < self.min_useful_tokens:
            return (
                True,
                f"testo utile insufficiente (~{useful_tokens} token dopo rimozione link)",
            )

        return False, ""

    @staticmethod
    def _is_link_only(line: str) -> bool:
        """
        True se la riga, depurata da prefissi lista/heading, contiene
        solo link Markdown e nulla altro.
        """
        # Rimuovi prefisso lista o heading se presente
        content = _LIST_OR_HEADING_PREFIX.sub("", line).strip()
        if not content:
            return False
        return bool(_ALL_LINKS.match(content))