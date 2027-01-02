"""SQLite persistence for leaf-core: ledger, gates, audit, idempotency, kv."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import UTC, datetime

# One shared connection is used from FastAPI's worker threads, so *every*
# statement (reads included) is serialized behind this re-entrant lock.
# Endpoints that check-then-act (budget debit, gates, approvals) hold it for
# the whole request via `serialized()` so concurrent requests cannot interleave.
_LOCK = threading.RLock()
_CONN: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    loop TEXT NOT NULL,
    tokens INTEGER NOT NULL,
    day TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS gates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    loop TEXT NOT NULL,
    stage TEXT NOT NULL,
    decision TEXT NOT NULL,
    reason TEXT NOT NULL,
    gate_token TEXT UNIQUE,
    resolved INTEGER NOT NULL DEFAULT 0,
    approved INTEGER,
    approver TEXT
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    loop TEXT NOT NULL,
    event TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS idempotency (
    key TEXT PRIMARY KEY,
    response TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def utcnow() -> datetime:
    return datetime.now(UTC)


def day_str(now: datetime) -> str:
    return now.strftime("%Y-%m-%d")


def init(db_path: str | None = None) -> None:
    global _CONN
    path = db_path or os.environ.get("LEAF_DB_PATH", "/data/leaf.db")
    if path != ":memory:":
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
    with _LOCK:
        _CONN = sqlite3.connect(path, check_same_thread=False)
        _CONN.row_factory = sqlite3.Row
        with _CONN:
            _CONN.executescript(SCHEMA)


def serialized() -> threading.RLock:
    """Return the store lock, for holding across a multi-statement operation."""
    return _LOCK


def conn() -> sqlite3.Connection:
    if _CONN is None:
        init()
    if _CONN is None:
        raise RuntimeError("leaf-core store failed to initialise")
    return _CONN


def audit(loop: str, event: str, detail: dict) -> None:
    with _LOCK, conn() as c:
        c.execute(
            "INSERT INTO audit (ts, loop, event, detail) VALUES (?, ?, ?, ?)",
            (utcnow().isoformat(), loop, event, json.dumps(detail)),
        )


def list_audit(tail: int) -> list[dict]:
    with _LOCK:
        rows = conn().execute(
            "SELECT ts, loop, event, detail FROM audit ORDER BY id DESC LIMIT ?", (tail,)
        ).fetchall()
    return [
        {"ts": r["ts"], "loop": r["loop"], "event": r["event"], "detail": json.loads(r["detail"])}
        for r in reversed(rows)
    ]


def idem_get(key: str) -> dict | None:
    with _LOCK:
        row = conn().execute("SELECT response FROM idempotency WHERE key = ?", (key,)).fetchone()
    return json.loads(row["response"]) if row else None


def idem_set(key: str, response: dict) -> None:
    with _LOCK, conn() as c:
        c.execute(
            "INSERT OR IGNORE INTO idempotency (key, response) VALUES (?, ?)",
            (key, json.dumps(response)),
        )


def spent_today(now: datetime) -> int:
    with _LOCK:
        row = conn().execute(
            "SELECT COALESCE(SUM(tokens), 0) AS s FROM ledger WHERE day = ?", (day_str(now),)
        ).fetchone()
    return int(row["s"])


def insert_debit(loop: str, tokens: int, key: str, now: datetime) -> None:
    with _LOCK, conn() as c:
        c.execute(
            "INSERT INTO ledger (ts, loop, tokens, day, idempotency_key) VALUES (?, ?, ?, ?, ?)",
            (now.isoformat(), loop, tokens, day_str(now), key),
        )


def kv_get(key: str) -> str | None:
    with _LOCK:
        row = conn().execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def kv_set(key: str, value: str) -> None:
    with _LOCK, conn() as c:
        c.execute("INSERT OR REPLACE INTO kv (key, value) VALUES (?, ?)", (key, value))


def kv_del(key: str) -> None:
    with _LOCK, conn() as c:
        c.execute("DELETE FROM kv WHERE key = ?", (key,))


def create_gate(loop: str, stage: str, decision: str, reason: str, gate_token: str) -> None:
    with _LOCK, conn() as c:
        c.execute(
            "INSERT INTO gates (ts, loop, stage, decision, reason, gate_token) VALUES (?, ?, ?, ?, ?, ?)",
            (utcnow().isoformat(), loop, stage, decision, reason, gate_token),
        )


def get_gate(gate_token: str) -> dict | None:
    with _LOCK:
        row = conn().execute("SELECT * FROM gates WHERE gate_token = ?", (gate_token,)).fetchone()
    return dict(row) if row else None


def resolve_gate(gate_token: str, approved: bool, approver: str) -> None:
    with _LOCK, conn() as c:
        c.execute(
            "UPDATE gates SET resolved = 1, approved = ?, approver = ? WHERE gate_token = ?",
            (1 if approved else 0, approver, gate_token),
        )


def pending_gates() -> list[dict]:
    with _LOCK:
        rows = conn().execute(
            "SELECT gate_token, loop, stage, ts FROM gates WHERE resolved = 0 ORDER BY id"
        ).fetchall()
    return [dict(r) for r in rows]


def cooldowns(now: datetime) -> dict[str, str]:
    with _LOCK:
        rows = conn().execute("SELECT key, value FROM kv WHERE key LIKE 'cooldown:%'").fetchall()
    active = {}
    for r in rows:
        until = datetime.fromisoformat(r["value"])
        if until > now:
            active[r["key"].split(":", 1)[1]] = r["value"]
    return active
