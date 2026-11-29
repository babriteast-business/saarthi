"""SAARTHI's memory and family accounts.

Uses Neon Postgres when DATABASE_URL is set (Render), otherwise a local SQLite file (your PC),
so the same code runs in both places. Kept deliberately small and boring.

What is stored, and nothing more (DPDP: collect only what a feature needs):
- users: name, role (owner/family), a scrypt hash of the PIN
- sessions: a hash of each login token, with an expiry
- notes: what you asked SAARTHI to remember
- messages: the last 40 lines of conversation per person
- kavach: risk level, scam type and one-line verdict per check (never the message itself)
- push: browser push addresses for alerts
- settings: server keys such as the push key pair
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
PG = DATABASE_URL.startswith(("postgres://", "postgresql://"))
SQLITE_PATH = Path(os.getenv("SQLITE_PATH", Path(__file__).resolve().parent / "saarthi.db"))
SESSION_DAYS = 90
_lock = threading.Lock()

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS users (
        id {pk}, name TEXT NOT NULL UNIQUE, role TEXT NOT NULL, pin_hash TEXT, created BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS sessions (
        token_hash TEXT PRIMARY KEY, user_id BIGINT NOT NULL, created BIGINT NOT NULL, expires BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS notes (
        id {pk}, user_id BIGINT NOT NULL, text TEXT NOT NULL, created BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS messages (
        id {pk}, user_id BIGINT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS kavach (
        id {pk}, user_id BIGINT NOT NULL, risk TEXT NOT NULL, scam_type TEXT, headline TEXT,
        created BIGINT NOT NULL, seen INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS push (
        endpoint TEXT PRIMARY KEY, user_id BIGINT NOT NULL, sub TEXT NOT NULL, created BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT NOT NULL)""",
    # Kaagaz (bills, renewals) and Vachan (promises): one line per item, never the email itself
    """CREATE TABLE IF NOT EXISTS life (
        id {pk}, user_id BIGINT NOT NULL, msg_id TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
        amount TEXT, due TEXT, who TEXT, status TEXT NOT NULL DEFAULT 'open', created BIGINT NOT NULL)""",
    # SAARTHI Ghar: medicine times and whether each dose was taken (yes/no only)
    """CREATE TABLE IF NOT EXISTS care_meds (
        id {pk}, user_id BIGINT NOT NULL, label TEXT NOT NULL, at TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
        created BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS care_log (
        id {pk}, user_id BIGINT NOT NULL, med_id BIGINT NOT NULL, day TEXT NOT NULL, status TEXT NOT NULL,
        token TEXT NOT NULL, sent_at BIGINT NOT NULL, nudged INTEGER NOT NULL DEFAULT 0, answered_at BIGINT)""",
    # RAASTA: one row per trip; position is only the latest point, wiped when the trip ends
    """CREATE TABLE IF NOT EXISTS trips (
        id TEXT PRIMARY KEY, user_id BIGINT NOT NULL, dest TEXT NOT NULL, dest_lat DOUBLE PRECISION, dest_lng DOUBLE PRECISION,
        mode TEXT, distance BIGINT, eta BIGINT, status TEXT NOT NULL, started BIGINT, updated BIGINT, moved_at BIGINT,
        lat DOUBLE PRECISION, lng DOUBLE PRECISION, speed DOUBLE PRECISION, remaining BIGINT, flags TEXT)""",
    """CREATE TABLE IF NOT EXISTS life_seen (msg_id TEXT PRIMARY KEY, user_id BIGINT NOT NULL, created BIGINT NOT NULL)""",
]


_pool = None


def _get_pool():
    """A few warm connections to Neon; each is re-checked before use because Neon sleeps when idle."""
    global _pool
    if _pool is None:
        from psycopg_pool import ConnectionPool
        _pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=4, open=True, timeout=20,
                               check=ConnectionPool.check_connection,
                               kwargs={"autocommit": True, "connect_timeout": 15})
    return _pool


@contextmanager
def conn():
    if PG:
        with _get_pool().connection() as c:
            yield c
        return
    with _lock:
        c = sqlite3.connect(SQLITE_PATH, timeout=10)
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()


