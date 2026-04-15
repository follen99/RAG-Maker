---
url: https://follen99.github.io/ranauro.giuliano/projects/keepalive
hash: e0b53a57e499e553a2c01b353e6cf50b
---

projects/keepalive/README.md
# KeepAlive - Uptime Monitoring & Host Health Dashboard
[![GitHub](https://img.shields.io/badge/GitHub-KeepAlive-blue?style=flat&logo=github)](https://github.com/follen99/KeepAlive)
![KeepAlive Dashboard](https://follen99.github.io/ranauro.giuliano/projects/keepalive/assets/dashboard.png)
Applicazione web moderna per monitorare la disponibilità e la salute di host/servizi remoti. Realizzata con **Flask** , **SQLite** , e **APScheduler** per eseguire check periodici automatici in background. Ideale per mantenere sotto controllo infrastrutture, siti web e servizi critici con uptime tracking e storico delle risposte.
**Tech Stack:** Python 3.9+ | Flask | SQLAlchemy | APScheduler | HTML/CSS | SQLite | Docker
## Uso con Docker Compose (consigliato)
Prima crea la cartella persistente del database:

```
mkdir -p instance

```

Avvio in background:

```
docker compose up -d --build

```

Log in tempo reale:

```
docker compose logs -f

```

Stop dei servizi:

```
docker compose down

```

L'app sarà disponibile su:

```
http://localhost:5000

```