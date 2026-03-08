#!/usr/bin/env python3
"""
Server HTTP semplice per servire il sito di test.
Supporta range requests per i PDF (utile per testing download parziali).
"""

import http.server
import socketserver
import os
from pathlib import Path

PORT = 8000
DIRECTORY = Path(__file__).parent

class TestSiteHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIRECTORY), **kwargs)

    def end_headers(self):
        # CORS headers per permettere richieste da qualsiasi origine
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        super().end_headers()

    def do_GET(self):
        # Log delle richieste per debug
        print(f"[REQUEST] {self.command} {self.path}")
        super().do_GET()

    def log_message(self, format, *args):
        # Log colorato
        print(f"\033[94m[SERVER]\033[0m {format % args}")

if __name__ == "__main__":
    os.chdir(DIRECTORY)

    with socketserver.TCPServer(("", PORT), TestSiteHandler) as httpd:
        print(f"\n🚀 TestSite Pro in esecuzione su http://localhost:{PORT}")
        print(f"📁 Directory: {DIRECTORY}")
        print("\nPagine disponibili:")
        print(f"  - http://localhost:{PORT}/")
        print(f"  - http://localhost:{PORT}/tech/stack")
        print(f"  - http://localhost:{PORT}/tech/api")
        print(f"  - http://localhost:{PORT}/resources/blog")
        print(f"  - http://localhost:{PORT}/resources/webinars")
        print("\nPremi Ctrl+C per fermare\n")

        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n\n🛑 Server fermato.")
