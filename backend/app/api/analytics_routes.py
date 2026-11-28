"""Read-only analytical endpoints. Every route resolves dataset ownership first (deps.dataset_for)."""
from __future__ import annotations

import csv
import io
import re
from typing import Any

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from .. import auth
from ..analytics import core
from ..analytics.core import Filters, clean
from ..db import store
from ..deps import dataset_for, filters
from ..pipeline.run import rules_payload

router = APIRouter(prefix="/api/d/{dataset_id}", tags=["analytics"])
_cache: dict[tuple, Any] = {}


def _frame(ds: dict[str, Any], f: Filters) -> tuple[pd.DataFrame, dict[str, Any], dict[str, Any]]:
    try:
        df, mode = store.get_frame(ds)
    except store.Unavailable as e:
        raise HTTPException(503, str(e))
    meta = ds["meta"]
    out = core.apply_filters(df, f)
    info = {"mode": mode, "dataset": {"id": ds["id"], "name": ds["name"], "kind": ds["kind"], "as_of": meta.get("as_of")}, "records": int(len(out)),
            "records_total": int(len(df)), "caps": {k: v for k, v in meta.get("caps", {}).items() if k != "unavailable"},
            "unavailable": meta.get("caps", {}).get("unavailable", {})}
    return out, meta, info


def _cached(name: str, ds: dict[str, Any], f: Filters, extra: tuple, fn):
    key = (name, ds["id"], ds["content_hash"], f.key(), extra)
    if key not in _cache:
        if len(_cache) > 300:
            _cache.clear()
        _cache[key] = fn()
    return _cache[key]


def _wrap(info: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    return {"_meta": info, **clean(data)}


@router.get("/filters")
def get_filters(ds=Depends(dataset_for)):
    df, mode = store.get_frame(ds)
    return {**clean(core.filter_options(df)), "mode": mode, "as_of": ds["meta"].get("as_of")}


@router.get("/overview")
def overview(ds=Depends(dataset_for), f: Filters = Depends(filters)):
    df, meta, info = _frame(ds, f)
    if df.empty:
        return _wrap(info, {"empty": True})
    return _wrap(info, _cached("overview", ds, f, (), lambda: core.overview(df, meta["caps"], meta)))


@router.get("/cohorts")
def cohorts(ds=Depends(dataset_for), f: Filters = Depends(filters)):
    df, meta, info = _frame(ds, f)
    if df.empty:
        return _wrap(info, {"empty": True})
    return _wrap(info, _cached("cohorts", ds, f, (), lambda: core.cohorts(df, meta["caps"])))


@router.get("/engagement")
def engagement(ds=Depends(dataset_for), f: Filters = Depends(filters)):
    df, meta, info = _frame(ds, f)
    if df.empty:
        return _wrap(info, {"empty": True})
    return _wrap(info, _cached("engagement", ds, f, (), lambda: core.engagement(df, meta["caps"])))


@router.get("/support")
def support(ds=Depends(dataset_for), f: Filters = Depends(filters)):
    df, meta, info = _frame(ds, f)
    if df.empty:
        return _wrap(info, {"empty": True})

    def go():
        t = store.tickets_frame(ds) if meta["caps"].get("support") else None
        return core.support(df, meta["caps"], t)
    return _wrap(info, _cached("support", ds, f, (), go))


@router.get("/risk")
def risk(ds=Depends(dataset_for), f: Filters = Depends(filters)):
    df, meta, info = _frame(ds, f)
    if df.empty:
        return _wrap(info, {"empty": True})
    return _wrap(info, _cached("risk", ds, f, (), lambda: core.risk(df, meta["caps"])))


@router.get("/review-queue")
def review_queue(ds=Depends(dataset_for), f: Filters = Depends(filters), page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100),
                 group: list[str] = Query([])):
    df, _, info = _frame(ds, f)
    groups = [g for g in group if g in ("high", "moderate")] or None
    return _wrap(info, core.review_queue(df, page, size, groups))


@router.get("/records")
def records(ds=Depends(dataset_for), f: Filters = Depends(filters), page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100),
            sort: str = "period_start", desc: bool = True):
    df, _, info = _frame(ds, f)
    return _wrap(info, core.explorer(df, page, size, sort, desc))


