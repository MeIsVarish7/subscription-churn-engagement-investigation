"""One facade over MongoDB (primary) and SQLite (verified fallback).

Rules enforced here:
* every read is verified (row count + content hash) before being served; a mismatch is never served silently;
* the active mode is always reported so the UI can label it;
* callers must resolve ownership first (see app.deps.get_dataset_for_user)."""
from __future__ import annotations

import datetime as dt
import threading
from collections import OrderedDict
from typing import Any

import numpy as np
import pandas as pd

from .. import config
from ..pipeline.reconcile import Result
from ..pipeline.run import content_hash
from . import mongo, sqlite

BOOL_COLS = ["is_final", "shared_signal", "usage_observed"]
_cache: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
_cache_lock = threading.Lock()
_load_locks: dict[str, threading.Lock] = {}


class Unavailable(RuntimeError):
    """No verified copy of the dataset can be served."""


def _bool_fix(df: pd.DataFrame) -> pd.DataFrame:
    for c in BOOL_COLS:
        if c in df.columns:
            df[c] = df[c].fillna(False).astype(bool)
    if "ticket_cats" not in df.columns:
        df["ticket_cats"] = None
    for c in ("merged_customer_ids", "contract_end", "invoice_status"):
        if c in df.columns:
            df[c] = df[c].fillna("")
    return df


def invalidate(dataset_id: str | None = None) -> None:
    with _cache_lock:
        if dataset_id is None:
            _cache.clear()
        else:
            _cache.pop(dataset_id, None)


def mongo_status() -> dict[str, Any]:
    return mongo.ping()


def mode_info(ds: dict[str, Any] | None = None, used: str | None = None) -> dict[str, Any]:
    st = mongo.ping()
    configured = st.get("configured", False)
    if used == "mongodb":
        return {"mode": "mongodb", "label": "MongoDB (primary analytical database)", "degraded": False, "mongo_ok": True, "mongo_configured": True}
    if used == "sqlite":
        if configured:
            return {"mode": "sqlite-fallback", "label": "MongoDB unavailable \u2014 displaying verified local fallback data" if not st["ok"] else
                    "MongoDB copy of this dataset is unavailable \u2014 displaying verified local fallback data", "degraded": True,
                    "mongo_ok": st["ok"], "mongo_configured": True, "detail": st.get("error", "")}
        return {"mode": "sqlite-local", "label": "Local SQLite mode (MongoDB is not configured)", "degraded": False, "mongo_ok": False, "mongo_configured": False}
    return {"mode": "mongodb" if st.get("ok") else ("sqlite-fallback" if configured else "sqlite-local"),
            "label": "MongoDB (primary analytical database)" if st.get("ok") else
            ("MongoDB unavailable \u2014 using verified local fallback" if configured else "Local SQLite mode (MongoDB is not configured)"),
            "degraded": configured and not st.get("ok"), "mongo_ok": bool(st.get("ok")), "mongo_configured": configured}


# ---------------------------------------------------------------- persist
def persist(dataset_id: str, owner_id: int | None, name: str, kind: str, res: Result, source: str, extra_meta: dict[str, Any] | None = None) -> dict[str, Any]:
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    P = res.periods
    report = res.log.to_report()
    chash = content_hash(P)
    quarantine = res.log.quarantine
    pend = P[(P["outcome"] == "pending") & P["risk_group"].isin(["high", "moderate"])]
    risk_queue = pend[["period_key", "customer_id", "contract_id", "plan", "period_start", "risk_group", "risk_score", "days_since_activity",
                       "events_recent", "events_prior", "tickets_90d", "open_tickets_pre", "adjustments_90d", "cutoff_date"]]
    meta = {
        "source": source, "as_of": str(res.as_of.date()), "caps": res.caps, "mode": res.mode,
        "counts": {"customer_periods": int(len(P)), "unique_customers": int(P["customer_id"].nunique()), "contracts": int(P["contract_id"].nunique()),
                   "quarantined": report["quarantine_total"]},
        "processing_seconds": res.meta.get("seconds"), "mapping": res.meta.get("mapping"), "created_at": started,
        **(extra_meta or {}),
    }
    sqlite.upsert_dataset({"id": dataset_id, "owner_id": owner_id, "name": name, "kind": kind, "status": "processing", "meta": meta})
    sq_ok, mg_ok, errors = False, False, []
    try:
        sqlite.write_fallback(dataset_id, P, res.billing, res.tickets, quarantine, report, owner_id)
        sq_ok = sqlite.count_fallback(dataset_id) == len(P)
    except Exception as e:  # noqa: BLE001
        errors.append(f"SQLite write failed: {e}")
    st = mongo.ping(force=True)
    if st.get("ok"):
        try:
            mongo.write_dataset(dataset_id, owner_id, P, res.billing, res.tickets, quarantine, report, meta, risk_queue)
            mg_ok = mongo.count_periods(dataset_id) == len(P)
            mongo.log_run(dataset_id, {"started_at": started, "seconds": res.meta.get("seconds"), "rows": int(len(P)), "content_hash": chash, "source": source})
        except Exception as e:  # noqa: BLE001
            errors.append(f"MongoDB write failed: {type(e).__name__}: {str(e)[:200]}")
    elif st.get("configured"):
        errors.append(f"MongoDB unreachable during processing: {st.get('error')}")
    status = "ready" if (sq_ok or mg_ok) else "failed"
    meta["storage"] = {"mongodb": mg_ok, "sqlite": sq_ok, "errors": errors}
    sqlite.upsert_dataset({"id": dataset_id, "owner_id": owner_id, "name": name, "kind": kind, "status": status, "row_count": int(len(P)),
                           "content_hash": chash, "meta": meta, "error": "; ".join(errors) or None,
                           "mongo_verified": int(mg_ok), "sqlite_verified": int(sq_ok)})
    sqlite.log_run(dataset_id, started, float(res.meta.get("seconds") or 0), status, "; ".join(errors))
    invalidate(dataset_id)
    return {"status": status, "mongodb": mg_ok, "sqlite": sq_ok, "errors": errors, "content_hash": chash}


