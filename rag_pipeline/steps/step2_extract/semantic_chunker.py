"""
semantic_chunker.py — Sub-step 2.5: Chunking semantico del testo pulito.

Strategia principale: split su confini strutturali Markdown (H1/H2/H3,
poi paragrafi doppi) rispettando limiti di token min/max.

Fallback automatico: se il chunking semantico non produce chunk validi
(documento privo di heading, o chunk troppo grandi/piccoli), viene
applicato il chunking token-based con overlap (comportamento pre-esistente).

Ogni chunk eredita il titolo della sezione di appartenenza (heading),
che viene usato nell'arricchimento metadati (sub-step 2.6).
"""

import logging
import re
from typing import List, Optional, Tuple

import tiktoken

from config import (
    CHUNK_OVERLAP_TOKENS,
    CHUNK_SIZE_TOKENS,
    CHUNKING_STRATEGY,
    SEMANTIC_MAX_CHUNK_TOKENS,
    SEMANTIC_MIN_CHUNK_TOKENS,
)

logger = logging.getLogger(__name__)

_ENCODING = tiktoken.get_encoding("cl100k_base")

# Pattern di heading Markdown (H1, H2, H3)
_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+)$", re.MULTILINE)


def _token_count(text: str) -> int:
    try:
        return len(_ENCODING.encode(text))
    except Exception:
        return len(text) // 4


class SemanticChunkerImpl:
    """
    Chunker semantico basato sulla struttura Markdown del documento.
    """

    def __init__(
        self,
        min_tokens: int = SEMANTIC_MIN_CHUNK_TOKENS,
        max_tokens: int = SEMANTIC_MAX_CHUNK_TOKENS,
    ):
        self.min_tokens = min_tokens
        self.max_tokens = max_tokens

    def split(self, text: str) -> List[Tuple[str, str]]:
        """
        Divide il testo in chunk semantici.

        Returns:
            Lista di (heading, testo_chunk). Il heading è il titolo della
            sezione Markdown più vicina, stringa vuota se assente.
        """
        sections = self._split_by_headings(text)

        # Ogni sezione potrebbe essere ancora troppo grande: suddividi per paragrafo
        result: List[Tuple[str, str]] = []
        for heading, body in sections:
            result.extend(self._split_section(heading, body))

        # Merge chunk troppo piccoli con il successivo
        result = self._merge_small_chunks(result)

        return result

    def is_valid(self, chunks: List[Tuple[str, str]]) -> bool:
        """Verifica che il chunking semantico abbia prodotto risultati sensati."""
        if not chunks:
            return False
        # Almeno metà dei chunk deve stare nel range [min, max] token
        valid = sum(
            1 for _, text in chunks
            if self.min_tokens <= _token_count(text) <= self.max_tokens
        )
        return valid >= len(chunks) / 2

    # ── helpers ───────────────────────────────────────────────────────────────

    def _split_by_headings(self, text: str) -> List[Tuple[str, str]]:
        """Divide il documento alle intestazioni Markdown."""
        matches = list(_HEADING_RE.finditer(text))
        if not matches:
            return [("", text)]

        sections: List[Tuple[str, str]] = []
        # Testo prima del primo heading
        pre = text[: matches[0].start()].strip()
        if pre:
            sections.append(("", pre))

        for i, m in enumerate(matches):
            heading_text = m.group(2).strip()
            start = m.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            body = text[start:end].strip()
            if body:
                sections.append((heading_text, body))

        return sections

    def _split_qa(self, text: str) -> List[str]:
        """Identifica blocchi Domanda-Risposta (Q&A) e previene che vengano divisi a metà."""
        lines = text.split('\n')
        blocks = []
        current_block = []
        
        for line in lines:
            stripped = line.strip()
            is_question = stripped.endswith('?') 
            
            if is_question:
                # Se abbiamo già iniziato a costruire una risposta nel blocco corrente
                has_answer = any(not l.strip().endswith('?') and l.strip() != '' for l in current_block)
                if current_block and has_answer:
                    blocks.append('\n'.join(current_block))
                    current_block = [line]
                else:
                    current_block.append(line)
            else:
                current_block.append(line)
                
        if current_block:
            blocks.append('\n'.join(current_block))
            
        return blocks

    def _split_qa(self, text: str) -> List[str]:
        """Identifica blocchi Domanda-Risposta (Q&A) e previene che vengano divisi a metà."""
        lines = text.split('\n')
        blocks = []
        current_block = []
        
        for line in lines:
            stripped = line.strip()
            is_question = stripped.endswith('?') 
            
            if is_question:
                # Se abbiamo già iniziato a costruire una risposta nel blocco corrente
                has_answer = any(not l.strip().endswith('?') and l.strip() != '' for l in current_block)
                if current_block and has_answer:
                    blocks.append('\n'.join(current_block))
                    current_block = [line]
                else:
                    current_block.append(line)
            else:
                current_block.append(line)
                
        if current_block:
            blocks.append('\n'.join(current_block))
            
        return blocks

    def _split_section(self, heading: str, body: str) -> List[Tuple[str, str]]:
        """Suddivide una singola sezione ricorsivamente per rispettare max_tokens."""
        qa_blocks = self._split_qa(body)
        separators = ["\n\n", "\n", ". ", " ", ""]
        
        def _recursive_split(text: str, seps: List[str]) -> List[str]:
            if _token_count(text) <= self.max_tokens:
                return [text]
            
            if not seps:
                return [text] # Fallback extremo: non può più splittare in modo intelligente
                
            separator = seps[0]
            # Troviamo un separatore che generi almeno 2 split validi
            for s in seps:
                if s == "":
                    separator = s
                    break
                if s in text:
                    separator = s
                    break
            
            next_seps = seps[seps.index(separator) + 1:] if separator in seps else []
            splits = text.split(separator) if separator != "" else list(text)
            
            # Ricorsione sui pezzi grandi ed accorpamento dei piccoli
            chunks = []
            current_pieces = []
            current_tokens = 0
            
            for piece in splits:
                # Riaggiungi il separatore tranne all'ultimo elemento (gestito nativamente da split)
                # Per comodità, manteniamo la stringa ricostruita
                sub_pieces = _recursive_split(piece, next_seps)
                for sub in sub_pieces:
                    sub_toks = _token_count(sub)
                    # Gestiamo lo spazio se usavamo un separatore non vuoto
                    # Per essere accurati al 100% con il reconnect, di base 
                    # langchain lo unisce controllando la size totale.
                    # Qui facciamo un merge semplificato per rispettare i token.
                    
                    if current_tokens + sub_toks > self.max_tokens and current_pieces:
                        # Flush del buffer
                        joined_chunk = separator.join(current_pieces)
                        # Assicuriamoci che non superi i token, altrimenti tronchiamo aggressivamente come ultima spiaggia (non dovrebbe accadere con ricorsione ben fatta)
                        if _token_count(joined_chunk) > self.max_tokens:
                            # Hard fallback to token-based split for this chunk
                            chunks.extend(self._hard_token_split(joined_chunk))
                        else:
                            chunks.append(joined_chunk)
                        current_pieces = [sub]
                        current_tokens = sub_toks
                    else:
                        current_pieces.append(sub)
                        current_tokens += sub_toks + (0 if not current_pieces else _token_count(separator))
                        
            if current_pieces:
                joined_chunk = separator.join(current_pieces)
                if _token_count(joined_chunk) > self.max_tokens:
                    chunks.extend(self._hard_token_split(joined_chunk))
                else:
                    chunks.append(joined_chunk)
                    
            return chunks

        final_chunks: List[Tuple[str, str]] = []
        for block in qa_blocks:
            for c in _recursive_split(block.strip(), separators):
                if c.strip():
                    final_chunks.append((heading, c.strip()))
        
        return final_chunks

    def _hard_token_split(self, text: str) -> List[str]:
        """Ultima spiaggia per porzioni indiscutibilmente indissolubili ma troppo grandi."""
        tokens = _ENCODING.encode(text)
        res = []
        for i in range(0, len(tokens), self.max_tokens):
            chunk = _ENCODING.decode(tokens[i:i + self.max_tokens])
            res.append(chunk)
        return res

    def _merge_small_chunks(
        self, chunks: List[Tuple[str, str]]
    ) -> List[Tuple[str, str]]:
        """Unisce chunk troppo piccoli al successivo (stesso heading preferito)."""
        if len(chunks) <= 1:
            return chunks

        merged: List[Tuple[str, str]] = []
        buffer_heading, buffer_text = chunks[0]
        buffer_tokens = _token_count(buffer_text)

        for heading, text in chunks[1:]:
            tok = _token_count(text)
            
            # Non uniamo se il buffer corrente risulta essere un blocco di Q&A "isolabile"
            is_qa = any(l.strip().endswith('?') for l in buffer_text.split('\n'))
            
            if buffer_tokens < self.min_tokens and not (is_qa and buffer_tokens > 30):
                # Aggiunge al buffer corrente
                buffer_text = buffer_text + "\n\n" + text
                buffer_tokens += tok
                # Prendi l'heading del chunk più grande tra i due
                if not buffer_heading:
                    buffer_heading = heading
            else:
                merged.append((buffer_heading, buffer_text))
                buffer_heading, buffer_text, buffer_tokens = heading, text, tok

        merged.append((buffer_heading, buffer_text))
        return merged


