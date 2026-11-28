"""SQLite: accounts, sessions, dataset registry (ownership) and the verified analytical fallback."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

import numpy as np
import pandas as pd

from .. import config

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS datasets (
  id TEXT PRIMARY KEY,
  owner_id INTEGER REFERENCES users(id) ON DELETE CASCADE,   -- NULL = shared read-only demo
  name TEXT NOT NULL,
  kind TEXT NOT NULL,                                          -- demo | upload
  status TEXT NOT NULL,                                        -- processing | ready | failed
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  row_count INTEGER NOT NULL DEFAULT 0,
  content_hash TEXT,
  meta TEXT,
  error TEXT,
  mongo_verified INTEGER NOT NULL DEFAULT 0,
  sqlite_verified INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_datasets_owner ON datasets(owner_id);
CREATE TABLE IF NOT EXISTS fb_reports (dataset_id TEXT PRIMARY KEY, report TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS processing_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, dataset_id TEXT NOT NULL, started_at TEXT, seconds REAL, status TEXT, detail TEXT
);
"""

BOOL_COLS = ["is_final", "shared_signal", "usage_observed"]


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    con = sqlite3.connect(config.SQLITE_PATH, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init() -> None:
    config.SQLITE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as con:
        con.executescript(SCHEMA)
        # tables for analytical fallback are created lazily by pandas.to_sql with indexes added after
        con.execute("DELETE FROM sessions WHERE expires_at < datetime('now')")


def _table_exists(con: sqlite3.Connection, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


# ---------------------------------------------------------------- fallback analytical storage
def write_fallback(dataset_id: str, periods: pd.DataFrame, billing: pd.DataFrame, tickets: pd.DataFrame,
                   quarantine: list[dict[str, Any]], report: dict[str, Any], owner_id: int | None) -> None:
    p = periods.copy()
    p["ticket_cats"] = p["ticket_cats"].map(lambda v: json.dumps(v) if isinstance(v, dict) else None)
    for c in BOOL_COLS:
        p[c] = p[c].astype(int)
    p.insert(0, "dataset_id", dataset_id)
    p.insert(1, "owner_id", -1 if owner_id is None else owner_id)
    b = billing.copy()
    b.insert(0, "dataset_id", dataset_id)
    b.insert(1, "owner_id", -1 if owner_id is None else owner_id)
    t = tickets.copy()
    t.insert(0, "dataset_id", dataset_id)
    t.insert(1, "owner_id", -1 if owner_id is None else owner_id)
    q = pd.DataFrame([{**{k: v for k, v in r.items() if k != "raw"}, "raw": json.dumps(r.get("raw", {}))} for r in quarantine],
                     columns=["table", "reason", "source_id", "detail", "suggestion", "raw"])
    q.insert(0, "dataset_id", dataset_id)
    q.insert(1, "owner_id", -1 if owner_id is None else owner_id)
    with connect() as con:
        for tbl, df in (("fb_periods", p), ("fb_billing", b), ("fb_tickets", t), ("fb_quarantine", q)):
            if _table_exists(con, tbl):
                con.execute(f"DELETE FROM {tbl} WHERE dataset_id=?", (dataset_id,))
            df.to_sql(tbl, con, if_exists="append", index=False, chunksize=20000)
        con.execute("CREATE INDEX IF NOT EXISTS ix_fbp_ds ON fb_periods(dataset_id)")
        con.execute("CREATE INDEX IF NOT EXISTS ix_fbp_cust ON fb_periods(dataset_id, customer_id)")
        con.execute("CREATE INDEX IF NOT EXISTS ix_fbb_cust ON fb_billing(dataset_id, customer_id)")
        con.execute("CREATE INDEX IF NOT EXISTS ix_fbt_cust ON fb_tickets(dataset_id, customer_id)")
        con.execute("CREATE INDEX IF NOT EXISTS ix_fbq_ds ON fb_quarantine(dataset_id)")
        con.execute("INSERT OR REPLACE INTO fb_reports(dataset_id, report) VALUES (?,?)", (dataset_id, json.dumps(report, default=str)))


def read_fallback_periods(dataset_id: str) -> pd.DataFrame:
    with connect() as con:
        if not _table_exists(con, "fb_periods"):
            return pd.DataFrame()
        df = pd.read_sql_query("SELECT * FROM fb_periods WHERE dataset_id=?", con, params=(dataset_id,))
    if df.empty:
        return df
    df = df.drop(columns=["dataset_id", "owner_id"])
    for c in BOOL_COLS:
        df[c] = df[c].astype(bool)
    df["ticket_cats"] = df["ticket_cats"].map(lambda v: json.loads(v) if isinstance(v, str) else None)
    return df


def read_fallback_table(table: str, dataset_id: str, where: str = "", params: tuple = ()) -> pd.DataFrame:
    with connect() as con:
        if not _table_exists(con, table):
            return pd.DataFrame()
        q = f"SELECT * FROM {table} WHERE dataset_id=?" + (f" AND {where}" if where else "")
        df = pd.read_sql_query(q, con, params=(dataset_id, *params))
    return df.drop(columns=[c for c in ("dataset_id", "owner_id") if c in df.columns])


def read_fallback_report(dataset_id: str) -> dict[str, Any] | None:
    with connect() as con:
        r = con.execute("SELECT report FROM fb_reports WHERE dataset_id=?", (dataset_id,)).fetchone()
    return json.loads(r["report"]) if r else None


def read_fallback_quarantine(dataset_id: str, page: int, size: int, reason: str | None, table: str | None) -> tuple[list[dict[str, Any]], int]:
    where, params = ["dataset_id=?"], [dataset_id]
    if reason:
        where.append("reason=?"); params.append(reason)
    if table:
        where.append("\"table\"=?"); params.append(table)
    with connect() as con:
        if not _table_exists(con, "fb_quarantine"):
            return [], 0
        total = con.execute(f"SELECT COUNT(*) c FROM fb_quarantine WHERE {' AND '.join(where)}", params).fetchone()["c"]
        rows = con.execute(f"SELECT \"table\",reason,source_id,detail,suggestion,raw FROM fb_quarantine WHERE {' AND '.join(where)} LIMIT ? OFFSET ?",
                           [*params, size, (page - 1) * size]).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["raw"] = json.loads(d["raw"]) if d.get("raw") else {}
        out.append(d)
    return out, int(total)


def delete_fallback(dataset_id: str) -> None:
    with connect() as con:
        for tbl in ("fb_periods", "fb_billing", "fb_tickets", "fb_quarantine"):
            if _table_exists(con, tbl):
                con.execute(f"DELETE FROM {tbl} WHERE dataset_id=?", (dataset_id,))
        con.execute("DELETE FROM fb_reports WHERE dataset_id=?", (dataset_id,))


def count_fallback(dataset_id: str) -> int:
    with connect() as con:
        if not _table_exists(con, "fb_periods"):
            return 0
        return int(con.execute("SELECT COUNT(*) c FROM fb_periods WHERE dataset_id=?", (dataset_id,)).fetchone()["c"])


# ---------------------------------------------------------------- dataset registry
def upsert_dataset(d: dict[str, Any]) -> None:
    with connect() as con:
        con.execute(
            """INSERT INTO datasets(id, owner_id, name, kind, status, row_count, content_hash, meta, error, mongo_verified, sqlite_verified)
               VALUES(:id,:owner_id,:name,:kind,:status,:row_count,:content_hash,:meta,:error,:mongo_verified,:sqlite_verified)
               ON CONFLICT(id) DO UPDATE SET name=excluded.name, status=excluded.status, row_count=excluded.row_count,
                 content_hash=excluded.content_hash, meta=excluded.meta, error=excluded.error,
                 mongo_verified=excluded.mongo_verified, sqlite_verified=excluded.sqlite_verified""",
            {"owner_id": None, "row_count": 0, "content_hash": None, "meta": None, "error": None, "mongo_verified": 0, "sqlite_verified": 0, **d,
             "meta": json.dumps(d.get("meta"), default=str) if d.get("meta") is not None else None},
        )


def _row(r: sqlite3.Row) -> dict[str, Any]:
    d = dict(r)
    d["meta"] = json.loads(d["meta"]) if d.get("meta") else {}
    return d


def get_dataset(dataset_id: str) -> dict[str, Any] | None:
    with connect() as con:
        r = con.execute("SELECT * FROM datasets WHERE id=?", (dataset_id,)).fetchone()
    return _row(r) if r else None


def list_datasets(owner_id: int | None) -> list[dict[str, Any]]:
    """Demo (owner NULL) plus the caller's own datasets. Never another user's."""
    with connect() as con:
        if owner_id is None:
            rows = con.execute("SELECT * FROM datasets WHERE owner_id IS NULL ORDER BY created_at").fetchall()
        else:
            rows = con.execute("SELECT * FROM datasets WHERE owner_id IS NULL OR owner_id=? ORDER BY (owner_id IS NULL) DESC, created_at DESC", (owner_id,)).fetchall()
    return [_row(r) for r in rows]


def delete_dataset(dataset_id: str, owner_id: int) -> bool:
    with connect() as con:
        cur = con.execute("DELETE FROM datasets WHERE id=? AND owner_id=?", (dataset_id, owner_id))
        return cur.rowcount > 0


def log_run(dataset_id: str, started_at: str, seconds: float, status: str, detail: str = "") -> None:
    with connect() as con:
        con.execute("INSERT INTO processing_runs(dataset_id, started_at, seconds, status, detail) VALUES (?,?,?,?,?)",
                    (dataset_id, started_at, seconds, status, detail[:2000]))
