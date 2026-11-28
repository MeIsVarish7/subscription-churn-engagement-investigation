"""Canonical schema + automatic detection of file types / columns + mapping application.

The same mapping object drives both the sample dataset and user uploads, so there is exactly one
processing engine."""
from __future__ import annotations

import re
from typing import Any

import pandas as pd

from .clean import to_str_frame

# table -> {field: (required, [synonyms])}
CANON: dict[str, dict[str, tuple[bool, list[str]]]] = {
    "contracts": {
        "customer_id": (True, ["customer_id", "user_id", "customerid", "account_id", "client_id", "userid", "cust_id", "customer", "member_id"]),
        "start_date": (True, ["start_date", "started_at", "begin_date", "subscription_start", "start", "contract_start", "period_start_date"]),
        "contract_id": (False, ["contract_id", "user_subscription_id", "subscription_record_id", "sub_id", "usersubscription_id"]),
        "plan": (False, ["plan", "plan_name", "plan_id", "subscription_id", "subscription_name", "tier", "product", "subscription_plan"]),
        "end_date": (False, ["end_date", "ended_at", "cancel_date", "cancellation_date", "cancelled_at", "expiry_date", "end", "contract_end"]),
        "status": (False, ["status", "state", "subscription_status", "contract_status"]),
    },
    "plans": {
        "plan": (True, ["plan_id", "subscription_id", "id", "plan"]),
        "plan_name": (False, ["plan_name", "subscription_name", "name", "tier"]),
        "price": (False, ["price", "monthly_price", "amount", "cost"]),
    },
    "customers": {
        "customer_id": (True, ["customer_id", "user_id", "id", "account_id", "client_id"]),
        "email": (False, ["email", "email_address"]),
        "name": (False, ["name", "user_name", "username", "full_name", "customer_name"]),
        "registration_date": (False, ["registration_date", "signup_date", "created_at", "created_date", "joined_at"]),
    },
    "invoices": {
        "contract_id": (True, ["user_subscription_id", "contract_id", "subscription_record_id", "sub_id"]),
        "invoice_date": (True, ["invoice_date", "billing_date", "issued_date", "date", "issue_date"]),
        "amount": (False, ["total_amount", "amount", "invoice_amount", "total"]),
        "status": (False, ["status", "invoice_status"]),
        "invoice_id": (False, ["invoice_id", "id"]),
    },
    "payments": {
        "contract_id": (True, ["user_subscription_id", "contract_id", "subscription_record_id", "sub_id"]),
        "payment_date": (True, ["payment_date", "paid_at", "paid_date", "date"]),
        "amount": (False, ["amount", "payment_amount", "total_amount"]),
        "payment_id": (False, ["payment_id", "id"]),
    },
    "usage": {
        "customer_id": (True, ["customer_id", "user_id", "account_id", "client_id", "userid"]),
        "event_date": (True, ["event_date", "activity_date", "request_date", "usage_date", "date", "timestamp", "event_time", "created_at"]),
        "event_type": (False, ["event_type", "activity_type", "request_endpoint", "action", "event", "type"]),
        "http_status": (False, ["response_code", "status_code", "http_status"]),
    },
    "tickets": {
        "customer_id": (True, ["customer_id", "user_id", "account_id", "client_id"]),
        "created_date": (True, ["created_date", "created_at", "opened_at", "ticket_date", "date"]),
        "ticket_id": (False, ["ticket_id", "id"]),
        "status": (False, ["status", "ticket_status"]),
        "subject": (False, ["subject", "category", "topic", "title", "ticket_type"]),
    },
    "ticket_responses": {
        "ticket_id": (True, ["ticket_id"]),
        "response_date": (True, ["response_date", "responded_at", "reply_date", "date"]),
    },
}

# period-ready ("flattened") schema: one row per customer-period
PERIOD_FIELDS: dict[str, tuple[bool, list[str]]] = {
    "customer_id": (True, ["customer_id", "user_id", "account_id", "client_id"]),
    "period_start": (True, ["period_start", "billing_period_start", "period_start_date", "period"]),
    "outcome": (True, ["outcome", "renewal_status", "renewed", "result", "churned", "renewal_outcome"]),
    "contract_id": (False, ["contract_id", "user_subscription_id", "subscription_record_id", "sub_id"]),
    "plan": (False, ["plan", "plan_name", "subscription_name", "tier"]),
    "period_end": (False, ["period_end", "billing_period_end", "period_end_date"]),
    "usage_events": (False, ["usage_events", "events", "usage", "total_events", "usage_count", "api_calls"]),
    "active_days": (False, ["active_days", "days_active"]),
    "sessions": (False, ["sessions", "logins", "session_count"]),
    "tickets": (False, ["tickets", "support_tickets", "ticket_count"]),
    "open_tickets": (False, ["open_tickets", "unresolved_tickets"]),
    "invoice_amount": (False, ["invoice_amount", "billed_amount", "amount"]),
    "days_since_activity": (False, ["days_since_last_activity", "days_since_activity", "inactivity_days"]),
}

