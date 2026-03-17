"""
llm_extractor.py — Sub-step llm_clean: pulizia boilerplate per chunk + estrazione
                   metadati deterministica da Markdown.

CAMBIAMENTO RISPETTO ALLA VERSIONE PRECEDENTE:
  Prima: l'LLM riceveva l'intero documento (potenzialmente migliaia di token),
         che veniva internamente spezzato in chunk solo quando troppo grande.
  Ora:   il chunking avviene PRIMA (sub-step chunk), quindi l'LLM riceve
         già chunk ben delimitati (~100-1500 token). Questo significa:
         - Contesto minimo: ogni chiamata è indipendente e leggera.
         - Nessuno split interno: se il chunk supera MAX_INPUT_TOKENS
           (caso raro con chunk semantici già piccoli), viene troncato.
         - Parallelismo efficiente: i chunk di uno stesso documento possono
           essere puliti in parallelo (controllato dal semaforo LLM in extractor.py).

Responsabilità:
  ChunkCleaner       → pulisce un singolo chunk (boilerplate removal via LLM).
  extract_metadata() → estrae titolo, data e tipo documento dal testo pulito
                       con regex deterministiche. Usata anche da pdf_extractor.py.
"""

import logging
import re
from datetime import datetime
from typing import Tuple

import tiktoken

from config import MAX_INPUT_TOKENS

from .llm_client import build_agent
from .models import DocumentMetadata

logger = logging.getLogger(__name__)

_ENCODING = tiktoken.get_encoding("cl100k_base")

# ── System prompt ─────────────────────────────────────────────────────────────
# Riceve un chunk già delimitato: prompt più semplice, nessuna istruzione
# di splitting. Il focus è solo sulla rimozione del rumore residuo.
_CLEANING_SYSTEM_PROMPT = """\
Sei un pre-processore testi per RAG. Ricevi un frammento Markdown da una pagina web.

FAI:
1. RIMUOVI menu, footer, cookie banner, link isolati, disclaimer ripetitivi.
2. CONSERVA tutto il contenuto informativo (testo, tabelle, liste, codice).
3. STRUTTURA con ## / ### per le sezioni logiche già presenti.
4. NON inventare. NON riassumere. Riscrivi pulito SOLO ciò che è nel testo.

VIETATO:
- Ripetere qualsiasi frase o paragrafo, anche parzialmente.
- Aggiungere testo non presente nell'input.
- Scrivere riassunti, note o commenti.

Se il frammento non contiene informazioni utili, rispondi SOLO con: [EMPTY_CHUNK]
"""

# ── Pattern per estrazione metadati deterministici ────────────────────────────

_TITLE_RE = re.compile(r"^#{1,2}\s+(.+)$", re.MULTILINE)

_DATE_PATTERNS = [
    re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"),
    re.compile(
        r"\b(\d{1,2})[\/\-\s](gennaio|febbraio|marzo|aprile|maggio|giugno|"
        r"luglio|agosto|settembre|ottobre|novembre|dicembre)[\/\-\s](\d{4})\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{4})\b"),
]

_MONTH_IT = {
    "gennaio": "01", "febbraio": "02", "marzo": "03", "aprile": "04",
    "maggio": "05", "giugno": "06", "luglio": "07", "agosto": "08",
    "settembre": "09", "ottobre": "10", "novembre": "11", "dicembre": "12",
}

_DOCTYPE_PATTERNS = [
    ("faq",       re.compile(r"\b(domande\s+frequenti|FAQ|come\s+fare|how\s+to)\b", re.I)),
    ("guide",     re.compile(r"\b(guida|tutorial|istruzioni|step\s+\d|passo\s+\d)\b", re.I)),
    ("reference", re.compile(r"\b(API|parametri|configurazione|reference|schema)\b", re.I)),
    ("article",   re.compile(r"\b(notizia|comunicato|annuncio|pubblicato\s+il)\b", re.I)),
]


# ══════════════════════════════════════════════════════════════════════════════

class ChunkCleaner:
    """
    Pulisce un singolo chunk via LLM (boilerplate removal).

    L'agente viene creato una sola volta nell'__init__ per riutilizzare
    la connessione HTTP tra chiamate successive.

    Uso tipico (da extractor.py):
        cleaner = ChunkCleaner()
        clean_text = await cleaner.clean(chunk_text)
    """

    def __init__(self) -> None:
        self._agent = build_agent(system_prompt=_CLEANING_SYSTEM_PROMPT)

    async def clean(self, text: str) -> str:
        """
        Pulisce il testo del chunk. Se supera MAX_INPUT_TOKENS viene troncato
        (i chunk semantici sono già piccoli, questo è un safety net).

        Returns:
            Testo pulito, o stringa vuota se il chunk non contiene
            informazioni utili ([EMPTY_CHUNK]).
        """
        tokens = _ENCODING.encode(text)
        if len(tokens) > MAX_INPUT_TOKENS:
            text = _ENCODING.decode(tokens[:MAX_INPUT_TOKENS])
            logger.warning(
                f"  [LLM-CLEAN] Chunk troncato: {len(tokens)} → {MAX_INPUT_TOKENS} token"
            )

        try:
            result = await self._agent.run(f"[FRAMMENTO DA PULIRE]\n\n{text}")
            cleaned = result.output.strip()
            if not cleaned or cleaned == "[EMPTY_CHUNK]":
                return ""
            return cleaned
        except Exception as exc:
            logger.error(f"  [LLM-CLEAN] Errore: {exc}")
            return text  # fallback: testo originale


# ══════════════════════════════════════════════════════════════════════════════
# Estrazione metadati deterministica (usata anche da pdf_extractor.py)
# ══════════════════════════════════════════════════════════════════════════════

def extract_metadata(text: str, source_file: str, source_url: str) -> DocumentMetadata:
    """
    Estrae metadati dal testo con regex deterministiche.
    Non usa LLM: rapido, prevedibile, senza effetti collaterali.
    """
    return DocumentMetadata(
        source_file=source_file,
        source_url=source_url,
        title=_extract_title(text),
        date=_extract_date(text),
        doc_type=_extract_doc_type(text),
    )


def _extract_title(text: str) -> str:
    m = _TITLE_RE.search(text)
    if m:
        return m.group(1).strip()[:120]
    # Fallback: prima riga non vuota
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:120]
    return ""


def _extract_date(text: str) -> str:
    m = _DATE_PATTERNS[0].search(text)
    if m:
        return m.group(1)

    m = _DATE_PATTERNS[1].search(text)
    if m:
        day   = m.group(1).zfill(2)
        month = _MONTH_IT.get(m.group(2).lower(), "01")
        year  = m.group(3)
        return f"{year}-{month}-{day}"

    m = _DATE_PATTERNS[2].search(text)
    if m:
        day, month, year = m.group(1).zfill(2), m.group(2).zfill(2), m.group(3)
        if 1990 <= int(year) <= datetime.now().year + 1:
            return f"{year}-{month}-{day}"

    return ""


def _extract_doc_type(text: str) -> str:
    for doc_type, pattern in _DOCTYPE_PATTERNS:
        if pattern.search(text):
            return doc_type
    return "other"