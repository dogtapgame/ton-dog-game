
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from bot import main as run_bot

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class GameHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"TON DOG is running!")
            return

        super().do_GET()

    def log_message(self, format, *args):
        pass


def start_server():
    port = int(os.environ.get("PORT", 10000))

    handler = partial(GameHandler, directory=BASE_DIR)
    server = ThreadingHTTPServer(("0.0.0.0", port), handler)

    print(f"TON DOG GAME running on port {port}")
    server.serve_forever()


if __name__ == "__main__":
    threading.Thread(target=start_server, daemon=True).start()

    print("Starting TON DOG Telegram bot...")
    run_bot()
