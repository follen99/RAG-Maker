#!/usr/bin/env python3
"""
evaluator.py — LLM-as-a-Judge Evaluator per RAG Results

Questo script legge i risultati del test runner (run_latest.json) e usa Google Gemini
per valutare la qualità delle risposte del RAG con metriche LLM-as-a-Judge.

Usa la configurazione da .env per la chiave API e il modello.
Implementa rate limiting per rispettare i limiti dell'API Google.

Uso:
    python evaluator.py [--limit N] [--resume]

Opzioni:
    --limit N      Valuta al massimo N risultati NON ancora valutati (default: tutti)
    --resume       Riprendi da un checkpoint precedente (legacy, ora sempre attivo)
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from collections import defaultdict

import google.generativeai as genai
from dotenv import load_dotenv
import os
from tqdm import tqdm

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURAZIONE
# ─────────────────────────────────────────────────────────────────────────────

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

SCRIPT_DIR = Path(__file__).parent
RESULTS_DIR = SCRIPT_DIR / "results"
RESULTS_FILE = RESULTS_DIR / "run_latest.json"
EVALUATED_FILE = RESULTS_DIR / "run_latest_evaluated.json"
CHECKPOINT_FILE = RESULTS_DIR / ".checkpoint_eval.json"

# Load environment variables
env_path = SCRIPT_DIR / ".env"
if env_path.exists():
    load_dotenv(env_path, override=True)
    logger.debug(f"✓ Caricato .env da: {env_path}")
else:
    logger.warning(f"⚠️ File .env non trovato in: {env_path}")

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-2.0-flash").strip()
EVALUATION_TEMPERATURE = float(os.getenv("EVALUATION_TEMPERATURE", "0.7"))
EVALUATION_TOP_P = float(os.getenv("EVALUATION_TOP_P", "0.95"))

# Rate limiting configuration
RATE_LIMIT_RPM = int(os.getenv("RATE_LIMIT_RPM", "15"))  # Requests Per Minute
RATE_LIMIT_TPM = int(os.getenv("RATE_LIMIT_TPM", "250000"))  # Tokens Per Minute
RATE_LIMIT_RPD = int(os.getenv("RATE_LIMIT_RPD", "500"))  # Requests Per Day

logger.debug(f"📋 Configurazione caricata:")
logger.debug(f"   LLM_MODEL: {LLM_MODEL}")
logger.debug(f"   RATE_LIMIT_RPM: {RATE_LIMIT_RPM}")

if not GOOGLE_API_KEY or GOOGLE_API_KEY == "your_google_api_key_here":
    logger.error("❌ GOOGLE_API_KEY non configurata in .env!")
    logger.error("   Per ottenere una chiave: https://ai.google.dev/")
    sys.exit(1)

# Configure Google Generative AI
genai.configure(api_key=GOOGLE_API_KEY)
logger.info(f"✓ Google Genai configurata con modello: {LLM_MODEL}")
logger.info(f"✓ Rate limiting: {RATE_LIMIT_RPM} RPM, {RATE_LIMIT_TPM} TPM, {RATE_LIMIT_RPD} RPD")


# ─────────────────────────────────────────────────────────────────────────────
# DATA CLASSES
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class RateLimiter:
    """Gestisce il rate limiting per le API Google."""
    rpm_limit: int
    tpm_limit: int
    rpd_limit: int
    
    request_times: list[float] = field(default_factory=list)
    token_count: int = 0
    daily_requests: int = 0
    day_start: float = field(default_factory=time.time)
    
    def wait_if_needed(self, estimated_tokens: int = 100):
        """Attende se necessario per rispettare i limiti."""
        current_time = time.time()
        
        # Reset giornaliero
        if current_time - self.day_start > 86400:
            self.day_start = current_time
            self.daily_requests = 0
            self.token_count = 0
        
        # Check RPD (Requests Per Day)
        if self.daily_requests >= self.rpd_limit:
            wait_time = 86400 - (current_time - self.day_start)
            logger.warning(f"⚠️ Limite RPD raggiunto ({self.rpd_limit}/giorno). Attendere {wait_time:.0f}s")
            time.sleep(wait_time)
            self.day_start = time.time()
            self.daily_requests = 0
        
        # Check TPM (Tokens Per Minute)
        if self.token_count + estimated_tokens > self.tpm_limit:
            wait_time = 60 - (current_time - self.day_start if current_time - self.day_start < 60 else 0)
            if wait_time > 0:
                logger.debug(f"⏳ Rate limit TPM: attendere {wait_time:.1f}s")
                time.sleep(wait_time)
                self.token_count = 0
        
        # Check RPM (Requests Per Minute)
        minute_ago = current_time - 60
        self.request_times = [t for t in self.request_times if t > minute_ago]
        
        if len(self.request_times) >= self.rpm_limit:
            wait_time = 60 - (current_time - self.request_times[0]) + 1
            logger.debug(f"⏳ Rate limit RPM: attendere {wait_time:.1f}s")
            time.sleep(wait_time)
            self.request_times = []
        
        self.request_times.append(current_time)
        self.daily_requests += 1
        self.token_count += estimated_tokens


@dataclass
class EvaluationScore:
    answer_correctness: int
    context_relevance: int
    faithfulness: int
    answer_relevance: int


@dataclass
class CheckpointData:
    evaluated_indices: list[int] = field(default_factory=list)
    evaluated_ids: list[int] = field(default_factory=list)


# ─────────────────────────────────────────────────────────────────────────────
# EVALUATION FUNCTIONS
# ─────────────────────────────────────────────────────────────────────────────

def extract_json_from_text(text: str) -> dict | None:
    """
    Estrae il primo JSON valido da un testo, gestendo extra text dal modello.
    Usa regex per trovare pattern {...} e JSON decode per validare.
    """
    # Prova a trovare blocchi JSON con regex
    json_pattern = r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}'
    matches = re.findall(json_pattern, text)
    
    for match in matches:
        try:
            return json.loads(match)
        except json.JSONDecodeError:
            continue
    
    return None


def evaluate_result(item: dict, limiter: RateLimiter) -> EvaluationScore | None:
    """
    Valuta un singolo risultato usando Google Gemini.
    
    Restituisce EvaluationScore con:
    - answer_correctness (0-100): accuratezza della risposta
    - context_relevance (0-100): rilevanza dei contesti recuperati
    - faithfulness (0-100): fedeltà ai contesti forniti, senza allucinazioni
    - answer_relevance (0-100): pertinenza e rilevanza della risposta
    """
    query = item.get("query", "")
    expected_answer = item.get("expected_answer", "")
    generated_answer = item.get("generated_answer", "")
    retrieved_contexts = item.get("retrieved_contexts", [])
    
    contexts_text = "\n".join(retrieved_contexts) if retrieved_contexts else "Nessun contesto recuperato"
    
    prompt = f"""Sei un valutatore esperto di qualità per sistemi RAG (Retrieval-Augmented Generation).

