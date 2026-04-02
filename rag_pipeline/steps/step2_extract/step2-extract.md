# Project Context: step2_extract

================================================================================
### PROJECT STRUCTURE ###
================================================================================

> Total Size: 19.10 KB | Est. Tokens: ~4,891
📁 step2_extract/
├── 📄 __init__.py (0.3% | ~17t)
├── 📄 cleaners.py (14.8% | ~723t)
├── 📄 extractor.py (29.5% | ~1.4k t)
├── 📄 link_filter.py (7.0% | ~344t)
├── 📄 models.py (1.5% | ~75t)
├── 📄 pdf_extractor.py (10.5% | ~516t)
├── 📄 semantic_chunker.py (34.7% | ~1.7k t)
└── 📄 token_utils.py (1.6% | ~80t)


================================================================================
### FILE CONTENTS ###
================================================================================

--- START OF FILE: __init__.py ---

from .extractor import ExtractionStep

__all__ = ["ExtractionStep"]

--- END OF FILE: __init__.py ---
----------------------------------------

--- START OF FILE: cleaners.py ---

import logging
from collections import Counter
from typing import List, Set, Dict

import httpx
from config import OLLAMA_URL, OLLAMA_MODEL

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "Sei un assistente specializzato nell'estrazione di contenuto utile da pagine web. "
    "Il tuo compito è ripulire il testo grezzo estraendo solo le informazioni utili. "
    "Prediligi domande-risposte e testo informativo. "
    "Elimina header, footer, menu, banner, contatti, link social e testo rumoroso. "
    "Non inventare nulla. Rispondi SOLO con il testo pulito in formato Markdown, senza commenti."
)

# --- 1. PULIZIA STATICA (Deduplicazione Globale + Intra-file) ---

def build_line_blacklist(files_content: Dict[str, str], min_files: int) -> Set[str]:
    """Crea un set di righe di testo (es. menu) presenti in almeno `min_files` documenti."""
    counter: Counter = Counter()
    for content in files_content.values():
        # Aggiungiamo solo righe uniche per singolo file al conteggio globale
        unique_lines = {line.strip() for line in content.splitlines() if line.strip()}
        counter.update(unique_lines)
    
    blacklist = {line for line, count in counter.items() if count >= min_files}
    if blacklist:
        logger.info(f"[STATIC CLEAN] Trovate {len(blacklist)} righe boilerplate (presenti in >={min_files} file).")
    return blacklist

def apply_static_clean(text: str, blacklist: Set[str]) -> str:
    """Rimuove le righe nella blacklist E rimuove righe duplicate nello stesso file."""
    result = []
    seen_in_file = set()
    
    for line in text.splitlines():
        clean_line = line.strip()
        if not clean_line:
            continue
        
        # 1. Salta se è boilerplate globale
        if clean_line in blacklist:
            continue
            
        # 2. Salta se è un duplicato esatto interno al file (Intra-file dedup)
        if clean_line in seen_in_file:
            continue
            
        seen_in_file.add(clean_line)
        result.append(line) # Mantieni la formattazione originale (indentazioni)
        
    return "\n".join(result)


# --- 2. PULIZIA LLM (Ollama) ---

def call_ollama_cleaner(text: str) -> str:
    """Invia l'intero documento a Ollama per estrarre il testo utile."""
    payload = {
        "model": OLLAMA_MODEL,
        "stream": False,
        "think": False,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user",   "content": f"Pulisci questo testo:\n\n{text}"},
        ],
    }
    
    try:
        r = httpx.post(OLLAMA_URL, json=payload, timeout=300)
        r.raise_for_status()
        return r.json()["message"]["content"].strip()
    except Exception as e:
        logger.error(f"[OLLAMA] Errore durante la pulizia LLM: {e}")
        return text # Fallback: restituisce il testo originale in caso di errore

--- END OF FILE: cleaners.py ---
----------------------------------------

