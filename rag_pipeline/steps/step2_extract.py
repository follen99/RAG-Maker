import os
import asyncio
import time
import requests
import tiktoken
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from config import RAW_DIR, PROCESSED_DIR, LM_STUDIO_URL, LM_STUDIO_API_KEY, MODEL_NAME, MAX_INPUT_TOKENS, RETRY_DELAY
from utils import get_site_name

# --- 1. Gestione Token e Connessione (Invariata) ---

def count_tokens(text: str) -> int:
    try:
        encoding = tiktoken.get_encoding("cl100k_base")
        return len(encoding.encode(text))
    except Exception:
        return len(text) // 4

def truncate_content(text: str, max_tokens: int) -> str:
    encoding = tiktoken.get_encoding("cl100k_base")
    tokens = encoding.encode(text)
    
    if len(tokens) <= max_tokens:
        return text
    
    print(f"   [TRUNCATE] Input too long ({len(tokens)} tokens). Truncating to {max_tokens}...")
    # Decode solo la parte che rientra nel limite
    return encoding.decode(tokens[:max_tokens])

def check_lm_studio_status():
    try:
        resp = requests.get(f"{LM_STUDIO_URL}/models", timeout=2)
        if resp.status_code == 200:
            data = resp.json()
            if not data.get('data'):
                return False, "LM Studio running but NO MODEL LOADED."
            return True, "OK"
        return False, f"Status Code: {resp.status_code}"
    except Exception as e:
        return False, str(e)

# --- 2. Configurazione Agente "Text-to-Text" ---

model = OpenAIChatModel(
    model_name=MODEL_NAME,
    provider=OpenAIProvider(
        base_url=LM_STUDIO_URL,
        api_key=LM_STUDIO_API_KEY,
    )
)

# NOTA: Abbiamo rimosso output_type=RagDocument.
# Ora l'agente restituisce una stringa semplice, che è molto più facile per il modello 0.8B.
extractor_agent = Agent(
    model,
    retries=2,
    system_prompt=(
        "Sei un analista dati RAG. Trasforma il Markdown grezzo in una base di conoscenza strutturata.\n"
        "REGOLE:\n"
        "1. Rimuovi boilerplate, menu, footer e tag HTML inutili.\n"
        "2. Crea blocchi atomici indipendenti di testo.\n"
        "3. Ogni blocco DEVE iniziare con '### [Titolo Contestualizzato]'.\n"
        "4. Inserisci parole chiave (Keywords:) all'inizio di ogni blocco per il retrieval.\n"
        "5. Output: SOLO il testo pulito e formattato come richiesto. Niente preamboli."
    )
)

# --- 3. Logica dello Step ---
class ExtractionStep:
    def __init__(self, sitemap_url: str):
        self.site_name = get_site_name(sitemap_url)
        self.input_dir = os.path.join(RAW_DIR, self.site_name)
        # Salviamo in una cartella diversa per distinguere i markdown puliti
        self.output_dir = os.path.join(PROCESSED_DIR, self.site_name)
        os.makedirs(self.output_dir, exist_ok=True)

    async def process_file(self, filename: str):
        input_path = os.path.join(self.input_dir, filename)
        # Salviamo come markdown pulito (_cleaned.md) invece di json
        output_filename = filename.replace(".md", "_cleaned.md")
        output_path = os.path.join(self.output_dir, output_filename)

        if os.path.exists(output_path):
            return

        print(f"Processing: {filename}...")
        
        # Health Check
        is_ready, msg = check_lm_studio_status()
        if not is_ready:
            print(f" -> [ERROR] LM Studio not ready: {msg}")
            time.sleep(RETRY_DELAY)
            return

        try:
            with open(input_path, "r", encoding="utf-8") as f:
                raw_content = f.read()

            if not raw_content.strip():
                return

            # Token Truncation
            safe_content = truncate_content(raw_content, MAX_INPUT_TOKENS)

            # Esecuzione Agente
            # Qui otteniamo una STRINGA formattata (Markdown pulito)
            result = await extractor_agent.run(f"Input Markdown:\n\n{safe_content}")
            
            cleaned_text = result.output  # Cambiato da result.data a result.output

            # Aggiungiamo un'intestazione con la fonte originale
            final_output = f"---\nsource_file: {filename}\noriginal_length: {len(raw_content)}\n---\n\n{cleaned_text}"

            with open(output_path, "w", encoding="utf-8") as f:
                f.write(final_output)
            
            print(f" -> Done: {output_filename}")
            
            # Pausa di raffreddamento
            time.sleep(0.5)

        except Exception as e:
            print(f" -> Failed {filename}: {str(e)}")
            # Gestione crash
            if "Connection refused" in str(e):
                time.sleep(10)

    async def run(self):
        print(f"\n--- STEP 2: CLEANING & REWRITING [{self.site_name}] ---")
        
        if not os.path.exists(self.input_dir):
            print(f"Directory not found: {self.input_dir}")
            return

        files = [f for f in os.listdir(self.input_dir) if f.endswith(".md")]
        files.sort()
        
        if not files:
            print("No .md files found.")
            return

        print(f"Found {len(files)} raw files. Rewrite mode active.")

        for f in files:
            await self.process_file(f)