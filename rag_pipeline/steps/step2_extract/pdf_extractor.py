"""
pdf_extractor.py — Sub-step 2.3b: Estrazione testo da PDF via LLM vision.

Ogni pagina PDF viene renderizzata in PNG (tramite PyMuPDF) e inviata al
modello LLM con supporto vision (es. Qwen2.5-VL su LM Studio) attraverso
l'API OpenAI-compatible con contenuto image_url in base64.

Il testo estratto include tabelle (convertite in Markdown table syntax) e
viene restituito già strutturato con heading Markdown, pronto per i
sub-step successivi (SemanticChunker → MetadataEnricher).

Dipendenze runtime:
    pip install PyMuPDF httpx
"""

import asyncio
import base64
import logging
import re
from pathlib import Path
from typing import List, Optional, Tuple

try:
    import fitz  # PyMuPDF — rendering PDF → PNG
    _PYMUPDF_OK = True
except ImportError:
    _PYMUPDF_OK = False

try:
    import httpx  # Chiamate HTTP async (vision API non supportata da pydantic-ai)
    _HTTPX_OK = True
except ImportError:
    _HTTPX_OK = False

from config import (
    LM_STUDIO_API_KEY,
    LM_STUDIO_URL,
    MODEL_NAME,
    PDF_DPI,
    PDF_MAX_PAGES,
    PDF_VISION_MAX_TOKENS,
    RETRY_DELAY,
    PDF_PROVIDER,
    GEMINI_API_KEY,
    GEMINI_MODEL_NAME,
)
from .llm_client import check_lm_studio_status
from .models import DocumentMetadata
from .token_utils import count_tokens

logger = logging.getLogger(__name__)

# ── Prompt di sistema per l'estrazione da pagina PDF ─────────────────────────
"""
_PDF_SYSTEM_PROMPT = (
    "Sei un estrattore di dati da documenti PDF per sistemi RAG. "
    "Ricevi l'immagine di una pagina PDF e devi:\n\n"
    "1. ESTRARRE tutto il testo visibile nella pagina.\n"
    "2. TABELLE: convertile in formato Markdown (pipe syntax | col1 | col2 |). "
    "Se una tabella è incompleta (continua nella pagina successiva), "
    "aggiungila comunque con una nota '<!-- tabella continua -->'.\n"
    "3. INTESTAZIONI: usa Markdown (# / ## / ###) per titoli e sottotitoli "
    "riconoscibili dalla formattazione visiva.\n"
    "4. LISTE: usa - o 1. per elenchi puntati e numerati.\n"
    "5. NON INVENTARE dati. Estrai solo ciò che è visibile nella pagina.\n"
    "6. IGNORA: numeri di pagina isolati, intestazioni/piè di pagina "
    "ripetitivi (es. nome documento + data), watermark.\n\n"
    "Alla fine scrivi ESATTAMENTE:\n"
    "[SUMMARY_FOR_NEXT: <2-3 frasi sul contenuto appena estratto>]\n\n"
    "Se la pagina è vuota, è solo un'immagine/grafico senza testo, "
    "o il contenuto è illeggibile, rispondi solo con:\n"
    "[EMPTY_PAGE]"
)
"""

_PDF_SYSTEM_PROMPT = (
    "Sei un estrattore di testo da immagini di documenti.\n\n"
    "REGOLE:\n"
    "- Scrivi TUTTO il testo visibile nell'immagine.\n"
    "- Usa # per i titoli, ## per i sottotitoli.\n"
    "- NON usare MAI tabelle Markdown (no | e no ---). "
    "Converti ogni tabella in frasi descrittive come nell'esempio sotto.\n"
    "- Non inventare nulla. Scrivi solo quello che vedi.\n"
    "- Ignora numeri di pagina, watermark e intestazioni ripetute.\n\n"
    "ESEMPIO TABELLA:\n"
    "Se vedi una tabella o un calendario con giorni della settimana, "
    "tipi di rifiuto e colori di sacchetti/bidoni, ad esempio "
    "\"Lunedì - Organico - Bidone Marrone\", \"Mercoledì - Carta - Bidone Blu\", "
    "\"Venerdì - Plastica e Metalli - Sacchetto Giallo\", scrivi così:\n"
    "Il calendario di raccolta rifiuti prevede i seguenti conferimenti:\n"
    "- Lunedì: conferimento dell'organico nel bidone marrone.\n"
    "- Mercoledì: conferimento della carta nel bidone blu.\n"
    "- Venerdì: conferimento di plastica e metalli nel sacchetto giallo.\n\n"
    "FORMATO FINALE OBBLIGATORIO:\n"
    "Alla fine della tua risposta, scrivi esattamente:\n"
    "[SUMMARY_FOR_NEXT: <2-3 frasi sul contenuto appena estratto>]\n\n"
    "Se la pagina è vuota, contiene solo un'immagine o un grafico senza testo, "
    "oppure il contenuto è illeggibile, rispondi solo con:\n"
    "[EMPTY_PAGE]"
)

