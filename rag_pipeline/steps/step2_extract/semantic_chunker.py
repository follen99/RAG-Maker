import logging
import re
from typing import List

from config import STEP2_CHUNK_SIZE_TOKENS, STEP2_CHUNK_OVERLAP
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


def _overlap_seed(paragraphs: List[str], overlap_tokens: int) -> List[str]:
    """
    Ritorna gli ultimi paragrafi di `paragraphs` la cui somma di token non supera
    `overlap_tokens`, preservando l'ordine. Usati come contesto (overlap naturale)
    all'inizio del chunk successivo.
    """
    if overlap_tokens <= 0 or not paragraphs:
        return []
    seed: List[str] = []
    budget = 0
    for p in reversed(paragraphs):
        t = count_tokens(p)
        if budget + t > overlap_tokens:
            break
        seed.insert(0, p)
        budget += t
    return seed


def _split_by_paragraphs(text: str, max_tokens: int) -> List[str]:
    """Divide per paragrafi, raggruppandoli e mantenendo unite le Q&A.

    Applica un overlap naturale (STEP2_CHUNK_OVERLAP token): quando un chunk viene
    chiuso, il chunk successivo eredita i paragrafi finali del precedente come contesto.
    """
    paragraphs = re.split(r'\n{2,}', text)
    chunks = []
    current_chunk = []
    current_tokens = 0

    min_tokens = _min_chunk_tokens(max_tokens)
    soft_limit = int(max_tokens * _SOFT_OVERFLOW_RATIO)
    overlap_tokens = min(STEP2_CHUNK_OVERLAP, max_tokens // 2)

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
                # Overlap naturale: il nuovo chunk eredita la coda del precedente.
                seed = _overlap_seed(current_chunk, overlap_tokens)
                current_chunk = seed + [p]
                current_tokens = sum(count_tokens(x) for x in current_chunk)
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