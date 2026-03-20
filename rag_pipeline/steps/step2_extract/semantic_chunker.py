import logging
import re
from typing import List

from config import STEP2_CHUNK_SIZE_TOKENS
from .token_utils import count_tokens

logger = logging.getLogger(__name__)

# Regex per intercettare i titoli Markdown (da H1 a H6)
_HEADING_RE = re.compile(r"^(#{1,6}\s+.+)$", re.MULTILINE)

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
            
    return final_chunks


def _split_by_paragraphs(text: str, max_tokens: int) -> List[str]:
    """Divide per paragrafi, raggruppandoli e mantenendo unite le Q&A."""
    paragraphs = re.split(r'\n{2,}', text)
    chunks = []
    current_chunk = []
    current_tokens = 0
    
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
            chunks.append("\n\n".join(current_chunk))
            
            # Gestione Overlap Naturale: porta l'ultimo paragrafo nel nuovo chunk 
            # (solo se non occupa troppo spazio, max 30% del nuovo chunk)
            overlap_p = current_chunk[-1]
            overlap_tokens = count_tokens(overlap_p)
            
            if overlap_tokens < (max_tokens * 0.3):
                current_chunk = [overlap_p, p]
                current_tokens = overlap_tokens + p_tokens
            else:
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
    sentences = re.split(r'(?<=\.)\s+', paragraph)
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