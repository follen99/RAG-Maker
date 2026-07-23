"""
cli.py — Loop CLI interattivo per il chatbot RAG.

Comunica col backend FastAPI via HTTP (httpx).
Supporta comandi slash (vedi commands.py) e domande libere al RAG.

Comandi built-in:
    /help      — lista comandi disponibili
    /status    — info vector store e modello
    /reset     — azzera la history della conversazione
"""

from __future__ import annotations

import asyncio
import logging

import httpx

from .commands import get as get_command, all_commands

logger = logging.getLogger(__name__)

SEPARATOR = "─" * 60
EXIT_COMMANDS = frozenset({"quit", "exit", "q", ":q", "esci"})

# Sessione dedicata alla CLI: isola la sua history da quella dei client web.
CLI_SESSION_ID = "cli"


async def run_cli(base_url: str = "http://localhost:5000") -> None:
    """
    Loop CLI principale. Si connette al backend FastAPI su base_url.
    Presuppone che il server sia già avviato.
    """
    print()
    print(SEPARATOR)
    print("🤖  RAG CLI  —  digita /help per i comandi, 'quit' per uscire")
    print(SEPARATOR)

    turn = 0

    async with httpx.AsyncClient(timeout=180.0, base_url=base_url) as client:
        while True:
            print()
            try:
                user_input = input("🧑  Tu: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n\n👋  CLI terminata.")
                break

            if not user_input:
                continue

            # ── Uscita ────────────────────────────────────────────────────────
            if user_input.lower() in EXIT_COMMANDS:
                print("👋  Arrivederci.")
                break

            # ── Comandi slash ─────────────────────────────────────────────────
            if user_input.startswith("/"):
                parts = user_input.split()
                cmd_name = parts[0].lower()
                cmd_args = parts[1:]

                cmd = get_command(cmd_name)
                if cmd is None:
                    print(f"❓  Comando sconosciuto: '{cmd_name}'. Digita /help per la lista.")
                    continue

                # /reset e /clear: chiamata HTTP al backend
                if cmd_name in {"/reset", "/clear"}:
                    try:
                        await client.post("/api/reset", json={"session_id": CLI_SESSION_ID})
                        print("🔄  History azzerata.")
                    except Exception as exc:
                        print(f"❌  Errore reset: {exc}")
                    continue

                # /thinking on|off
                if cmd_name == "/thinking":
                    if not cmd_args or cmd_args[0].lower() not in {"on", "off"}:
                        print("Uso: /thinking on  oppure  /thinking off")
                        continue
                    enabled = cmd_args[0].lower() == "on"
                    try:
                        await client.post("/api/thinking", json={"enabled": enabled})
                        stato = "✅ ON" if enabled else "⭕ OFF"
                        print(f"🧠  Thinking: {stato}")
                    except Exception as exc:
                        print(f"❌  Errore: {exc}")
                    continue

                # /status: chiamata HTTP al backend
                if cmd_name == "/status":
                    try:
                        resp = await client.get("/api/status")
                        resp.raise_for_status()
                        data = resp.json()
                        info     = data.get("info", {})
                        thinking = data.get("thinking", False)
                        if "error" in info:
                            print(f"⚠  {info['error']}")
                        else:
                            import config
                            thinking_label = "✅ ON" if thinking else "⭕ OFF"
                            print(
                                f"\n── Vector Store ─────────────────────────────\n"
                                f"  Sito          : {info.get('site_name', '—')}\n"
                                f"  Percorso DB   : {info.get('vector_db_path', '—')}\n"
                                f"  Collection    : {info.get('collection', '—')}\n"
                                f"  Chunk indiciz.: {info.get('document_count', '—')}\n\n"
                                f"── Modello LLM ──────────────────────────────\n"
                                f"  Modello       : {config.OLLAMA_MODEL}\n"
                                f"  URL           : {config.OLLAMA_BASE_URL}\n"
                                f"  Thinking      : {thinking_label}\n"
                                f"  Temperatura   : {config.RAG_TEMPERATURE}\n"
                                f"  Max tokens    : {config.RAG_MAX_TOKENS}\n"
                                f"  Context window: {config.CTX_WINDOW}\n\n"
                                f"── Retrieval ────────────────────────────────\n"
                                f"  Top-K         : {config.RAG_TOP_K}\n"
                                f"  Score soglia  : {config.RAG_SCORE_THRESHOLD}\n"
                                f"  Max chunk ctx : {config.RAG_MAX_CTX_CHUNKS}"
                            )
                    except Exception as exc:
                        print(f"❌  Errore status: {exc}")
                    continue

                # /help e altri comandi puramente locali (nessuna HTTP call)
                try:
                    result = await cmd.handler(None, cmd_args)
                    print(result)
                except Exception as exc:
                    print(f"❌  Errore nel comando {cmd_name}: {exc}")
                continue

            # ── Domanda al RAG ────────────────────────────────────────────────
            turn += 1
            print(f"\n{SEPARATOR}")
            print(f"Turno {turn} — elaborazione in corso…")

            try:
                resp = await client.post(
                    "/api/chat",
                    json={"message": user_input, "session_id": CLI_SESSION_ID},
                )
                resp.raise_for_status()
                data = resp.json()

                answer = data.get("answer", "(Nessuna risposta)")
                sources = data.get("sources", [])

                print(f"\n🤖  Risposta:\n")
                print(answer)

                if sources:
                    print(f"\n📚  Fonti ({len(sources)}):")
                    for s in sources:
                        score = s.get("score", "—")
                        title = s.get("title", "—")
                        url   = s.get("url", "—")
                        print(f"  [{score}%] {title}")
                        print(f"         {url}")

                print(f"\n{SEPARATOR}")

            except httpx.HTTPStatusError as exc:
                logger.error("Errore HTTP dal backend: %s", exc)
                print(f"\n❌  Errore dal server: {exc.response.status_code}")
            except Exception as exc:
                logger.exception("Errore inatteso nella CLI")
                print(f"\n❌  Errore: {exc}")