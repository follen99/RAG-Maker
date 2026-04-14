# Usa un'immagine Python ufficiale e leggera
FROM python:3.11-slim

# Imposta la directory di lavoro
WORKDIR /app

# Installa le dipendenze di sistema necessarie con opzioni robuste per reti instabili.
RUN set -eux; \
        apt-get \
            -o Acquire::Retries=5 \
            -o Acquire::http::Timeout=30 \
            -o Acquire::https::Timeout=30 \
            -o Acquire::ForceIPv4=true \
            update; \
        apt-get install -y --no-install-recommends \
            wget \
            curl \
            git \
            build-essential \
            poppler-utils; \
        rm -rf /var/lib/apt/lists/*

# Crea la struttura attesa dal tuo codice
RUN mkdir -p /app/rag_pipeline

# Copia l'unico file requirements.txt presente nel progetto
COPY rag_pipeline/requirements.txt /app/requirements.txt

# Crea il virtual environment esattamente dove il tuo codice se lo aspetta
ENV VENV_PATH="/app/rag_pipeline/.venv"
RUN python3 -m venv $VENV_PATH

# Aggiorna pip e installa le dipendenze
RUN $VENV_PATH/bin/pip install --no-cache-dir --upgrade pip && \
    $VENV_PATH/bin/pip install --no-cache-dir -r /app/requirements.txt

# Installa Playwright e i browser con le dipendenze di sistema associate
RUN $VENV_PATH/bin/playwright install --with-deps chromium

# Crea un utente non-root per evitare problemi di permessi con i volumi Docker
RUN groupadd -r appuser && useradd -r -g appuser -u 1000 -m -d /home/appuser appuser

# Assegna la proprietà di /app all'utente non-root
RUN chown -R appuser:appuser /app

# Copia tutto il codice sorgente nel container
COPY . /app/

# Esponi la porta della GUI
EXPOSE 8080

# Variabili d'ambiente di default (sovrascrivibili dal docker-compose)
ENV DATA_DIR="/app/data"
ENV HOST_VAL="0.0.0.0"
ENV PORT="8080"

# Esegui il container come utente non-root
USER appuser

# Eseguiamo direttamente uvicorn usando il python del venv
CMD ["/app/rag_pipeline/.venv/bin/python", "-m", "uvicorn", "gui.server:app", "--host", "0.0.0.0", "--port", "8080"]