"""
llm_client.py — Factory dell'agente LLM e health-check verso LM Studio.

Centralizza la creazione del modello/agente in modo che ogni step futuro
possa importare build_agent() senza conoscere i dettagli del provider.

Modifiche v2:
  - Rimosso il singleton `extractor_agent` a livello di modulo: ogni componente
    crea il proprio agente tramite build_agent(). Questo evita side-effect
    all'import e rende il codice più testabile.
  - check_lm_studio_status() rimane invariato: viene chiamato UNA SOLA VOLTA
    dall'orchestratore (ExtractionStep.run) prima del loop di processing.
"""

import logging
import requests

from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from config import LM_STUDIO_URL, LM_STUDIO_API_KEY, MODEL_NAME

logger = logging.getLogger(__name__)

# System prompt dell'agente estrattore (usato come default da build_agent)
_EXTRACTOR_SYSTEM_PROMPT = (
    "Sei un estrattore dati per RAG. Il tuo compito è estrarre SOLO le informazioni utili "
    "dal Markdown, ignorando menu, link, file scaricabili (immagini, pdf) e footer.\n\n"
    "REGOLE TASSATIVE:\n"
    "1. FORMATO BLOCCO: Inizia ogni blocco con '### [Titolo]'.\n"
    "2. KEYWORDS: Inserisci 'Keywords: parola1, parola2' sotto il titolo.\n"
    "3. SINTESI: Scrivi il testo pulito.\n"
    "4. STOP: NON RIPETERE MAI lo stesso testo. Estrai l'informazione una sola volta.\n"
    "5. FINE: Quando hai estratto le info utili, scrivi ESATTAMENTE "
    "'[SUMMARY_FOR_NEXT: <breve riassunto>]' e FERMATI IMMEDIATAMENTE.\n\n"
    "Se il testo non contiene informazioni utili, rispondi SOLO con "
    "'[SUMMARY_FOR_NEXT: Nessuna informazione utile]'. Non inventare testo."
)


def build_agent(system_prompt: str = _EXTRACTOR_SYSTEM_PROMPT, retries: int = 2) -> Agent:
    """
    Costruisce e restituisce un Agent pydantic-ai configurato per LM Studio.

    Args:
        system_prompt: Override del system prompt (utile per step futuri).
        retries: Numero di tentativi in caso di errore del modello.

    Returns:
        Agent pronto all'uso.
    """
    model = OpenAIChatModel(
        model_name=MODEL_NAME,
        provider=OpenAIProvider(
            base_url=LM_STUDIO_URL,
            api_key=LM_STUDIO_API_KEY,
        ),
    )
    return Agent(model, retries=retries, system_prompt=system_prompt)


def check_lm_studio_status() -> tuple[bool, str]:
    """
    Verifica che LM Studio sia raggiungibile e abbia un modello caricato.
    Chiamare UNA SOLA VOLTA prima del loop di processing (in ExtractionStep.run).

    Returns:
        (True, "OK") se tutto è pronto, (False, motivo) altrimenti.
    """
    try:
        resp = requests.get(f"{LM_STUDIO_URL}/models", timeout=2)
        if resp.status_code == 200:
            data = resp.json()
            if not data.get("data"):
                return False, "LM Studio in esecuzione ma nessun modello caricato."
            loaded = data["data"][0].get("id", "unknown")
            return True, f"modello caricato: {loaded}"
        return False, f"Status code inatteso: {resp.status_code}"
    except Exception as exc:
        return False, str(exc)