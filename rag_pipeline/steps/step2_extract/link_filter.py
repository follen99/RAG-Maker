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