
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

import psycopg
from psycopg.rows import dict_row

DATABASE_URL = os.getenv("DATABASE_URL")
DB_PATH = "doggame.sqlite3"


@contextmanager
def db():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is missing in environment variables")

    with psycopg.connect(
        DATABASE_URL,
        row_factory=dict_row,
        connect_timeout=15
    ) as con:
        yield con


def init_db():
    with db() as c:
        c.execute("""
        CREATE TABLE IF NOT EXISTS players (
            user_id BIGINT PRIMARY KEY,
            username TEXT,
            points BIGINT NOT NULL DEFAULT 0,
            energy INTEGER NOT NULL DEFAULT 500,
            last_energy DOUBLE PRECISION NOT NULL DEFAULT 0,
            last_daily TEXT,
            taps BIGINT NOT NULL DEFAULT 0
        )
        """)

        c.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            charge_id TEXT PRIMARY KEY,
            user_id BIGINT NOT NULL,
            package TEXT NOT NULL,
            stars INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )
        """)
        c.execute("""
        CREATE TABLE IF NOT EXISTS skin_ownership (
            user_id BIGINT NOT NULL,
            skin_key TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (user_id, skin_key)
        )
        """)
        c.execute("""
        CREATE TABLE IF NOT EXISTS equipped_skins (
            user_id BIGINT PRIMARY KEY,
            skin_key TEXT NOT NULL
        )
        """)

    migrate_sqlite()


def migrate_sqlite():
    if not os.path.exists(DB_PATH):
        return

    try:
        old = sqlite3.connect(DB_PATH)
        old.row_factory = sqlite3.Row

        players = old.execute("SELECT * FROM players").fetchall()
        payments = old.execute("SELECT * FROM payments").fetchall()

        with db() as c:
            for p in players:
                c.execute("""
                    INSERT INTO players
                    (user_id, username, points, energy,
                     last_energy, last_daily, taps)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (user_id) DO NOTHING
                """, (
                    p["user_id"], p["username"], p["points"],
                    p["energy"], p["last_energy"],
                    p["last_daily"], p["taps"]
                ))

            for p in payments:
                c.execute("""
                    INSERT INTO payments
                    (charge_id,user_id,package,stars,created_at)
                    VALUES (%s,%s,%s,%s,%s)
                    ON CONFLICT (charge_id) DO NOTHING
                """, (
                    p["charge_id"], p["user_id"],
                    p["package"], p["stars"], p["created_at"]
                ))

        old.close()
        print("SQLite migration completed.")

    except Exception as e:
        print("SQLite migration error:", e)


def player(uid, username=None):
    now = datetime.now(timezone.utc).timestamp()

    with db() as c:
        c.execute("""
            INSERT INTO players(user_id, username, last_energy)
            VALUES(%s,%s,%s)
            ON CONFLICT (user_id) DO NOTHING
        """, (uid, username, now))

        if username is not None:
            c.execute(
                "UPDATE players SET username=%s WHERE user_id=%s",
                (username, uid)
            )

        row = c.execute(
            "SELECT * FROM players WHERE user_id=%s",
            (uid,)
        ).fetchone()

        return dict(row)


def update_player(uid, **fields):
    allowed = {
        "points", "energy", "last_energy",
        "last_daily", "taps", "username"
    }

    fields = {k: v for k, v in fields.items() if k in allowed}

    if not fields:
        return

    cols = ", ".join(f"{k}=%s" for k in fields)

    with db() as c:
        c.execute(
            f"UPDATE players SET {cols} WHERE user_id=%s",
            (*fields.values(), uid)
        )


def add_points(uid, amount):
    with db() as c:
        c.execute(
            "UPDATE players SET points=points+%s WHERE user_id=%s",
            (int(amount), uid)
        )


def record_payment(charge_id, uid, package, stars):
    with db() as c:
        cur = c.execute("""
            INSERT INTO payments
            (charge_id,user_id,package,stars,created_at)
            VALUES(%s,%s,%s,%s,%s)
            ON CONFLICT (charge_id) DO NOTHING
        """, (
            charge_id,
            uid,
            package,
            int(stars),
            datetime.now(timezone.utc).isoformat()
        ))

        return cur.rowcount == 1


def record_skin_payment(charge_id, uid, skin_key, stars):
    now = datetime.now(timezone.utc).isoformat()
    with db() as c:
        cur = c.execute("""
            INSERT INTO payments
            (charge_id,user_id,package,stars,created_at)
            VALUES(%s,%s,%s,%s,%s)
            ON CONFLICT (charge_id) DO NOTHING
        """, (charge_id, uid, "skin:" + skin_key, int(stars), now))
        if cur.rowcount == 1:
            c.execute("""
                INSERT INTO skin_ownership(user_id, skin_key, created_at)
                VALUES(%s,%s,%s)
                ON CONFLICT (user_id, skin_key) DO NOTHING
            """, (uid, skin_key, now))
            return True
        return False


def owned_skins(uid):
    with db() as c:
        rows = c.execute(
            "SELECT skin_key FROM skin_ownership WHERE user_id=%s ORDER BY created_at",
            (uid,)
        ).fetchall()
        equipped = c.execute(
            "SELECT skin_key FROM equipped_skins WHERE user_id=%s",
            (uid,)
        ).fetchone()
        return [r["skin_key"] for r in rows], (equipped["skin_key"] if equipped else "original")


def equip_owned_skin(uid, skin_key):
    with db() as c:
        if skin_key == "original":
            c.execute("DELETE FROM equipped_skins WHERE user_id=%s", (uid,))
            return True
        row = c.execute(
            "SELECT 1 FROM skin_ownership WHERE user_id=%s AND skin_key=%s",
            (uid, skin_key)
        ).fetchone()
        if not row:
            return False
        c.execute("""
            INSERT INTO equipped_skins(user_id, skin_key) VALUES(%s,%s)
            ON CONFLICT (user_id) DO UPDATE SET skin_key=EXCLUDED.skin_key
        """, (uid, skin_key))
        return True


def top_players(limit=10):
    with db() as c:
        rows = c.execute("""
            SELECT user_id,username,points,taps
            FROM players
            ORDER BY points DESC
            LIMIT %s
        """, (int(limit),)).fetchall()

        return [dict(r) for r in rows]


def record_energy_payment(charge_id, uid, package, stars, amount, max_energy=2000):
    """Record a Telegram Stars energy purchase and credit it exactly once."""
    with db() as c:
        cur = c.execute("""
            INSERT INTO payments
            (charge_id,user_id,package,stars,created_at)
            VALUES(%s,%s,%s,%s,%s)
            ON CONFLICT (charge_id) DO NOTHING
        """, (
            charge_id, uid, "energy:" + package, int(stars),
            datetime.now(timezone.utc).isoformat()
        ))
        if cur.rowcount != 1:
            return False
        c.execute("""
            UPDATE players
            SET energy=LEAST(%s, energy + %s)
            WHERE user_id=%s
        """, (int(max_energy), int(amount), uid))
        return True
