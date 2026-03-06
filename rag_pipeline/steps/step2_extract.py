import os
import asyncio
from typing import List
from pydantic import BaseModel, Field

from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from config import RAW_DIR, PROCESSED_DIR, LM_STUDIO_URL, LM_STUDIO_API_KEY, MODEL_NAME
from utils import get_site_name

# --- 1. Definizione del Modello Dati (Output Strutturato) ---
class RagDocument(BaseModel):
    title: str = Field(description="The main title of the page")
    summary: str = Field(description="A concise summary (3-4 sentences) of the content")
    keywords: List[str] = Field(description="List of 5-10 relevant technical keywords")
    clean_content: str = Field(description="The main content in Markdown, stripped of navigation/footer")

# --- 2. Configurazione Client e Modello ---

# OpenAIProvider gestisce la connessione al server locale (LM Studio)
model = OpenAIChatModel(
    model_name=MODEL_NAME,
    provider=OpenAIProvider(
        base_url=LM_STUDIO_URL,
        api_key=LM_STUDIO_API_KEY,
    )
)

# Creazione dell'Agente
extractor_agent = Agent(
    model,
    output_type=RagDocument,
    # File: agent_config.py (o dove definisci l'oggetto Agent)

    system_prompt=(
        "Sei un analista dati RAG. Trasforma il Markdown grezzo in una base di conoscenza strutturata. "
        "REGOLE: "
        "1. Rimuovi boilerplate, menu e tag HTML. "
        "2. Crea blocchi atomici indipendenti. "
        "3. Ogni blocco inizia con '### [Titolo Contestualizzato]'. "
        "4. Inserisci parole chiave all'inizio di ogni chunk per il retrieval. "
        "5. Output: solo testo pulito, no commenti o introduzioni."
    )
    
# --- 3. Logica dello Step ---
class ExtractionStep:
    def __init__(self, sitemap_url: str):
        self.site_name = get_site_name(sitemap_url)
        self.input_dir = os.path.join(RAW_DIR, self.site_name)
        self.output_dir = os.path.join(PROCESSED_DIR, self.site_name)
        os.makedirs(self.output_dir, exist_ok=True)

    async def process_file(self, filename: str):
        input_path = os.path.join(self.input_dir, filename)
        output_filename = filename.replace(".md", ".json")
        output_path = os.path.join(self.output_dir, output_filename)

        # Skip se il file esiste già (idempotenza)
        if os.path.exists(output_path):
            return

        print(f"Processing: {filename}...")
        
        try:
            with open(input_path, "r", encoding="utf-8") as f:
                raw_content = f.read()

            if not raw_content.strip():
                print(f" -> Skipping empty file: {filename}")
                return

            # Tronchiamo il contenuto se eccessivo per il modello locale
            # Qwen 0.5B/1.5B ha contesti limitati, 15k char è una stima sicura per iniziare
            truncated_content = raw_content[:15000]

            # Eseguiamo l'agente
            result = await extractor_agent.run(f"Extract data from:\n\n{truncated_content}")
            
            # Salviamo il risultato strutturato
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(result.output.model_dump_json(indent=2))
            
            print(f" -> Done: {output_filename}")
            
        except Exception as e:
            # Se fallisce, logghiamo l'errore ma non fermiamo l'intera pipeline
            print(f" -> Failed {filename}: {e}")

    async def run(self):
        print(f"\n--- STEP 2: EXTRACTION [{self.site_name}] ---")
        
        if not os.path.exists(self.input_dir):
            print(f"Directory not found: {self.input_dir}")
            print("Run Step 1 (crawling) first.")
            return

        files = [f for f in os.listdir(self.input_dir) if f.endswith(".md")]
        files.sort() # Ordine alfabetico per coerenza
        
        if not files:
            print("No .md files found to process.")
            return

        print(f"Found {len(files)} raw files. Starting extraction with local model...")

        # Elaborazione sequenziale (per non sovraccaricare la GPU locale)
        for f in files:
            await self.process_file(f)