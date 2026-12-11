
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
            daily_points BIGINT NOT NULL DEFAULT 0,
            daily_points_date TEXT,
            energy INTEGER NOT NULL DEFAULT 500,
            last_energy DOUBLE PRECISION NOT NULL DEFAULT 0,
            last_daily TEXT,
            taps BIGINT NOT NULL DEFAULT 0
        )
        """)
        c.execute("ALTER TABLE players ADD COLUMN IF NOT EXISTS daily_points BIGINT NOT NULL DEFAULT 0")
        c.execute("ALTER TABLE players ADD COLUMN IF NOT EXISTS daily_points_date TEXT")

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
        c.execute("""
        CREATE TABLE IF NOT EXISTS daily_login (
            user_id BIGINT PRIMARY KEY,
            last_claim_date TEXT NOT NULL,
            streak_day INTEGER NOT NULL DEFAULT 0
        )
        """)

        c.execute("""
        CREATE TABLE IF NOT EXISTS referrals (
            referred_id BIGINT PRIMARY KEY,
            inviter_id BIGINT NOT NULL,
            qualified BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TEXT NOT NULL
        )
        """)

        c.execute("""
        CREATE TABLE IF NOT EXISTS mission_progress (
            user_id BIGINT NOT NULL,
            mission_date TEXT NOT NULL,
            mission_key TEXT NOT NULL,
            progress INTEGER NOT NULL DEFAULT 0,
            claimed BOOLEAN NOT NULL DEFAULT FALSE,
            PRIMARY KEY (user_id, mission_date, mission_key)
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
            """UPDATE players SET points=points+%s,
               daily_points=CASE WHEN daily_points_date=%s THEN daily_points+%s ELSE %s END,
               daily_points_date=%s WHERE user_id=%s""",
            (int(amount), datetime.now(timezone.utc).date().isoformat(), int(amount), int(amount), datetime.now(timezone.utc).date().isoformat(), uid)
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
    today = datetime.now(timezone.utc).date().isoformat()
    with db() as c:
        rows = c.execute("""
            SELECT user_id,username,daily_points AS points,taps
            FROM players
            WHERE daily_points_date=%s AND daily_points>0
            ORDER BY daily_points DESC
            LIMIT %s
        """, (today, int(limit))).fetchall()

        return [dict(r) for r in rows]


def record_energy_payment(charge_id, uid, package, stars, amount, max_energy=5000):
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


def increment_daily_missions(uid, amount=1):
    today = datetime.now(timezone.utc).date().isoformat()
    with db() as c:
        for key in ("tap100", "tap500"):
            c.execute("""
                INSERT INTO mission_progress(user_id, mission_date, mission_key, progress)
                VALUES(%s,%s,%s,%s)
                ON CONFLICT (user_id, mission_date, mission_key)
                DO UPDATE SET progress=mission_progress.progress + EXCLUDED.progress
            """, (uid, today, key, int(amount)))


def daily_missions(uid):
    today = datetime.now(timezone.utc).date().isoformat()
    with db() as c:
        rows = c.execute("""
            SELECT mission_key, progress, claimed
            FROM mission_progress
            WHERE user_id=%s AND mission_date=%s
        """, (uid, today)).fetchall()
    data = {r["mission_key"]: dict(r) for r in rows}
    result = []
    for key, title, target, reward in (
        ("tap100", "Good Pup", 100, 250),
        ("tap500", "Super Tapper", 500, 1500),
    ):
        item = data.get(key, {})
        result.append({
            "key": key, "title": title, "target": target, "reward": reward,
            "progress": min(target, int(item.get("progress", 0))),
            "claimed": bool(item.get("claimed", False))
        })
    return result


def claim_daily_mission(uid, mission_key):
    config = {"tap100": (100, 250), "tap500": (500, 1500)}
    if mission_key not in config:
        return "invalid"
    target, reward = config[mission_key]
    today = datetime.now(timezone.utc).date().isoformat()
    with db() as c:
        row = c.execute("""
            SELECT progress, claimed FROM mission_progress
            WHERE user_id=%s AND mission_date=%s AND mission_key=%s
            FOR UPDATE
        """, (uid, today, mission_key)).fetchone()
        if not row or int(row["progress"]) < target:
            return "incomplete"
        if row["claimed"]:
            return "claimed"
        c.execute("""
            UPDATE mission_progress SET claimed=TRUE
            WHERE user_id=%s AND mission_date=%s AND mission_key=%s
        """, (uid, today, mission_key))
        today = datetime.now(timezone.utc).date().isoformat()
        c.execute("""UPDATE players SET points=points+%s,
            daily_points=CASE WHEN daily_points_date=%s THEN daily_points+%s ELSE %s END,
            daily_points_date=%s WHERE user_id=%s""", (reward, today, reward, reward, today, uid))
    return reward


def buy_points_energy(uid, points_cost=500, energy_amount=500, max_energy=5000):
    with db() as c:
        cur = c.execute("""
            UPDATE players
            SET points=points-%s, energy=energy+%s
            WHERE user_id=%s AND points >= %s AND energy + %s <= %s
        """, (points_cost, energy_amount, uid, points_cost, energy_amount, max_energy))
        return cur.rowcount == 1


def register_referral(inviter_id, referred_id):
    """Attach a new referral once; self-referrals and duplicate claims are rejected."""
    if int(inviter_id) == int(referred_id):
        return False
    with db() as c:
        cur = c.execute("""
            INSERT INTO referrals(inviter_id, referred_id, qualified, created_at)
            VALUES(%s,%s,FALSE,%s)
            ON CONFLICT (referred_id) DO NOTHING
        """, (int(inviter_id), int(referred_id), datetime.now(timezone.utc).isoformat()))
        return cur.rowcount == 1


def qualify_referral(referred_id, tap_total):
    """Pay rewards once when the referred player reaches 100 lifetime taps."""
    if int(tap_total) < 100:
        return False
    with db() as c:
        row = c.execute("""
            SELECT inviter_id FROM referrals
            WHERE referred_id=%s AND qualified=FALSE
            FOR UPDATE
        """, (int(referred_id),)).fetchone()
        if not row:
            return False
        c.execute("UPDATE referrals SET qualified=TRUE WHERE referred_id=%s", (int(referred_id),))
        today = datetime.now(timezone.utc).date().isoformat()
        c.execute("""UPDATE players SET points=points+1000,
            daily_points=CASE WHEN daily_points_date=%s THEN daily_points+1000 ELSE 1000 END,
            daily_points_date=%s WHERE user_id=%s""", (today, today, int(row["inviter_id"])))
        c.execute("""UPDATE players SET points=points+500,
            daily_points=CASE WHEN daily_points_date=%s THEN daily_points+500 ELSE 500 END,
            daily_points_date=%s WHERE user_id=%s""", (today, today, int(referred_id)))
        return True


def referral_stats(uid):
    with db() as c:
        row = c.execute("""
            SELECT COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE qualified=TRUE) AS qualified
            FROM referrals WHERE inviter_id=%s
        """, (int(uid),)).fetchone()
        return {"total": int(row["total"]), "qualified": int(row["qualified"])}


DAILY_LOGIN_REWARDS = [100, 200, 300, 500, 700, 1000, 2000]


def daily_login_status(uid):
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("Asia/Manila")).date()
    today_s = today.isoformat()
    yesterday_s = (today - __import__("datetime").timedelta(days=1)).isoformat()
    with db() as c:
        row = c.execute(
            "SELECT last_claim_date, streak_day FROM daily_login WHERE user_id=%s",
            (int(uid),)
        ).fetchone()
    if not row:
        day, claimed = 1, False
    elif row["last_claim_date"] == today_s:
        day, claimed = int(row["streak_day"]), True
    elif row["last_claim_date"] == yesterday_s:
        day, claimed = (int(row["streak_day"]) % 7) + 1, False
    else:
        day, claimed = 1, False
    return {
        "day": day,
        "claimed": claimed,
        "reward": DAILY_LOGIN_REWARDS[day - 1],
        "rewards": DAILY_LOGIN_REWARDS
    }