FILENAME_HINTS = {
    "contracts": ["subscription", "contract", "customer_period", "membership"],
    "plans": ["plan", "subscriptions.csv", "products"],
    "customers": ["user", "customer", "account"],
    "invoices": ["invoice", "billing"],
    "payments": ["payment"],
    "usage": ["usage", "event", "activity", "request"],
    "tickets": ["ticket", "support"],
    "ticket_responses": ["response", "reply"],
}


def norm_col(c: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_")


def _match_fields(columns: list[str], spec: dict[str, tuple[bool, list[str]]]) -> tuple[dict[str, str], int, bool]:
    """Greedy synonym matching: earlier synonyms win; each source column is used once."""
    norm = {norm_col(c): c for c in columns}
    used: set[str] = set()
    mapping: dict[str, str] = {}
    for field_, (_req, syns) in spec.items():
        for s in syns:
            if s in norm and norm[s] not in used:
                mapping[field_] = norm[s]
                used.add(norm[s])
                break
    req_ok = all(f in mapping for f, (req, _) in spec.items() if req)
    return mapping, len(mapping), req_ok


def detect_file(name: str, df: pd.DataFrame) -> dict[str, Any]:
    cols = list(df.columns)
    lname = name.lower()
    best: dict[str, Any] | None = None
    cands = []
    for table, spec in CANON.items():
        mapping, n, req_ok = _match_fields(cols, spec)
        hint = any(h in lname for h in FILENAME_HINTS[table])
        # plans table is tiny; customers table needs a name/email to be distinguished from usage keys
        score = n + (3 if hint else 0) + (2 if req_ok else -5)
        if table == "customers" and not ({"email", "name"} & set(mapping)):
            score -= 6
        if table == "plans" and len(df) > 200:
            score -= 8
        if table == "contracts" and "end_date" not in mapping and "status" not in mapping:
            score -= 1
        cands.append((score, table, mapping, req_ok))
    cands.sort(key=lambda t: -t[0])
    score, table, mapping, req_ok = cands[0]
    # usage via key table (e.g. api requests keyed by api-key id, keys point at the customer)
    via = None
    low = {norm_col(c) for c in cols}
    if not req_ok or table not in ("usage",):
        keycols = [c for c in cols if norm_col(c).endswith("key_id") or norm_col(c) in ("apikey_id", "api_key_id", "key_id")]
        datecols = [c for c in cols if any(k in norm_col(c) for k in ("request_date", "event_date", "usage_date"))]
        if keycols and datecols and "customer_id" not in {norm_col(c) for c in cols} and "user_id" not in low:
            m = {"event_date": datecols[0]}
            et = [c for c in cols if norm_col(c) in ("request_endpoint", "event_type", "action")]
            hs = [c for c in cols if norm_col(c) in ("response_code", "status_code", "http_status")]
            if et:
                m["event_type"] = et[0]
            if hs:
                m["http_status"] = hs[0]
            return {"file": name, "table": "usage", "fields": m, "via": {"key_column": keycols[0]}, "score": 9, "confident": True, "columns": cols}
    return {"file": name, "table": table if (req_ok and score > 2) else None, "fields": mapping if req_ok else {}, "score": score, "confident": req_ok and score >= 5, "columns": cols}


def detect_period_file(df: pd.DataFrame) -> dict[str, Any] | None:
    mapping, n, ok = _match_fields(list(df.columns), PERIOD_FIELDS)
    return {"fields": mapping, "complete": ok} if ok else None


def propose(files: dict[str, pd.DataFrame]) -> dict[str, Any]:
    """Return a complete proposal: how each file is read, the mapping, and what analyses are available."""
    per_file = []
    period_candidate = None
    for name, df in files.items():
        pf = detect_period_file(df)
        if pf and any(f in pf["fields"] for f in ("period_start",)) and "outcome" in pf["fields"]:
            period_candidate = {"file": name, **pf}
    for name, df in files.items():
        d = detect_file(name, df)
        d["rows"] = int(len(df))
        d["preview"] = df.head(3).astype(str).to_dict(orient="records")
        per_file.append(d)

    if period_candidate is not None:
        return {
            "mode": "period",
            "files": per_file,
            "period": period_candidate,
            "tables": {},
            "ignored": [f["file"] for f in per_file if f["file"] != period_candidate["file"]],
        }

    tables: dict[str, Any] = {}
    ignored = []
    for f in sorted(per_file, key=lambda x: -x["score"]):
        t = f["table"]
        if t is None:
            ignored.append(f["file"])
            continue
        if t == "usage":
            tables.setdefault("usage", {"sources": []})["sources"].append(
                {"file": f["file"], "fields": f["fields"], **({"via": f["via"]} if f.get("via") else {})}
            )
        elif t in tables:
            ignored.append(f["file"])  # keep highest-scoring file per table
        else:
            tables[t] = {"file": f["file"], "fields": f["fields"]}
    # resolve via-joins: the key table maps key column -> customer id
    for src in tables.get("usage", {}).get("sources", []):
        if "via" in src and "key_file" not in src["via"]:
            kc = src["via"]["key_column"]
            for f in per_file:
                if f["file"] == src["file"]:
                    continue
                cols = {norm_col(c): c for c in f["columns"]}
                cust = next((cols[c] for c in ("user_id", "customer_id", "account_id") if c in cols), None)
                if norm_col(kc) in cols and cust:
                    src["via"] = {"key_column": kc, "key_file": f["file"], "key_field": cols[norm_col(kc)], "customer_column": cust}
                    if f["file"] in ignored:
                        ignored.remove(f["file"])
                    break
            else:
                src["via_unresolved"] = True
    if "usage" in tables:
        tables["usage"]["sources"] = [s for s in tables["usage"]["sources"] if not s.get("via_unresolved")]
        if not tables["usage"]["sources"]:
            del tables["usage"]
    # drop key file from 'customers' if it was wrongly picked
    return {"mode": "relational", "files": per_file, "tables": tables, "ignored": ignored, "period": None}


def capabilities(mapping: dict[str, Any]) -> dict[str, Any]:
    """What can be analysed, and a plain-language reason for what cannot."""
    if mapping.get("mode") == "period":
        f = mapping["period"]["fields"]
        cap = {
            "usage": any(k in f for k in ("usage_events", "active_days", "sessions")),
            "support": "tickets" in f,
            "billing": "invoice_amount" in f,
            "plans": "plan" in f,
            "customers_table": False,
            "inactivity": "days_since_activity" in f,
        }
    else:
        t = mapping.get("tables", {})
        cap = {
            "usage": "usage" in t,
            "support": "tickets" in t,
            "billing": "invoices" in t or "payments" in t,
            "plans": "plans" in t or "plan" in t.get("contracts", {}).get("fields", {}),
            "customers_table": "customers" in t,
            "inactivity": "usage" in t,
        }
    cap["unavailable"] = {
        k: msg
        for k, msg in {
            "usage": "No usage/event file was mapped, so Engagement metrics and inactivity rules are unavailable.",
            "support": "No ticket file was mapped, so Support Analysis and support risk rules are unavailable.",
            "billing": "No invoice/payment file was mapped, so billing adjustments are not assessed.",
        }.items()
        if not cap[k]
    }
    return cap


# ---------------------------------------------------------------- apply mapping
def _pick(df: pd.DataFrame, fields: dict[str, str]) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    for canon, src in fields.items():
        if src in df.columns:
            out[canon] = df[src]
    return out


def build_canonical(files: dict[str, pd.DataFrame], mapping: dict[str, Any]) -> dict[str, pd.DataFrame]:
    """Apply a mapping to raw (all-string) frames and return canonical tables with source row ids."""
    files = {k: to_str_frame(v) for k, v in files.items()}
    out: dict[str, pd.DataFrame] = {}
    if mapping["mode"] == "period":
        pm = mapping["period"]
        df = files[pm["file"]]
        t = _pick(df, pm["fields"])
        t["_src_file"] = pm["file"]
        t["_src_row"] = [str(i + 2) for i in range(len(t))]  # +2: header is line 1
        out["periods_input"] = t
        return out
    for table, spec in mapping["tables"].items():
        if table == "usage":
            parts = []
            for src in spec["sources"]:
                df = files[src["file"]]
                t = _pick(df, src["fields"])
                if "via" in src:
                    v = src["via"]
                    kf = files[v["key_file"]][[v["key_field"], v["customer_column"]]].copy()
                    kf.columns = ["__key", "customer_id"]
                    kf = kf.drop_duplicates("__key")
                    t["__key"] = df[v["key_column"]]
                    t = t.merge(kf, on="__key", how="left").drop(columns="__key")
                    t["customer_id"] = t["customer_id"].fillna("")
                t["_src_file"] = src["file"]
                t["_kind"] = "api" if "via" in src else "activity"
                t["_src_row"] = [str(i + 2) for i in range(len(t))]
                parts.append(t)
            if parts:
                out["usage"] = pd.concat(parts, ignore_index=True)
            continue
        df = files[spec["file"]]
        t = _pick(df, spec["fields"])
        t["_src_file"] = spec["file"]
        t["_src_row"] = [str(i + 2) for i in range(len(t))]
        # natural source id for audit when available
        idf = {"contracts": "contract_id", "invoices": "invoice_id", "payments": "payment_id", "tickets": "ticket_id", "customers": "customer_id"}.get(table)
        if idf and idf in t.columns:
            t["_src_id"] = t[idf]
        else:
            t["_src_id"] = t["_src_row"]
        out[table] = t
    return out
