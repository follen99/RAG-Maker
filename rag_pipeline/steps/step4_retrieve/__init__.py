"""
steps/step4_retrieve — Step di retrieval RAG e chatbot interattivo.

Esporta RetrievalStep come punto d'ingresso pubblico, coerentemente
con l'interfaccia degli step precedenti.
"""

from .chatbot import run_chat_loop
from .retriever import Retriever, RetrievedChunk


class RetrievalStep:
    """
    Interfaccia step-compatibile per il chatbot RAG.

    Uso (da main.py):
        step = RetrievalStep(sitemap_url)
        await step.run()
    """

    def __init__(self, sitemap_url: str) -> None:
        self.sitemap_url = sitemap_url

    async def run(self) -> None:
        await run_chat_loop(self.sitemap_url)


__all__ = ["RetrievalStep", "Retriever", "RetrievedChunk"]