_SUMMARY_RE = re.compile(r"\[SUMMARY_FOR_NEXT:\s*(.*?)\]", re.DOTALL | re.IGNORECASE)


# ══════════════════════════════════════════════════════════════════════════════

class PdfLLMExtractor:
    """
    Converte un PDF in Markdown strutturato usando l'LLM vision locale.

    Ogni pagina viene renderizzata separatamente e inviata al modello
    con il contesto della pagina precedente (rolling summary).
    """

    def __init__(
        self,
        dpi: int = PDF_DPI,
        max_pages: int = PDF_MAX_PAGES,
    ) -> None:
        self.dpi       = dpi
        self.max_pages = max_pages

    # ── Entry point ──────────────────────────────────────────────────────────

    async def process(
        self,
        pdf_path: str,
        filename: str,
        source_url: str = "",
    ) -> Tuple[str, DocumentMetadata]:
        """
        Estrae il contenuto di un PDF e restituisce (markdown, DocumentMetadata).

        Il `filename` viene usato come `source_file` nel metadata; il prefisso
        ``PDF__`` nel chunk_id segnala l'origine PDF a tutti i componenti a valle.

        Returns:
            (testo_markdown, DocumentMetadata) — testo vuoto se fallisce.
        """
        empty_meta = DocumentMetadata(
            source_file=filename,
            source_url=source_url,
            source_type="pdf",
        )

        if not _PYMUPDF_OK:
            logger.error("[PDF] PyMuPDF non installato. Esegui: pip install PyMuPDF")
            return "", empty_meta

        if not _HTTPX_OK:
            logger.error("[PDF] httpx non installato. Esegui: pip install httpx")
            return "", empty_meta

        if PDF_PROVIDER == "gemini":
            if not GEMINI_API_KEY:
                logger.error("[PDF] GEMINI_API_KEY non configurata. Impostala nel file .env o usa PDF_PROVIDER=local")
                return "", empty_meta
        else:
            is_ready, msg = check_lm_studio_status()
            if not is_ready:
                logger.error(f"[PDF] LM Studio non pronto: {msg}")
                await asyncio.sleep(RETRY_DELAY)
                return "", empty_meta

        # ── 1. Rendering pagine ──────────────────────────────────────────────
        logger.info(f"  [PDF] Rendering {filename} @ {self.dpi} dpi…")
        images = self._render_pages(pdf_path)
        if not images:
            logger.warning(f"  [PDF] Nessuna pagina resa da {filename}")
            return "", empty_meta

        logger.info(f"  [PDF] {len(images)} pagine → estrazione LLM")

        # ── 2. Estrazione pagina per pagina ──────────────────────────────────
        parts: List[str] = []
        previous_summary: str = ""

        for i, img_bytes in enumerate(images):
            page_num = i + 1
            logger.info(f"    → Pagina {page_num}/{len(images)}")
            text, summary = await self._extract_page(
                img_bytes, page_num, len(images), previous_summary
            )
            if text and text.strip() not in ("", "[EMPTY_PAGE]"):
                parts.append(text.strip())
            previous_summary = summary

        if not parts:
            logger.warning(f"  [PDF] Nessun contenuto estratto da {filename}")
            return "", empty_meta

        # ── 3. Assemblaggio e metadati ───────────────────────────────────────
        full_text = "\n\n---\n\n".join(parts)

        # Riuso _extract_metadata dal modulo llm_extractor (euristica regex)
        from .llm_extractor import _extract_metadata  # import locale evita dipendenza circolare
        metadata = _extract_metadata(full_text, filename, source_url)
        metadata.source_type = "pdf"
        metadata.char_count  = len(full_text)
        metadata.token_count = count_tokens(full_text)

        return full_text, metadata

    # ── Rendering ─────────────────────────────────────────────────────────────

    def _render_pages(self, pdf_path: str) -> List[bytes]:
        """Renderizza le pagine del PDF come PNG usando PyMuPDF."""
        result: List[bytes] = []
        try:
            doc = fitz.open(pdf_path)
            total = len(doc)
            if total > self.max_pages:
                logger.warning(
                    f"  [PDF] Il documento ha {total} pagine; "
                    f"verranno elaborate solo le prime {self.max_pages}."
                )
                total = self.max_pages

            scale = self.dpi / 72.0  # i PDF usano 72 dpi come unità base
            mat   = fitz.Matrix(scale, scale)

            for page_num in range(total):
                page = doc.load_page(page_num)
                pix  = page.get_pixmap(matrix=mat, alpha=False)
                result.append(pix.tobytes("png"))

            doc.close()
        except Exception as exc:
            logger.error(f"  [PDF] Errore rendering: {exc}", exc_info=True)
        return result

    # ── LLM vision ────────────────────────────────────────────────────────────

    async def _extract_page(
        self,
        img_bytes: bytes,
        page_num: int,
        total_pages: int,
        previous_summary: str,
    ) -> Tuple[str, str]:
        if PDF_PROVIDER == "gemini":
            return await self._extract_page_gemini(img_bytes, page_num, total_pages, previous_summary)
        else:
            return await self._extract_page_local(img_bytes, page_num, total_pages, previous_summary)

    async def _extract_page_local(
        self,
        img_bytes: bytes,
        page_num: int,
        total_pages: int,
        previous_summary: str,
    ) -> Tuple[str, str]:
        """
        Invia la pagina all'LLM vision e restituisce
        (testo_estratto, summary_per_pagina_successiva).
        """
        img_b64 = base64.b64encode(img_bytes).decode("utf-8")

        # Testo contestuale con rolling summary
        user_text = f"[Pagina {page_num} di {total_pages}]"
        if previous_summary:
            user_text += f"\n\n[Contesto pagina precedente: {previous_summary}]"
        user_text += "\n\nEstrai il contenuto di questa pagina."

        payload = {
            "model": MODEL_NAME,
            "messages": [
                {"role": "system", "content": _PDF_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{img_b64}",
                                "detail": "high",
                            },
                        },
                    ],
                },
            ],
            "max_tokens": PDF_VISION_MAX_TOKENS,
            "temperature": 0.1,  # Bassa temperatura: estrazione fedele, non creativa
        }

        max_attempts = 3
        for attempt in range(max_attempts):
            try:
                async with httpx.AsyncClient(timeout=180.0) as client:
                    resp = await client.post(
                        f"{LM_STUDIO_URL}/chat/completions",
                        json=payload,
                        headers={
                            "Authorization": f"Bearer {LM_STUDIO_API_KEY}",
                            "Content-Type": "application/json",
                        },
                    )
                    resp.raise_for_status()
                    content = resp.json()["choices"][0]["message"]["content"]
                    return _split_summary(content)

            except httpx.TimeoutException:
                logger.warning(
                    f"    [PDF] Timeout pagina {page_num} "
                    f"(tentativo {attempt + 1}/{max_attempts})"
                )
                if attempt < max_attempts - 1:
                    await asyncio.sleep(RETRY_DELAY * (attempt + 1))

            except httpx.HTTPStatusError as exc:
                logger.warning(
                    f"    [PDF] HTTP {exc.response.status_code} pagina {page_num} "
                    f"(tentativo {attempt + 1}/{max_attempts})"
                )
                if attempt < max_attempts - 1:
                    await asyncio.sleep(RETRY_DELAY)

            except Exception as exc:
                logger.warning(
                    f"    [PDF] Errore pagina {page_num} "
                    f"(tentativo {attempt + 1}/{max_attempts}): {exc}"
                )
                if attempt < max_attempts - 1:
                    await asyncio.sleep(RETRY_DELAY)

        logger.error(
            f"    [PDF] Estrazione fallita per pagina {page_num} "
            f"dopo {max_attempts} tentativi"
        )
        return "", ""

    async def _extract_page_gemini(
        self,
        img_bytes: bytes,
        page_num: int,
        total_pages: int,
        previous_summary: str,
    ) -> Tuple[str, str]:
        """
        Invia la pagina a Google Gemini (API cloud) e restituisce
        (testo_estratto, summary_per_pagina_successiva).
        """
        img_b64 = base64.b64encode(img_bytes).decode("utf-8")

        user_text = f"[Pagina {page_num} di {total_pages}]"
        if previous_summary:
            user_text += f"\n\n[Contesto pagina precedente: {previous_summary}]"
        user_text += "\n\nEstrai il contenuto di questa pagina."

        # Combiniamo il system prompt e il prompt utente per compatibilità con modelli 
        # come Gemma che non supportano "systemInstruction" via API.
        combined_text = f"{_PDF_SYSTEM_PROMPT}\n\n{user_text}"

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL_NAME}:generateContent?key={GEMINI_API_KEY}"
        
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": combined_text},
                        {
                            "inlineData": {
                                "mimeType": "image/png",
                                "data": img_b64,
                            }
                        }
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": PDF_VISION_MAX_TOKENS,
            }
        }

        max_attempts = 3
        for attempt in range(max_attempts):
            try:
                async with httpx.AsyncClient(timeout=180.0) as client:
                    resp = await client.post(
                        url,
                        json=payload,
                        headers={"Content-Type": "application/json"},
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    
                    if "candidates" in data and len(data["candidates"]) > 0:
                        content = data["candidates"][0]["content"]["parts"][0]["text"]
                        return _split_summary(content)
                    else:
                        logger.warning(f"    [PDF] Risposta imprevista da Gemini per pagina {page_num}: {data}")

            except httpx.TimeoutException:
                logger.warning(f"    [PDF] Timeout Gemini per pagina {page_num} (tentativo {attempt + 1}/{max_attempts})")
                if attempt < max_attempts - 1:
                    await asyncio.sleep(RETRY_DELAY * (attempt + 1))

            except httpx.HTTPStatusError as exc:
                logger.warning(f"    [PDF] HTTP {exc.response.status_code} da Gemini per pagina {page_num} (tentativo {attempt + 1}/{max_attempts}): {exc.response.text}")
                if attempt < max_attempts - 1:
                    await asyncio.sleep(RETRY_DELAY)

            except Exception as exc:
                logger.warning(f"    [PDF] Errore Gemini per pagina {page_num} (tentativo {attempt + 1}/{max_attempts}): {exc}")
                if attempt < max_attempts - 1:
                    await asyncio.sleep(RETRY_DELAY)

        logger.error(f"    [PDF] Estrazione Gemini fallita per pagina {page_num} dopo {max_attempts} tentativi")
        return "", ""

# ── Funzioni helper module-level ──────────────────────────────────────────────

def _split_summary(content: str) -> Tuple[str, str]:
    """
    Separa il testo estratto dal tag [SUMMARY_FOR_NEXT: ...].

    Returns:
        (testo_pulito, summary)
    """
    m = _SUMMARY_RE.search(content)
    summary = m.group(1).strip() if m else ""
    text    = _SUMMARY_RE.sub("", content).strip()
    return text, summary


def check_pdf_deps() -> Tuple[bool, str]:
    """
    Verifica la disponibilità delle dipendenze runtime per l'estrazione PDF.

    Returns:
        (ok, messaggio_errore)
    """
    missing = []
    if not _PYMUPDF_OK:
        missing.append("PyMuPDF  →  pip install PyMuPDF")
    if not _HTTPX_OK:
        missing.append("httpx    →  pip install httpx")
    if missing:
        return False, "Dipendenze mancanti:\n  " + "\n  ".join(missing)
    return True, "OK"
