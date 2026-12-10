import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DB = "doggame.sqlite3"

@contextmanager
def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS players(
          user_id INTEGER PRIMARY KEY, username TEXT,
          points INTEGER NOT NULL DEFAULT 0,
          energy INTEGER NOT NULL DEFAULT 500,
          last_energy TEXT, last_daily TEXT,
          taps INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS payments(
          charge_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL,
          package TEXT NOT NULL, stars INTEGER NOT NULL,
          created_at TEXT NOT NULL
        );
        """)

def player(uid, username=None):
    with db() as c:
        c.execute("""INSERT OR IGNORE INTO players(user_id,username,last_energy)
                     VALUES(?,?,?)""", (uid, username, datetime.now(timezone.utc).isoformat()))
        if username is not None:
            c.execute("UPDATE players SET username=? WHERE user_id=?", (username, uid))
        return dict(c.execute("SELECT * FROM players WHERE user_id=?", (uid,)).fetchone())

def add_points(uid, amount):
    with db() as c:
        c.execute("UPDATE players SET points=points+? WHERE user_id=?", (amount, uid))

def record_payment(charge_id, uid, package, stars):
    with db() as c:
        cur = c.execute("""INSERT OR IGNORE INTO payments
          (charge_id,user_id,package,stars,created_at) VALUES(?,?,?,?,?)""",
          (charge_id, uid, package, stars, datetime.now(timezone.utc).isoformat()))
        return cur.rowcount == 1

def top_players(limit=10):
    with db() as c:
        return [dict(x) for x in c.execute(
            "SELECT user_id,username,points,taps FROM players ORDER BY points DESC LIMIT ?",
            (limit,)).fetchall()]
