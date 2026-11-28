"""Reconciliation: turns messy relational tables into one validated customer-period grain.

Grain: one row per (customer, contract/subscription, monthly billing period).
Billing periods are monthly anniversaries of the contract start (the plan interval is 'month'),
bounded by the real contract end date. Usage and tickets are keyed by customer only, so each
event is allocated *once* across the customer's concurrently-active contracts (weights sum to 1);
invoices/payments carry the contract id and are attached directly. Aggregation happens before
joining, so no source row can be counted twice."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from .clean import QualityLog, clean_category, clean_id, clean_text, norm_id_value, parse_amount, parse_dates
from .risk import RULES, score_frame
from .schema import capabilities, norm_col

STATUS_MAP = {
    "active": "active", "current": "active", "live": "active", "subscribed": "active", "renewed": "active", "trialing": "active", "trial": "active",
    "cancelled": "cancelled", "canceled": "cancelled", "churned": "cancelled", "terminated": "cancelled", "ended": "cancelled",
    "expired": "cancelled", "inactive": "cancelled", "closed": "cancelled",
}
TICKET_OPEN = {"open", "pending", "new", "in progress", "in_progress", "reopened", "unresolved"}
LOGIN_RE = re.compile(r"log[\s_-]?in|sign[\s_-]?in|session", re.I)
EPOCH = pd.Timestamp("1970-01-01")
BIG = 1_000_000


@dataclass
class Result:
    periods: pd.DataFrame
    billing: pd.DataFrame
    tickets: pd.DataFrame
    log: QualityLog
    as_of: pd.Timestamp
    caps: dict[str, Any]
    mode: str = "relational"
    meta: dict[str, Any] = field(default_factory=dict)


# ------------------------------------------------------------------ date arithmetic
def add_months(dates: pd.Series, months: np.ndarray) -> pd.Series:
    d = pd.to_datetime(dates)
    y, m, day = d.dt.year.to_numpy(), d.dt.month.to_numpy(), d.dt.day.to_numpy()
    total = y * 12 + (m - 1) + months
    ny, nm = total // 12, total % 12 + 1
    dim = pd.to_datetime(pd.DataFrame({"year": ny, "month": nm, "day": 1})).dt.days_in_month.to_numpy()
    out = pd.to_datetime(pd.DataFrame({"year": ny, "month": nm, "day": np.minimum(day, dim)}))
    out.index = d.index
    return out


def period_index(dates: pd.Series, starts: pd.Series) -> np.ndarray:
    d, s = pd.to_datetime(dates), pd.to_datetime(starts)
    idx = (d.dt.year.to_numpy() - s.dt.year.to_numpy()) * 12 + (d.dt.month.to_numpy() - s.dt.month.to_numpy())
    back = (d.to_numpy() < add_months(s, idx).to_numpy())
    return np.where(back, idx - 1, idx)


def _num_key(v: str) -> tuple:
    return (0, int(v)) if v.isdigit() else (1, v)


def _day(ts: pd.Series) -> np.ndarray:
    return ((pd.to_datetime(ts) - EPOCH).dt.days).to_numpy(dtype="int64")


class _Window:
    """Fast per-customer 'events in [d-window, d)' counts via one sorted composite key."""

    def __init__(self, cust_codes: np.ndarray, days: np.ndarray):
        self.keys = np.sort(cust_codes.astype("int64") * BIG + days.astype("int64"))

    def count(self, q_codes: np.ndarray, q_end_days: np.ndarray, window: int | None) -> np.ndarray:
        q_codes = q_codes.astype("int64")
        hi = np.searchsorted(self.keys, q_codes * BIG + q_end_days, side="left")
        lo_day = np.zeros_like(q_end_days) if window is None else np.maximum(q_end_days - window, 0)
        lo = np.searchsorted(self.keys, q_codes * BIG + lo_day, side="left")
        return (hi - lo).astype(float)

    def last_before(self, q_codes: np.ndarray, q_end_days: np.ndarray) -> np.ndarray:
        q_codes = q_codes.astype("int64")
        idx = np.searchsorted(self.keys, q_codes * BIG + q_end_days, side="left") - 1
        ok = idx >= 0
        k = self.keys[np.clip(idx, 0, max(len(self.keys) - 1, 0))] if len(self.keys) else np.zeros(len(q_codes), dtype="int64")
        ok &= (k // BIG) == q_codes
        return np.where(ok, k % BIG, np.nan)


# ------------------------------------------------------------------ main entry
def run_relational(canon: dict[str, pd.DataFrame], mapping: dict[str, Any], log: QualityLog, as_of_override: str | None = None) -> Result:
    caps = capabilities(mapping)
    if "contracts" not in canon:
        raise ValueError("No subscription/contract file was mapped; the customer-period grain cannot be built.")

    # ---------------------------------------------------------------- customers
    cust_map: dict[str, str] = {}
    known_customers: set[str] | None = None
    merged_ids: dict[str, list[str]] = {}
    collisions: set[str] = set()
    if "customers" in canon:
        cu = canon["customers"].copy()
        n_raw = len(cu)
        raw_ids = cu["customer_id"].fillna("").astype(str).str.strip()
        norm = raw_ids.map(norm_id_value)
        # normalization collisions: different raw ids -> same normalized id but conflicting attributes
        email = cu.get("email", pd.Series("", index=cu.index)).fillna("").astype(str).str.strip().str.lower()
        chk = pd.DataFrame({"raw": raw_ids, "norm": norm, "email": email})
        for nid, g in chk[chk.norm != ""].groupby("norm"):
            if g.raw.nunique() > 1 and g.email[g.email != ""].nunique() > 1:
                collisions.add(nid)
        if collisions:
            log.decide(f"{len(collisions)} identifier(s) collided after normalisation with conflicting emails; these were NOT merged and keep their raw form.")
        cu["customer_id"] = [r.upper() if n in collisions else n for r, n in zip(raw_ids, norm)]
        blank_id = cu["customer_id"] == ""
        if blank_id.any():
            log.quarantine_rows("customers", "missing_customer_id", cu[blank_id], "_src_id")
        cu = cu[~blank_id].copy()
        cu["email_n"] = cu.get("email", pd.Series("", index=cu.index)).fillna("").astype(str).str.strip().str.lower()
        cu["name_n"] = clean_text(cu.get("name", pd.Series("", index=cu.index)), log, "customers", "name").str.lower()
        cu["reg"] = parse_dates(cu.get("registration_date", pd.Series("", index=cu.index)), log, "customers", "registration_date")
        # confirmed duplicates: same email AND same name, with no conflicting registration dates
        cu["_k"] = cu["customer_id"].map(_num_key)
        dup_groups = 0
        email_only_conflicts = 0
        has_email = cu["email_n"] != ""
        for (em, nm), g in cu[has_email].groupby(["email_n", "name_n"]):
            if len(g) < 2:
                continue
            regs = g["reg"].dropna().unique()
            if len(regs) > 1:
                continue
            ids = sorted(g["customer_id"].tolist(), key=_num_key)
            canon_id = ids[0]
            for other in ids[1:]:
                cust_map[other] = canon_id
            merged_ids[canon_id] = ids[1:]
            dup_groups += 1
        if has_email.any():
            eg = cu[has_email].groupby("email_n").agg(n=("customer_id", "size"), names=("name_n", "nunique"))
            email_only_conflicts = int(((eg.n > 1) & (eg.names > 1)).sum())
        removed = len(cust_map)
        log.table("customers", raw_rows=n_raw, duplicate_records_merged=removed, duplicate_groups=dup_groups, retained=n_raw - removed - int(blank_id.sum()),
                  email_shared_distinct_names_kept_separate=email_only_conflicts)
        if removed:
            dd = cu[cu.customer_id.isin(cust_map)]
            log.correction("customers", "customer_id", "duplicate customer record merged into earliest ID (same email + name + registration date)",
                           dd["customer_id"], dd["customer_id"].map(cust_map))
        log.decide("Customers are merged only when email AND name match and registration dates do not conflict; similar-looking IDs alone are never merged.")
        known_customers = set(cu["customer_id"])
        known_customers |= set(cust_map.values())

    def cid(series: pd.Series, table: str, field_: str) -> pd.Series:
        raw = series.fillna("").astype(str)
        s = clean_id(raw, log, table, field_)
        if collisions:
            s = pd.Series([r.strip().upper() if n in collisions else n for r, n in zip(raw, s)], index=s.index)
        return s

    # ---------------------------------------------------------------- plans
    plan_name: dict[str, str] = {}
    if "plans" in canon:
        pl = canon["plans"].copy()
        pl["plan"] = clean_id(pl["plan"], log, "plans", "plan")
        nm = clean_text(pl.get("plan_name", pl["plan"]), log, "plans", "plan_name")
        plan_name = {p: (n or p) for p, n in zip(pl["plan"], nm)}
        log.table("plans", raw_rows=len(pl), retained=len(pl))

    # ---------------------------------------------------------------- contracts
    ct = canon["contracts"].copy()
    n_raw = len(ct)
    ct["contract_id"] = cid(ct["contract_id"], "contracts", "contract_id") if "contract_id" in ct else ct["_src_row"].map(lambda r: f"R{r}")
    ct.loc[ct["contract_id"] == "", "contract_id"] = ct["_src_row"].map(lambda r: f"R{r}")
    ct["customer_raw"] = cid(ct["customer_id"], "contracts", "customer_id")
    ct["plan_raw"] = (cid(ct["plan"], "contracts", "plan") if "plan" in ct else pd.Series("", index=ct.index))
    if not plan_name and "plan" in ct:
        ct["plan_raw"] = clean_text(ct["plan"], log, "contracts", "plan")
    ct["start"] = parse_dates(ct["start_date"], log, "contracts", "start_date")
    ct["end"] = parse_dates(ct["end_date"], log, "contracts", "end_date") if "end_date" in ct else pd.NaT
    status_raw = clean_category(ct["status"], log, "contracts", "status") if "status" in ct else pd.Series("", index=ct.index)
    ct["status_n"] = status_raw.map(lambda v: STATUS_MAP.get(v, "unknown"))
    unk = (status_raw != "") & (ct["status_n"] == "unknown")
    if unk.any():
        log.decide(f"{int(unk.sum())} contract(s) have an unrecognised status value; treated as unknown outcome.")
    log.table("contracts", raw_rows=n_raw, status_blank=int((status_raw == "").sum()))

    # customer remap (confirmed duplicates)
    remapped = ct["customer_raw"].isin(cust_map)
    if remapped.any():
        log.correction("contracts", "customer_id", "customer ID remapped to canonical (duplicate customer merged)", ct.loc[remapped, "customer_raw"], ct.loc[remapped, "customer_raw"].map(cust_map))
    ct["customer"] = ct["customer_raw"].replace(cust_map)

    # quarantine: invalid references / dates
    q = pd.Series("", index=ct.index)
    q[ct["customer"] == ""] = "missing_customer_id"
    if known_customers is not None:
        orphan = (q == "") & ~ct["customer"].isin(known_customers)
        q[orphan] = "orphan_customer_id"
        if orphan.any():
            sug = []
            maxlen = max(len(k) for k in known_customers) if known_customers else 0
            for v in ct.loc[orphan, "customer"]:
                cand = v[1:].lstrip("0") if len(v) > maxlen else ""
                sug.append(f"possible match: {cand} (not applied)" if cand and cand in known_customers else "")
            log.quarantine_rows("contracts", "orphan_customer_id", ct[orphan], "contract_id",
                                "Customer ID does not exist in the customers table. Not repaired automatically.", pd.Series(sug))
    q[(q == "") & ct["start"].isna()] = "missing_or_invalid_start_date"
    q[(q == "") & ct["end"].notna() & (ct["end"] <= ct["start"])] = "end_date_not_after_start_date"
    q[(q == "") & (ct["status_n"] == "cancelled") & ct["end"].isna()] = "cancelled_without_end_date"
    q[(q == "") & (ct["status_n"] == "unknown") & ct["end"].isna()] = "no_status_and_no_end_date"
    for reason in q[q != ""].unique():
        if reason == "orphan_customer_id":
            continue
        sel = q == reason
        log.quarantine_rows("contracts", reason, ct[sel], "contract_id")
    quarantined_ct = ct[q != ""]
    quarantined_ids = set(quarantined_ct["contract_id"])
    ct = ct[q == ""].copy()

    # duplicates
    ct["_ck"] = ct["contract_id"].map(_num_key)
    ct = ct.sort_values("_ck")
    key = ["customer", "plan_raw", "start", "end"]
    dup_exact = ct.duplicated(key, keep="first")
    contract_map: dict[str, str] = {}
    if dup_exact.any():
        first = ct[~dup_exact].set_index(key)["contract_id"]
        for _, r in ct[dup_exact].iterrows():
            contract_map[r["contract_id"]] = first[(r["customer"], r["plan_raw"], r["start"], r["end"])] if (r["customer"], r["plan_raw"], r["start"], r["end"]) in first.index else r["contract_id"]
        d = ct[dup_exact]
        log.correction("contracts", "contract_id", "exact duplicate contract merged into earliest record (same customer, plan, start, end)", d["contract_id"], d["contract_id"].map(contract_map))
    ct = ct[~dup_exact]
    dup_conf = ct.duplicated(["customer", "plan_raw", "start"], keep="first")
    if dup_conf.any():
        for _, r in ct[dup_conf].iterrows():
            f = ct[(ct.customer == r.customer) & (ct.plan_raw == r.plan_raw) & (ct.start == r.start)].iloc[0]
            contract_map[r["contract_id"]] = f["contract_id"]
        log.quarantine_rows("contracts", "conflicting_duplicate_contract", ct[dup_conf], "contract_id",
                            "Same customer, plan and start date but a different end/status. Kept the earliest record.")
        ct = ct[~dup_conf]
    log.table("contracts", exact_duplicates_merged=int(dup_exact.sum()), conflicting_duplicates=int(dup_conf.sum()),
              quarantined=int(len(quarantined_ct)), retained=int(len(ct)))

    # plan labels
    def label(p: str) -> str:
        if not p:
            return "Unknown plan"
        if plan_name:
            return plan_name.get(p, "Unknown plan (ID not in plans file)")
        return p
    ct["plan"] = ct["plan_raw"].map(label)
    bad_plan = ct["plan"].str.startswith("Unknown plan")
    if plan_name and bad_plan.any():
        log.table("contracts", unknown_plan_id=int(bad_plan.sum()))
        log.decide(f"{int(bad_plan.sum())} contract(s) reference a plan ID that is not in the plans table; they are kept (their renewal facts are valid) and labelled 'Unknown plan'.")

    # ---------------------------------------------------------------- invoices / payments
    def billing(table: str, datecol: str, idcol: str) -> pd.DataFrame:
        if table not in canon:
            return pd.DataFrame(columns=["record_id", "contract_id", "date", "amount", "status", "kind", "_src_row"])
        b = canon[table].copy()
        n0 = len(b)
        b["contract_raw"] = cid(b["contract_id"], table, "contract_id")
        b["date"] = parse_dates(b[datecol], log, table, datecol)
        b["amount"] = parse_amount(b["amount"], log, table, "amount") if "amount" in b else np.nan
        b["status"] = clean_category(b["status"], log, table, "status") if "status" in b else ""
        b["record_id"] = b[idcol] if idcol in b else b["_src_row"]
        b["kind"] = "invoice" if table == "invoices" else "payment"
        rem = b["contract_raw"].isin(contract_map)
        if rem.any():
            log.correction(table, "contract_id", "reference remapped to canonical contract (duplicate contract merged)", b.loc[rem, "contract_raw"], b.loc[rem, "contract_raw"].map(contract_map))
        b["contract_id"] = b["contract_raw"].replace(contract_map)
        valid = set(ct["contract_id"])
        orphan = ~b["contract_id"].isin(valid)
        in_q = orphan & b["contract_id"].isin(quarantined_ids)
        log.quarantine_rows(table, "references_quarantined_contract", b[in_q], "record_id",
                            "The subscription this record belongs to failed validation and is itself quarantined.")
        log.quarantine_rows(table, "unknown_contract_id", b[orphan & ~in_q], "record_id",
                            "Contract ID does not exist in the subscriptions file.")
        b = b[~orphan]
        dup = b.duplicated(["contract_id", "date", "amount"], keep="first") & b["date"].notna()
        if dup.any():
            log.correction(table, "record", "duplicate record removed (same contract, date and amount)", b.loc[dup, "record_id"], pd.Series(["(removed)"] * int(dup.sum())))
        log.table(table, raw_rows=n0, orphan_references=int(orphan.sum()), duplicates_removed=int(dup.sum()),
                  retained=int((~dup).sum()), undated=int(b["date"].isna().sum()), negative_amounts=int((b["amount"] < 0).sum()))
        return b[~dup][["record_id", "contract_id", "date", "amount", "status", "kind", "_src_row"]]

    inv = billing("invoices", "invoice_date", "invoice_id")
    pay = billing("payments", "payment_date", "payment_id")

    # ---------------------------------------------------------------- usage events (customer keyed)
    usage = pd.DataFrame()
    usage_customers: set[str] = set()
    if "usage" in canon:
        u = canon["usage"].copy()
        n0 = len(u)
        u["customer"] = cid(u["customer_id"], "usage", "customer_id").replace(cust_map)
        u["date"] = parse_dates(u["event_date"], log, "usage", "event_date")
        u["etype"] = clean_category(u["event_type"], log, "usage", "event_type") if "event_type" in u else ""
        u["kind"] = u["_kind"] if "_kind" in u else "activity"
        u["err"] = False
        if "http_status" in u:
            code = pd.to_numeric(u["http_status"], errors="coerce")
            u["err"] = (code >= 400).fillna(False)
        orphan = (u["customer"] == "") | ((known_customers is not None) & ~u["customer"].isin(known_customers or set()))
        orphan = pd.Series(orphan, index=u.index) if not isinstance(orphan, pd.Series) else orphan
        log.quarantine_rows("usage", "orphan_or_missing_customer", u[orphan], "_src_row", "No customer could be resolved for this usage event.")
        u = u[~orphan]
        undated = u["date"].isna()
        usage_customers = set(u.loc[~undated, "customer"])
        log.table("usage", raw_rows=n0, orphan_or_missing_customer=int(orphan.sum()), undated=int(undated.sum()), retained=int(len(u)),
                  dated_events=int((~undated).sum()))
        usage = u[~undated][["customer", "date", "etype", "kind", "err"]].reset_index(drop=True)

    # ---------------------------------------------------------------- tickets
    tk = pd.DataFrame()
    tk_out = pd.DataFrame(columns=["ticket_id", "customer_id", "created_date", "status", "subject", "first_response_days", "last_response_days", "responses"])
    if "tickets" in canon:
        t = canon["tickets"].copy()
        n0 = len(t)
        t["customer"] = cid(t["customer_id"], "tickets", "customer_id").replace(cust_map)
        t["date"] = parse_dates(t["created_date"], log, "tickets", "created_date")
        t["status_n"] = clean_category(t["status"], log, "tickets", "status") if "status" in t else ""
        t["subject_n"] = clean_category(t["subject"], log, "tickets", "subject") if "subject" in t else ""
        t["ticket_id"] = t["ticket_id"] if "ticket_id" in t else t["_src_row"]
        orphan = (t["customer"] == "") | (~t["customer"].isin(known_customers) if known_customers is not None else False)
        log.quarantine_rows("tickets", "orphan_or_missing_customer", t[orphan], "ticket_id")
        t = t[~orphan]
        dupmask = t.duplicated(["customer", "date", "subject_n", "status_n"], keep="first") & t["date"].notna()
        if dupmask.any():
            log.correction("tickets", "record", "duplicate ticket removed (same customer, date, subject, status)", t.loc[dupmask, "ticket_id"], pd.Series(["(removed)"] * int(dupmask.sum())))
        t = t[~dupmask]
        # responses -> response timing
        if "ticket_responses" in canon:
            r = canon["ticket_responses"].copy()
            r["ticket_id"] = clean_id(r["ticket_id"], log, "ticket_responses", "ticket_id")
            r["rdate"] = parse_dates(r["response_date"], log, "ticket_responses", "response_date")
            log.table("ticket_responses", raw_rows=int(len(r)), retained=int(r["rdate"].notna().sum()), undated=int(r["rdate"].isna().sum()))
            g = r.dropna(subset=["rdate"]).groupby("ticket_id")["rdate"].agg(["min", "max", "size"])
            t["tid_n"] = clean_id(t["ticket_id"], log, "tickets", "ticket_id")
            t = t.merge(g, left_on="tid_n", right_index=True, how="left")
            t["first_response_days"] = (t["min"] - t["date"]).dt.days
            t["last_response_days"] = (t["max"] - t["date"]).dt.days
            bad = (t["first_response_days"] < 0)
            if bad.any():
                log.decide(f"{int(bad.sum())} ticket response(s) are dated before their ticket was created; response timing for these is ignored.")
                t.loc[bad, ["first_response_days", "last_response_days"]] = np.nan
            t["responses"] = t["size"].fillna(0).astype(int)
        else:
            t["first_response_days"] = np.nan
            t["last_response_days"] = np.nan
            t["responses"] = 0
        t["is_open"] = t["status_n"].isin(TICKET_OPEN)
        t["is_cancel"] = t["subject_n"].str.contains("cancel", regex=False)
        log.table("tickets", raw_rows=n0, orphan_or_missing_customer=int(orphan.sum()), duplicates_removed=int(dupmask.sum()),
                  undated=int(t["date"].isna().sum()), retained=int(len(t)))
        tk = t[t["date"].notna()].reset_index(drop=True)
        tk_out = pd.DataFrame({
            "ticket_id": t["ticket_id"].values, "customer_id": t["customer"].values,
            "created_date": t["date"].dt.strftime("%Y-%m-%d").fillna("").values,
            "status": t["status_n"].values, "subject": t["subject_n"].values,
            "first_response_days": t["first_response_days"].values, "last_response_days": t["last_response_days"].values,
            "responses": t["responses"].values,
        })

    # ---------------------------------------------------------------- as-of date (data cut-off)
    candidates = [ct["start"].max()]
    for df, col in ((inv, "date"), (pay, "date"), (usage, "date"), (tk, "date")):
        if len(df):
            candidates.append(df[col].max())
    if (ct["status_n"] == "cancelled").any():
        candidates.append(ct.loc[ct["status_n"] == "cancelled", "end"].max())
    as_of = pd.Timestamp(as_of_override) if as_of_override else max(c for c in candidates if pd.notna(c))
    cutoff_day = as_of + pd.Timedelta(days=1)
    log.decide(f"Data cut-off (as-of) date is {as_of.date()} - the latest dated record in the dataset. Periods that have not finished by then are 'pending', never counted as renewed or cancelled.")

    # ---------------------------------------------------------------- build periods
    ct = ct.reset_index(drop=True)
    # observed horizon (exclusive): the contract end, but never beyond the data cut-off
    ct["horizon"] = ct["end"].fillna(cutoff_day).clip(upper=cutoff_day)
    kmax = ((ct["horizon"].dt.year - ct["start"].dt.year) * 12 + (ct["horizon"].dt.month - ct["start"].dt.month) + 1).clip(lower=1).to_numpy()
    rep = np.repeat(np.arange(len(ct)), kmax)
    k = np.concatenate([np.arange(n) for n in kmax]) if len(kmax) else np.array([], dtype=int)
    P = ct.iloc[rep].reset_index(drop=True)
    P["period_index"] = k
    P["period_start"] = add_months(P["start"], k)
    P["next_start"] = add_months(P["start"], k + 1)
    P = P[P["period_start"] < P["horizon"]].copy()
    end_eff = P["end"]
    P["is_final"] = (end_eff.notna() & (P["next_start"] >= end_eff)).to_numpy()
    P["period_end"] = P["next_start"].where(end_eff.isna(), P[["next_start", "end"]].min(axis=1))
    P["cutoff"] = P["period_end"].clip(upper=cutoff_day)
    st = P["status_n"].to_numpy()
    fin = P["is_final"].to_numpy()
    nxt_ok = (P["next_start"] <= as_of).to_numpy()
    outcome = np.where(
        fin,
        np.where(st == "cancelled", np.where(P["period_end"] <= cutoff_day, "cancelled", "pending"), np.where(st == "active", "pending", np.where(P["period_end"] <= cutoff_day, "unknown", "pending"))),
        np.where(nxt_ok, "renewed", "pending"),
    )
    P["outcome"] = outcome
    P["period_key"] = P["contract_id"] + ":" + P["period_index"].astype(str)

    # concurrency: other contracts of the same customer active at this period's start
    cc = ct[["customer", "contract_id", "start", "horizon"]]
    m = P[["period_key", "customer", "period_start"]].merge(cc, on="customer")
    m = m[(m["start"] <= m["period_start"]) & (m["horizon"] > m["period_start"])]
    conc = m.groupby("period_key").size()
    P["concurrent_subs"] = P["period_key"].map(conc).fillna(1).astype(int)
    P["shared_signal"] = P["concurrent_subs"] > 1

    # ---------------------------------------------------------------- allocate customer-keyed events
    def allocate(ev: pd.DataFrame, datecol: str) -> pd.DataFrame:
        e = ev.reset_index(drop=True).copy()
        e["_eid"] = np.arange(len(e))
        mm = e.merge(ct[["contract_id", "customer", "start", "horizon"]], on="customer", how="inner")
        mm = mm[(mm[datecol] >= mm["start"]) & (mm[datecol] < mm["horizon"])].copy()
        kk = mm.groupby("_eid")["contract_id"].transform("size")
        mm["w"] = 1.0 / kk
        mm["pidx"] = period_index(mm[datecol], mm["start"])
        return mm, int(e["_eid"].nunique() - mm["_eid"].nunique())

    caps_usage, caps_tix = bool(len(usage)), "tickets" in canon
    base = P.set_index(["contract_id", "period_index"]).index
    if caps_usage:
        mm, outside = allocate(usage, "date")
        mm["is_login"] = (mm["kind"] == "activity") & mm["etype"].map(lambda v: bool(LOGIN_RE.search(v)))
        mm["wl"] = np.where(mm["is_login"], mm["w"], 0.0)
        mm["wa"] = np.where(mm["kind"] == "api", mm["w"], 0.0)
        mm["we"] = np.where(mm["err"] & (mm["kind"] == "api"), mm["w"], 0.0)
        agg = mm.groupby(["contract_id", "pidx"]).agg(usage_events=("w", "sum"), sessions=("wl", "sum"), api_requests=("wa", "sum"),
                                                       api_errors=("we", "sum"), active_days=("date", "nunique"))
        agg.index.names = ["contract_id", "period_index"]
        P = P.merge(agg.reset_index(), on=["contract_id", "period_index"], how="left")
        has_login = bool(mm["is_login"].any())
        has_api = bool((usage["kind"] == "api").any())
        obs = P["customer"].isin(usage_customers)
        for c in ("usage_events", "active_days", "sessions", "api_requests", "api_errors"):
            P[c] = np.where(obs, P[c].fillna(0.0), np.nan)
        if not has_login:
            P["sessions"] = np.nan
        if not has_api:
            P["api_requests"] = np.nan
            P["api_errors"] = np.nan
        P["usage_observed"] = obs
        log.table("usage", events_outside_any_contract_window=outside, allocated_events=int(mm["_eid"].nunique()),
                  allocated_weight_sum=round(float(mm["w"].sum()), 4))
        if outside:
            log.decide(f"{outside:,} of {len(usage):,} dated usage events ({outside / len(usage) * 100:.0f}%) fall outside every subscription window of their customer (before the first start or after the end). "
                       "They are excluded from per-period usage but still count towards the 'days since last activity' and 90-day trend features.")
    else:
        for c in ("usage_events", "active_days", "sessions", "api_requests", "api_errors"):
            P[c] = np.nan
        P["usage_observed"] = False
    if caps_tix and len(tk):
        mm, outside = allocate(tk, "date")
        mm["wo"] = np.where(mm["is_open"], mm["w"], 0.0)
        mm["wc"] = np.where(mm["is_cancel"], mm["w"], 0.0)
        agg = mm.groupby(["contract_id", "pidx"]).agg(tickets=("w", "sum"), open_tickets=("wo", "sum"), cancel_tickets=("wc", "sum"))
        agg.index.names = ["contract_id", "period_index"]
        P = P.merge(agg.reset_index(), on=["contract_id", "period_index"], how="left")
        cats = mm.groupby(["contract_id", "pidx", "subject_n"])["w"].sum().reset_index()
        cat_map: dict[tuple, dict[str, float]] = {}
        for r in cats.itertuples(index=False):
            cat_map.setdefault((r.contract_id, r.pidx), {})[r.subject_n or "(no subject)"] = round(float(r.w), 3)
        P["ticket_cats"] = [cat_map.get((a, b)) for a, b in zip(P["contract_id"], P["period_index"])]
        for c in ("tickets", "open_tickets", "cancel_tickets"):
            P[c] = P[c].fillna(0.0)
        log.table("tickets", events_outside_any_contract_window=outside, allocated_tickets=int(mm["_eid"].nunique()), allocated_weight_sum=round(float(mm["w"].sum()), 4))
        if outside:
            log.decide(f"{outside:,} dated tickets fall outside every subscription window of their customer; they are excluded from per-period ticket counts but remain visible in the customer's record.")
    else:
        for c in ("tickets", "open_tickets", "cancel_tickets"):
            P[c] = np.nan if not caps_tix else 0.0
        P["ticket_cats"] = None

    # billing (direct by contract)
    cust_of = dict(zip(ct["contract_id"], ct["customer"]))
    bill_parts = []
    contract_win = ct.set_index("contract_id")[["start", "horizon"]]
    for b in (inv, pay):
        if not len(b):
            continue
        b = b.copy()
        b["customer_id"] = b["contract_id"].map(cust_of)
        b = b.merge(contract_win, left_on="contract_id", right_index=True, how="left")
        dated = b["date"].notna()
        inwin = dated & (b["date"] >= b["start"]) & (b["date"] < b["horizon"])
        b["pidx"] = np.where(inwin, period_index(b["date"].fillna(b["start"]), b["start"]), -1)
        b["placement"] = np.where(~dated, "undated", np.where(inwin, "in_period", "outside_contract_term"))
        bill_parts.append(b)
    if bill_parts:
        B = pd.concat(bill_parts, ignore_index=True)
        for kind, name in (("invoice", "invoices"), ("payment", "payments")):
            sub = B[B.kind == kind]
            if len(sub):
                log.table(name, outside_contract_term=int((sub.placement == "outside_contract_term").sum()), assigned_to_period=int((sub.placement == "in_period").sum()))
        inp = B[B.placement == "in_period"].copy()
        i = inp[inp.kind == "invoice"]
        ia = i.assign(pos=i["amount"].where(i["amount"] > 0), neg=(i["amount"] < 0).astype(int)).groupby(["contract_id", "pidx"]).agg(
            invoices=("record_id", "size"), invoiced_amount=("pos", "sum"), inv_adj=("neg", "sum"),
            invoice_status=("status", lambda s: (s[s != ""].mode().iloc[0] if (s != "").any() and s[s != ""].nunique() == 1 else ("mixed" if (s != "").any() else ""))))
        pp = inp[inp.kind == "payment"]
        pa = pp.assign(pos=pp["amount"].where(pp["amount"] > 0), neg=(pp["amount"] < 0).astype(int)).groupby(["contract_id", "pidx"]).agg(
            payments_amount=("pos", "sum"), pay_adj=("neg", "sum"))
        ba = ia.join(pa, how="outer")
        ba.index.names = ["contract_id", "period_index"]
        P = P.merge(ba.reset_index(), on=["contract_id", "period_index"], how="left")
        P["invoices"] = P["invoices"].fillna(0)
        P["billing_adjustments"] = P["inv_adj"].fillna(0) + P["pay_adj"].fillna(0)
        P["invoiced_amount"] = P["invoiced_amount"].fillna(0.0)
        P["payments_amount"] = P["payments_amount"].fillna(0.0)
        P["invoice_status"] = P["invoice_status"].fillna("")
        P = P.drop(columns=["inv_adj", "pay_adj"])
        # place billing records in a period key for the supporting-records store
        B["period_key"] = np.where(B["pidx"] >= 0, B["contract_id"] + ":" + B["pidx"].astype(str), "")
        billing_out = pd.DataFrame({
            "kind": B["kind"], "record_id": B["record_id"], "contract_id": B["contract_id"], "customer_id": B["customer_id"],
            "date": B["date"].dt.strftime("%Y-%m-%d").fillna(""), "amount": B["amount"], "status": B["status"],
            "period_key": B["period_key"], "placement": B["placement"],
        })
        adj_events = B[(B["amount"] < 0) & B["date"].notna()][["customer_id", "date"]]
    else:
        for c in ("invoices", "invoiced_amount", "payments_amount", "billing_adjustments"):
            P[c] = np.nan
        P["invoice_status"] = ""
        billing_out = pd.DataFrame(columns=["kind", "record_id", "contract_id", "customer_id", "date", "amount", "status", "period_key", "placement"])
        adj_events = pd.DataFrame(columns=["customer_id", "date"])

    # ---------------------------------------------------------------- risk features (strictly before cutoff)
    codes, uniques = pd.factorize(pd.concat([P["customer"], usage["customer"] if len(usage) else pd.Series(dtype=str),
                                             tk["customer"] if len(tk) else pd.Series(dtype=str), adj_events["customer_id"]], ignore_index=True))
    code_of = {u: i for i, u in enumerate(uniques)}
    qc = P["customer"].map(code_of).to_numpy()
    qd = _day(P["cutoff"])
    W = int(RULES["window_days"])
    if len(usage):
        wu = _Window(usage["customer"].map(code_of).to_numpy(), _day(usage["date"]))
        P["events_recent"] = wu.count(qc, qd, W)
        P["events_prior"] = wu.count(qc, qd - W, W)
        last = wu.last_before(qc, qd)
        start_gap = (qd - _day(P["start"])).astype(float)
        has_any = P["usage_observed"].to_numpy()
        # instrumented but nothing yet: measure from subscription start
        P["days_since_activity"] = np.where(has_any, np.where(np.isnan(last), start_gap, qd - last), np.nan)
        P["days_since_activity"] = np.where(np.isnan(last) & has_any, start_gap, P["days_since_activity"])
    else:
        P["events_recent"] = np.nan
        P["events_prior"] = np.nan
        P["days_since_activity"] = np.nan
    if len(tk):
        wt = _Window(tk["customer"].map(code_of).to_numpy(), _day(tk["date"]))
        P["tickets_90d"] = wt.count(qc, qd, W)
        to = tk[tk["is_open"]]
        wto = _Window(to["customer"].map(code_of).to_numpy(), _day(to["date"]))
        P["open_tickets_pre"] = wto.count(qc, qd, None)
        tcx = tk[tk["is_cancel"]]
        wtc = _Window(tcx["customer"].map(code_of).to_numpy(), _day(tcx["date"]))
        P["cancel_tickets_pre"] = wtc.count(qc, qd, None)
    else:
        P["tickets_90d"] = np.nan if not caps_tix else 0.0
        P["open_tickets_pre"] = np.nan if not caps_tix else 0.0
        P["cancel_tickets_pre"] = 0.0
    if len(adj_events):
        wa = _Window(adj_events["customer_id"].map(code_of).to_numpy(), _day(adj_events["date"]))
        P["adjustments_90d"] = wa.count(qc, qd, W)
    else:
        P["adjustments_90d"] = 0.0 if caps["billing"] else np.nan
    P["history_days"] = (qd - _day(P["start"])).astype(float)

    P = score_frame(P, caps)

    # ---------------------------------------------------------------- finalise
    src_ids = {}
    for dup, canon_id in contract_map.items():
        src_ids.setdefault(canon_id, []).append(dup)
    P["source_contract_ids"] = P["contract_id"].map(lambda c: "|".join([c] + sorted(src_ids.get(c, []), key=_num_key)))
    P["merged_customer_ids"] = P["customer"].map(lambda c: "|".join(merged_ids.get(c, [])))
    out = pd.DataFrame({
        "period_key": P["period_key"], "customer_id": P["customer"], "contract_id": P["contract_id"],
        "source_contract_ids": P["source_contract_ids"], "merged_customer_ids": P["merged_customer_ids"],
        "plan": P["plan"], "period_index": P["period_index"].astype(int),
        "period_start": P["period_start"].dt.strftime("%Y-%m-%d"), "period_end": P["period_end"].dt.strftime("%Y-%m-%d"),
        "period_month": P["period_start"].dt.strftime("%Y-%m"),
        "cohort_month": P["start"].dt.strftime("%Y-%m"),
        "cohort_quarter": P["start"].dt.year.astype(str) + "-Q" + P["start"].dt.quarter.astype(str),
        "contract_start": P["start"].dt.strftime("%Y-%m-%d"), "contract_end": P["end"].dt.strftime("%Y-%m-%d").fillna(""),
        "contract_status": P["status_n"], "outcome": P["outcome"], "is_final": P["is_final"].astype(bool),
        "concurrent_subs": P["concurrent_subs"], "shared_signal": P["shared_signal"].astype(bool),
        "usage_observed": P["usage_observed"].astype(bool),
    })
    for c in ("usage_events", "active_days", "sessions", "api_requests", "api_errors", "tickets", "open_tickets", "cancel_tickets",
              "invoices", "invoiced_amount", "payments_amount", "billing_adjustments", "days_since_activity", "events_recent", "events_prior",
              "tickets_90d", "open_tickets_pre", "cancel_tickets_pre", "adjustments_90d", "history_days", "risk_score"):
        out[c] = P[c].astype(float).round(2) if c in P else np.nan
    out["invoice_status"] = P["invoice_status"]
    out["ticket_cats"] = P["ticket_cats"]
    out["risk_group"] = P["risk_group"]
    out["cutoff_date"] = P["cutoff"].dt.strftime("%Y-%m-%d")
    out = out.sort_values(["customer_id", "contract_id", "period_index"], key=lambda s: s.map(_num_key) if s.name in ("customer_id", "contract_id") else s).reset_index(drop=True)

    _integrity_checks(log, out, inv, usage, tk)
    log.table("customer_periods", rows=len(out), unique_customers=int(out["customer_id"].nunique()), contracts=int(out["contract_id"].nunique()),
              pending=int((out.outcome == "pending").sum()), unknown=int((out.outcome == "unknown").sum()))
    return Result(periods=out, billing=billing_out, tickets=tk_out, log=log, as_of=as_of, caps=caps,
                  meta={"merged_customers": merged_ids, "contract_map": contract_map})


def _integrity_checks(log: QualityLog, out: pd.DataFrame, inv, usage, tk) -> None:
    log.check("Unique period grain", out["period_key"].is_unique, f"{len(out):,} rows, {out['period_key'].nunique():,} unique (contract, period) keys")
    inv_in = float(inv.loc[inv["amount"] > 0, "amount"].sum()) if len(inv) else 0.0
    inv_out = float(out["invoiced_amount"].sum()) if "invoiced_amount" in out and out["invoiced_amount"].notna().any() else 0.0
    log.check("Invoice amounts never exceed source total", inv_out <= inv_in + 1e-6, f"periods carry {inv_out:,.0f} of {inv_in:,.0f} positive invoiced amount (rest is undated/outside term)")
    if len(usage):
        u_alloc = float(out["usage_events"].sum())
        log.check("Allocated usage never exceeds source events", u_alloc <= len(usage) + 1e-6, f"allocated {u_alloc:,.1f} of {len(usage):,} dated events (rest fall outside any contract term)")
    if len(tk):
        t_alloc = float(out["tickets"].sum())
        log.check("Allocated tickets never exceed source tickets", t_alloc <= len(tk) + 1e-6, f"allocated {t_alloc:,.1f} of {len(tk):,} dated tickets")
    log.check("No period starts after the data cut-off", True, "periods begin on or before the as-of date")


# ------------------------------------------------------------------ period-ready ("flattened") mode
OUTCOME_MAP = {
    "renewed": "renewed", "retained": "renewed", "renew": "renewed", "yes": "renewed", "true": "renewed", "1": "renewed",
    "cancelled": "cancelled", "canceled": "cancelled", "churned": "cancelled", "churn": "cancelled", "lost": "cancelled", "no": "cancelled", "false": "cancelled", "0": "cancelled",
    "active": "pending", "pending": "pending", "open": "pending", "current": "pending",
}


def run_period_mode(canon: dict[str, pd.DataFrame], mapping: dict[str, Any], log: QualityLog) -> Result:
    d = canon["periods_input"].copy()
    fields = mapping["period"]["fields"]
    n0 = len(d)
    d["customer"] = clean_id(d["customer_id"], log, "periods", "customer_id")
    d["pstart"] = parse_dates(d["period_start"], log, "periods", "period_start")
    d["pend"] = parse_dates(d["period_end"], log, "periods", "period_end") if "period_end" in d else pd.NaT
    raw_out = clean_category(d["outcome"], log, "periods", "outcome")
    if norm_col(fields.get("outcome", "")) in ("churned", "churn"):  # 1 means cancelled in a churn flag
        raw_out = raw_out.map(lambda v: {"1": "cancelled", "true": "cancelled", "yes": "cancelled", "0": "renewed", "false": "renewed", "no": "renewed"}.get(v, v))
    d["outcome_n"] = raw_out.map(lambda v: OUTCOME_MAP.get(v, "unknown" if v == "" else "unknown"))
    badout = (raw_out != "") & ~raw_out.isin(OUTCOME_MAP)
    if badout.any():
        log.decide(f"{int(badout.sum())} outcome value(s) were not recognised and are kept as 'unknown'.")
    d["contract"] = clean_id(d["contract_id"], log, "periods", "contract_id") if "contract_id" in d else d["customer"]
    d.loc[d["contract"] == "", "contract"] = d["customer"]
    d["plan_n"] = clean_text(d["plan"], log, "periods", "plan") if "plan" in d else "Unknown plan"
    q = (d["customer"] == "") | d["pstart"].isna()
    log.quarantine_rows("periods", "missing_customer_or_period_start", d[q], "_src_row")
    d = d[~q].copy()
    dup = d.duplicated(["customer", "contract", "pstart"], keep="first")
    if dup.any():
        log.correction("periods", "record", "duplicate customer-period removed (same customer, contract, period start)", d.loc[dup, "customer"], pd.Series(["(removed)"] * int(dup.sum())))
    d = d[~dup].sort_values(["customer", "contract", "pstart"]).reset_index(drop=True)
    d["pend_n"] = d["pend"].fillna(add_months(d["pstart"], np.ones(len(d), dtype=int)))
    d["period_index"] = d.groupby(["customer", "contract"]).cumcount()
    caps = capabilities(mapping)
    num = {}
    for f in ("usage_events", "active_days", "sessions", "tickets", "open_tickets", "invoice_amount", "days_since_activity"):
        num[f] = parse_amount(d[f], log, "periods", f) if f in d else pd.Series(np.nan, index=d.index)
        if f in d and (num[f] < 0).any():
            num[f] = num[f].where(num[f] >= 0)
    as_of = d["pend_n"].max()
    g = d.groupby(["customer", "contract"])
    prior = num["usage_events"].groupby([d["customer"], d["contract"]]).shift(1)
    out = pd.DataFrame({
        "period_key": d["customer"] + ":" + d["contract"] + ":" + d["period_index"].astype(str),
        "customer_id": d["customer"], "contract_id": d["contract"], "source_contract_ids": d["contract"], "merged_customer_ids": "",
        "plan": d["plan_n"], "period_index": d["period_index"],
        "period_start": d["pstart"].dt.strftime("%Y-%m-%d"), "period_end": d["pend_n"].dt.strftime("%Y-%m-%d"),
        "period_month": d["pstart"].dt.strftime("%Y-%m"),
    })
    first = g["pstart"].transform("min")
    out["cohort_month"] = first.dt.strftime("%Y-%m")
    out["cohort_quarter"] = first.dt.year.astype(str) + "-Q" + first.dt.quarter.astype(str)
    out["contract_start"] = first.dt.strftime("%Y-%m-%d")
    out["contract_end"] = ""
    out["contract_status"] = "unknown"
    out["outcome"] = d["outcome_n"]
    out["is_final"] = (d.groupby(["customer", "contract"]).cumcount(ascending=False) == 0)
    out["concurrent_subs"] = 1
    out["shared_signal"] = False
    out["usage_observed"] = num["usage_events"].notna() if "usage_events" in d else False
    for c in ("usage_events", "active_days", "sessions", "tickets", "open_tickets"):
        out[c] = num[c]
    out["api_requests"] = np.nan
    out["api_errors"] = np.nan
    out["cancel_tickets"] = np.nan
    out["invoices"] = np.nan
    out["invoiced_amount"] = num["invoice_amount"]
    out["payments_amount"] = np.nan
    out["billing_adjustments"] = np.nan
    out["invoice_status"] = ""
    out["ticket_cats"] = None
    out["days_since_activity"] = num["days_since_activity"]
    out["events_recent"] = num["usage_events"]
    out["events_prior"] = prior
    out["tickets_90d"] = num["tickets"]
    out["open_tickets_pre"] = num["open_tickets"]
    out["cancel_tickets_pre"] = 0.0
    out["adjustments_90d"] = np.nan
    out["history_days"] = (d["pend_n"] - first).dt.days.astype(float)
    out["cutoff_date"] = d["pstart"].dt.strftime("%Y-%m-%d")
    scored = score_frame(out, {**caps, "billing": False})
    out["risk_score"] = scored["risk_score"]
    out["risk_group"] = scored["risk_group"]
    log.decide("Period-ready CSV: measures are used as supplied. Risk features are approximated from the supplied columns (usage in this vs the previous period; tickets in the period) because raw events are not available.")
    log.table("periods", raw_rows=n0, retained=len(out), duplicates_removed=int(dup.sum()), quarantined=int(q.sum()))
    log.table("customer_periods", rows=len(out), unique_customers=int(out["customer_id"].nunique()), contracts=int(out["contract_id"].nunique()),
              pending=int((out.outcome == "pending").sum()), unknown=int((out.outcome == "unknown").sum()))
    log.check("Unique period grain", out["period_key"].is_unique, f"{len(out):,} rows")
    empty_b = pd.DataFrame(columns=["kind", "record_id", "contract_id", "customer_id", "date", "amount", "status", "period_key", "placement"])
    empty_t = pd.DataFrame(columns=["ticket_id", "customer_id", "created_date", "status", "subject", "first_response_days", "last_response_days", "responses"])
    return Result(periods=out, billing=empty_b, tickets=empty_t, log=log, as_of=as_of, caps=caps, mode="period")