--- START OF FILE: extractor.py ---

import logging
import os
import re

from config import (
    RAW_DIR, PROCESSED_DIR, 
    STEP2_ENABLE_LLM_CLEAN, STEP2_MIN_FILES_DEDUP
)
from utils import get_site_name

from .link_filter import LinkFilter
from .cleaners import build_line_blacklist, apply_static_clean, call_ollama_cleaner
from .semantic_chunker import chunk_document
from .models import DocumentMetadata, SemanticChunk
from .pdf_extractor import process_pdf

logger = logging.getLogger(__name__)

class ExtractionStep:
    def __init__(self, sitemap_url: str, process_pdfs: bool = True, **kwargs):
        self.site_name = get_site_name(sitemap_url)
        
        self.input_dir = os.path.join(RAW_DIR, self.site_name)
        self.downloads_dir = os.path.join(self.input_dir, "downloads")
        self.output_dir = os.path.join(PROCESSED_DIR, self.site_name, "chunks")
        self.overwrite = kwargs.get("overwrite", False)
        
        os.makedirs(self.output_dir, exist_ok=True)
        self.link_filter = LinkFilter()
        self.process_pdfs = process_pdfs

    def _extract_url(self, raw_text: str) -> tuple[str, str]:
        """Estrae l'URL sorgente inserito dallo Step 1 (se presente)."""
        match = re.search(r"^---\nurl:\s*(.+)\n---\n(.*)", raw_text, re.DOTALL)
        if match:
            return match.group(1).strip(), match.group(2).strip()
        return "", raw_text

    async def run(self):
        # Aggiunto "async" per compatibilità con il main.py
        logger.info(f"=== STEP 2: EXTRACTION [{self.site_name}] ===")

        if self.overwrite:
            import shutil
            if os.path.exists(self.output_dir):
                logger.info(f"[Extraction] Modalità overwrite — svuoto la cartella chunk: {self.output_dir}")
                shutil.rmtree(self.output_dir)
            os.makedirs(self.output_dir, exist_ok=True)
        
        md_files = [f for f in os.listdir(self.input_dir) if f.endswith(".md")]
        
        valid_contents = {}
        urls = {}
        
        # --- FASE 1: Lettura Markdown e Filtro Link ---
        logger.info("Fase 1: Analisi statica e Link Filtering...")
        for filename in md_files:
            filepath = os.path.join(self.input_dir, filename)
            with open(filepath, "r", encoding="utf-8") as f:
                raw_text = f.read()
                
            url, text = self._extract_url(raw_text)
            
            if self.link_filter.should_drop(text):
                logger.debug(f"[LINK FILTER] Scartato {filename}")
                continue
                
            valid_contents[filename] = text
            urls[filename] = url

        # Costruisce la blacklist boilerplate
        blacklist = build_line_blacklist(valid_contents, STEP2_MIN_FILES_DEDUP)

        # --- FASE 2: Streaming MD ---
        logger.info(f"Fase 2: Processamento di {len(valid_contents)} file Markdown...")
        for filename, text in valid_contents.items():
            logger.info(f"Processando: {filename}")
            
            clean_text = apply_static_clean(text, blacklist)
            
            if STEP2_ENABLE_LLM_CLEAN:
                clean_text = call_ollama_cleaner(clean_text)
                
            if not clean_text:
                continue

            self._process_and_save_chunks(clean_text, filename, urls[filename], "web")

        # --- FASE 3: Elaborazione PDF (Opzionale) ---
        if self.process_pdfs and os.path.isdir(self.downloads_dir):
            pdf_files = [f for f in os.listdir(self.downloads_dir) if f.endswith(".pdf")]
            if pdf_files:
                logger.info(f"Fase 3: Elaborazione di {len(pdf_files)} PDF (tramite Ollama Vision)...")
                for pdf_file in pdf_files:
                    logger.info(f"Processando PDF: {pdf_file}")
                    pdf_path = os.path.join(self.downloads_dir, pdf_file)
                    
                    pdf_text = process_pdf(pdf_path)
                    
                    # Usa il cleaner testuale LLM anche sul testo estratto dai PDF se attivo
                    if STEP2_ENABLE_LLM_CLEAN and pdf_text:
                        pdf_text = call_ollama_cleaner(pdf_text)
                        
                    if pdf_text:
                        self._process_and_save_chunks(pdf_text, pdf_file, "", "pdf")

        logger.info("=== STEP 2 COMPLETATO ===")

    def _process_and_save_chunks(self, text: str, filename: str, url: str, source_type: str):
        import os
        from .semantic_chunker import chunk_document
        from .models import DocumentMetadata, SemanticChunk
        
        raw_chunks = chunk_document(text)
        meta = DocumentMetadata(source_file=filename, source_url=url, source_type=source_type)
        
        for i, chunk_text in enumerate(raw_chunks):
            chunk = SemanticChunk(
                chunk_id=f"{filename}__chunk_{i:04d}",
                text=chunk_text,
                metadata=meta,
                chunk_index=i,
                total_chunks=len(raw_chunks)
            )
            
            filepath = os.path.join(self.output_dir, f"{chunk.chunk_id}.md")
            
            # YAML Frontmatter standard: compatibile al 100% con lo Step 3
            content = (
                f"---\n"
                f"chunk_id: {chunk.chunk_id}\n"
                f"source_file: {meta.source_file}\n"
                f"source_url: {meta.source_url}\n"
                f"source_type: {meta.source_type}\n"
                f"chunk_index: {chunk.chunk_index}\n"
                f"total_chunks: {chunk.total_chunks}\n"
                f"---\n\n"
                f"{chunk.text}\n"
            )
            
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(content)

