import sys
import argparse
from flask import Flask, render_template, request, jsonify

# Importa il tuo chatbot
from steps.step4_retrieve.chatbot import RAGChatbot
from main import KNOWN_SITES

app = Flask(__name__)
chatbot_instance = None
site_name_display = "Sconosciuto"
site_key_display = "sconosciuto"

@app.route("/")
def index():
    return render_template("index.html", site_name=site_name_display, site_key=site_key_display)

@app.route("/api/chat", methods=["POST"])
async def chat():
    data = request.json
    user_message = data.get("message", "")
    if not user_message:
        return jsonify({"error": "Messaggio vuoto"}), 400

    try:
        # Chiama il nuovo metodo asincrono
        response_data = await chatbot_instance.answer_for_ui(user_message)
        return jsonify(response_data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/reset", methods=["POST"])
def reset():
    chatbot_instance.reset_history()
    return jsonify({"status": "ok"})

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Avvia la UI del Chatbot RAG")
    parser.add_argument("site", help="Nome del sito o URL della sitemap elaborata")
    parser.add_argument("--port", type=int, default=5000, help="Porta del server Flask")
    args = parser.parse_args()

    # Risoluzione URL
    sitemap_url = KNOWN_SITES.get(args.site, args.site)
    site_name_display = sitemap_url
    site_key_display = args.site

    print(f"Inizializzazione Chatbot per {sitemap_url}...")
    chatbot_instance = RAGChatbot(sitemap_url)

    # Avvia Flask (supporta le def async in modo nativo su Flask 2.x+)
    app.run(host="0.0.0.0", port=args.port, debug=True)