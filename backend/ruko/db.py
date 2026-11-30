"""SQLite storage. Stores ONLY transcripts, scores and payment states - never audio."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

from . import config
from .wallet import Payment

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
_path: Path | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  language TEXT DEFAULT 'hi', consent_at REAL, contact_name TEXT, contact_phone TEXT, contact_upi TEXT,
  unclear_streak INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS checks (
  id TEXT PRIMARY KEY, created_at REAL, source TEXT, status TEXT, transcript TEXT, language TEXT, languages TEXT,
  asr_conf REAL, asr_engine TEXT, clone REAL, clone_confident INTEGER, clone_method TEXT, scam REAL,
  rules_score REAL, llm_score REAL, signals TEXT, amount INTEGER, upi_id TEXT, payee TEXT, new_payee REAL,
  risk REAL, level TEXT, action TEXT, reasons TEXT, quality TEXT, audio_deleted INTEGER, timings TEXT
);
CREATE TABLE IF NOT EXISTS payments (id TEXT PRIMARY KEY, check_id TEXT, state TEXT, data TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL, payment_id TEXT, check_id TEXT, kind TEXT,
  to_name TEXT, to_phone TEXT, message TEXT, status TEXT
);
"""


def conn() -> sqlite3.Connection:
    global _conn, _path
    with _lock:
        p = Path(config.settings.db_path)
        if _conn is None or _path != p:
            p.parent.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(str(p), check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.executescript(SCHEMA)
            _conn.execute("INSERT OR IGNORE INTO profile (id, language) VALUES (1, 'hi')")
            _conn.commit()
            _path = p
        return _conn


def reset() -> None:
    with _lock:
        c = conn()
        for t in ("checks", "payments", "alerts"):
            c.execute(f"DELETE FROM {t}")
        c.execute("UPDATE profile SET unclear_streak = 0")
        c.commit()


def get_profile() -> dict:
    with _lock:
        return dict(conn().execute("SELECT * FROM profile WHERE id = 1").fetchone())


def update_profile(**fields) -> dict:
    allowed = {"language", "consent_at", "contact_name", "contact_phone", "contact_upi", "unclear_streak"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if fields:
        with _lock:
            sets = ", ".join(f"{k} = ?" for k in fields)
            conn().execute(f"UPDATE profile SET {sets} WHERE id = 1", list(fields.values()))
            conn().commit()
    return get_profile()


_JSON_COLS = {"signals", "reasons", "quality", "languages", "timings"}


def save_check(row: dict) -> None:
    data = {k: (json.dumps(v, ensure_ascii=False) if k in _JSON_COLS else v) for k, v in row.items()}
    with _lock:
        cols = ", ".join(data)
        q = ", ".join("?" for _ in data)
        conn().execute(f"INSERT OR REPLACE INTO checks ({cols}) VALUES ({q})", list(data.values()))
        conn().commit()


def _check_row(r: sqlite3.Row) -> dict:
    d = dict(r)
    for k in _JSON_COLS:
        if d.get(k):
            d[k] = json.loads(d[k])
    return d


def get_check(check_id: str) -> dict | None:
    with _lock:
        r = conn().execute("SELECT * FROM checks WHERE id = ?", (check_id,)).fetchone()
    return _check_row(r) if r else None


def list_checks(limit: int = 50) -> list[dict]:
    with _lock:
        rows = conn().execute("SELECT * FROM checks ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [_check_row(r) for r in rows]


def save_payment(p: Payment) -> None:
    with _lock:
        conn().execute("INSERT OR REPLACE INTO payments (id, check_id, state, data, updated_at) VALUES (?,?,?,?,?)",
                       (p.id, p.check_id, p.state, json.dumps(p.dict(), ensure_ascii=False), p.updated_at))
        conn().commit()


def get_payment(pid: str) -> Payment | None:
    with _lock:
        r = conn().execute("SELECT data FROM payments WHERE id = ?", (pid,)).fetchone()
    return Payment(**json.loads(r["data"])) if r else None


def mutate_payment(pid: str, fn) -> Payment:
    """Load → mutate → save under one lock so concurrent elder/family replies cannot last-write-wins."""
    with _lock:
        r = conn().execute("SELECT data FROM payments WHERE id = ?", (pid,)).fetchone()
        if r is None:
            raise KeyError(pid)
        p = Payment(**json.loads(r["data"]))
        fn(p)
        conn().execute("INSERT OR REPLACE INTO payments (id, check_id, state, data, updated_at) VALUES (?,?,?,?,?)",
                       (p.id, p.check_id, p.state, json.dumps(p.dict(), ensure_ascii=False), p.updated_at))
        conn().commit()
        return p


def list_payments(open_only: bool = False) -> list[Payment]:
    q = "SELECT data FROM payments"
    if open_only:
        q += " WHERE state NOT IN ('released','cancelled')"
    with _lock:
        rows = conn().execute(q + " ORDER BY updated_at DESC").fetchall()
    return [Payment(**json.loads(r["data"])) for r in rows]


def add_alert(kind: str, payment_id: str | None, check_id: str | None, to_name: str, to_phone: str, message: str,
              status: str = "sent") -> dict:
    with _lock:
        cur = conn().execute(
            "INSERT INTO alerts (created_at, payment_id, check_id, kind, to_name, to_phone, message, status) VALUES (?,?,?,?,?,?,?,?)",
            (time.time(), payment_id, check_id, kind, to_name, to_phone, message, status))
        conn().commit()
        return dict(conn().execute("SELECT * FROM alerts WHERE id = ?", (cur.lastrowid,)).fetchone())


def update_alerts(payment_id: str, status: str) -> None:
    with _lock:
        conn().execute("UPDATE alerts SET status = ? WHERE payment_id = ?", (status, payment_id))
        conn().commit()


def list_alerts(limit: int = 50) -> list[dict]:
    with _lock:
        rows = conn().execute("SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]
