import os, json, hmac, hashlib, urllib.parse, time
from datetime import datetime, timezone
from aiohttp import web
from dotenv import load_dotenv
from database import init_db, player, db

load_dotenv()
TOKEN = os.environ["BOT_TOKEN"]
WEB_DIR = os.path.dirname(os.path.abspath(__file__))
MAX_AGE = 86400
ENERGY_MAX = 500
TAP_REWARD = 1
DAILY_REWARD = 100

def validate_init_data(raw):
    if not raw:
        return None
    data = dict(urllib.parse.parse_qsl(raw, keep_blank_values=True))
    received = data.pop("hash", None)
    if not received:
        return None
    auth_date = int(data.get("auth_date","0"))
    if abs(time.time() - auth_date) > MAX_AGE:
        return None
    check = "\n".join(f"{k}={v}" for k,v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(digest, received):
        return None
    try:
        return json.loads(data["user"])
    except Exception:
        return None

@web.middleware
async def auth(request, handler):
    if request.path in ("/", "/index.html", "/health"):
        return await handler(request)
    raw = request.headers.get("Authorization","")
    user = validate_init_data(raw.removeprefix("tma "))
    if not user:
        return web.json_response({"error":"Unauthorized Telegram session"}, status=401)
    request["tg_user"] = user
    return await handler(request)

async def index(request):
    return web.FileResponse(os.path.join(WEB_DIR,"index.html"))

async def health(request):
    return web.json_response({"ok":True})

async def state(request):
    u=request["tg_user"]
    p=player(int(u["id"]),u.get("username"))
    return web.json_response({"points":p["points"],"energy":p["energy"],"energy_max":ENERGY_MAX})

async def tap(request):
    u=request["tg_user"]; uid=int(u["id"]); player(uid,u.get("username"))
    now=datetime.now(timezone.utc).isoformat()
    with db() as c:
        p=c.execute("SELECT * FROM players WHERE user_id=?",(uid,)).fetchone()
        if p["energy"] <= 0:
            return web.json_response({"error":"Out of energy","points":p["points"],"energy":0},status=429)
        c.execute("UPDATE players SET points=points+?, energy=energy-1, taps=taps+1 WHERE user_id=?",(TAP_REWARD,uid))
        p=c.execute("SELECT * FROM players WHERE user_id=?",(uid,)).fetchone()
    return web.json_response({"points":p["points"],"energy":p["energy"]})

async def daily(request):
    u=request["tg_user"]; uid=int(u["id"]); player(uid,u.get("username"))
    today=datetime.now(timezone.utc).date().isoformat()
    with db() as c:
        p=c.execute("SELECT * FROM players WHERE user_id=?",(uid,)).fetchone()
        if p["last_daily"]==today:
            return web.json_response({"error":"Daily reward already claimed","points":p["points"]},status=409)
        c.execute("UPDATE players SET points=points+?,last_daily=? WHERE user_id=?",(DAILY_REWARD,today,uid))
        p=c.execute("SELECT * FROM players WHERE user_id=?",(uid,)).fetchone()
    return web.json_response({"points":p["points"],"reward":DAILY_REWARD})

async def leaderboard(request):
    with db() as c:
        rows=c.execute("SELECT username,points FROM players ORDER BY points DESC LIMIT 10").fetchall()
    return web.json_response({"leaders":[{"username":r["username"] or "Dog Player","points":r["points"]} for r in rows]})

def main():
    init_db()
    app=web.Application(middlewares=[auth])
    app.router.add_get("/",index); app.router.add_get("/index.html",index)
    app.router.add_get("/health",health)
    app.router.add_get("/api/state",state); app.router.add_post("/api/tap",tap)
    app.router.add_post("/api/daily",daily); app.router.add_get("/api/leaderboard",leaderboard)
    web.run_app(app,host="0.0.0.0",port=int(os.getenv("PORT","8080")))

if __name__=="__main__":
    main()