class TokenChunkerFallback:
    """
    Chunker token-based con overlap (comportamento originale).
    Usato come fallback quando il chunking semantico non è applicabile.
    """

    def __init__(
        self,
        max_tokens: int = CHUNK_SIZE_TOKENS,
        overlap: int = CHUNK_OVERLAP_TOKENS,
    ):
        self.max_tokens = max_tokens
        self.overlap = overlap

    def split(self, text: str) -> List[Tuple[str, str]]:
        """Restituisce lista di ("", testo_chunk)."""
        tokens = _ENCODING.encode(text)
        chunks: List[Tuple[str, str]] = []
        start = 0

        while start < len(tokens):
            end = min(start + self.max_tokens, len(tokens))
            if end < len(tokens):
                window = _ENCODING.decode(tokens[end: min(end + 200, len(tokens))])
                pb = window.find("\n\n")
                if pb != -1 and pb < 100:
                    end += pb + 2

            chunk_text = _ENCODING.decode(tokens[start:end])
            chunks.append(("", chunk_text))

            is_last = end >= len(tokens)
            start = end - self.overlap if not is_last else end

        return chunks


def chunk_document(text: str) -> List[Tuple[str, str]]:
    """
    Funzione principale: seleziona la strategia in base alla config e
    applica il fallback automatico se necessario.

    Returns:
        Lista di (heading, testo_chunk).
    """
    if CHUNKING_STRATEGY == "token":
        logger.debug("  [CHUNK] Strategia: token-based (forzata da config)")
        return TokenChunkerFallback().split(text)

    # Strategia semantica con fallback
    semantic = SemanticChunkerImpl()
    chunks = semantic.split(text)

    if semantic.is_valid(chunks):
        logger.debug(f"  [CHUNK] Semantico: {len(chunks)} chunk")
        return chunks

    logger.info(
        "  [CHUNK] Semantico non applicabile, fallback a token-based"
    )
    return TokenChunkerFallback().split(text)