--- END OF FILE: extractor.py ---
----------------------------------------

--- START OF FILE: link_filter.py ---

import re
import logging
from config import LINK_FILTER_MAX_LINK_RATIO, LINK_FILTER_MIN_USEFUL_CHARS

logger = logging.getLogger(__name__)

class LinkFilter:
    def __init__(self):
        self.max_link_ratio = LINK_FILTER_MAX_LINK_RATIO
        self.min_chars = LINK_FILTER_MIN_USEFUL_CHARS
        
        # Regex per riga composta unicamente da link markdown (es. [testo](url))
        self._all_links = re.compile(r"^(?:\[(?:[^\]]*)\]\([^)]+\)\s*)+$")
        # Regex per rimuovere solo la formattazione link e tenere il testo
        self._strip_links = re.compile(r"\[([^\]]*)\]\([^)]+\)")

    def should_drop(self, text: str) -> bool:
        """Ritorna True se il testo è spazzatura (troppi link, poco testo utile)."""
        lines = [l for l in text.splitlines() if l.strip()]
        if not lines:
            return True

        # Conta quante righe sono ESCLUSIVAMENTE link
        link_lines = sum(1 for l in lines if self._all_links.match(l.strip()))
        ratio = link_lines / len(lines)

        if ratio >= self.max_link_ratio:
            return True

        # Rimuove l'ingombro dei link e conta se rimane testo utile reale
        text_no_links = self._strip_links.sub(r"\1", text)
        useful_chars = len(text_no_links.replace(" ", "").replace("\n", ""))

        if useful_chars < self.min_chars:
            return True

        return False

--- END OF FILE: link_filter.py ---
----------------------------------------

--- START OF FILE: models.py ---

from dataclasses import dataclass

@dataclass
class DocumentMetadata:
    source_file: str
    source_url: str = ""
    source_type: str = "web"  # "web" o "pdf"

@dataclass
class SemanticChunk:
    chunk_id: str
    text: str
    metadata: DocumentMetadata
    chunk_index: int
    total_chunks: int

--- END OF FILE: models.py ---
----------------------------------------

--- START OF FILE: pdf_extractor.py ---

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

