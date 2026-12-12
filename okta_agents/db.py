"""SQLite store for agent runs and human feedback; the analytics page is computed from these tables."""
import json
import sqlite3
import time
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,
    number INTEGER,
    title TEXT,
    kind TEXT,
    started_at REAL NOT NULL,
    duration_ms INTEGER,
    status TEXT NOT NULL,          -- ok | error
    mode TEXT,                     -- llm | rules
    model TEXT,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    cost REAL DEFAULT 0,
    result TEXT,                   -- JSON
    error TEXT,
    posted INTEGER DEFAULT 0       -- 1 if written back to GitHub
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    verdict TEXT NOT NULL,         -- accept | reject
    note TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_agent ON runs(agent, started_at);
"""


@contextmanager
def conn():
    c = sqlite3.connect(config.DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init() -> None:
    with conn() as c:
        c.executescript(SCHEMA)


def record_run(**fields) -> int:
    if "result" in fields and not isinstance(fields["result"], str):
        fields["result"] = json.dumps(fields["result"])
    cols = ", ".join(fields)
    marks = ", ".join("?" for _ in fields)
    with conn() as c:
        cur = c.execute(f"INSERT INTO runs ({cols}) VALUES ({marks})", list(fields.values()))
        return cur.lastrowid


def mark_posted(run_id: int) -> None:
    with conn() as c:
        c.execute("UPDATE runs SET posted = 1 WHERE id = ?", (run_id,))


def get_run(run_id: int) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not row:
            return None
        fb = c.execute("SELECT verdict, note, created_at FROM feedback WHERE run_id = ? ORDER BY id DESC", (run_id,)).fetchall()
    return _row(row) | {"feedback": [dict(f) for f in fb]}


def list_runs(limit: int = 100, agent: str | None = None) -> list[dict]:
    q = "SELECT r.*, (SELECT verdict FROM feedback f WHERE f.run_id = r.id ORDER BY f.id DESC LIMIT 1) AS verdict FROM runs r"
    args: list = []
    if agent:
        q += " WHERE agent = ?"
        args.append(agent)
    q += " ORDER BY started_at DESC LIMIT ?"
    args.append(limit)
    with conn() as c:
        return [_row(r) for r in c.execute(q, args).fetchall()]


def add_feedback(run_id: int, verdict: str, note: str = "") -> None:
    with conn() as c:
        c.execute("INSERT INTO feedback (run_id, verdict, note, created_at) VALUES (?, ?, ?, ?)",
                  (run_id, verdict, note, time.time()))


def all_runs_since(ts: float) -> list[dict]:
    with conn() as c:
        rows = c.execute(
            "SELECT r.*, (SELECT verdict FROM feedback f WHERE f.run_id = r.id ORDER BY f.id DESC LIMIT 1) AS verdict "
            "FROM runs r WHERE started_at >= ? ORDER BY started_at", (ts,)).fetchall()
    return [_row(r) for r in rows]


def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    if d.get("result"):
        try:
            d["result"] = json.loads(d["result"])
        except ValueError:
            pass
    return d
