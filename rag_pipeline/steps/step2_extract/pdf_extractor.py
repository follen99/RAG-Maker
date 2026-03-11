"""
pdf_extractor.py — Sub-step 2.3b: Estrazione testo da PDF via LLM vision.

Ogni pagina PDF viene renderizzata in PNG (tramite PyMuPDF), opzionalmente
ridimensionata, e inviata al modello LLM con supporto vision (es. Qwen2.5-VL
su LM Studio) attraverso l'API OpenAI-compatible con contenuto image_url
in base64.

Il testo estratto viene restituito già strutturato con heading Markdown,
pronto per i sub-step successivi (SemanticChunker → MetadataEnricher).

Dipendenze runtime:
    pip install PyMuPDF httpx Pillow

Modifiche v3:
  - Rimosso check_lm_studio_status() da process(): viene eseguito una sola
    volta dall'orchestratore prima del loop.
  - Aggiunto _resize_image(): le immagini vengono scalate a PDF_MAX_IMAGE_PX
    lato lungo prima dell'encoding base64. Questo riduce drasticamente il
    numero di token visivi e previene "failed to find a memory slot" sulla
    KV-cache di LM Studio dopo N file processati.
  - `detail` cambiato da "high" a "low": su modelli locali 2B-8B non c'è
    differenza qualitativa apprezzabile ma il costo in token è molto minore.
  - In caso di HTTP 400 (KV-cache esaurita) viene applicato un cooldown
    esponenziale prima del retry, invece di riprovare subito.
  - Log della dimensione immagine (KB) per facilitare il tuning di PDF_DPI
    e PDF_MAX_IMAGE_PX.
"""

import asyncio
import base64
import io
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

try:
    from PIL import Image as _PILImage
    _PIL_OK = True
except ImportError:
    _PIL_OK = False

from config import (
    LM_STUDIO_API_KEY,
    LM_STUDIO_URL,
    MODEL_NAME,
    PDF_DPI,
    PDF_MAX_PAGES,
    PDF_MAX_IMAGE_PX,   # lato lungo max immagine dopo resize (default 1024)
    PDF_VISION_MAX_TOKENS,
    RETRY_DELAY,
    PDF_PROVIDER,
    GEMINI_API_KEY,
    GEMINI_MODEL_NAME,
)
from .models import DocumentMetadata
from .token_utils import count_tokens

logger = logging.getLogger(__name__)

# ── Prompt di sistema per l'estrazione da pagina PDF ─────────────────────────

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


def check_pdf_deps() -> Tuple[bool, str]:
    """Verifica che PyMuPDF e httpx siano installati."""
    if not _PYMUPDF_OK:
        return False, "PyMuPDF non installato (pip install PyMuPDF)"
    if not _HTTPX_OK:
        return False, "httpx non installato (pip install httpx)"
    if not _PIL_OK:
        logger.warning("[PDF] Pillow non installato: resize immagini disabilitato "
                       "(pip install Pillow). Le immagini potrebbero saturare la KV-cache.")
    return True, "OK"


