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

    Args:
        site_language:        Lingua dominante del sito (codice ISO 639-1).
                              Se None, viene auto-rilevata dai primi calibration_docs.
        accepted_secondary:   Lingue secondarie accettate come contenuto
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
        self.min_confidence   = min_confidence
        self.calibration_docs = calibration_docs
        self.min_text_length  = min_text_length

        self._site_language: Optional[str] = site_language
        self._accepted_secondary: Set[str] = accepted_secondary or {"en"}
        self._calibration_buffer: list = []

    def detect(self, text: str) -> Tuple[str, float]:
        """
        Rileva la lingua principale del testo.

        Returns:
            (codice_lingua, confidenza) — ("unknown", 0.0) se non rilevabile.
        """
        if not _LANGDETECT_AVAILABLE or len(text) < self.min_text_length:
            return "unknown", 0.0

        try:
            results = detect_langs(text)
            if not results:
                return "unknown", 0.0
            top = results[0]
            return top.lang, top.prob
        except Exception:
            return "unknown", 0.0

    def should_filter(self, text: str, lang: str, conf: float) -> Tuple[bool, str]:
        """
        Decide se il documento deve essere scartato per lingua.

        Returns:
            (True, motivo) se va scartato, (False, "") altrimenti.
        """
        self._calibrate(lang, conf)

        if lang == "unknown" or conf < self.min_confidence:
            return False, ""  # incerto → conserva

        if self._site_language is None:
            return False, ""  # lingua sito ancora non determinata → conserva

        accepted = {self._site_language} | self._accepted_secondary
        if lang not in accepted:
            return (
                True,
                f"lingua '{lang}' (conf={conf:.2f}) non tra quelle accettate {accepted}",
            )
        return False, ""

    def filter_paragraphs(self, text: str) -> str:
        """
        Rimuove i paragrafi in lingue del tutto inattese.
        Conserva i paragrafi in lingua sito + lingue secondarie accettate.
        """
        if self._site_language is None:
            return text

        accepted = {self._site_language} | self._accepted_secondary
        paragraphs = re.split(r"\n{2,}", text)
        filtered = []

        for para in paragraphs:
            if len(para.strip()) < self.min_text_length:
                filtered.append(para)
                continue
            lang, conf = self.detect(para)
            if self._is_paragraph_acceptable(lang, conf, accepted):
                filtered.append(para)
            else:
                logger.debug(
                    f"  [LANG] Paragrafo rimosso (lang={lang}, conf={conf:.2f}): "
                    f"{para[:60]!r}"
                )

        if len(filtered) < len(paragraphs):
            logger.info(
                f"  [LANG] {len(paragraphs) - len(filtered)} paragrafi rimossi "
                f"in lingua non accettata"
            )

        return "\n\n".join(filtered)

    # ── helpers ───────────────────────────────────────────────────────────────

    def _is_paragraph_acceptable(
        self, lang: str, conf: float, accepted: Set[str]
    ) -> bool:
        if lang == "unknown" or conf < self.min_confidence:
            return True  # incerto → conserva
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