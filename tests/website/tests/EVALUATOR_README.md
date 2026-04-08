# Evaluator - LLM-as-a-Judge per RAG

## Setup

### 1️⃣ Configurare la chiave Google API

1. Vai su https://ai.google.dev/ e crea una chiave API gratuita
2. Nel file `.env` della cartella `tests/evaluator.py`, sostituisci:
   ```
   GOOGLE_API_KEY=your_google_api_key_here
   ```
   con la tua chiave effettiva

### 2️⃣ Modelli disponibili

Nel file `.env` puoi cambiare il modello da usare modificando `LLM_MODEL`:

- `gemini-2.0-flash` (consigliato - più veloce)
- `gemini-1.5-pro` (più potente ma più lento)
- `gemini-1.5-flash` (veloce)

Esempio:
```env
LLM_MODEL=gemini-1.5-pro
```

### 3️⃣ Eseguire la valutazione

```bash
# Valuta tutti i risultati
python evaluator.py

# Valuta solo i primi 5 risultati (per test)
python evaluator.py --limit 5

# Riprendi da un checkpoint precedente interrotto
python evaluator.py --resume
```

## Output

Lo script genera:

- ✅ `tests/results/run_latest_evaluated.json` - Risultati con punteggi di valutazione
- 📊 Report in console con:
  - Media overall di `answer_correctness` (1-5)
  - Media overall di `context_relevance` (1-5)  
  - Latenza media
  - Medie suddivise per categoria (es. "table", "accordion", etc.)

## Parametri di configurazione nel `.env`

- `EVALUATION_TEMPERATURE` - Creatività del modello (default: 0.7, range 0.0-1.0)
- `EVALUATION_TOP_P` - Diversity del modello (default: 0.95, range 0.0-1.0)

## Metriche di valutazione

### `answer_correctness` (1-5)
Quanto la risposta generata è accurata e completa rispetto alla risposta attesa.

### `context_relevance` (1-5)  
Quanto i contesti recuperati contengono le informazioni necessarie per rispondere.

---

**Nota**: La prima esecuzione richiede ~2-5 minuti a seconda del numero di risultati.
