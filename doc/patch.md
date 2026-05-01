# Action Plan per Patch

1. Modificare la logica nel generatore in `chatbot.py` in modo da restituire l'ID del chunk o il nome del file al posto di un generico "Documento".
2. Risolvere il problema dei "source_texts" nei metadati: al momento la deduplicazione avviene per URL o titolo impedendo di avere più chunk come fonti distinte. Modificare la deduplicazione per basarsi sull'ID del chunk (o eliminare del tutto la deduplicazione) così che ogni sorgente riporti il proprio testo esatto (page_content).