# ---------------------------------------------------------------- load
def _choose(ds: dict[str, Any]) -> list[str]:
    order = []
    if ds.get("mongo_verified") and mongo.ping().get("ok"):
        order.append("mongodb")
    if ds.get("sqlite_verified"):
        order.append("sqlite")
    return order


def _load_from(kind: str, ds: dict[str, Any]) -> pd.DataFrame:
    df = mongo.read_periods(ds["id"]) if kind == "mongodb" else sqlite.read_fallback_periods(ds["id"])
    if len(df) != ds["row_count"]:
        raise Unavailable(f"{kind}: row count {len(df)} does not match registered {ds['row_count']}")
    df = _bool_fix(df)
    if content_hash(df) != ds["content_hash"]:
        raise Unavailable(f"{kind}: content hash mismatch")
    return df


def get_frame(ds: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Return (periods DataFrame, mode info). Falls back only to a *verified* copy."""
    if ds["status"] != "ready":
        raise Unavailable(f"Dataset is {ds['status']}.")
    want = _choose(ds)
    with _cache_lock:
        c = _cache.get(ds["id"])
        if c and c["hash"] == ds["content_hash"] and (c["kind"] in want[:1] or (not want)):
            _cache.move_to_end(ds["id"])
            return c["df"], mode_info(ds, c["kind"])
    lock = _load_locks.setdefault(ds["id"], threading.Lock())
    with lock:                                  # one loader per dataset; concurrent requests wait instead of re-reading
        with _cache_lock:
            c = _cache.get(ds["id"])
            if c and c["hash"] == ds["content_hash"] and c["kind"] in want[:1]:
                return c["df"], mode_info(ds, c["kind"])
        problems = []
        for kind in want:
            try:
                df = _load_from(kind, ds)
            except Exception as e:  # noqa: BLE001
                problems.append(f"{kind}: {e}")
                continue
            with _cache_lock:
                _cache[ds["id"]] = {"df": df, "hash": ds["content_hash"], "kind": kind}
                while len(_cache) > 3:
                    _cache.popitem(last=False)
            return df, mode_info(ds, kind)
    raise Unavailable("No verified copy of this dataset is available. " + " | ".join(problems))


def active_kind(ds: dict[str, Any]) -> str:
    _, info = get_frame(ds)
    return "mongodb" if info["mode"] == "mongodb" else "sqlite"


def customer_records(ds: dict[str, Any], customer_id: str) -> dict[str, list[dict[str, Any]]]:
    kind = active_kind(ds)
    if kind == "mongodb":
        return {k: mongo.read_customer(k, ds["id"], customer_id) for k in ("periods", "billing", "tickets")}
    out = {}
    for key, tbl in (("periods", "fb_periods"), ("billing", "fb_billing"), ("tickets", "fb_tickets")):
        df = sqlite.read_fallback_table(tbl, ds["id"], "customer_id=?", (customer_id,))
        out[key] = [{k: (None if (isinstance(v, float) and np.isnan(v)) else v) for k, v in r.items()} for r in df.to_dict("records")]
    return out


def quality_report(ds: dict[str, Any]) -> dict[str, Any]:
    kind = active_kind(ds)
    r = mongo.read_report(ds["id"]) if kind == "mongodb" else sqlite.read_fallback_report(ds["id"])
    if r is None:
        raise Unavailable("Quality report not found.")
    return r


def quarantine(ds: dict[str, Any], page: int, size: int, reason: str | None, table: str | None) -> tuple[list[dict[str, Any]], int]:
    kind = active_kind(ds)
    if kind == "mongodb":
        return mongo.read_quarantine(ds["id"], page, size, reason, table)
    return sqlite.read_fallback_quarantine(ds["id"], page, size, reason, table)


def delete(dataset_id: str, owner_id: int) -> bool:
    ok = sqlite.delete_dataset(dataset_id, owner_id)
    if not ok:
        return False
    sqlite.delete_fallback(dataset_id)
    try:
        if mongo.ping().get("ok"):
            mongo.delete_dataset(dataset_id)
    except Exception:  # noqa: BLE001
        pass
    invalidate(dataset_id)
    return True


def tickets_frame(ds: dict[str, Any]) -> pd.DataFrame:
    kind = active_kind(ds)
    if kind == "mongodb":
        return mongo.read_table("tickets", ds["id"])
    return sqlite.read_fallback_table("fb_tickets", ds["id"])
