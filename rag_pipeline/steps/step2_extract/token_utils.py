"""
token_utils.py — Funzioni di utilità per il conteggio e la troncatura dei token.
"""

import logging

import tiktoken

from config import MAX_INPUT_TOKENS

logger = logging.getLogger(__name__)

_ENCODING_NAME = "cl100k_base"


def get_encoding() -> tiktoken.Encoding:
    """Restituisce l'encoding tiktoken condiviso."""
    return tiktoken.get_encoding(_ENCODING_NAME)


def count_tokens(text: str) -> int:
    """
    Conta i token nel testo.
    In caso di errore tiktoken usa la stima approssimativa len/4.
    """
    try:
        return len(get_encoding().encode(text))
    except Exception:
        logger.warning("Tiktoken non disponibile, uso stima len/4")
        return len(text) // 4


def truncate_to_tokens(text: str, max_tokens: int = MAX_INPUT_TOKENS) -> str:
    """
    Tronca il testo al numero massimo di token specificato.
    Logga un warning se la troncatura viene applicata.
    """
    encoding = get_encoding()
    tokens = encoding.encode(text)

    if len(tokens) <= max_tokens:
        return text

    logger.warning(
        f"Input troppo lungo ({len(tokens)} token). Troncato a {max_tokens}."
    )
    return encoding.decode(tokens[:max_tokens])