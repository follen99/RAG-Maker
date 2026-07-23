import logging
from collections import Counter
from typing import List, Set, Dict

import httpx
from config import OLLAMA_URL, OLLAMA_MODEL

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "Sei un assistente specializzato nell'estrazione di contenuto utile da pagine web. "
    "Il tuo compito è ripulire il testo grezzo estraendo solo le informazioni utili. "
    "Prediligi domande-risposte e testo informativo. "
    "Elimina header, footer, menu, banner, contatti, link social e testo rumoroso. "
    "Non inventare nulla. Rispondi SOLO con il testo pulito in formato Markdown, senza commenti."
)

# --- 1. PULIZIA STATICA (Deduplicazione Globale + Intra-file) ---

def build_line_blacklist(files_content: Dict[str, str], min_files: int) -> Set[str]:
    """Crea un set di righe di testo (es. menu) presenti in almeno `min_files` documenti."""
    counter: Counter = Counter()
    for content in files_content.values():
        # Aggiungiamo solo righe uniche per singolo file al conteggio globale
        unique_lines = {line.strip() for line in content.splitlines() if line.strip()}
        counter.update(unique_lines)
    
    blacklist = {line for line, count in counter.items() if count >= min_files}
    if blacklist:
        logger.info(f"[STATIC CLEAN] Trovate {len(blacklist)} righe boilerplate (presenti in >={min_files} file).")
    return blacklist

def apply_static_clean(text: str, blacklist: Set[str]) -> str:
    """
    Rimuove le righe boilerplate (blacklist globale) e i duplicati esatti interni
    al file, PRESERVANDO le righe vuote come separatori di paragrafo.

    Nota: mantenere i confini di paragrafo è essenziale, perché il chunker semantico
    divide per paragrafi su `\\n{2,}`. Le righe vuote consecutive vengono compattate
    a una sola per evitare accumuli.
    """
    result = []
    seen_in_file = set()

    for line in text.splitlines():
        clean_line = line.strip()

        # Riga vuota → separatore di paragrafo (compatta i vuoti consecutivi)
        if not clean_line:
            if result and result[-1] != "":
                result.append("")
            continue

        # 1. Salta se è boilerplate globale
        if clean_line in blacklist:
            continue

        # 2. Salta se è un duplicato esatto interno al file (Intra-file dedup)
        if clean_line in seen_in_file:
            continue

        seen_in_file.add(clean_line)
        result.append(line)  # Mantieni la formattazione originale (indentazioni)

    # Rimuove eventuali righe vuote iniziali/finali
    while result and result[0] == "":
        result.pop(0)
    while result and result[-1] == "":
        result.pop()

    return "\n".join(result)


# --- 2. PULIZIA LLM (Ollama) ---

def call_ollama_cleaner(text: str) -> str:
    """Invia l'intero documento a Ollama per estrarre il testo utile."""
    payload = {
        "model": OLLAMA_MODEL,
        "stream": False,
        "think": False,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user",   "content": f"Pulisci questo testo:\n\n{text}"},
        ],
    }
    
    try:
        r = httpx.post(OLLAMA_URL, json=payload, timeout=300)
        r.raise_for_status()
        return r.json()["message"]["content"].strip()
    except Exception as e:
        logger.error(f"[OLLAMA] Errore durante la pulizia LLM: {e}")
        return text # Fallback: restituisce il testo originale in caso di errore