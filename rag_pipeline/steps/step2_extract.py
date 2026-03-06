from config import RAW_DIR, PROCESSED_DIR, LM_STUDIO_URL, LM_STUDIO_API_KEY, MODEL_NAME, MAX_INPUT_TOKENS, RETRY_DELAY
import os
import asyncio
import time
import requests
import tiktoken
from typing import List, Dict, Optional
from dataclasses import dataclass
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider


from utils import get_site_name
# --- Configurazione Chunking ---
CHUNK_SIZE_TOKENS = 3000        # Dimensione di ogni chunk (lascia spazio per context + output)
CHUNK_OVERLAP_TOKENS = 200      # Sovrapposizione per mantenere continuità
SUMMARY_TOKENS = 300            # Dimensione massima riassunto "carry-over"
MIN_TOKENS = 200                # Soglia minima per processare un file (evita file troppo piccoli)

@dataclass
class ChunkResult:
    """Risultato del processing di un singolo chunk"""
    chunk_index: int
    processed_text: str
    summary: str  # Riassunto da passare al chunk successivo
    metadata: Dict

class SmartChunker:
    """
    Chunker intelligente che mantiene continuità attraverso:
    1. Sovrapposizione di contesto (overlap)
    2. Riassunto progressivo (rolling summary)
    3. Header contestuali automatici
    """
    
    def __init__(self, max_tokens: int = CHUNK_SIZE_TOKENS, overlap: int = CHUNK_OVERLAP_TOKENS):
        self.max_tokens = max_tokens
        self.overlap = overlap
        self.encoding = tiktoken.get_encoding("cl100k_base")
    
    def split_into_chunks(self, text: str) -> List[Dict]:
        """
        Divide il testo in chunk con sovrapposizione intelligente.
        Cerca di spezzare ai confini dei paragrafi quando possibile.
        """
        tokens = self.encoding.encode(text)
        chunks = []
        
        start = 0
        chunk_index = 0
        
        while start < len(tokens):
            end = min(start + self.max_tokens, len(tokens))
            
            # Se non siamo alla fine, cerca un punto di spezzatura naturale
            if end < len(tokens):
                # Decodifica la fine del chunk per cercare \n\n
                window_end = min(end + 200, len(tokens))
                window_text = self.encoding.decode(tokens[end:window_end])
                
                # Cerca fine paragrafo nei prossimi 200 token
                paragraph_break = window_text.find('\n\n')
                if paragraph_break != -1 and paragraph_break < 100:
                    end += paragraph_break + 2
            
            chunk_tokens = tokens[start:end]
            chunk_text = self.encoding.decode(chunk_tokens)
            
            # Calcola l'overlap per il prossimo chunk
            overlap_start = max(0, end - self.overlap)
            overlap_tokens = tokens[overlap_start:end] if end < len(tokens) else []
            
            chunks.append({
                'index': chunk_index,
                'text': chunk_text,
                'start_token': start,
                'end_token': end,
                'overlap_text': self.encoding.decode(overlap_tokens) if overlap_tokens else "",
                'is_first': chunk_index == 0,
                'is_last': end >= len(tokens)
            })
            
            # Avanza con sovrapposizione
            start = end - self.overlap if not chunks[-1]['is_last'] else end
            chunk_index += 1
        
        return chunks
    
    def create_chunk_prompt(self, chunk: Dict, previous_summary: Optional[str] = None) -> str:
        """
        Crea un prompt contestualizzato per il chunk corrente.
        Include il riassunto del chunk precedente se disponibile.
        """
        context_parts = []
        
        # Header con posizione
        position_info = f"[Parte {chunk['index'] + 1}"
        if not chunk['is_last']:
            position_info += " - continua]"
        else:
            position_info += " - finale]"
        context_parts.append(position_info)
        
        # Riassunto dal chunk precedente (continuità)
        if previous_summary:
            context_parts.append(f"\n[CONTEXTO PRECEDENTE]\n{previous_summary}\n")
        elif not chunk['is_first']:
            context_parts.append("\n[NOTA: Questo è un segmento intermedio del documento]\n")
        
        # Istruzioni specifiche per il modello
        instructions = """
[ISTRUZIONI]
- Elabora SOLO il contenuto fornito sotto [CONTENUTO]
- Mantieni riferimenti a concetti introdotti nel contesto precedente
- Se trovi riferimenti ambigui (es. "come detto sopra"), risolvili usando il contesto
- Genera un riassunto di 2-3 frasi per il prossimo segmento
- Output formato:
  ### [Titolo Contestualizzato]
  [Contenuto pulito]
  
  [KEYWORDS: keyword1, keyword2, ...]
  
  [SUMMARY_FOR_NEXT: riassunto per continuità]
"""
        
        full_prompt = f"{' | '.join(context_parts)}\n{instructions}\n\n[CONTENUTO]\n{chunk['text']}"
        return full_prompt