Valuta la seguente risposta generata da un sistema RAG.

=== QUERY ORIGINALE ===
{query}

=== RISPOSTA ATTESA (GOLDEN STANDARD) ===
{expected_answer}

=== RISPOSTA GENERATA DAL RAG ===
{generated_answer}

=== CONTESTI RECUPERATI ===
{contexts_text}

=== TASK DI VALUTAZIONE ===
Valuta la qualità della risposta generata su quattro dimensioni usando una scala 1-100.
SII RIGOROSO E CRITICO: 100 solo per risposte IDENTICHE/PERFETTE, 0 per COMPLETAMENTE SBAGLIATE.

1. **answer_correctness** (1-100): Quanto la risposta generata corrisponde FactUALMENTE alla expected_answer?
   - 100: IDENTICA o sostanzialmente identica alla risposta di controllo (tutte le informazioni corrette)
   - 90-99: Altamente accurata, informazioni essenziali corrette con dettagli minori possibili difetti
   - 80-89: Molto accurata, informazioni principali corrette, potrebbero mancare dettagli secondari
   - 70-79: Principalmente accurata con informazioni corrette, ma falte evidenti o lacune moderate
   - 60-69: Parzialmente corretta con errori/lacune significative ma base fattuale presente
   - 50-59: Circa il 50% accurato, mix di informazioni corrette e errate
   - 40-49: Prevalentemente imprecisa ma contiene qualche elemento corretto
   - 30-39: Scarsa accuratezza, molti errori, alcuni elementi corretti
   - 10-29: Principalmente inaccurata con minimi elementi corretti
   - 1-9: Quasi completamente sbagliata, irrilevante o fuorviante
   - 0: COMPLETAMENTE INACCURATA, contraddice direttamente la risposta attesa