def claim_daily_login(uid):
    from zoneinfo import ZoneInfo
    from datetime import timedelta
    today = datetime.now(ZoneInfo("Asia/Manila")).date()
    today_s = today.isoformat()
    yesterday_s = (today - timedelta(days=1)).isoformat()
    with db() as c:
        c.execute("""
            INSERT INTO daily_login(user_id, last_claim_date, streak_day)
            VALUES(%s, %s, 0)
            ON CONFLICT (user_id) DO NOTHING
        """, (int(uid), ""))
        row = c.execute("""
            SELECT last_claim_date, streak_day FROM daily_login
            WHERE user_id=%s FOR UPDATE
        """, (int(uid),)).fetchone()
        if row["last_claim_date"] == today_s:
            return {"ok": False, "error": "Today's login reward is already claimed."}
        if row["last_claim_date"] == yesterday_s:
            day = (int(row["streak_day"]) % 7) + 1
        else:
            day = 1
        reward = DAILY_LOGIN_REWARDS[day - 1]
        c.execute("""
            UPDATE daily_login SET last_claim_date=%s, streak_day=%s
            WHERE user_id=%s
        """, (today_s, day, int(uid)))
        c.execute("""UPDATE players SET points=points+%s,
            daily_points=CASE WHEN daily_points_date=%s THEN daily_points+%s ELSE %s END,
            daily_points_date=%s WHERE user_id=%s""",
            (reward, today_s, reward, reward, today_s, int(uid)))
    return {"ok": True, "day": day, "reward": reward}