class ContextManager:
    """
    Gestisce la cache e il contesto tra chiamate al modello.
    Implementa una memoria a breve termine con rolling summary.
    """
    
    def __init__(self, max_cache_size: int = 3):
        self.cache: Dict[str, Dict] = {}  # file_path -> {last_summary, chunk_results, metadata}
        self.max_cache_size = max_cache_size
    
    def get_cached_summary(self, file_path: str) -> Optional[str]:
        """Recupera l'ultimo riassunto per un file in elaborazione"""
        if file_path in self.cache:
            return self.cache[file_path].get('last_summary')
        return None
    
    def update_cache(self, file_path: str, chunk_index: int, summary: str, result: str):
        """Aggiorna la cache con il risultato dell'ultimo chunk"""
        if file_path not in self.cache:
            self.cache[file_path] = {
                'results': [],
                'metadata': {}
            }
        
        entry = self.cache[file_path]
        entry['last_summary'] = summary
        entry['current_chunk'] = chunk_index
        entry['results'].append({
            'index': chunk_index,
            'content': result,
            'summary': summary
        })
        
        # Pulisci cache se troppo grande
        if len(self.cache) > self.max_cache_size:
            oldest = min(self.cache.keys(), key=lambda k: self.cache[k].get('timestamp', 0))
            del self.cache[oldest]
    
    def get_file_results(self, file_path: str) -> List[Dict]:
        """Recupera tutti i risultati processati per un file"""
        return self.cache.get(file_path, {}).get('results', [])
    
    def clear_file_cache(self, file_path: str):
        """Pulisce la cache per un file completato"""
        if file_path in self.cache:
            del self.cache[file_path]

# --- Configurazione Agente ---

model = OpenAIChatModel(
    model_name=MODEL_NAME,
    provider=OpenAIProvider(
        base_url=LM_STUDIO_URL,
        api_key=LM_STUDIO_API_KEY,
    )
)

# Agente ottimizzato per chunk processing
extractor_agent = Agent(
    model,
    retries=2,
    system_prompt=(
            "Sei un estrattore dati per RAG. Il tuo compito è estrarre SOLO le informazioni utili dal Markdown, ignorando menu, link, file scaricabili (immagini, pdf) e footer.\n\n"
            "REGOLE TASSATIVE:\n"
            "1. FORMATO BLOCCO: Inizia ogni blocco con '### [Titolo]'.\n"
            "2. KEYWORDS: Inserisci 'Keywords: parola1, parola2' sotto il titolo.\n"
            "3. SINTESI: Scrivi il testo pulito.\n"
            "4. STOP: NON RIPETERE MAI lo stesso testo. Estrai l'informazione una sola volta.\n"
            "5. FINE: Quando hai estratto le info utili, scrivi ESATTAMENTE '[SUMMARY_FOR_NEXT: <breve riassunto>]' e FERMATI IMMEDIATAMENTE.\n\n"
            "Se il testo non contiene informazioni utili, rispondi SOLO con '[SUMMARY_FOR_NEXT: Nessuna informazione utile]'. Non inventare testo."
    )
)

# --- Classe Principale di Estrazione ---