def _resize_image(img_bytes: bytes, max_px: int) -> bytes:
    """
    Ridimensiona l'immagine PNG in modo che il lato lungo non superi max_px.
    Se Pillow non è disponibile restituisce i bytes originali.
    Il resize avviene solo se necessario (no upscaling).
    """
    if not _PIL_OK or max_px <= 0:
        return img_bytes

    img = _PILImage.open(io.BytesIO(img_bytes))
    w, h = img.size
    longest = max(w, h)

    if longest <= max_px:
        return img_bytes  # già dentro il limite

    scale = max_px / longest
    new_w, new_h = int(w * scale), int(h * scale)
    img = img.resize((new_w, new_h), _PILImage.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    resized = buf.getvalue()

    logger.debug(
        f"  [PDF] Resize immagine: {w}×{h} → {new_w}×{new_h} "
        f"({len(img_bytes)//1024} KB → {len(resized)//1024} KB)"
    )
    return resized


# ══════════════════════════════════════════════════════════════════════════════

class PdfLLMExtractor:
    """
    Converte un PDF in Markdown strutturato usando l'LLM vision locale.

    Ogni pagina viene renderizzata separatamente e inviata al modello
    con il contesto della pagina precedente (rolling summary).

    Il controllo di disponibilità LM Studio è delegato all'orchestratore.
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

        if PDF_PROVIDER == "gemini" and not GEMINI_API_KEY:
            logger.error("[PDF] GEMINI_API_KEY non configurata.")
            return "", empty_meta

        # ── 1. Rendering pagine ──────────────────────────────────────────────
        logger.info(f"  [PDF] Rendering {filename} @ {self.dpi} dpi…")
        images = self._render_pages(pdf_path)
        if not images:
            logger.warning(f"  [PDF] Nessuna pagina resa da {filename}")
            return "", empty_meta

        logger.info(f"  [PDF] {len(images)} pagine → estrazione LLM")

        # ── 2. Estrazione pagina per pagina (sequenziale: rolling summary) ───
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

        from .llm_extractor import _extract_metadata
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

            scale = self.dpi / 72.0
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
        # Ridimensiona prima dell'encoding: riduce i token visivi e previene
        # "failed to find a memory slot" sulla KV-cache di LM Studio.
        img_bytes = _resize_image(img_bytes, PDF_MAX_IMAGE_PX)
        img_b64 = base64.b64encode(img_bytes).decode("utf-8")
        logger.debug(f"    [PDF] Immagine pagina {page_num}: {len(img_bytes)//1024} KB")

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
                                # "low" usa molti meno token visivi rispetto a "high";
                                # su modelli locali 2B-8B la qualità estratta è equivalente.
                                "detail": "low",
                            },
                        },
                    ],
                },
            ],
            "max_tokens": PDF_VISION_MAX_TOKENS,
            "temperature": 0.1,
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
                status = exc.response.status_code
                logger.warning(
                    f"    [PDF] HTTP {status} pagina {page_num} "
                    f"(tentativo {attempt + 1}/{max_attempts})"
                )
                if attempt < max_attempts - 1:
                    if status == 400:
                        # 400 = KV-cache esaurita o immagine troppo grande per il
                        # contesto residuo. Cooldown esponenziale per dare al
                        # modello il tempo di liberare slot prima del retry.
                        cooldown = RETRY_DELAY * (2 ** attempt)
                        logger.info(
                            f"    [PDF] KV-cache esaurita — cooldown {cooldown}s "
                            f"prima del retry"
                        )
                        await asyncio.sleep(cooldown)
                    else:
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
        img_b64 = base64.b64encode(img_bytes).decode("utf-8")

        user_text = f"[Pagina {page_num} di {total_pages}]"
        if previous_summary:
            user_text += f"\n\n[Contesto pagina precedente: {previous_summary}]"
        user_text += "\n\nEstrai il contenuto di questa pagina."

        combined_text = f"{_PDF_SYSTEM_PROMPT}\n\n{user_text}"

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{GEMINI_MODEL_NAME}:generateContent?key={GEMINI_API_KEY}"
        )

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
                "maxOutputTokens": PDF_VISION_MAX_TOKENS,
                "temperature": 0.1,
            },
        }

        max_attempts = 3
        for attempt in range(max_attempts):
            try:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    resp = await client.post(url, json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                    content = data["candidates"][0]["content"]["parts"][0]["text"]
                    return _split_summary(content)

            except httpx.TimeoutException:
                logger.warning(
                    f"    [PDF/Gemini] Timeout pagina {page_num} "
                    f"(tentativo {attempt + 1}/{max_attempts})"
                )
                if attempt < max_attempts - 1:
                    await asyncio.sleep(RETRY_DELAY * (attempt + 1))

            except Exception as exc:
                logger.warning(
                    f"    [PDF/Gemini] Errore pagina {page_num} "
                    f"(tentativo {attempt + 1}/{max_attempts}): {exc}"
                )
                if attempt < max_attempts - 1:
                    await asyncio.sleep(RETRY_DELAY)

        logger.error(
            f"    [PDF/Gemini] Estrazione fallita per pagina {page_num} "
            f"dopo {max_attempts} tentativi"
        )
        return "", ""


# ── Helpers ───────────────────────────────────────────────────────────────────

def _split_summary(text: str) -> Tuple[str, str]:
    """Estrae [SUMMARY_FOR_NEXT: ...] dall'output LLM."""
    m = _SUMMARY_RE.search(text)
    if m:
        summary = m.group(1).strip()
        clean = _SUMMARY_RE.sub("", text).strip()
        return clean, summary
    return text.strip(), ""