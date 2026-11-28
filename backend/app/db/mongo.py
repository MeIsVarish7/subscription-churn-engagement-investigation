"""MongoDB: primary analytical store. Writes ONLY to collections prefixed `subscope_`.
Source collections are read-only from this application's point of view (no drop/delete/update on them)."""
from __future__ import annotations

import threading
import time
from typing import Any

import numpy as np
import pandas as pd

from .. import config

_lock = threading.Lock()
_client: Any = None
_health: dict[str, Any] = {"ok": False, "checked": 0.0, "error": "not configured"}
_override_db: Any = None  # tests may inject a mongomock database


def collection_names() -> dict[str, str]:
    p = config.MONGO_PREFIX
    return {
        "datasets": f"{p}datasets",
        "periods": f"{p}customer_periods",
        "billing": f"{p}billing_records",
        "tickets": f"{p}tickets",
        "quarantine": f"{p}quarantine",
        "reports": f"{p}quality_reports",
        "risk": f"{p}risk_reviews",
        "runs": f"{p}processing_runs",
    }


def configured() -> bool:
    return _override_db is not None or bool(config.MONGODB_URI and config.MONGODB_DATABASE)


def set_test_db(db: Any) -> None:
    global _override_db
    _override_db = db
    _health.update({"ok": db is not None, "checked": 0.0, "error": "" if db is not None else "not configured"})


def db() -> Any:
    """Return the database handle, or raise if unreachable."""
    global _client
    if _override_db is not None:
        return _override_db
    if not configured():
        raise RuntimeError("MongoDB is not configured (set MONGODB_URI and MONGODB_DATABASE).")
    with _lock:
        if _client is None:
            from pymongo import MongoClient
            _client = MongoClient(config.MONGODB_URI, serverSelectionTimeoutMS=config.MONGO_TIMEOUT_MS,
                                  connectTimeoutMS=config.MONGO_TIMEOUT_MS, retryWrites=True, appname="Subscope")
    return _client[config.MONGODB_DATABASE]


def ping(force: bool = False) -> dict[str, Any]:
    """Cached health check (10 s) so every request doesn't pay a round-trip."""
    now = time.time()
    if not configured():
        return {"ok": False, "configured": False, "error": "MongoDB is not configured."}
    if not force and now - _health["checked"] < 10:
        return {**_health, "configured": True}
    try:
        d = db()
        if _override_db is None:
            d.client.admin.command("ping")
        _health.update({"ok": True, "checked": now, "error": ""})
    except Exception as e:  # noqa: BLE001
        _health.update({"ok": False, "checked": now, "error": f"{type(e).__name__}: {str(e)[:200]}"})
    return {**_health, "configured": True}


def ensure_indexes() -> None:
    d, n = db(), collection_names()
    d[n["periods"]].create_index([("dataset_id", 1), ("customer_id", 1)])
    d[n["periods"]].create_index([("dataset_id", 1), ("period_key", 1)], unique=True)
    d[n["periods"]].create_index([("dataset_id", 1), ("outcome", 1), ("risk_group", 1)])
    d[n["billing"]].create_index([("dataset_id", 1), ("customer_id", 1)])
    d[n["tickets"]].create_index([("dataset_id", 1), ("customer_id", 1)])
    d[n["quarantine"]].create_index([("dataset_id", 1), ("reason", 1)])
    d[n["reports"]].create_index([("dataset_id", 1)], unique=True)
    d[n["risk"]].create_index([("dataset_id", 1), ("risk_group", 1)])
    d[n["datasets"]].create_index([("dataset_id", 1)], unique=True)
    d[n["runs"]].create_index([("dataset_id", 1), ("started_at", -1)])


def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
    """DataFrame -> documents. Null numbers are omitted (absence == unknown, never silently 0)."""
    out = []
    cols = list(df.columns)
    for row in df.itertuples(index=False, name=None):
        doc = {}
        for c, v in zip(cols, row):
            if v is None or (isinstance(v, float) and np.isnan(v)):
                continue
            if isinstance(v, (np.integer,)):
                v = int(v)
            elif isinstance(v, (np.floating,)):
                v = float(v)
            elif isinstance(v, (np.bool_,)):
                v = bool(v)
            doc[c] = v
        out.append(doc)
    return out


def _insert(coll: Any, docs: list[dict[str, Any]], batch: int = 5000) -> None:
    for i in range(0, len(docs), batch):
        coll.insert_many(docs[i:i + batch], ordered=False)


