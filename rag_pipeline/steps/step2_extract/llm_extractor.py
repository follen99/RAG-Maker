"""
llm_extractor.py — Sub-step 2.3: Pulizia boilerplate via LLM + estrazione
                   metadati deterministica da Markdown.

Divisione delle responsabilità:
  - LLM  → riscrive il testo rimuovendo rumore residuo (menu, footer, banner,
            link isolati, disclaimer). NON viene usato per estrarre metadati.
  - Regex/euristica → estrae titolo, data e tipo documento dal Markdown pulito,
            senza costi aggiuntivi di inferenza.

Per documenti lunghi viene applicato lo stesso meccanismo di chunking con
rolling summary già presente nel progetto.

Nota tokenizer:
  Il chunker usa cl100k_base (tiktoken/OpenAI) come stima dei token, ma il
  modello in produzione è Qwen 8B con tokenizer diverso. Per sicurezza i limiti
  di chunk (_CLEAN_CHUNK_TOKENS) sono impostati al 70% dell'8k di contesto del
  modello, lasciando margine per system prompt + output.
  Se vuoi usare il tokenizer nativo di Qwen installa:
      pip install transformers
  e sostituisci SmartChunker con QwenAwareChunker (vedi token_utils.py).
"""

import asyncio
import logging
import re
from datetime import datetime
from typing import Optional, Tuple

from config import MAX_INPUT_TOKENS, SUMMARY_TOKENS

from .chunker import SmartChunker
from .llm_client import build_agent
from .models import DocumentMetadata
from .token_utils import count_tokens, truncate_content

logger = logging.getLogger(__name__)

# ── Prompt pulizia ────────────────────────────────────────────────────────────
# Prompt compatto: ogni token del system prompt sottrae spazio al contenuto
# su un modello 8B con finestra 8k. Versione ridotta rispetto alla v1.

_CLEANING_SYSTEM_PROMPT = (
    "Sei un pre-processore testi per RAG. Ricevi Markdown grezzo da una pagina web.\n\n"
    "FAI:\n"
    "1. RIMUOVI menu, footer, cookie banner, link isolati, disclaimer ripetitivi.\n"
    "2. CONSERVA tutto il contenuto informativo (testo, tabelle, liste, codice).\n"
    "3. STRUTTURA con ## / ### per le sezioni logiche.\n"
    "4. NON inventare. NON riassumere. Riscrivi pulito ciò che c'è.\n\n"
    "Alla fine scrivi ESATTAMENTE:\n"
    "[SUMMARY_FOR_NEXT: <2-3 frasi sul contenuto>]\n\n"
    "Se il testo è privo di contenuto utile, rispondi solo con:\n"
    "[EMPTY_DOCUMENT]"
)

# ~70% di 8k context window = ~5600 token disponibili per il contenuto,
# lasciando ~2400 token per system prompt + output generato.
_CLEAN_CHUNK_TOKENS  = 3500
_CLEAN_OVERLAP_TOKENS = 100   # overlap ridotto: meno token sprecati, 8B gestisce bene

_cleaning_agent = build_agent(system_prompt=_CLEANING_SYSTEM_PROMPT)

# ── Pattern per estrazione metadati deterministici ────────────────────────────

# Primo heading H1 o H2 come titolo
_TITLE_RE = re.compile(r"^#{1,2}\s+(.+)$", re.MULTILINE)

