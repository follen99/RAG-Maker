"""
llm_client.py — Factory dell'agente LLM e health-check verso LM Studio / Ollama.

Centralizza la creazione del modello/agente in modo che ogni componente
possa importare build_agent() senza conoscere i dettagli del provider.

NOTA: non viene creato nessun agente a livello di modulo per evitare
side-effect all'import. Ogni componente crea il proprio agente tramite
build_agent() nel proprio __init__.
"""

import logging
import requests

from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from config import LM_STUDIO_URL, LM_STUDIO_API_KEY, MODEL_NAME

logger = logging.getLogger(__name__)


def build_agent(system_prompt: str, retries: int = 2) -> Agent:
    """
    Costruisce e restituisce un Agent pydantic-ai configurato per LM Studio.

    Args:
        system_prompt: System prompt per l'agente.
        retries:       Numero di tentativi in caso di errore del modello.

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
    Verifica che LM Studio (o Ollama) sia raggiungibile e abbia un modello caricato.
    Chiamare UNA SOLA VOLTA prima del loop di processing (in ExtractionStep.run).

    Returns:
        (True, "OK - modello: <id>") se tutto è pronto, (False, motivo) altrimenti.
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