def write_dataset(dataset_id: str, owner_id: int | None, periods: pd.DataFrame, billing: pd.DataFrame, tickets: pd.DataFrame,
                  quarantine: list[dict[str, Any]], report: dict[str, Any], meta: dict[str, Any], risk_queue: pd.DataFrame) -> None:
    """Idempotent: removes this dataset's previous analytical documents first, then re-inserts.
    The datasets document is written last, with status=ready, so readers never see a half-written dataset as ready."""
    d, n = db(), collection_names()
    ensure_indexes()
    owner = -1 if owner_id is None else owner_id
    d[n["datasets"]].update_one({"dataset_id": dataset_id}, {"$set": {"dataset_id": dataset_id, "owner_id": owner, "status": "writing"}}, upsert=True)
    for k in ("periods", "billing", "tickets", "quarantine", "reports", "risk"):
        d[n[k]].delete_many({"dataset_id": dataset_id})
    stamp = {"dataset_id": dataset_id, "owner_id": owner}
    _insert(d[n["periods"]], [{**stamp, **r} for r in _records(periods)])
    if len(billing):
        _insert(d[n["billing"]], [{**stamp, **r} for r in _records(billing)])
    if len(tickets):
        _insert(d[n["tickets"]], [{**stamp, **r} for r in _records(tickets)])
    if quarantine:
        _insert(d[n["quarantine"]], [{**stamp, **r} for r in quarantine])
    d[n["reports"]].insert_one({**stamp, "report": report})
    if len(risk_queue):
        _insert(d[n["risk"]], [{**stamp, **r} for r in _records(risk_queue)])
    d[n["datasets"]].update_one({"dataset_id": dataset_id}, {"$set": {**stamp, "status": "ready", "meta": meta, "row_count": int(len(periods))}}, upsert=True)


def dataset_doc(dataset_id: str) -> dict[str, Any] | None:
    return db()[collection_names()["datasets"]].find_one({"dataset_id": dataset_id}, {"_id": 0})


def count_periods(dataset_id: str) -> int:
    return int(db()[collection_names()["periods"]].count_documents({"dataset_id": dataset_id}))


def read_periods(dataset_id: str) -> pd.DataFrame:
    cur = db()[collection_names()["periods"]].find({"dataset_id": dataset_id}, {"_id": 0, "dataset_id": 0, "owner_id": 0}, batch_size=20000)
    return pd.DataFrame(list(cur))


def read_customer(coll: str, dataset_id: str, customer_id: str) -> list[dict[str, Any]]:
    return list(db()[collection_names()[coll]].find({"dataset_id": dataset_id, "customer_id": customer_id}, {"_id": 0, "dataset_id": 0, "owner_id": 0}))


def read_report(dataset_id: str) -> dict[str, Any] | None:
    r = db()[collection_names()["reports"]].find_one({"dataset_id": dataset_id}, {"_id": 0})
    return r["report"] if r else None


def read_quarantine(dataset_id: str, page: int, size: int, reason: str | None, table: str | None) -> tuple[list[dict[str, Any]], int]:
    q: dict[str, Any] = {"dataset_id": dataset_id}
    if reason:
        q["reason"] = reason
    if table:
        q["table"] = table
    c = db()[collection_names()["quarantine"]]
    total = c.count_documents(q)
    rows = list(c.find(q, {"_id": 0, "dataset_id": 0, "owner_id": 0}).skip((page - 1) * size).limit(size))
    return rows, int(total)


def delete_dataset(dataset_id: str) -> None:
    d, n = db(), collection_names()
    for k in ("periods", "billing", "tickets", "quarantine", "reports", "risk", "datasets", "runs"):
        d[n[k]].delete_many({"dataset_id": dataset_id})


def log_run(dataset_id: str, doc: dict[str, Any]) -> None:
    db()[collection_names()["runs"]].insert_one({"dataset_id": dataset_id, **doc})


def inspect_source() -> dict[str, Any]:
    from ..pipeline.ingest import inspect_mongo_source
    return inspect_mongo_source(db())


def read_table(coll: str, dataset_id: str) -> pd.DataFrame:
    cur = db()[collection_names()[coll]].find({"dataset_id": dataset_id}, {"_id": 0, "dataset_id": 0, "owner_id": 0})
    return pd.DataFrame(list(cur))
