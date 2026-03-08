"""
normalizer.py — Sub-step 2.1: Normalizzazione del testo grezzo.

Responsabilità:
- Conversione / verifica encoding UTF-8
- Normalizzazione Unicode (NFC) per caratteri composti
- Pulizia whitespace (spazi multipli, tab, ritorni a capo eccessivi)
- Rimozione caratteri di controllo non stampabili
- Normalizzazione punteggiatura tipografica (smart quotes → ASCII, ecc.)
- Estrazione dell'URL sorgente dall'header YAML del file di step1
"""

import re
import unicodedata
import logging
from typing import Tuple

logger = logging.getLogger(__name__)


class Normalizer:
    """
    Applica una sequenza deterministica di normalizzazioni al testo grezzo.
    Non usa LLM: tutte le operazioni sono basate su regex e standard Unicode.
    """

    # Caratteri di controllo non stampabili (esclusi \t, \n, \r)
    _CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

    # Sequenze di whitespace orizzontale multiple → spazio singolo
    _MULTI_SPACE = re.compile(r"[ \t]+")

    # Più di 2 righe vuote consecutive → 2 righe vuote
    _EXCESS_NEWLINES = re.compile(r"\n{3,}")

    # Header YAML dello step1 (---\nchiave: valore\n---\n)
    _YAML_HEADER = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)

    # Riga "url: <valore>" dentro lo YAML
    _URL_FIELD = re.compile(r"^url:\s*(.+)$", re.MULTILINE)

    # Caratteri tipografici → ASCII equivalenti
    _TYPOGRAPHIC = [
        (re.compile(r"[\u2018\u2019\u201a\u201b\u2032\u2035]"), "'"),  # virgolette singole
        (re.compile(r"[\u201c\u201d\u201e\u201f\u2033\u2036]"), '"'),  # virgolette doppie
        (re.compile(r"[\u2013\u2014\u2015]"),                   "-"),  # trattini lunghi
        (re.compile(r"\u2026"),                                 "..."), # ellissi
        (re.compile(r"[\u00a0\u202f\u2009\u200a]"),             " "),  # spazi speciali
        (re.compile(r"[\u200b\u200c\u200d\ufeff]"),             ""),   # zero-width chars
    ]

    def normalize(self, raw_text: str) -> Tuple[str, str]:
        """
        Normalizza il testo grezzo proveniente da step1.

        Args:
            raw_text: Contenuto grezzo del file .md (incluso header YAML).

        Returns:
            (url_sorgente, testo_normalizzato) — l'URL è estratto dallo YAML
            se presente, stringa vuota altrimenti.
        """
        source_url, text = self._strip_yaml_header(raw_text)

        # 1. Normalizzazione Unicode NFC
        text = unicodedata.normalize("NFC", text)

        # 2. Caratteri tipografici → ASCII
        for pattern, replacement in self._TYPOGRAPHIC:
            text = pattern.sub(replacement, text)

        # 3. Rimozione caratteri di controllo
        text = self._CONTROL_CHARS.sub("", text)

        # 4. Whitespace orizzontale multiplo → singolo spazio
        #    (preserva i newline che hanno significato strutturale in Markdown)
        lines = text.split("\n")
        lines = [self._MULTI_SPACE.sub(" ", line).rstrip() for line in lines]
        text = "\n".join(lines)

        # 5. Righe vuote eccessive → massimo 2 consecutive
        text = self._EXCESS_NEWLINES.sub("\n\n", text)

        text = text.strip()
        return source_url, text

    # ── helpers ──────────────────────────────────────────────────────────────

    def _strip_yaml_header(self, text: str) -> Tuple[str, str]:
        """
        Rimuove l'header YAML inserito da step1 ed estrae l'URL sorgente.
        Se lo YAML non è presente restituisce ("", text) invariato.
        """
        m = self._YAML_HEADER.match(text)
        if not m:
            return "", text

        yaml_block = m.group(1)
        url_match = self._URL_FIELD.search(yaml_block)
        source_url = url_match.group(1).strip() if url_match else ""

        body = text[m.end():]
        return source_url, body