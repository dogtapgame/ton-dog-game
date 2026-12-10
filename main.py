
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from bot import main as run_bot


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"TON DOG TAP GAME is running!")

    def log_message(self, format, *args):
        pass


def start_bot():
    run_bot()


if __name__ == "__main__":
    bot_thread = threading.Thread(target=start_bot, daemon=True)
    bot_thread.start()

    port = int(os.environ.get("PORT", 10000))
    server = ThreadingHTTPServer(("0.0.0.0", port), HealthHandler)
    print(f"TON DOG server running on port {port}")
    server.serve_forever()
