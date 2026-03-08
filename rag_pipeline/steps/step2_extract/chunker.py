"""
chunker.py — Suddivisione intelligente del testo in chunk con overlap e
             generazione dei prompt contestualizzati.
"""

import logging
from typing import Dict, List, Optional

import tiktoken

from config import CHUNK_SIZE_TOKENS, CHUNK_OVERLAP_TOKENS

logger = logging.getLogger(__name__)


class SmartChunker:
    """
    Chunker intelligente che mantiene continuità attraverso:
    1. Sovrapposizione di contesto (overlap)
    2. Riassunto progressivo (rolling summary)
    3. Header contestuali automatici per ogni prompt
    """

    def __init__(
        self,
        max_tokens: int = CHUNK_SIZE_TOKENS,
        overlap: int = CHUNK_OVERLAP_TOKENS,
    ):
        self.max_tokens = max_tokens
        self.overlap = overlap
        self.encoding = tiktoken.get_encoding("cl100k_base")

    # ── Splitting ────────────────────────────────────────────────────────────

    def split_into_chunks(self, text: str) -> List[Dict]:
        """
        Divide il testo in chunk con sovrapposizione intelligente.
        Tenta di spezzare ai confini dei paragrafi quando possibile.
        """
        tokens = self.encoding.encode(text)
        chunks: List[Dict] = []
        start = 0
        chunk_index = 0

        while start < len(tokens):
            end = min(start + self.max_tokens, len(tokens))

            # Cerca un punto di spezzatura naturale (fine paragrafo)
            if end < len(tokens):
                window_end = min(end + 200, len(tokens))
                window_text = self.encoding.decode(tokens[end:window_end])
                paragraph_break = window_text.find("\n\n")
                if paragraph_break != -1 and paragraph_break < 100:
                    end += paragraph_break + 2

            chunk_tokens = tokens[start:end]
            chunk_text = self.encoding.decode(chunk_tokens)

            overlap_start = max(0, end - self.overlap)
            overlap_tokens = tokens[overlap_start:end] if end < len(tokens) else []

            is_last = end >= len(tokens)

            chunks.append(
                {
                    "index": chunk_index,
                    "text": chunk_text,
                    "start_token": start,
                    "end_token": end,
                    "overlap_text": (
                        self.encoding.decode(overlap_tokens) if overlap_tokens else ""
                    ),
                    "is_first": chunk_index == 0,
                    "is_last": is_last,
                }
            )

            start = end - self.overlap if not is_last else end
            chunk_index += 1

        return chunks

    # ── Prompt building ──────────────────────────────────────────────────────

    def create_chunk_prompt(
        self, chunk: Dict, previous_summary: Optional[str] = None
    ) -> str:
        """
        Crea un prompt contestualizzato per il chunk corrente.
        Include il riassunto del chunk precedente se disponibile.
        """
        context_parts: List[str] = []

        # Indicatore di posizione
        position_info = f"[Parte {chunk['index'] + 1}"
        position_info += " - finale]" if chunk["is_last"] else " - continua]"
        context_parts.append(position_info)

        if previous_summary:
            context_parts.append(f"\n[CONTEXTO PRECEDENTE]\n{previous_summary}\n")
        elif not chunk["is_first"]:
            context_parts.append(
                "\n[NOTA: Questo è un segmento intermedio del documento]\n"
            )

        instructions = """
[ISTRUZIONI]
- Elabora SOLO il contenuto fornito sotto [CONTENUTO]
- Mantieni riferimenti a concetti introdotti nel contesto precedente
- Se trovi riferimenti ambigui (es. "come detto sopra"), risolvili usando il contesto
- Genera un riassunto di 2-3 frasi per il prossimo segmento
- Output formato:
  ### [Titolo Contestualizzato]
  [Contenuto pulito]
  
  [KEYWORDS: keyword1, keyword2, ...]
  
  [SUMMARY_FOR_NEXT: riassunto per continuità]
"""

        return f"{' | '.join(context_parts)}\n{instructions}\n\n[CONTENUTO]\n{chunk['text']}"