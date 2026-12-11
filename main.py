import os, json, time, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from database import init_db, db, player, update_player, add_points, top_players, owned_skins, equip_owned_skin, increment_daily_missions, daily_missions, claim_daily_mission, buy_points_energy, referral_stats, qualify_referral
from bot import main as run_bot

MAX_ENERGY = 5000
REGEN_SECONDS = 30
DAILY_REWARD = 100
SKINS = {
    "shiba": {"name": "Corgi Premium", "stars": 500},
    "golden": {"name": "Golden Dog", "stars": 1000},
    "husky": {"name": "Husky", "stars": 1500},
    "samoyed": {"name": "Samoyed", "stars": 2500},
    "dragon": {"name": "Legendary Dragon Dog", "stars": 5000},
}

def telegram_user(init_data):
    # Verify Telegram Mini App initData signature using BOT_TOKEN.
    from urllib.parse import parse_qsl
    import hmac, hashlib
    token = os.getenv("BOT_TOKEN", "")
    if not token or not init_data:
        return None
    values = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = values.pop("hash", None)
    if not received_hash:
        return None
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(values.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    calculated = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received_hash):
        return None
    try:
        return json.loads(values["user"])
    except Exception:
        return None

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=os.path.dirname(__file__), **kwargs)
    def send_json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "https://web.telegram.org")
        self.end_headers()
        self.wfile.write(body)

    def auth_player(self):
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("tma "):
            return None
        user = telegram_user(auth[4:])
        if not user or "id" not in user:
            return None
        p = player(int(user["id"]), user.get("username"))
        now = time.time()
        if int(p["energy"]) >= MAX_ENERGY:
            energy = MAX_ENERGY
            last_energy = now
        else:
            elapsed = max(0, int((now - float(p["last_energy"])) / REGEN_SECONDS))
            energy = min(MAX_ENERGY, int(p["energy"]) + elapsed)
            last_energy = float(p["last_energy"]) + elapsed * REGEN_SECONDS
        update_player(int(user["id"]), energy=energy, last_energy=last_energy)
        p = player(int(user["id"]), user.get("username"))
        p["energy"] = energy
        return p

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "https://web.telegram.org")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            return self.send_json(200, {"ok": True})
        if path == "/api/state":
            p = self.auth_player()
            if not p: return self.send_json(401, {"error": "Open inside Telegram"})
            now = time.time()
            if int(p["energy"]) >= MAX_ENERGY:
                regen_in = 0
            else:
                regen_in = max(1, REGEN_SECONDS - int((now - float(p["last_energy"])) % REGEN_SECONDS))
            return self.send_json(200, {"points": p["points"], "energy": p["energy"], "taps": p["taps"], "regen_in": regen_in})
        if path == "/api/shop-link":
            p = self.auth_player()
            if not p:
                return self.send_json(401, {"error": "Open inside Telegram"})
            from urllib.parse import parse_qs
            key = parse_qs(urlparse(self.path).query).get("pack", [""])[0]
            packages = {"pro", "mega"}
            username = os.getenv("BOT_USERNAME", "").strip().lstrip("@")
            if key not in packages:
                return self.send_json(400, {"error": "Invalid shop package"})
            if not username:
                return self.send_json(503, {"error": "BOT_USERNAME is missing in Render environment"})
            return self.send_json(200, {"url": f"https://t.me/{username}?start=shop_{key}"})
        if path == "/api/energy-link":
            p = self.auth_player()
            if not p:
                return self.send_json(401, {"error": "Open inside Telegram"})
            from urllib.parse import parse_qs
            key = parse_qs(urlparse(self.path).query).get("pack", [""])[0]
            packages = {"e50": 100, "e99": 500, "e199": 1500, "e499": 2000, "e999": 5000}
            username = os.getenv("BOT_USERNAME", "").strip().lstrip("@")
            if key not in packages:
                return self.send_json(400, {"error": "Invalid energy package"})
            if int(p["energy"]) + packages[key] > MAX_ENERGY:
                return self.send_json(400, {"error": "Use some energy first so the full boost will fit."})
            if not username:
                return self.send_json(503, {"error": "BOT_USERNAME is missing in Render environment"})
            return self.send_json(200, {"url": f"https://t.me/{username}?start=energy_{key}"})
        if path == "/api/skins":
            p = self.auth_player()
            if not p:
                return self.send_json(401, {"error": "Open inside Telegram"})
            owned, equipped = owned_skins(int(p["user_id"]))
            return self.send_json(200, {
                "skins": [{"key": k, **v, "owned": k in owned, "equipped": equipped == k}
                          for k, v in SKINS.items()],
                "owned": owned,
                "equipped": equipped
            })
        if path == "/api/skin-link":
            p = self.auth_player()
            if not p:
                return self.send_json(401, {"error": "Open inside Telegram"})
            from urllib.parse import parse_qs
            key = parse_qs(urlparse(self.path).query).get("skin", [""])[0]
            username = os.getenv("BOT_USERNAME", "").strip().lstrip("@")
            if key not in SKINS:
                return self.send_json(400, {"error": "Invalid dog skin"})
            if not username:
                return self.send_json(503, {"error": "BOT_USERNAME is missing in Render environment"})
            owned, _ = owned_skins(int(p["user_id"]))
            if key in owned:
                return self.send_json(400, {"error": "You already own this skin"})
            return self.send_json(200, {"url": f"https://t.me/{username}?start=skin_{key}"})
        if path == "/api/referral":
            p = self.auth_player()
            if not p: return self.send_json(401, {"error": "Open inside Telegram"})
            username = os.getenv("BOT_USERNAME", "").strip().lstrip("@")
            if not username: return self.send_json(503, {"error": "BOT_USERNAME is missing in Render environment"})
            stats = referral_stats(int(p["user_id"]))
            return self.send_json(200, {
                "link": f"https://t.me/{username}?start=ref_{int(p['user_id'])}",
                "total": stats["total"], "qualified": stats["qualified"],
                "pending": stats["total"] - stats["qualified"]
            })
        if path == "/api/missions":
            p = self.auth_player()
            if not p: return self.send_json(401, {"error": "Open inside Telegram"})
            return self.send_json(200, {"missions": daily_missions(int(p["user_id"]))})
        if path == "/api/leaderboard":
            return self.send_json(200, {"players": top_players(10)})
        if path == "/tonconnect-manifest.json":
            base = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
            if not base: return self.send_json(503, {"error": "Set PUBLIC_BASE_URL"})
            return self.send_json(200, {
                "url": base,
                "name": "TON DOG GAME",
                "iconUrl": base + "/icon.svg"
            })
        if path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        p = self.auth_player()
        if not p:
            return self.send_json(401, {"error": "Open inside Telegram"})
        uid = int(p["user_id"])
        if path == "/api/equip":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
                skin_key = str(payload.get("skin", ""))
            except Exception:
                return self.send_json(400, {"error": "Invalid request"})
            if skin_key != "original" and skin_key not in SKINS:
                return self.send_json(400, {"error": "Invalid skin"})
            if not equip_owned_skin(uid, skin_key):
                return self.send_json(403, {"error": "You do not own this skin"})
            return self.send_json(200, {"ok": True, "equipped": skin_key})
        if path == "/api/tap":
            if int(p["energy"]) <= 0:
                return self.send_json(400, {"error": "No energy"})
            new_taps = int(p["taps"]) + 1
            update_player(uid, energy=int(p["energy"])-1, points=int(p["points"])+1,
                          taps=new_taps)
            increment_daily_missions(uid, 1)
            referral_paid = qualify_referral(uid, new_taps)
            return self.send_json(200, {"ok": True, "referral_rewarded": referral_paid})
        if path == "/api/mission-claim":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
                key = str(payload.get("mission", ""))
            except Exception:
                return self.send_json(400, {"error": "Invalid request"})
            result = claim_daily_mission(uid, key)
            if result == "invalid": return self.send_json(400, {"error": "Invalid mission"})
            if result == "incomplete": return self.send_json(400, {"error": "Mission not completed yet"})
            if result == "claimed": return self.send_json(400, {"error": "Mission reward already claimed"})
            return self.send_json(200, {"ok": True, "reward": result})
        if path == "/api/points-shop":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
                item = str(payload.get("item", ""))
            except Exception:
                return self.send_json(400, {"error": "Invalid request"})
            point_items = {
                "energy500": {"cost": 500, "energy": 700, "bonus": 200},
                "energy1000": {"cost": 1000, "energy": 1500, "bonus": 500},
                "energy3000": {"cost": 3000, "energy": 5000, "bonus": 2000},
            }
            pack = point_items.get(item)
            if not pack: return self.send_json(400, {"error": "Invalid shop item"})
            if not buy_points_energy(uid, pack["cost"], pack["energy"], MAX_ENERGY):
                return self.send_json(400, {"error": f"Need {pack['cost']} points and enough room for {pack['energy']} energy."})
            return self.send_json(200, {"ok": True, "points_spent": pack["cost"], "energy_added": pack["energy"], "bonus_energy": pack["bonus"]})
        if path == "/api/daily":
            from datetime import datetime, timezone
            today = datetime.now(timezone.utc).date().isoformat()
            if p["last_daily"] == today:
                return self.send_json(400, {"error": "Daily reward already claimed"})
            update_player(uid, points=int(p["points"])+DAILY_REWARD, last_daily=today)
            return self.send_json(200, {"ok": True, "reward": DAILY_REWARD})
        return self.send_json(404, {"error": "Not found"})

    def log_message(self, fmt, *args):
        pass

def start_server():
    port = int(os.getenv("PORT", "10000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.serve_forever()

if __name__ == "__main__":
    init_db()
    threading.Thread(target=start_server, daemon=True).start()
    run_bot()