--- END OF FILE: pdf_extractor.py ---
----------------------------------------

--- START OF FILE: semantic_chunker.py ---

import logging
import re
from typing import List

from config import STEP2_CHUNK_SIZE_TOKENS
from .token_utils import count_tokens

logger = logging.getLogger(__name__)

# Regex per intercettare i titoli Markdown (da H1 a H6)
_HEADING_RE = re.compile(r"^(#{1,6}\s+.+)$", re.MULTILINE)

# Evita chunk troppo piccoli e consente un leggero sforamento controllato
# TODO: questi parametri possono essere modificati dalla GUI.
# Tuning rapido:
# - _MIN_CHUNK_RATIO: aumenta per forzare chunk medi/piu lunghi; diminuisci per chunk piu corti.
# - _MIN_CHUNK_ABS: soglia minima assoluta in token; utile su testi brevi/spezzati.
# - _SOFT_OVERFLOW_RATIO: aumenta per accettare piu sforamento (meno split, chunk piu ricchi),
#   diminuisci verso 1.0 per split piu rigidi (piu chunk, meno contesto per chunk).
_MIN_CHUNK_RATIO = 0.25
_MIN_CHUNK_ABS = 80
_SOFT_OVERFLOW_RATIO = 1.2

def chunk_document(text: str) -> List[str]:
    """
    Divide il documento in chunk semantici.
    Strategia a cascata: Titoli -> Paragrafi (con logica Q&A) -> Frasi -> Token.
    """
    # 1. Divisione primaria per Titoli Markdown
    parts = _HEADING_RE.split(text)
    
    sections = []
    # Testo iniziale prima del primo titolo (se presente)
    if parts[0].strip():
        sections.append(parts[0].strip())
        
    # Ricompone i titoli con il loro corpo testuale
    for i in range(1, len(parts), 2):
        heading = parts[i].strip()
        body = parts[i+1].strip() if i+1 < len(parts) else ""
        sections.append(f"{heading}\n\n{body}".strip())
        
    final_chunks = []
    
    # 2. Validazione dimensione sezioni
    for section in sections:
        if count_tokens(section) <= STEP2_CHUNK_SIZE_TOKENS:
            final_chunks.append(section)
        else:
            # Se la sezione è troppo grande, scende al livello dei paragrafi
            final_chunks.extend(_split_by_paragraphs(section, STEP2_CHUNK_SIZE_TOKENS))

    # Merge finale per ridurre frammentazione e chunk troppo corti
    return _merge_short_chunks(final_chunks, STEP2_CHUNK_SIZE_TOKENS)


def _min_chunk_tokens(max_tokens: int) -> int:
    return max(_MIN_CHUNK_ABS, int(max_tokens * _MIN_CHUNK_RATIO))


def _merge_short_chunks(chunks: List[str], max_tokens: int) -> List[str]:
    """Unisce chunk adiacenti troppo corti, mantenendo un limite soft."""
    if not chunks:
        return chunks

    min_tokens = _min_chunk_tokens(max_tokens)
    soft_limit = int(max_tokens * _SOFT_OVERFLOW_RATIO)

    merged: List[str] = []
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk:
            continue

        if not merged:
            merged.append(chunk)
            continue

        prev = merged[-1]
        prev_tokens = count_tokens(prev)
        cur_tokens = count_tokens(chunk)
        candidate = f"{prev}\n\n{chunk}"
        candidate_tokens = count_tokens(candidate)

        # Se uno dei due chunk è troppo corto, prova a unirli.
        if (prev_tokens < min_tokens or cur_tokens < min_tokens) and candidate_tokens <= soft_limit:
            merged[-1] = candidate
        else:
            merged.append(chunk)

    return merged