def q(sql: str, args: tuple = (), one: bool = False, fetch: bool = True):
    """Run one statement. Write SQL with '?' placeholders; converted for Postgres."""
    if PG:
        sql = sql.replace("?", "%s")
    with conn() as c:
        cur = c.cursor()
        cur.execute(sql, args)
        if not fetch or cur.description is None:
            return None
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]
        out = [dict(zip(cols, r)) for r in rows]
        return (out[0] if out else None) if one else out


def init() -> None:
    pk = "BIGSERIAL PRIMARY KEY" if PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
    for stmt in SCHEMA:
        q(stmt.format(pk=pk), fetch=False)
    q("CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_id, id)", fetch=False)
    q("CREATE INDEX IF NOT EXISTS idx_notes_user ON notes(user_id, id)", fetch=False)


def now() -> int:
    return int(time.time())


# ------------------------------------------------------------------ PINs and sessions

def hash_pin(pin: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def check_pin(pin: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    _, salt, h = stored.split("$")
    test = hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(test.hex(), h)


def _th(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    q("INSERT INTO sessions (token_hash, user_id, created, expires) VALUES (?, ?, ?, ?)",
      (_th(token), user_id, now(), now() + SESSION_DAYS * 86400), fetch=False)
    return token


def user_for_token(token: str | None) -> dict | None:
    if not token:
        return None
    row = q("""SELECT u.id, u.name, u.role FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = ? AND s.expires > ?""", (_th(token), now()), one=True)
    return row


def end_session(token: str) -> None:
    q("DELETE FROM sessions WHERE token_hash = ?", (_th(token),), fetch=False)


# ------------------------------------------------------------------ users

def owner(name: str) -> dict:
    """The owner logs in with SAARTHI_PASSCODE; create the account the first time."""
    row = q("SELECT id, name, role FROM users WHERE role = 'owner'", one=True)
    if row:
        return row
    q("INSERT INTO users (name, role, pin_hash, created) VALUES (?, 'owner', NULL, ?)", (name, now()), fetch=False)
    return q("SELECT id, name, role FROM users WHERE role = 'owner'", one=True)


def family() -> list[dict]:
    return q("SELECT id, name, created FROM users WHERE role = 'family' ORDER BY name")


def add_family(name: str, pin: str) -> dict:
    if q("SELECT id FROM users WHERE lower(name) = lower(?)", (name,), one=True):
        raise ValueError(f"{name} is already added")
    q("INSERT INTO users (name, role, pin_hash, created) VALUES (?, 'family', ?, ?)", (name, hash_pin(pin), now()), fetch=False)
    return q("SELECT id, name FROM users WHERE name = ?", (name,), one=True)


def remove_family(uid: int) -> None:
    for t in ("sessions", "notes", "messages", "kavach", "push"):
        q(f"DELETE FROM {t} WHERE user_id = ?", (uid,), fetch=False)
    q("DELETE FROM users WHERE id = ? AND role = 'family'", (uid,), fetch=False)


def family_login(name: str, pin: str) -> dict | None:
    row = q("SELECT id, name, role, pin_hash FROM users WHERE lower(name) = lower(?) AND role = 'family'", (name.strip(),), one=True)
    if row and check_pin(pin, row["pin_hash"]):
        return {"id": row["id"], "name": row["name"], "role": row["role"]}
    return None


# ------------------------------------------------------------------ memory

def notes(uid: int) -> list[dict]:
    return q("SELECT id, text, created FROM notes WHERE user_id = ? ORDER BY id", (uid,))


def add_note(uid: int, text: str) -> None:
    q("INSERT INTO notes (user_id, text, created) VALUES (?, ?, ?)", (uid, text[:300], now()), fetch=False)


def delete_note(uid: int, nid: int) -> None:
    q("DELETE FROM notes WHERE id = ? AND user_id = ?", (nid, uid), fetch=False)


def history(uid: int, limit: int = 20) -> list[dict]:
    rows = q("SELECT role, content FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?", (uid, limit))
    return list(reversed(rows))


def add_message(uid: int, role: str, content: str) -> None:
    q("INSERT INTO messages (user_id, role, content, created) VALUES (?, ?, ?, ?)", (uid, role, content[:6000], now()), fetch=False)
    # keep the last 40 lines per person
    q("""DELETE FROM messages WHERE user_id = ? AND id NOT IN
         (SELECT id FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT 40)""", (uid, uid), fetch=False)


def clear_history(uid: int) -> None:
    q("DELETE FROM messages WHERE user_id = ?", (uid,), fetch=False)


# ------------------------------------------------------------------ Kavach log and alerts

def log_kavach(uid: int, risk: str, scam_type: str, headline: str) -> None:
    q("INSERT INTO kavach (user_id, risk, scam_type, headline, created) VALUES (?, ?, ?, ?, ?)",
      (uid, risk, (scam_type or "")[:80], (headline or "")[:240], now()), fetch=False)


def family_alerts(unseen_only: bool = True) -> list[dict]:
    sql = """SELECT k.id, u.name, k.risk, k.scam_type, k.headline, k.created, k.seen FROM kavach k
             JOIN users u ON u.id = k.user_id WHERE u.role = 'family' AND k.risk IN ('high', 'suspicious')"""
    if unseen_only:
        sql += " AND k.seen = 0"
    return q(sql + " ORDER BY k.id DESC LIMIT 30")


def mark_seen(ids: list[int]) -> None:
    for i in ids[:50]:
        q("UPDATE kavach SET seen = 1 WHERE id = ?", (i,), fetch=False)


# ------------------------------------------------------------------ push subscriptions and settings

def save_push(uid: int, endpoint: str, sub_json: str) -> None:
    q("DELETE FROM push WHERE endpoint = ?", (endpoint,), fetch=False)
    q("INSERT INTO push (endpoint, user_id, sub, created) VALUES (?, ?, ?, ?)", (endpoint, uid, sub_json, now()), fetch=False)


def push_targets(role: str = "owner") -> list[dict]:
    return q("SELECT p.endpoint, p.sub FROM push p JOIN users u ON u.id = p.user_id WHERE u.role = ?", (role,))


def push_for_user(uid: int) -> list[dict]:
    return q("SELECT endpoint, sub FROM push WHERE user_id = ?", (uid,))


def drop_push(endpoint: str) -> None:
    q("DELETE FROM push WHERE endpoint = ?", (endpoint,), fetch=False)


def setting(k: str) -> str | None:
    row = q("SELECT v FROM settings WHERE k = ?", (k,), one=True)
    return row["v"] if row else None


def set_setting(k: str, v: str) -> None:
    q("DELETE FROM settings WHERE k = ?", (k,), fetch=False)
    q("INSERT INTO settings (k, v) VALUES (?, ?)", (k, v), fetch=False)


# ------------------------------------------------------------------ Kaagaz + Vachan

def seen_ids(uid: int, ids: list[str]) -> set[str]:
    if not ids:
        return set()
    marks = ",".join("?" * len(ids))
    rows = q(f"SELECT msg_id FROM life_seen WHERE user_id = ? AND msg_id IN ({marks})", (uid, *ids))
    return {r["msg_id"] for r in rows}


def mark_scanned(uid: int, ids: list[str]) -> None:
    for i in ids:
        q("DELETE FROM life_seen WHERE msg_id = ?", (i,), fetch=False)
        q("INSERT INTO life_seen (msg_id, user_id, created) VALUES (?, ?, ?)", (i, uid, now()), fetch=False)


def add_life(uid: int, it: dict) -> bool:
    dup = q("SELECT id FROM life WHERE user_id = ? AND lower(title) = lower(?) AND coalesce(due, '') = coalesce(?, '')",
            (uid, it["title"], it.get("due")), one=True)
    if dup:
        return False
    q("""INSERT INTO life (user_id, msg_id, kind, title, amount, due, who, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
      (uid, it["msg_id"], it["kind"], it["title"][:160], (it.get("amount") or None), it.get("due"), (it.get("who") or None), now()),
      fetch=False)
    return True


def life(uid: int, status: str = "open") -> list[dict]:
    return q("""SELECT id, msg_id, kind, title, amount, due, who, status FROM life WHERE user_id = ? AND status = ?
                ORDER BY CASE WHEN due IS NULL THEN 1 ELSE 0 END, due, id""", (uid, status))


def set_life(uid: int, lid: int, status: str) -> None:
    q("UPDATE life SET status = ? WHERE id = ? AND user_id = ?", (status, lid, uid), fetch=False)


def get_life(uid: int, lid: int) -> dict | None:
    return q("SELECT * FROM life WHERE id = ? AND user_id = ?", (lid, uid), one=True)


# ------------------------------------------------------------------ SAARTHI Ghar: per-person settings and care

def uset(uid: int, key: str, value: str | None) -> None:
    k = f"u{uid}:{key}"
    if value is None:
        q("DELETE FROM settings WHERE k = ?", (k,), fetch=False)
    else:
        set_setting(k, value)


def uget(uid: int, key: str) -> str | None:
    return setting(f"u{uid}:{key}")


def meds(uid: int | None = None) -> list[dict]:
    if uid is None:
        return q("SELECT m.id, m.user_id, m.label, m.at, u.name FROM care_meds m JOIN users u ON u.id = m.user_id WHERE m.active = 1 ORDER BY m.at")
    return q("SELECT id, user_id, label, at FROM care_meds WHERE user_id = ? AND active = 1 ORDER BY at", (uid,))


def add_med(uid: int, label: str, at: str) -> None:
    q("INSERT INTO care_meds (user_id, label, at, created) VALUES (?, ?, ?, ?)", (uid, label[:60], at, now()), fetch=False)


def remove_med(mid: int) -> None:
    q("UPDATE care_meds SET active = 0 WHERE id = ?", (mid,), fetch=False)


def dose(med_id: int, day: str) -> dict | None:
    return q("SELECT * FROM care_log WHERE med_id = ? AND day = ?", (med_id, day), one=True)


def new_dose(uid: int, med_id: int, day: str, token: str, status: str = "sent") -> None:
    q("INSERT INTO care_log (user_id, med_id, day, status, token, sent_at) VALUES (?, ?, ?, ?, ?, ?)",
      (uid, med_id, day, status, token, now()), fetch=False)


def open_doses() -> list[dict]:
    return q("""SELECT l.*, m.label, u.name FROM care_log l JOIN care_meds m ON m.id = l.med_id JOIN users u ON u.id = l.user_id
                WHERE l.status = 'sent'""")


def set_dose(lid: int, status: str, nudged: int | None = None, sent_at: int | None = None) -> None:
    q("UPDATE care_log SET status = ?, answered_at = ? WHERE id = ?", (status, now() if status != "sent" else None, lid), fetch=False)
    if nudged is not None:
        q("UPDATE care_log SET nudged = ? WHERE id = ?", (nudged, lid), fetch=False)
    if sent_at is not None:
        q("UPDATE care_log SET sent_at = ? WHERE id = ?", (sent_at, lid), fetch=False)


def dose_by_token(token: str) -> dict | None:
    return q("SELECT l.*, m.label FROM care_log l JOIN care_meds m ON m.id = l.med_id WHERE l.token = ?", (token,), one=True)


def last_doses(med_id: int, n: int = 2) -> list[dict]:
    return q("SELECT status, day FROM care_log WHERE med_id = ? ORDER BY day DESC, id DESC LIMIT ?", (med_id, n))


def care_log(uid: int | None, since_day: str) -> list[dict]:
    sql = """SELECT l.id, l.user_id, u.name, m.label, m.at, l.day, l.status FROM care_log l JOIN care_meds m ON m.id = l.med_id
             JOIN users u ON u.id = l.user_id WHERE l.day >= ?"""
    args: tuple = (since_day,)
    if uid is not None:
        sql += " AND l.user_id = ?"
        args += (uid,)
    return q(sql + " ORDER BY l.day, m.at", args)
