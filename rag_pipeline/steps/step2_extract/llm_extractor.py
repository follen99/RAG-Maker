"""
llm_extractor.py — Sub-step 2.3: Pulizia boilerplate via LLM + estrazione
                   metadati deterministica da Markdown.

Divisione delle responsabilità:
  - LLM  → riscrive il testo rimuovendo rumore residuo (menu, footer, banner,
            link isolati, disclaimer). NON viene usato per estrarre metadati.
  - Regex/euristica → estrae titolo, data e tipo documento dal Markdown pulito.

Strategia anti-allucinazione:
  - Per documenti lunghi il testo viene spezzato in chunk SENZA overlap e SENZA
    rolling summary. Il rolling summary era la causa principale delle ripetizioni:
    il modello "completava" il riassunto del contesto precedente nel proprio output.
  - Ogni chunk viene processato in modo completamente indipendente (stateless).
  - Il system prompt include istruzioni esplicite anti-ripetizione.
  - Post-processing deterministico: rimozione di blocchi ripetuti prima di
    restituire il testo al chiamante (fallback sicuro).
"""

import logging
import re
from datetime import datetime
from typing import Tuple

import tiktoken

from config import MAX_INPUT_TOKENS, CHUNK_SIZE_TOKENS

from .llm_client import build_agent
from .models import DocumentMetadata

logger = logging.getLogger(__name__)

# ── Tokenizer ─────────────────────────────────────────────────────────────────
_ENCODING = tiktoken.get_encoding("cl100k_base")

# Dimensione massima chunk per la pulizia LLM.
# ~70% della context window (8k) → spazio per system prompt + output.
_CLEAN_CHUNK_TOKENS = 3500

# ── System prompt ─────────────────────────────────────────────────────────────
# Compatto e con divieti espliciti di ripetizione.
_CLEANING_SYSTEM_PROMPT = """\
Sei un pre-processore testi per RAG. Ricevi Markdown grezzo da una pagina web.

FAI:
1. RIMUOVI menu, footer, cookie banner, link isolati, disclaimer ripetitivi.
2. CONSERVA tutto il contenuto informativo (testo, tabelle, liste, codice).
3. STRUTTURA con ## / ### per le sezioni logiche già presenti.
4. NON inventare. NON riassumere. Riscrivi pulito SOLO ciò che è nel testo.

VIETATO:
- Ripetere qualsiasi frase o paragrafo, anche parzialmente.
- Aggiungere testo non presente nell'input.
- Scrivere riassunti, note o commenti.

Se il testo non contiene informazioni utili, rispondi SOLO con: [EMPTY_DOCUMENT]
"""

_cleaning_agent = build_agent(system_prompt=_CLEANING_SYSTEM_PROMPT)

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

# ── Dedup paragrafi post-LLM (fallback deterministico) ───────────────────────
# Rimuove blocchi di testo identici o quasi-identici prodotti dal modello.
# Usa confronto esatto normalizzato — veloce, senza dipendenze esterne.

def _remove_repeated_blocks(text: str, min_chars: int = 30) -> str:
    """
    Rimuove paragrafi (separati da riga vuota) duplicati o quasi-identici.
    Confronto: lowercase, strip punteggiatura, whitespace collassato.
    """
    blocks = re.split(r"\n{2,}", text)
    seen: set[str] = set()
    kept = []
    removed = 0

    for block in blocks:
        stripped = block.strip()
        if len(stripped) < min_chars:
            kept.append(block)
            continue
        # Normalizzazione leggera per il confronto
        key = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", stripped.lower())).strip()
        if key in seen:
            removed += 1
            logger.debug(f"  [DEDUP-POST-LLM] blocco rimosso: {stripped[:60]!r}")
        else:
            seen.add(key)
            kept.append(block)

    if removed:
        logger.info(f"  [LLM-CLEAN] Post-dedup: {removed} blocchi ripetuti rimossi")
    return "\n\n".join(kept)


# ── LLMExtractor ─────────────────────────────────────────────────────────────

class LLMExtractor:
    """
    Coordina pulizia LLM + estrazione metadati deterministica.

    Strategia per documenti lunghi:
      - Split in chunk SENZA overlap e SENZA rolling summary.
      - Ogni chunk viene inviato al modello indipendentemente.
      - Riduce drasticamente le allucinazioni da "completamento del contesto".
    """

    async def process(
        self, text: str, source_file: str, source_url: str = ""
    ) -> Tuple[str, DocumentMetadata]:
        """
        Returns:
            (testo_pulito, DocumentMetadata)
        """
        cleaned = await self._clean(text)

        if not cleaned.strip() or cleaned.strip() == "[EMPTY_DOCUMENT]":
            logger.info(f"  [EMPTY] {source_file} — nessun contenuto utile")
            return "", DocumentMetadata(source_file=source_file, source_url=source_url)

        metadata = _extract_metadata(cleaned, source_file, source_url)
        return cleaned, metadata

    # ── Pulizia ──────────────────────────────────────────────────────────────

    async def _clean(self, text: str) -> str:
        tokens = _ENCODING.encode(text)
        if len(tokens) <= _CLEAN_CHUNK_TOKENS:
            return await self._clean_single(text)
        return await self._clean_chunked(tokens)

    async def _clean_single(self, text: str) -> str:
        # Tronca hard se necessario (sicurezza)
        tokens = _ENCODING.encode(text)
        if len(tokens) > MAX_INPUT_TOKENS:
            text = _ENCODING.decode(tokens[:MAX_INPUT_TOKENS])
            logger.warning(f"  Input troncato a {MAX_INPUT_TOKENS} token")

        try:
            result = await _cleaning_agent.run(f"[TESTO DA PULIRE]\n\n{text}")
            cleaned = result.output.strip()
            if cleaned == "[EMPTY_DOCUMENT]":
                return cleaned
            return _remove_repeated_blocks(cleaned)
        except Exception as exc:
            logger.error(f"  Errore pulizia LLM: {exc}")
            return text  # fallback: testo originale

    async def _clean_chunked(self, tokens: list) -> str:
        """
        Divide in chunk senza overlap, processa ogni chunk in modo
        indipendente (NESSUN rolling summary → meno allucinazioni).
        """
        chunk_size = _CLEAN_CHUNK_TOKENS
        chunks_tokens = [
            tokens[i: i + chunk_size]
            for i in range(0, len(tokens), chunk_size)
        ]
        total = len(chunks_tokens)
        parts = []

        for i, chunk_tok in enumerate(chunks_tokens):
            chunk_text = _ENCODING.decode(chunk_tok)
            logger.info(f"    → Pulizia chunk {i + 1}/{total} ({len(chunk_tok)} token)")
            try:
                result = await _cleaning_agent.run(
                    f"[TESTO DA PULIRE — parte {i + 1} di {total}]\n\n{chunk_text}"
                )
                cleaned = result.output.strip()
                if cleaned and cleaned != "[EMPTY_DOCUMENT]":
                    parts.append(_remove_repeated_blocks(cleaned))
            except Exception as exc:
                logger.error(f"  Errore pulizia chunk {i + 1}: {exc}")
                parts.append(chunk_text)  # fallback: testo originale

        return "\n\n".join(parts)


# ── Estrazione metadati deterministica ────────────────────────────────────────

def _extract_metadata(text: str, source_file: str, source_url: str) -> DocumentMetadata:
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
        day = m.group(1).zfill(2)
        month = _MONTH_IT.get(m.group(2).lower(), "01")
        year = m.group(3)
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