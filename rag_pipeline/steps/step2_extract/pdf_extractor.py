import base64
import logging
from typing import Optional

import httpx
from config import OLLAMA_URL, OLLAMA_MODEL

logger = logging.getLogger(__name__)

try:
    import fitz  # PyMuPDF
    _PYMUPDF_OK = True
except ImportError:
    _PYMUPDF_OK = False

_PDF_PROMPT = (
    "Sei un estrattore di testo da documenti. "
    "Scrivi tutto il testo visibile nell'immagine in formato Markdown. "
    "Ignora watermark e numeri di pagina. Non inventare nulla."
)

def process_pdf(pdf_path: str) -> str:
    """Renderizza il PDF a immagini e chiede a Ollama di estrarne il testo."""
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
        logger.info(f"    -> Estrazione pagina {page_num + 1}/{len(doc)}")
        page = doc.load_page(page_num)
        
        # Rendering pagina (DPI 150 per limitare il peso dell'immagine per Ollama)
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
                    "content": f"Estrai il testo da questa pagina.",
                    "images": [img_b64]
                }
            ]
        }
        
        try:
            r = httpx.post(OLLAMA_URL, json=payload, timeout=120)
            r.raise_for_status()
            text = r.json()["message"]["content"].strip()
            if text:
                extracted_pages.append(text)
        except Exception as e:
            logger.error(f"Errore su pagina {page_num + 1}: {e}")
            
    return "\n\n---\n\n".join(extracted_pages)