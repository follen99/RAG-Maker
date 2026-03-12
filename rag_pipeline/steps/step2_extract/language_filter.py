"""
language_filter.py — Sub-step 2.4: Rilevazione e filtro lingua.

Strategia per siti principalmente italiani con parti in inglese:
  - La lingua dominante del sito può essere pre-impostata via config
    (LANG_SITE_LANGUAGE, es. "it") oppure auto-rilevata dai primi N doc.
  - I documenti interamente in lingua diversa da quella del sito vengono
    scartati (es. una pagina accidentalmente in tedesco).
  - I paragrafi in lingua secondaria ATTESA (es. EN in un sito IT) vengono
    CONSERVATI: sono contenuto legittimo (documentazione tecnica, citazioni).
  - Solo i paragrafi in lingue del tutto inattese vengono rimossi.

FIX v2:
  - filter_paragraphs() ora chiama self.detect() una sola volta per paragrafo
    (era già così, ma il metodo should_filter() interno chiamava _calibrate()
    di nuovo — estratto in _is_paragraph_acceptable() che bypassa calibrazione
    perché a quel punto la lingua del sito è già nota).
"""

import logging
import re
from collections import Counter
from typing import Optional, Set, Tuple

logger = logging.getLogger(__name__)

try:
    from langdetect import detect_langs, LangDetectException
    _LANGDETECT_AVAILABLE = True
except ImportError:
    _LANGDETECT_AVAILABLE = False
    logger.warning(
        "langdetect non installato: filtro lingua disabilitato. "
        "Installa con: pip install langdetect"
    )


class LanguageFilter:
    """
    Rileva la lingua di un documento e filtra contenuti in lingue non pertinenti.

    Parametri chiave:
        site_language:        Lingua dominante del sito (codice ISO 639-1).
                              Se None, viene auto-rilevata dai primi calibration_docs.
        accepted_secondary:   Set di lingue secondarie accettate come contenuto
                              legittimo (es. {"en"} per un sito IT con docs tecnici).
        min_confidence:       Soglia di confidenza minima per langdetect.
        calibration_docs:     Quanti documenti osservare prima di fissare la lingua
                              del sito (ignorato se site_language è già impostato).
        min_text_length:      Lunghezza minima in caratteri per tentare la rilevazione.
    """

    def __init__(
        self,
        site_language: Optional[str] = None,
        accepted_secondary: Optional[Set[str]] = None,
        min_confidence: float = 0.85,
        calibration_docs: int = 5,
        min_text_length: int = 80,
    ):
        self.min_confidence = min_confidence
        self.calibration_docs = calibration_docs
        self.min_text_length = min_text_length

        self._site_language: Optional[str] = site_language
        # Lingue secondarie tollerate a livello di paragrafo (non rimosse)
        self._accepted_secondary: Set[str] = accepted_secondary or set()

        self._calibration_buffer: list[str] = []
        self._enabled = _LANGDETECT_AVAILABLE

        if site_language:
            logger.info(f"[LANG] Lingua sito pre-impostata: '{site_language}'")

    # ── API pubblica ──────────────────────────────────────────────────────────

    @property
    def site_language(self) -> Optional[str]:
        return self._site_language

    def detect(self, text: str) -> Tuple[str, float]:
        """
        Rileva la lingua del testo.

        Returns:
            (codice_iso_639_1, confidenza) — ("unknown", 0.0) se non disponibile
            o testo troppo corto.
        """
        if not self._enabled or len(text) < self.min_text_length:
            return "unknown", 0.0
        try:
            results = detect_langs(text)
            if results:
                top = results[0]
                return top.lang, round(top.prob, 3)
        except Exception:
            pass
        return "unknown", 0.0

    def should_filter(
        self, text: str, detected_lang: str, confidence: float
    ) -> Tuple[bool, str]:
        """
        Decide se il documento deve essere scartato nella sua interezza.

        Un documento viene scartato solo se:
        - La sua lingua è rilevata con alta confidenza, E
        - È diversa dalla lingua del sito, E
        - Non è una lingua secondaria accettata.

        Returns:
            (True, motivo) se va filtrato, (False, "") altrimenti.
        """
        if not self._enabled:
            return False, ""

        self._calibrate(detected_lang, confidence)

        if self._site_language is None:
            return False, ""  # Ancora in calibrazione

        if detected_lang == "unknown" or confidence < self.min_confidence:
            return False, ""  # Incerto: conserva

        if detected_lang == self._site_language:
            return False, ""

        if detected_lang in self._accepted_secondary:
            return False, ""  # Lingua secondaria accettata (es. EN in sito IT)

        return True, f"lingua:{detected_lang} (sito:{self._site_language}, conf:{confidence})"

    def filter_paragraphs(self, text: str) -> str:
        """
        Rimuove i singoli paragrafi in lingue NON accettate.
        Le lingue accettate (site_language + accepted_secondary) vengono conservate.

        FIX: usa _is_paragraph_acceptable() che non ri-esegue la calibrazione
        (già completata da should_filter()) e chiama detect() una sola volta
        per paragrafo.
        """
        if not self._enabled or self._site_language is None:
            return text

        accepted = {self._site_language} | self._accepted_secondary
        paragraphs = re.split(r"\n{2,}", text)
        filtered = []
        removed = 0

        for para in paragraphs:
            lang, conf = self.detect(para)  # unica chiamata a detect per paragrafo
            if not self._is_paragraph_acceptable(lang, conf, accepted):
                removed += 1
                logger.debug(f"  [LANG] Paragrafo rimosso ({lang}, conf={conf})")
            else:
                filtered.append(para)

        if removed:
            logger.info(
                f"  [LANG] Rimossi {removed}/{len(paragraphs)} paragrafi "
                f"in lingua non accettata"
            )

        return "\n\n".join(filtered)

    # ── helpers ───────────────────────────────────────────────────────────────

    def _is_paragraph_acceptable(
        self, lang: str, conf: float, accepted: Set[str]
    ) -> bool:
        """
        Decide se un paragrafo è accettabile (non va rimosso).

        Non chiama _calibrate(): a livello paragrafo la lingua del sito è
        già nota (should_filter() viene sempre eseguito prima sul documento
        intero).

        Returns:
            True  → conserva il paragrafo
            False → rimuovi il paragrafo
        """
        if lang == "unknown" or conf < self.min_confidence:
            return True   # incerto → conserva (politica di default sicura)
        return lang in accepted

    def _calibrate(self, lang: str, confidence: float) -> None:
        """Determina la lingua del sito dai primi N documenti con alta confidenza."""
        if self._site_language is not None:
            return
        if lang != "unknown" and confidence >= self.min_confidence:
            self._calibration_buffer.append(lang)
        if len(self._calibration_buffer) >= self.calibration_docs:
            most_common, count = Counter(self._calibration_buffer).most_common(1)[0]
            self._site_language = most_common
            logger.info(
                f"[LANG] Lingua sito rilevata automaticamente: '{self._site_language}' "
                f"({count}/{len(self._calibration_buffer)} documenti)"
            )