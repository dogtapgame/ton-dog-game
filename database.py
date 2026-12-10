import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DB_PATH = "doggame.sqlite3"

@contextmanager
def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS players (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            points INTEGER NOT NULL DEFAULT 0,
            energy INTEGER NOT NULL DEFAULT 500,
            last_energy REAL NOT NULL DEFAULT 0,
            last_daily TEXT,
            taps INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS payments (
            charge_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            package TEXT NOT NULL,
            stars INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        """)

def player(uid, username=None):
    now = datetime.now(timezone.utc).timestamp()
    with db() as c:
        c.execute(
            "INSERT OR IGNORE INTO players(user_id, username, last_energy) VALUES(?,?,?)",
            (uid, username, now)
        )
        if username is not None:
            c.execute("UPDATE players SET username=? WHERE user_id=?", (username, uid))
        row = c.execute("SELECT * FROM players WHERE user_id=?", (uid,)).fetchone()
        return dict(row)

def update_player(uid, **fields):
    allowed = {"points", "energy", "last_energy", "last_daily", "taps", "username"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    with db() as c:
        c.execute(f"UPDATE players SET {cols} WHERE user_id=?", (*fields.values(), uid))

def add_points(uid, amount):
    with db() as c:
        c.execute("UPDATE players SET points=points+? WHERE user_id=?", (int(amount), uid))

def record_payment(charge_id, uid, package, stars):
    with db() as c:
        cur = c.execute(
            """INSERT OR IGNORE INTO payments(charge_id,user_id,package,stars,created_at)
               VALUES(?,?,?,?,?)""",
            (charge_id, uid, package, int(stars), datetime.now(timezone.utc).isoformat())
        )
        return cur.rowcount == 1

def top_players(limit=10):
    with db() as c:
        return [dict(r) for r in c.execute(
            "SELECT user_id,username,points,taps FROM players ORDER BY points DESC LIMIT ?",
            (int(limit),)
        ).fetchall()]
