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

    def _split_section(self, heading: str, body: str) -> List[Tuple[str, str]]:
        """Suddivide una singola sezione per paragrafo se supera max_tokens."""
        if _token_count(body) <= self.max_tokens:
            return [(heading, body)]

        paragraphs = re.split(r"\n{2,}", body)
        chunks: List[Tuple[str, str]] = []
        current_parts: List[str] = []
        current_tokens = 0

        for para in paragraphs:
            para_tokens = _token_count(para)
            if current_tokens + para_tokens > self.max_tokens and current_parts:
                chunks.append((heading, "\n\n".join(current_parts)))
                current_parts = []
                current_tokens = 0
            current_parts.append(para)
            current_tokens += para_tokens

        if current_parts:
            chunks.append((heading, "\n\n".join(current_parts)))

        return chunks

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
            if buffer_tokens < self.min_tokens:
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