@router.get("/customers/{customer_id}")
def customer(customer_id: str, ds=Depends(dataset_for)):
    if not re.fullmatch(r"[\w.\-@ ]{1,80}", customer_id):
        raise HTTPException(400, "Invalid customer id.")
    try:
        rec = store.customer_records(ds, customer_id)
    except store.Unavailable as e:
        raise HTTPException(503, str(e))
    if not rec["periods"]:
        raise HTTPException(404, "No records for this customer in this dataset.")
    return clean(core.customer_detail(rec["periods"], rec["billing"], rec["tickets"], customer_id))


@router.get("/quality")
def quality(ds=Depends(dataset_for)):
    try:
        rep = store.quality_report(ds)
    except store.Unavailable as e:
        raise HTTPException(503, str(e))
    return {"report": clean(rep), "dataset": {"id": ds["id"], "name": ds["name"], "source": ds["meta"].get("source"), "as_of": ds["meta"].get("as_of"),
                                              "storage": ds["meta"].get("storage"), "content_hash": ds["content_hash"], "seconds": ds["meta"].get("processing_seconds"),
                                              "mapping": ds["meta"].get("mapping")}, "mode": store.mode_info(ds, store.active_kind(ds))}


@router.get("/quarantine")
def quarantine(ds=Depends(dataset_for), page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=100), reason: str | None = Query(None, max_length=80),
               table: str | None = Query(None, max_length=40)):
    rows, total = store.quarantine(ds, page, size, reason, table)
    return {"rows": clean(rows), "total": total, "page": page, "size": size}


@router.get("/rules")
def rules(ds=Depends(dataset_for)):
    return rules_payload()


# ---------------------------------------------------------------- exports
def _safe(df: pd.DataFrame) -> pd.DataFrame:
    """Neutralise spreadsheet formula injection in text cells."""
    df = df.copy()
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].map(lambda v: "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v)
    return df


def _csv(df: pd.DataFrame, name: str) -> StreamingResponse:
    buf = io.StringIO()
    _safe(df).to_csv(buf, index=False, quoting=csv.QUOTE_MINIMAL)
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


EXPORT_COLS = ["customer_id", "contract_id", "source_contract_ids", "plan", "period_index", "period_start", "period_end", "outcome", "risk_group", "risk_score",
               "usage_events", "active_days", "sessions", "api_requests", "tickets", "open_tickets", "invoices", "invoiced_amount", "payments_amount",
               "billing_adjustments", "days_since_activity", "concurrent_subs", "shared_signal", "cutoff_date"]


@router.get("/export/{kind}")
def export(kind: str, ds=Depends(dataset_for), f: Filters = Depends(filters)):
    safe = re.sub(r"[^A-Za-z0-9]+", "-", ds["name"]).strip("-").lower() or "dataset"
    if kind == "periods":
        df, _, _ = _frame(ds, f)
        return _csv(df[[c for c in EXPORT_COLS if c in df.columns]], f"subscope-{safe}-customer-periods.csv")
    if kind == "review":
        df, _, _ = _frame(ds, f)
        q = core.review_queue(df, 1, 10**6)
        rows = [{**{k: v for k, v in r.items() if k != "reasons"}, "reasons": " | ".join(r["reasons"])} for r in q["rows"]]
        return _csv(pd.DataFrame(rows), f"subscope-{safe}-review-queue.csv")
    if kind == "quality":
        rep = store.quality_report(ds)
        rows = [{"section": "correction", "table": c["table"], "field": c["field"], "item": c["kind"], "count": c["count"],
                 "example": " | ".join(f"{e['before']} -> {e['after']}" for e in c["examples"][:3])} for c in rep["corrections"]]
        for t, rs in rep["quarantine_summary"].items():
            rows += [{"section": "quarantine", "table": t, "field": "", "item": r, "count": n, "example": ""} for r, n in rs.items()]
        rows += [{"section": "decision", "table": "", "field": "", "item": d, "count": "", "example": ""} for d in rep["decisions"]]
        return _csv(pd.DataFrame(rows), f"subscope-{safe}-data-quality.csv")
    if kind == "quarantine":
        rows, _ = store.quarantine(ds, 1, 10**6, None, None)
        flat = [{"table": r["table"], "reason": r["reason"], "source_id": r["source_id"], "detail": r.get("detail", ""), "suggestion": r.get("suggestion", ""),
                 "raw": "; ".join(f"{k}={v}" for k, v in (r.get("raw") or {}).items())} for r in rows]
        return _csv(pd.DataFrame(flat), f"subscope-{safe}-quarantined-records.csv")
    raise HTTPException(404, "Unknown export.")
