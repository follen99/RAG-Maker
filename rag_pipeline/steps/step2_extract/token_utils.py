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