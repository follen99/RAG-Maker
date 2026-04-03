import base64
import logging
import shutil
import subprocess
from typing import Optional

import httpx
from config import OLLAMA_URL, OLLAMA_MODEL, STEP2_PDF_MIN_CHARS

logger = logging.getLogger(__name__)

try:
    import fitz  # PyMuPDF
    _PYMUPDF_OK = True
except ImportError:
    _PYMUPDF_OK = False

_PDFTOTEXT_OK = shutil.which("pdftotext") is not None

_PDF_PROMPT = (
    "Sei un estrattore di testo da documenti. "
    "Scrivi tutto il testo visibile nell'immagine in formato Markdown. "
    "Ignora watermark e numeri di pagina. Non inventare nulla."
)


def _extract_with_pdftotext(pdf_path: str) -> str:
    """Estrae testo da un PDF searchable tramite pdftotext (poppler-utils)."""
    try:
        result = subprocess.run(
            ["pdftotext", "-layout", "-enc", "UTF-8", pdf_path, "-"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        return result.stdout.strip()
    except Exception as e:
        logger.error(f"pdftotext fallito su {pdf_path}: {e}")
        return ""


def _extract_with_ai(pdf_path: str) -> str:
    """Estrae testo da un PDF tramite Ollama Vision (pagina per pagina)."""
    if not _PYMUPDF_OK:
        logger.error("PyMuPDF non installato (pip install pymupdf). Skip PDF.")
        return ""

    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        logger.error(f"Impossibile aprire il PDF {pdf_path}: {e}")
        return ""

    extracted_pages = []

    for page_num in range(len(doc)):
        logger.info(f"    -> Estrazione AI pagina {page_num + 1}/{len(doc)}")
        page = doc.load_page(page_num)

        pix = page.get_pixmap(dpi=150)
        img_bytes = pix.tobytes("png")
        img_b64 = base64.b64encode(img_bytes).decode("utf-8")

        payload = {
            "model": OLLAMA_MODEL,
            "stream": False,
            "messages": [
                {"role": "system", "content": _PDF_PROMPT},
                {
                    "role": "user",
                    "content": "Estrai il testo da questa pagina.",
                    "images": [img_b64],
                },
            ],
        }

        try:
            r = httpx.post(OLLAMA_URL, json=payload, timeout=120)
            r.raise_for_status()
            text = r.json()["message"]["content"].strip()
            if text:
                extracted_pages.append(text)
        except Exception as e:
            logger.error(f"Errore AI su pagina {page_num + 1}: {e}")

    return "\n\n---\n\n".join(extracted_pages)


def process_pdf(pdf_path: str, use_ai: bool = False) -> str:
    """
    Estrae testo da un PDF con strategia a due livelli:
      1. pdftotext  — veloce, per PDF searchable
      2. Ollama AI  — fallback per PDF scansionati/immagine (solo se use_ai=True)
    """
    if not _PDFTOTEXT_OK:
        logger.warning("pdftotext non trovato nel PATH. Installa poppler-utils.")
    else:
        text = _extract_with_pdftotext(pdf_path)
        if len(text) >= STEP2_PDF_MIN_CHARS:
            logger.info(f"    -> pdftotext OK ({len(text)} chars): {pdf_path}")
            return text
        logger.info(f"    -> pdftotext insufficiente ({len(text)} chars), PDF probabilmente scansionato.")

    if use_ai:
        logger.info(f"    -> Fallback AI per: {pdf_path}")
        return _extract_with_ai(pdf_path)

    logger.warning(f"    -> PDF non-searchable ignorato (AI disabilitata): {pdf_path}")
    return ""