2. **context_relevance** (1-100): Quanto i contesti recuperati contengono informazioni utili per rispondere?
   - 100: Tutti i contesti sono altamente rilevanti e SUFFICIENTI per rispondere perfettamente
   - 90-99: Contesti quasi tutti rilevanti, contengono praticamente tutte le info necessarie
   - 80-89: Contesti principalmente rilevanti, la maggior parte è utile per la risposta
   - 70-79: Contesti rilevanti ma con alcuni elementi meno utili o tangenziali
   - 60-69: Circa il 60% dei contesti è rilevante, presente rumore significativo
   - 50-59: Mix equilibrato di contesti rilevanti e irrilevanti
   - 40-49: Minorità dei contesti è rilevante, molto rumore
   - 30-39: Pochi contesti utili, predomina il materiale irrilevante
   - 10-29: Scarsissimi elementi rilevanti
   - 1-9: Quasi nessun contesto rilevante
   - 0: Contesti completamente irrilevanti o assenti

3. **faithfulness** (1-100): Quanto la risposta si basa ESCLUSIVAMENTE sui contesti forniti, senza inventare/allucinare?
   - 100: Completamente fedele, 0% allucinazioni, tutto deriva DIRETTAMENTE dai contesti
   - 90-99: Principalmente fedele, nessuna allucinazione evidente ma possibili deduzioni minori
   - 80-89: Molto fedele, basata primarily sui contesti con piccole ricostruzioni logiche
   - 70-79: Fedele nella maggior parte, piccole allucinazioni o deduzioni non supportate
   - 60-69: Sostanzialmente fedele ma con qualche invenzione evidente
   - 50-59: Mix equilibrato di contenuti dai contesti e allucinazioni
   - 40-49: Significativa proporzione di contenuto inventato/allucinato
   - 30-39: Molte allucinazioni e invenzioni, poco basato sui contesti
   - 10-29: Prevalentemente inventato, poco ancorato ai testi forniti
   - 1-9: Quasi completamente allucinato/inventato
   - 0: Pura invenzione, contraddice i contesti forniti

4. **answer_relevance** (1-100): Quanto la risposta è diretta, concisa e strettamente pertinente al quesito?
   - 100: Perfettamente diretta, concisa e COMPLETAMENTE focalizzata sulla domanda
   - 90-99: Altamente pertinente con minime informazioni extra interessanti
   - 80-89: Pertinente con qualche informazione aggiuntiva non richiesta
   - 70-79: Principalmente pertinente ma con digressioni minori
   - 60-69: Pertinente nel complesso ma con qualche elemento tangenziale
   - 50-59: Mix di contenuti pertinenti e tangenziali
   - 40-49: Significativa proporzione di contenuto non direttamente rilevante
   - 30-39: Molte digressioni, meno della metà è strettamente pertinente
   - 10-29: Poco rilevante, difficile cogliere la risposta tra le digressioni
   - 1-9: Quasi completamente fuori tema o irrilevante
   - 0: Completamente fuori tema, non risponde alla domanda