def record_mystery_box_payment(charge_id, uid, stars=100, points=1000, energy=250, max_energy=5000):
    """Credit one guaranteed digital reward for a Telegram Stars box purchase, exactly once."""
    with db() as c:
        cur = c.execute("""
            INSERT INTO payments
            (charge_id,user_id,package,stars,created_at)
            VALUES(%s,%s,%s,%s,%s)
            ON CONFLICT (charge_id) DO NOTHING
        """, (
            charge_id, int(uid), "premium_surprise_box", int(stars),
            datetime.now(timezone.utc).isoformat()
        ))
        if cur.rowcount != 1:
            return False
        c.execute("""
            UPDATE players
            SET points=points+%s,
                daily_points=CASE WHEN daily_points_date=%s THEN daily_points+%s ELSE %s END,
                daily_points_date=%s,
                energy=LEAST(%s, energy+%s)
            WHERE user_id=%s
        """, (int(points), datetime.now(timezone.utc).date().isoformat(), int(points), int(points), datetime.now(timezone.utc).date().isoformat(), int(max_energy), int(energy), int(uid)))
        return True

def refresh_player_energy(uid, now, regen_seconds=30, max_energy=5000):
    """Apply energy regeneration under a row lock so concurrent requests cannot overwrite taps."""
    with db() as c:
        row = c.execute(
            "SELECT * FROM players WHERE user_id=%s FOR UPDATE", (int(uid),)
        ).fetchone()
        if not row:
            return None
        energy = int(row["energy"])
        last_energy = float(row["last_energy"])
        if energy >= int(max_energy):
            energy = int(max_energy)
            last_energy = float(now)
        else:
            elapsed = max(0, int((float(now) - last_energy) / int(regen_seconds)))
            energy = min(int(max_energy), energy + elapsed)
            last_energy += elapsed * int(regen_seconds)
        c.execute(
            "UPDATE players SET energy=%s, last_energy=%s WHERE user_id=%s",
            (energy, last_energy, int(uid))
        )
        updated = c.execute(
            "SELECT * FROM players WHERE user_id=%s", (int(uid),)
        ).fetchone()
        return dict(updated)


def tap_player(uid, now, regen_seconds=30, max_energy=5000):
    """Regenerate and consume one energy while atomically crediting one point and one tap."""
    with db() as c:
        row = c.execute(
            "SELECT * FROM players WHERE user_id=%s FOR UPDATE", (int(uid),)
        ).fetchone()
        if not row:
            return None
        energy = int(row["energy"])
        last_energy = float(row["last_energy"])
        if energy >= int(max_energy):
            energy = int(max_energy)
            last_energy = float(now)
        else:
            elapsed = max(0, int((float(now) - last_energy) / int(regen_seconds)))
            energy = min(int(max_energy), energy + elapsed)
            last_energy += elapsed * int(regen_seconds)
        if energy <= 0:
            c.execute(
                "UPDATE players SET energy=%s, last_energy=%s WHERE user_id=%s",
                (energy, last_energy, int(uid))
            )
            return None
        energy -= 1
        c.execute("""
            UPDATE players
            SET energy=%s, last_energy=%s, points=points+1,
                daily_points=CASE WHEN daily_points_date=%s THEN daily_points+1 ELSE 1 END,
                daily_points_date=%s, taps=taps+1
            WHERE user_id=%s
        """, (energy, last_energy, datetime.now(timezone.utc).date().isoformat(), datetime.now(timezone.utc).date().isoformat(), int(uid)))
        updated = c.execute(
            "SELECT * FROM players WHERE user_id=%s", (int(uid),)
        ).fetchone()
        return dict(updated)