def _split_by_paragraphs(text: str, max_tokens: int) -> List[str]:
    """Divide per paragrafi, raggruppandoli e mantenendo unite le Q&A."""
    paragraphs = re.split(r'\n{2,}', text)
    chunks = []
    current_chunk = []
    current_tokens = 0
    
    min_tokens = _min_chunk_tokens(max_tokens)
    soft_limit = int(max_tokens * _SOFT_OVERFLOW_RATIO)

    # Flag per forzare l'unione del paragrafo successivo (Logica Q&A)
    is_question_pending = False

    for p in paragraphs:
        p = p.strip()
        if not p:
            continue
            
        p_tokens = count_tokens(p)

        # Fallback 1: Un singolo paragrafo è gigantesco
        if p_tokens > max_tokens:
            if current_chunk:
                chunks.append("\n\n".join(current_chunk))
                current_chunk = []
                current_tokens = 0
                is_question_pending = False
            # Scende al livello delle frasi
            chunks.extend(_split_by_sentences(p, max_tokens))
            continue

        # Se aggiungendo questo paragrafo superiamo il limite
        # E NON stiamo aspettando la risposta a una domanda
        if not is_question_pending and (current_tokens + p_tokens > max_tokens) and current_chunk:
            # Se il chunk corrente è ancora troppo corto, consenti un piccolo sforamento
            # per evitare frammentazione e perdita di contesto.
            if current_tokens < min_tokens and (current_tokens + p_tokens) <= soft_limit:
                current_chunk.append(p)
                current_tokens += p_tokens
            else:
                chunks.append("\n\n".join(current_chunk))
                current_chunk = [p]
                current_tokens = p_tokens
        else:
            current_chunk.append(p)
            current_tokens += p_tokens

        # Rileva se questo paragrafo è una domanda.
        # Se sì, imposta il flag per impedire lo split prima della risposta.
        lower_p = p.lower()
        is_question_pending = p.endswith('?') or lower_p.startswith(('q:', 'domanda:', 'faq:'))

    if current_chunk:
        chunks.append("\n\n".join(current_chunk))

    return chunks


def _split_by_sentences(paragraph: str, max_tokens: int) -> List[str]:
    """Divide per frasi (punto seguito da spazio)."""
    sentences = re.split(r'(?<=[\.!?])\s+', paragraph)
    chunks = []
    current_chunk = []
    current_tokens = 0

    for s in sentences:
        s = s.strip()
        if not s:
            continue
            
        s_tokens = count_tokens(s)

        # Fallback estremo: una singola frase (senza punti) è enorme
        if s_tokens > max_tokens:
            if current_chunk:
                chunks.append(" ".join(current_chunk))
                current_chunk = []
                current_tokens = 0
            chunks.extend(_blind_token_split(s, max_tokens))
            continue

        if (current_tokens + s_tokens > max_tokens) and current_chunk:
            chunks.append(" ".join(current_chunk))
            current_chunk = [s]
            current_tokens = s_tokens
        else:
            current_chunk.append(s)
            current_tokens += s_tokens

    if current_chunk:
        chunks.append(" ".join(current_chunk))

    return chunks


def _blind_token_split(text: str, max_tokens: int) -> List[str]:
    """Ultima spiaggia: divide brutalmente contando i token (senza overlap)."""
    import tiktoken
    enc = tiktoken.get_encoding("cl100k_base")
    tokens = enc.encode(text)
    chunks = []
    for i in range(0, len(tokens), max_tokens):
        chunks.append(enc.decode(tokens[i:i + max_tokens]))
    return chunks

--- END OF FILE: semantic_chunker.py ---
----------------------------------------

--- START OF FILE: token_utils.py ---

import logging
import tiktoken

logger = logging.getLogger(__name__)
_ENCODING = tiktoken.get_encoding("cl100k_base")

def count_tokens(text: str) -> int:
    try:
        return len(_ENCODING.encode(text))
    except Exception:
        logger.warning("Tiktoken errore, fallback su len/4")
        return len(text) // 4

--- END OF FILE: token_utils.py ---
----------------------------------------