=== OUTPUT ===
Rispondi ESCLUSIVAMENTE con un JSON valido (senza testo aggiuntivo):
{{"answer_correctness": <numero 1-100>, "context_relevance": <numero 1-100>, "faithfulness": <numero 1-100>, "answer_relevance": <numero 1-100>}}
"""
    
    try:
        # Rate limiting
        limiter.wait_if_needed(estimated_tokens=len(prompt.split()) + 100)
        
        model = genai.GenerativeModel(LLM_MODEL)
        response = model.generate_content(
            prompt,
            generation_config=genai.types.GenerationConfig(
                temperature=EVALUATION_TEMPERATURE,
                top_p=EVALUATION_TOP_P,
                max_output_tokens=200,
            )
        )
        
        response_text = response.text.strip()
        
        # Estrai JSON dalla risposta
        parsed = extract_json_from_text(response_text)
        
        if not parsed:
            logger.warning(f"⚠️ Non riuscito a parsare JSON: {response_text[:100]}")
            return None
        
        score = EvaluationScore(
            answer_correctness=int(parsed.get("answer_correctness", 0)),
            context_relevance=int(parsed.get("context_relevance", 0)),
            faithfulness=int(parsed.get("faithfulness", 0)),
            answer_relevance=int(parsed.get("answer_relevance", 0))
        )
        
        # Valida range
        if not (0 <= score.answer_correctness <= 100 and 
                0 <= score.context_relevance <= 100 and
                0 <= score.faithfulness <= 100 and
                0 <= score.answer_relevance <= 100):
            logger.warning(f"⚠️ Score fuori range: {score}")
            return None
        
        return score
        
    except Exception as e:
        logger.error(f"❌ Errore nella valutazione: {e}")
        return None


def load_checkpoint() -> CheckpointData:
    """Carica il checkpoint di valutazione precedente."""
    if CHECKPOINT_FILE.exists():
        try:
            with open(CHECKPOINT_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return CheckpointData(
                    evaluated_indices=data.get("evaluated_indices", []),
                    evaluated_ids=data.get("evaluated_ids", []),
                )
        except Exception as e:
            logger.warning(f"⚠️ Impossibile caricare checkpoint: {e}")
    return CheckpointData()


def save_checkpoint(checkpoint: CheckpointData):
    """Salva il checkpoint di valutazione."""
    with open(CHECKPOINT_FILE, "w", encoding="utf-8") as f:
        json.dump(asdict(checkpoint), f, indent=2)


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None, help="Valuta al massimo N risultati non ancora valutati")
    parser.add_argument("--resume", action="store_true", help="Riprendi da un checkpoint precedente")
    args = parser.parse_args()

    if args.limit is not None and args.limit <= 0:
        logger.error("❌ --limit deve essere un intero positivo")
        sys.exit(1)
    
    # Carica dati originali
    if not RESULTS_FILE.exists():
        logger.error(f"❌ File non trovato: {RESULTS_FILE}")
        sys.exit(1)
    
    with open(RESULTS_FILE, "r", encoding="utf-8") as f:
        all_results = json.load(f)
    
    logger.info(f"📊 Caricati {len(all_results)} risultati da valutare")
    
    # Carica checkpoint (SEMPRE, non solo con --resume)
    checkpoint = load_checkpoint()
    if checkpoint.evaluated_indices or checkpoint.evaluated_ids:
        logger.info(
            "✓ Checkpoint trovato: %s indici, %s id già valutati",
            len(checkpoint.evaluated_indices),
            len(checkpoint.evaluated_ids),
        )

    # Compatibilità checkpoint vecchi (basati su indice) + nuovi (basati su id)
    evaluated_indices = set(checkpoint.evaluated_indices)
    evaluated_ids = set(checkpoint.evaluated_ids)

    for idx in evaluated_indices:
        if 0 <= idx < len(all_results):
            item_id = all_results[idx].get("id")
            if item_id is not None:
                evaluated_ids.add(item_id)

    # Considera già valutati anche gli elementi con evaluation già presente nel file
    for idx, item in enumerate(all_results):
        if item.get("evaluation") is not None:
            evaluated_indices.add(idx)
            item_id = item.get("id")
            if item_id is not None:
                evaluated_ids.add(item_id)

    pending_items: list[tuple[int, dict]] = []
    for idx, item in enumerate(all_results):
        item_id = item.get("id")
        if item_id is not None:
            already_done = (item_id in evaluated_ids) or (item.get("evaluation") is not None)
        else:
            already_done = (idx in evaluated_indices) or (item.get("evaluation") is not None)

        if not already_done:
            pending_items.append((idx, item))

    # --limit ora applica sui risultati pendenti (non sui primi N assoluti)
    items_to_evaluate = pending_items[:args.limit] if args.limit else pending_items

    if args.limit:
        logger.info(
            f"📍 Limitato a {args.limit} risultati non valutati "
            f"(pendenti totali: {len(pending_items)}, da valutare ora: {len(items_to_evaluate)})"
        )
    else:
        logger.info(f"📍 Da valutare: {len(items_to_evaluate)} risultati")
    
    if not items_to_evaluate:
        logger.info("✓ Tutti gli elementi richiesti sono già stati valutati!")
        return
    
    # Inizializza rate limiter
    limiter = RateLimiter(
        rpm_limit=RATE_LIMIT_RPM,
        tpm_limit=RATE_LIMIT_TPM,
        rpd_limit=RATE_LIMIT_RPD
    )
    
    # Valuta risultati
    for idx, item in tqdm(items_to_evaluate, desc="Valutazione in corso"):
        score = evaluate_result(item, limiter)
        
        if score:
            all_results[idx]["evaluation"] = {
                "model": LLM_MODEL,
                "answer_correctness": score.answer_correctness,
                "context_relevance": score.context_relevance,
                "faithfulness": score.faithfulness,
                "answer_relevance": score.answer_relevance
            }
            evaluated_indices.add(idx)
            item_id = item.get("id")
            if item_id is not None:
                evaluated_ids.add(item_id)
            checkpoint.evaluated_indices = list(sorted(evaluated_indices))
            checkpoint.evaluated_ids = list(sorted(evaluated_ids))
            save_checkpoint(checkpoint)
        else:
            logger.warning(f"⚠️ Valutazione fallita per item {idx}")
            # NON salvare elementi non valutati
    
    # Salva solo gli elementi che hanno una valutazione effettiva
    evaluated_results = [r for r in all_results if r.get("evaluation") is not None]
    
    # Se il file esiste, carica i precedenti e fai un merge per non sovrascrivere
    if EVALUATED_FILE.exists():
        try:
            with open(EVALUATED_FILE, "r", encoding="utf-8") as f:
                previous_results = json.load(f)
            # Mappa per evitare duplicati (fallback su indice se id assente)
            prev_map = {
                r.get("id", f"__idx__{i}"): r
                for i, r in enumerate(previous_results)
            }
            # Aggiorna con i nuovi risultati
            for i, item in enumerate(evaluated_results):
                key = item.get("id", f"__idx__{i}")
                prev_map[key] = item
            evaluated_results = list(prev_map.values())
            logger.info(f"✓ Merge con {len(previous_results)} risultati precedenti")
        except Exception as e:
            logger.warning(f"⚠️ Impossibile caricare file precedente: {e}")
    
    # Salva i risultati valutati (solo elementi con valutazione)
    with open(EVALUATED_FILE, "w", encoding="utf-8") as f:
        json.dump(evaluated_results, f, indent=2, ensure_ascii=False)
    
    logger.info(f"✓ Risultati salvati in {EVALUATED_FILE} ({len(evaluated_results)} elementi valutati)")
    
    # Calcola e stampa statistiche solo sugli elementi valutati
    print_statistics(evaluated_results)


def print_statistics(results: list[dict]):
    """Calcola e stampa statistiche di valutazione."""
    print("\n" + "="*70)
    print("📈 RAPPORTO DI VALUTAZIONE")
    print("="*70)
    
    # Filtra solo risultati valutati
    evaluated = [r for r in results if r.get("evaluation")]
    
    if not evaluated:
        print("❌ Nessun risultato valutato")
        return
    
    print(f"\n✓ Risultati valutati: {len(evaluated)}/{len(results)}")
    
    # Metriche globali
    correctness_scores = [r["evaluation"]["answer_correctness"] for r in evaluated]
    relevance_scores = [r["evaluation"]["context_relevance"] for r in evaluated]
    faithfulness_scores = [r["evaluation"]["faithfulness"] for r in evaluated]
    answer_relevance_scores = [r["evaluation"]["answer_relevance"] for r in evaluated]
    latencies = [r.get("latency_sec", 0) for r in evaluated]
    
    avg_correctness = sum(correctness_scores) / len(correctness_scores)
    avg_relevance = sum(relevance_scores) / len(relevance_scores)
    avg_faithfulness = sum(faithfulness_scores) / len(faithfulness_scores)
    avg_answer_relevance = sum(answer_relevance_scores) / len(answer_relevance_scores)
    avg_latency = sum(latencies) / len(latencies) if latencies else 0
    
    # Estrai il modello usato (sono tutti uguali)
    eval_model = evaluated[0].get("evaluation", {}).get("model", "unknown")
    
    print(f"\n📊 MEDIE COMPLESSIVI (Modello: {eval_model}):")
    print(f"   Answer Correctness: {avg_correctness:.2f}/100")
    print(f"   Context Relevance:  {avg_relevance:.2f}/100")
    print(f"   Faithfulness:       {avg_faithfulness:.2f}/100")
    print(f"   Answer Relevance:   {avg_answer_relevance:.2f}/100")
    print(f"   Latenza media:      {avg_latency:.2f}s")
    
    # Medie per categoria
    categories = defaultdict(list)
    for item in evaluated:
        category = item.get("category", "unknown")
        categories[category].append(item)
    
    if len(categories) > 1:
        print(f"\n📊 MEDIE PER CATEGORIA:")
        for category, items in sorted(categories.items()):
            cat_correctness = [i["evaluation"]["answer_correctness"] for i in items]
            cat_relevance = [i["evaluation"]["context_relevance"] for i in items]
            cat_faithfulness = [i["evaluation"]["faithfulness"] for i in items]
            cat_answer_relevance = [i["evaluation"]["answer_relevance"] for i in items]
            
            avg_cat_correctness = sum(cat_correctness) / len(cat_correctness)
            avg_cat_relevance = sum(cat_relevance) / len(cat_relevance)
            avg_cat_faithfulness = sum(cat_faithfulness) / len(cat_faithfulness)
            avg_cat_answer_relevance = sum(cat_answer_relevance) / len(cat_answer_relevance)
            
            print(f"   {category.upper()} (n={len(items)}):")
            print(f"      Correctness:    {avg_cat_correctness:.2f}/100")
            print(f"      Relevance:      {avg_cat_relevance:.2f}/100")
            print(f"      Faithfulness:   {avg_cat_faithfulness:.2f}/100")
            print(f"      Answer Relev.:  {avg_cat_answer_relevance:.2f}/100")
    
    print("\n" + "="*70 + "\n")


if __name__ == "__main__":
    main()
