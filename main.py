
import os
import json
import hmac
import hashlib
import time
import threading
from datetime import datetime, timezone, timedelta
from urllib.parse import parse_qsl, urlsplit
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from bot import main as run_bot
from database import init_db, db, player, top_players

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BOT_TOKEN = os.environ["BOT_TOKEN"]

MAX_ENERGY = 500
REGEN_SECONDS = 3
DAILY_REWARD = 100


def validate_telegram(init_data):
    if not init_data:
        return None

    try:
        values = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = values.pop("hash", None)

        if not received_hash:
            return None

        auth_date = int(values.get("auth_date", "0"))

        if time.time() - auth_date > 86400:
            return None

        data_check = "\n".join(
            f"{k}={v}" for k, v in sorted(values.items())
        )

        secret = hmac.new(
            b"WebAppData",
            BOT_TOKEN.encode(),
            hashlib.sha256
        ).digest()

        calculated = hmac.new(
            secret,
            data_check.encode(),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(calculated, received_hash):
            return None

        user = json.loads(values["user"])
        return user

    except Exception:
        return None


def get_authenticated_player(handler):
    auth = handler.headers.get("Authorization", "")

    if not auth.startswith("tma "):
        return None

    user = validate_telegram(auth[4:])

    if not user or not user.get("id"):
        return None

    return player(user["id"], user.get("username"))


def refresh_energy(p):
    now = datetime.now(timezone.utc)

    try:
        last = datetime.fromisoformat(p["last_energy"])
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
    except Exception:
        last = now

    elapsed = max(0, int((now - last).total_seconds()))
    gained = elapsed // REGEN_SECONDS

    energy = min(MAX_ENERGY, p["energy"] + gained)

    if energy >= MAX_ENERGY:
        new_last = now
    else:
        new_last = last + timedelta(seconds=gained * REGEN_SECONDS)

    with db() as c:
        c.execute(
            "UPDATE players SET energy=?, last_energy=? WHERE user_id=?",
            (energy, new_last.isoformat(), p["user_id"])
        )

    p["energy"] = energy
    p["last_energy"] = new_last.isoformat()
    return p


class GameHandler(SimpleHTTPRequestHandler):

    def send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def get_player(self):
        p = get_authenticated_player(self)

        if not p:
            self.send_json({"error": "Invalid Telegram session. Open the game from Telegram."}, 401)
            return None

        return refresh_energy(p)

    def do_GET(self):
        path = urlsplit(self.path).path

        if path == "/health":
            self.send_json({"status": "ok"})
            return

        if path == "/api/state":
            p = self.get_player()
            if p:
                self.send_json({
                    "points": p["points"],
                    "energy": p["energy"],
                    "taps": p["taps"]
                })
            return

        if path == "/api/leaderboard":
            rows = top_players(10)
            self.send_json({
                "leaders": [
                    {
                        "username": r["username"] or f'Player {r["user_id"]}',
                        "points": r["points"]
                    }
                    for r in rows
                ]
            })
            return

        if path.startswith("/api/"):
            self.send_json({"error": "API endpoint not found"}, 404)
            return

        super().do_GET()

    def do_POST(self):
        path = urlsplit(self.path).path

        if path not in ("/api/tap", "/api/daily"):
            self.send_json({"error": "API endpoint not found"}, 404)
            return

        p = self.get_player()
        if not p:
            return

        uid = p["user_id"]

        if path == "/api/tap":
            if p["energy"] <= 0:
                self.send_json({"error": "No energy left. Please wait for regeneration."}, 400)
                return

            with db() as c:
                c.execute("""
                    UPDATE players
                    SET points=points+1, energy=energy-1, taps=taps+1
                    WHERE user_id=?
                """, (uid,))

                row = c.execute(
                    "SELECT points,energy,taps FROM players WHERE user_id=?",
                    (uid,)
                ).fetchone()

            self.send_json(dict(row))
            return

        if path == "/api/daily":
            today = datetime.now(timezone.utc).date().isoformat()

            if p["last_daily"] == today:
                self.send_json({"error": "Daily reward already claimed. Come back tomorrow!"}, 400)
                return

            with db() as c:
                c.execute("""
                    UPDATE players
                    SET points=points+?, last_daily=?
                    WHERE user_id=?
                """, (DAILY_REWARD, today, uid))

                row = c.execute(
                    "SELECT points,energy,taps FROM players WHERE user_id=?",
                    (uid,)
                ).fetchone()

            result = dict(row)
            result["reward"] = DAILY_REWARD
            self.send_json(result)

    def log_message(self, format, *args):
        pass


def start_server():
    port = int(os.environ.get("PORT", 10000))
    handler = partial(GameHandler, directory=BASE_DIR)

    server = ThreadingHTTPServer(("0.0.0.0", port), handler)
    print(f"TON DOG GAME running on port {port}")
    server.serve_forever()


if __name__ == "__main__":
    init_db()

    threading.Thread(target=start_server, daemon=True).start()

    print("Starting TON DOG Telegram bot...")
    run_bot()