# Date in vari formati comuni nei siti italiani
_DATE_PATTERNS = [
    # ISO: 2024-03-15
    re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"),
    # Italiano: 15 marzo 2024 / 15/03/2024 / 15-03-2024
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

# Tipo documento euristico basato su pattern nel testo
_DOCTYPE_PATTERNS = [
    ("faq",       re.compile(r"\b(domande\s+frequenti|FAQ|come\s+fare|how\s+to)\b", re.I)),
    ("guide",     re.compile(r"\b(guida|tutorial|istruzioni|step\s+\d|passo\s+\d)\b", re.I)),
    ("reference", re.compile(r"\b(API|parametri|configurazione|reference|schema)\b", re.I)),
    ("article",   re.compile(r"\b(notizia|comunicato|annuncio|pubblicato\s+il)\b", re.I)),
]


class LLMExtractor:
    """
    Coordina pulizia LLM + estrazione metadati deterministica.

    NOTA: il controllo di disponibilità di LM Studio NON viene eseguito qui.
    È responsabilità dell'orchestratore (ExtractionStep.run) verificare lo
    stato una sola volta prima di avviare il processing parallelo.
    """

    async def process(
        self, text: str, source_file: str, source_url: str = ""
    ) -> Tuple[str, DocumentMetadata]:
        """
        Returns:
            (testo_pulito, DocumentMetadata)
        """
        # 1. Pulizia LLM
        cleaned = await self._clean(text)

        if not cleaned.strip() or cleaned.strip() == "[EMPTY_DOCUMENT]":
            logger.info(f"  [EMPTY] {source_file} — nessun contenuto utile")
            return "", DocumentMetadata(source_file=source_file, source_url=source_url)

        # 2. Metadati deterministici sul testo pulito
        metadata = _extract_metadata(cleaned, source_file, source_url)

        return cleaned, metadata

    # ── Pulizia ──────────────────────────────────────────────────────────────

    async def _clean(self, text: str) -> str:
        if count_tokens(text) <= _CLEAN_CHUNK_TOKENS:
            return await self._clean_single(text)
        return await self._clean_chunked(text)

    async def _clean_single(self, text: str) -> str:
        safe = truncate_content(text, MAX_INPUT_TOKENS)
        try:
            result = await _cleaning_agent.run(f"[TESTO DA PULIRE]\n\n{safe}")
            cleaned, _ = _split_summary_tag(result.output)
            return cleaned
        except Exception as exc:
            logger.error(f"  Errore pulizia: {exc}")
            return text

    async def _clean_chunked(self, text: str) -> str:
        chunker = SmartChunker(
            max_tokens=_CLEAN_CHUNK_TOKENS, overlap=_CLEAN_OVERLAP_TOKENS
        )
        chunks = chunker.split_into_chunks(text)
        parts = []
        previous_summary: Optional[str] = None

        for i, chunk in enumerate(chunks):
            logger.info(f"    → Pulizia chunk {i + 1}/{len(chunks)}")
            prompt = chunker.create_chunk_prompt(chunk, previous_summary)
            try:
                result = await _cleaning_agent.run(prompt)
                cleaned, summary = _split_summary_tag(result.output)
                parts.append(cleaned)
                previous_summary = summary[: SUMMARY_TOKENS * 4]
                # Nessun sleep: il semaforo in ExtractionStep gestisce la concorrenza
            except Exception as exc:
                logger.error(f"  Errore pulizia chunk {i}: {exc}")
                parts.append(chunk["text"])

        return "\n\n".join(parts)


# ── Estrazione metadati deterministica (funzioni module-level) ────────────────

def _extract_metadata(
    text: str, source_file: str, source_url: str
) -> DocumentMetadata:
    return DocumentMetadata(
        source_file=source_file,
        source_url=source_url,
        title=_extract_title(text),
        date=_extract_date(text),
        doc_type=_extract_doc_type(text),
        # language e topics vengono popolati da LanguageFilter e SemanticChunker
    )


def _extract_title(text: str) -> str:
    """Primo H1/H2 del documento come titolo, troncato a 120 caratteri."""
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
    """
    Cerca la prima data riconoscibile nel testo e la normalizza in ISO 8601.
    Restituisce stringa vuota se non trovata.
    """
    # Pattern ISO
    m = _DATE_PATTERNS[0].search(text)
    if m:
        return m.group(1)

    # Pattern italiano con nome mese
    m = _DATE_PATTERNS[1].search(text)
    if m:
        day = m.group(1).zfill(2)
        month = _MONTH_IT.get(m.group(2).lower(), "01")
        year = m.group(3)
        return f"{year}-{month}-{day}"

    # Pattern numerico GG/MM/AAAA
    m = _DATE_PATTERNS[2].search(text)
    if m:
        day, month, year = m.group(1).zfill(2), m.group(2).zfill(2), m.group(3)
        # Sanity check: anno ragionevole
        if 1990 <= int(year) <= datetime.now().year + 1:
            return f"{year}-{month}-{day}"

    return ""


def _extract_doc_type(text: str) -> str:
    """Euristica basata su parole chiave per classificare il tipo di documento."""
    for doc_type, pattern in _DOCTYPE_PATTERNS:
        if pattern.search(text):
            return doc_type
    return "other"


def _split_summary_tag(output: str) -> Tuple[str, str]:
    """Estrae [SUMMARY_FOR_NEXT: ...] dall'output LLM."""
    match = re.search(
        r"\[SUMMARY_FOR_NEXT:\s*(.*?)\s*\]",
        output, re.DOTALL | re.IGNORECASE,
    )
    if match:
        summary = match.group(1).strip()
        clean = re.sub(
            r"\[SUMMARY_FOR_NEXT:.*?\]\s*$", "", output,
            flags=re.DOTALL | re.IGNORECASE,
        ).strip()
        return clean, summary
    sentences = output.split(".")[:3]
    return output, ". ".join(s for s in sentences if s.strip()) + "."