class ExtractionStep:
    def __init__(self, sitemap_url: str):
        self.site_name = get_site_name(sitemap_url)
        self.input_dir = os.path.join(RAW_DIR, self.site_name)
        self.output_dir = os.path.join(PROCESSED_DIR, self.site_name)
        os.makedirs(self.output_dir, exist_ok=True)
        
        self.chunker = SmartChunker()
        self.context_manager = ContextManager()
    
    def extract_summary_from_output(self, output: str) -> str:
        """
        Estrae il riassunto per il prossimo chunk dall'output del modello.
        Se non trova il tag, genera un riassunto semplice.
        """
        import re
        
        # Cerca il tag SUMMARY_FOR_NEXT
        match = re.search(r'\[SUMMARY_FOR_NEXT:\s*(.*?)\s*\](?:\s*$|\s*\n)', output, re.DOTALL | re.IGNORECASE)
        if match:
            summary = match.group(1).strip()
            # Rimuovi il tag dall'output finale
            clean_output = re.sub(r'\[SUMMARY_FOR_NEXT:.*?\]\s*$', '', output, flags=re.DOTALL | re.IGNORECASE).strip()
            return summary, clean_output
        
        # Fallback: prendi le prime 3 frasi come riassunto
        sentences = output.split('.')[:3]
        fallback_summary = '. '.join(sentences) + '.' if sentences else "Continuazione del documento..."
        
        return fallback_summary[:500], output  # Limita lunghezza
    
    async def process_chunk(self, chunk: Dict, file_path: str, previous_summary: Optional[str] = None) -> ChunkResult:
        """
        Processa un singolo chunk con gestione del contesto.
        """
        prompt = self.chunker.create_chunk_prompt(chunk, previous_summary)
        
        try:
            result = await extractor_agent.run(prompt)
            raw_output = result.output
            
            # Estrai riassunto e output pulito
            summary, clean_output = self.extract_summary_from_output(raw_output)
            
            # Tronca il riassunto se troppo lungo
            if len(summary) > SUMMARY_TOKENS * 4:  # stima caratteri
                summary = summary[:SUMMARY_TOKENS * 4] + "..."
            
            return ChunkResult(
                chunk_index=chunk['index'],
                processed_text=clean_output,
                summary=summary,
                metadata={
                    'is_first': chunk['is_first'],
                    'is_last': chunk['is_last'],
                    'original_position': f"{chunk['start_token']}-{chunk['end_token']}"
                }
            )
            
        except Exception as e:
            print(f"    -> Error on chunk {chunk['index']}: {e}")
            # Fallback: restituisci il testo originale con warning
            return ChunkResult(
                chunk_index=chunk['index'],
                processed_text=f"<!-- PROCESSING ERROR: {e} -->\n{chunk['text'][:500]}...",
                summary="Errore nel processing del chunk precedente",
                metadata={'error': str(e)}
            )
    
    async def process_file(self, filename: str):
        input_path = os.path.join(self.input_dir, filename)
        output_filename = filename.replace(".md", "_cleaned.md")
        output_path = os.path.join(self.output_dir, output_filename)
        
        if os.path.exists(output_path):
            print(f"  [SKIP] {filename} already processed")
            return
        
        print(f"\nProcessing: {filename}")
        
        # Health Check
        is_ready, msg = check_lm_studio_status()
        if not is_ready:
            print(f" -> [ERROR] LM Studio not ready: {msg}")
            await asyncio.sleep(RETRY_DELAY)
            return
        
        try:
            with open(input_path, "r", encoding="utf-8") as f:
                raw_content = f.read()

            if not raw_content.strip():
                print(f" -> [EMPTY] {filename}")
                return

            # Calcola i token
            total_tokens = count_tokens(raw_content)
            print(f"  [INFO] Total tokens: {total_tokens}")

            # Filtro: ignora file troppo piccoli
            if total_tokens < MIN_TOKENS:
                print(f"  [SKIP] {filename} ignored (tokens < {MIN_TOKENS})")
                return

            if total_tokens <= CHUNK_SIZE_TOKENS:
                # File piccolo: processa direttamente (comportamento originale)
                print(f"  [MODE] Single-shot processing")
                safe_content = truncate_content(raw_content, MAX_INPUT_TOKENS)
                result = await extractor_agent.run(f"Input Markdown:\n\n{safe_content}")

                final_output = self._format_output(filename, raw_content, [result.output])

            else:
                # File grande: chunking intelligente
                print(f"  [MODE] Chunked processing ({(total_tokens // CHUNK_SIZE_TOKENS) + 1} chunks)")

                chunks = self.chunker.split_into_chunks(raw_content)
                chunk_results = []
                previous_summary = None

                for i, chunk in enumerate(chunks):
                    print(f"    -> Processing chunk {i+1}/{len(chunks)}...")

                    result = await self.process_chunk(chunk, input_path, previous_summary)
                    chunk_results.append(result)

                    # Aggiorna il riassunto per il prossimo chunk
                    previous_summary = result.summary

                    # Piccola pausa tra chunk per non sovraccaricare LM Studio
                    if not chunk['is_last']:
                        await asyncio.sleep(0.3)

                # Combina i risultati
                final_output = self._combine_chunk_results(filename, raw_content, chunk_results)

            # Salva output
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(final_output)

            print(f"  [DONE] Saved to {output_filename}")
            await asyncio.sleep(0.5)

        except Exception as e:
            print(f" -> [FAILED] {filename}: {str(e)}")
            if "Connection refused" in str(e):
                await asyncio.sleep(10)
    
    def _format_output(self, filename: str, original_content: str, processed_parts: List[str]) -> str:
        """Formatta l'output per file non chunkati"""
        combined = "\n\n---\n\n".join(processed_parts)
        return f"""---
source_file: {filename}
original_length: {len(original_content)}
processing_mode: single-shot
chunks: 1
---

{combined}"""
    
    def _combine_chunk_results(self, filename: str, original_content: str, results: List[ChunkResult]) -> str:
        """
        Combina i risultati dei chunk in un unico documento coerente.
        Rimuove duplicazioni e gestisce i metadati.
        """
        # Rimuovi eventuali duplicazioni nelle sovrapposizioni
        processed_sections = []
        for i, result in enumerate(results):
            text = result.processed_text
            
            # Se non è il primo chunk, rimuovi potenziali ripetizioni dell'header
            if i > 0:
                lines = text.split('\n')
                # Se inizia con lo stesso titolo del precedente, salta le prime righe
                if lines and lines[0].strip() == processed_sections[-1].split('\n')[0].strip():
                    text = '\n'.join(lines[1:]).strip()
            
            processed_sections.append(text)
        
        combined_content = "\n\n".join(processed_sections)
        
        # Genera metadati di mapping
        chunk_map = "\n".join([
            f"  chunk_{r.chunk_index}: tokens {r.metadata.get('original_position', 'N/A')}"
            for r in results
        ])
        
        return f"""---
source_file: {filename}
original_length: {len(original_content)}
processing_mode: chunked
chunks: {len(results)}
chunk_map:
{chunk_map}
---

{combined_content}"""
    
    async def run(self):
        print(f"\n{'='*60}")
        print(f"STEP 2: SMART CLEANING & REWRITING [{self.site_name}]")
        print(f"{'='*60}")
        print(f"Config: chunk_size={CHUNK_SIZE_TOKENS}, overlap={CHUNK_OVERLAP_TOKENS}")
        
        if not os.path.exists(self.input_dir):
            print(f"[ERROR] Directory not found: {self.input_dir}")
            return
        
        files = [f for f in os.listdir(self.input_dir) if f.endswith(".md")]
        files.sort()
        
        if not files:
            print("[WARN] No .md files found.")
            return
        
        print(f"[INFO] Found {len(files)} files to process\n")
        
        for f in files:
            await self.process_file(f)
        
        print(f"\n{'='*60}")
        print(f"Completed processing {len(files)} files")
        print(f"{'='*60}")

# --- Funzioni di utilità originali (mantenute) ---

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

# --- Entry point ---
async def main(sitemap_url: str):
    step = ExtractionStep(sitemap_url)
    await step.run()

if __name__ == "__main__":
    # Esempio di utilizzo
    import sys
    sitemap_url = sys.argv[1] if len(sys.argv) > 1 else "https://example.com/sitemap.xml"
    asyncio.run(main(sitemap_url))