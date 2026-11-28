"""All dashboard analytics. Pure functions over the (filtered) customer-period DataFrame.

Conventions
* "eligible" record = outcome is renewed or cancelled (pending/unknown never enter a rate denominator).
* every rate carries n, a Wilson 95% interval and a small-sample flag (n<30 insufficient, n<100 caution).
* group comparisons use contract-clustered standard errors because periods of one contract are not independent.
* wording is associative, never causal."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from ..pipeline.risk import RULES, RULE_DOCS, GROUP_DOCS, explain

MIN_N = 30
CAUTION_N = 100
RISK_ORDER = ["high", "moderate", "low", "insufficient"]


@dataclass
class Filters:
    date_from: str | None = None      # YYYY-MM (billing month)
    date_to: str | None = None
    period: str | None = None         # single billing month YYYY-MM
    plans: list[str] = field(default_factory=list)
    outcomes: list[str] = field(default_factory=list)
    risk_groups: list[str] = field(default_factory=list)
    q: str | None = None
    exclude_shared: bool = False

    def key(self) -> str:
        return repr((self.date_from, self.date_to, self.period, tuple(self.plans), tuple(self.outcomes), tuple(self.risk_groups), self.q, self.exclude_shared))


def apply_filters(df: pd.DataFrame, f: Filters) -> pd.DataFrame:
    m = pd.Series(True, index=df.index)
    if f.date_from:
        m &= df["period_month"] >= f.date_from
    if f.date_to:
        m &= df["period_month"] <= f.date_to
    if f.period:
        m &= df["period_month"] == f.period
    if f.plans:
        m &= df["plan"].isin(f.plans)
    if f.outcomes:
        m &= df["outcome"].isin(f.outcomes)
    if f.risk_groups:
        m &= df["risk_group"].isin(f.risk_groups)
    if f.q:
        q = f.q.strip().lower()
        m &= df["customer_id"].str.lower().str.contains(q, regex=False) | df["contract_id"].str.lower().str.contains(q, regex=False)
    if f.exclude_shared:
        m &= ~df["shared_signal"]
    return df[m]


# ---------------------------------------------------------------- stats helpers
def clean(o: Any) -> Any:
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return None if (math.isnan(o) or math.isinf(o)) else round(float(o), 4)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, pd.Timestamp):
        return o.strftime("%Y-%m-%d")
    return o


def wilson(k: float, n: float, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def flag_n(n: int) -> str:
    return "insufficient" if n < MIN_N else ("caution" if n < CAUTION_N else "ok")


def rate(k: int, n: int) -> dict[str, Any]:
    lo, hi = wilson(k, n)
    return {"k": int(k), "n": int(n), "rate": (k / n if n else None), "lo": lo, "hi": hi, "flag": flag_n(int(n))}


def eligible(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["outcome"].isin(["renewed", "cancelled"])]


def _cluster_mean(y: pd.Series, cl: pd.Series) -> tuple[float, float, int]:
    y = y.dropna()
    n = len(y)
    if n == 0:
        return (float("nan"), float("nan"), 0)
    mu = y.mean()
    e = (y - mu)
    s = e.groupby(cl.loc[y.index]).sum()
    c = len(s)
    var = (s ** 2).sum() / (n ** 2) * (c / (c - 1) if c > 1 else 1)
    return (mu, math.sqrt(var), n)


def compare(df: pd.DataFrame, col: str, label: str, unit: str = "") -> dict[str, Any]:
    """Cancelled vs renewed mean of `col` with a contract-clustered 95% interval on the difference."""
    e = eligible(df)
    a, b = e[e.outcome == "renewed"], e[e.outcome == "cancelled"]
    ma, sa, na = _cluster_mean(a[col], a["contract_id"])
    mb, sb, nb = _cluster_mean(b[col], b["contract_id"])
    out = {"measure": label, "col": col, "unit": unit, "renewed": ma, "cancelled": mb, "n_renewed": na, "n_cancelled": nb}
    if na and nb and not any(math.isnan(x) for x in (sa, sb)):
        d = mb - ma
        se = math.sqrt(sa ** 2 + sb ** 2)
        out.update({"diff": d, "lo": d - 1.96 * se, "hi": d + 1.96 * se})
        out["clear"] = bool((d - 1.96 * se > 0) or (d + 1.96 * se < 0))
        out["rel_pct"] = (d / ma * 100) if ma else None
    else:
        out.update({"diff": None, "lo": None, "hi": None, "clear": False, "rel_pct": None})
    out["flag"] = flag_n(min(na, nb))
    # same-month check: cancellations bunch up late in the data window, so compare within each billing month
    adj = None
    if na and nb and "period_month" in e:
        num = den = 0.0
        for _, g in e.groupby("period_month"):
            ga, gb = g[g.outcome == "renewed"][col].dropna(), g[g.outcome == "cancelled"][col].dropna()
            if len(ga) >= 5 and len(gb) >= 1:
                num += (gb.mean() - ga.mean()) * len(gb)
                den += len(gb)
        adj = num / den if den else None
    out["adjusted_diff"] = adj
    out["robust"] = bool(out["clear"] and adj is not None and (adj * out["diff"] > 0) and abs(adj) >= 0.5 * abs(out["diff"])) if out["diff"] is not None else False
    return out


# ---------------------------------------------------------------- overview
def kpis(df: pd.DataFrame, caps: dict[str, Any]) -> dict[str, Any]:
    e = eligible(df)
    k_ren, k_can = int((e.outcome == "renewed").sum()), int((e.outcome == "cancelled").sum())
    obs = df[df.usage_observed]
    queue = df[(df.outcome == "pending") & df.risk_group.isin(["high", "moderate"])]
    out = {
        "customers": int(df.customer_id.nunique()), "contracts": int(df.contract_id.nunique()), "periods": int(len(df)),
        "eligible": int(len(e)), "renewed": k_ren, "cancelled": k_can,
        "pending": int((df.outcome == "pending").sum()), "unknown": int((df.outcome == "unknown").sum()),
        "renewal": rate(k_ren, len(e)), "cancellation": rate(k_can, len(e)),
        "review_queue": int(len(queue)), "review_high": int((queue.risk_group == "high").sum()),
        "pending_total": int((df.outcome == "pending").sum()),
    }
    out["avg_usage"] = float(obs.usage_events.mean()) if caps.get("usage") and len(obs) else None
    out["active_period_share"] = float((obs.usage_events > 0).mean()) if caps.get("usage") and len(obs) else None
    out["avg_tickets"] = float(df.tickets.mean()) if caps.get("support") and len(df) and df.tickets.notna().any() else None
    out["usage_observed_share"] = float(df.usage_observed.mean()) if caps.get("usage") and len(df) else None
    return out


def monthly_trend(df: pd.DataFrame) -> list[dict[str, Any]]:
    e = eligible(df)
    if e.empty:
        return []
    g = e.groupby("period_month").outcome.agg(n="size", k=lambda s: int((s == "cancelled").sum()))
    out = []
    for m, r in g.iterrows():
        rr = rate(int(r.k), int(r.n))
        out.append({"month": m, "eligible": int(r.n), "cancelled": int(r.k), "renewed": int(r.n - r.k),
                    "renewal_rate": None if rr["flag"] == "insufficient" else 1 - rr["rate"], "cancel_rate": rr["rate"], "flag": rr["flag"]})
    return out


def by_group(df: pd.DataFrame, col: str) -> list[dict[str, Any]]:
    out = []
    for key, g in df.groupby(col):
        e = eligible(g)
        k = int((e.outcome == "cancelled").sum())
        r = rate(k, len(e))
        out.append({"group": key, "periods": int(len(g)), "contracts": int(g.contract_id.nunique()), "customers": int(g.customer_id.nunique()),
                    "eligible": int(len(e)), "cancelled": k, "renewal_rate": None if r["rate"] is None else 1 - r["rate"],
                    "renewal_lo": None if r["rate"] is None else 1 - r["hi"], "renewal_hi": None if r["rate"] is None else 1 - r["lo"],
                    "cancel_rate": r["rate"], "flag": r["flag"],
                    "avg_usage": float(g[g.usage_observed].usage_events.mean()) if g.usage_observed.any() else None})
    return out


def overview(df: pd.DataFrame, caps: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    k = kpis(df, caps)
    comp = []
    if caps.get("usage"):
        obs = df[df.usage_observed]
        comp.append(compare(obs, "usage_events", "Usage events per period", "events"))
        comp.append(compare(obs, "active_days", "Active days per period", "days"))
        comp.append(compare(obs, "days_since_activity", "Days since last activity at cutoff", "days"))
    if caps.get("support"):
        comp.append(compare(df, "tickets", "Support tickets per period", "tickets"))
    plans = sorted(by_group(df, "plan"), key=lambda r: -r["periods"])
    rg = df.groupby("risk_group").size().reindex(RISK_ORDER).fillna(0).astype(int)
    q = df[(df.outcome == "pending") & df.risk_group.isin(RISK_ORDER)].groupby("risk_group").size().reindex(RISK_ORDER).fillna(0).astype(int)
    out = {
        "kpis": k, "trend": monthly_trend(df), "plans": plans, "comparison": comp,
        "risk_distribution": [{"group": g, "records": int(rg[g]), "pending": int(q[g])} for g in RISK_ORDER],
        "outcome_mix": [{"outcome": o, "records": int((df.outcome == o).sum())} for o in ("renewed", "cancelled", "pending", "unknown")],
        "as_of": meta.get("as_of"),
    }
    out["interpretation"] = interpret(k, comp, out, caps)
    return out


def _f(v: float) -> str:
    a = abs(v)
    return f"{v:.1f}" if a >= 10 else (f"{v:.2f}" if a >= 1 else f"{v:.3f}")


def interpret(k: dict[str, Any], comp: list[dict[str, Any]], ov: dict[str, Any], caps: dict[str, Any]) -> list[dict[str, str]]:
    notes: list[dict[str, str]] = []
    r = k["renewal"]
    if r["n"]:
        notes.append({"title": "Renewal outcome", "tone": "info",
                      "text": f"Across {r['n']:,} billing periods with a known outcome, {r['rate'] * 100:.1f}% renewed and {k['cancellation']['rate'] * 100:.1f}% ended in cancellation "
                              f"(95% interval for cancellation {k['cancellation']['lo'] * 100:.1f}\u2013{k['cancellation']['hi'] * 100:.1f}%). {k['pending']:,} periods are still pending and are excluded from these rates."})
    tr = [t for t in ov.get("trend", []) if t["flag"] != "insufficient"]
    if len(tr) >= 12:
        early, late = tr[:6], tr[-6:]
        er = sum(t["cancelled"] for t in early) / max(1, sum(t["eligible"] for t in early))
        lr = sum(t["cancelled"] for t in late) / max(1, sum(t["eligible"] for t in late))
        if er > 0 and lr / er >= 1.5:
            notes.append({"title": "Cancellations are rising over time", "tone": "caution",
                          "text": f"The monthly cancellation rate was {er * 100:.1f}% across the first six months shown ({early[0]['month']} to {early[-1]['month']}) and {lr * 100:.1f}% across the latest six ({late[0]['month']} to {late[-1]['month']}). "
                                  "Because of this, differences between renewed and cancelled periods can partly reflect timing and subscription age; each comparison below is re-checked within the same billing month."})
    for c in comp:
        if c["diff"] is None:
            continue
        name = c["measure"].lower()
        very_rare = c["col"] in ("tickets",) and max(c["renewed"] or 0, c["cancelled"] or 0) < 0.01
        if c["flag"] == "insufficient":
            notes.append({"title": c["measure"], "tone": "caution", "text": f"Too few records (n={min(c['n_renewed'], c['n_cancelled'])}) to compare {name} between renewed and cancelled periods."})
        elif very_rare:
            notes.append({"title": c["measure"], "tone": "caution", "text": f"Ticket volume is very low ({_f(c['renewed'] * 100)} per 100 renewed periods versus {_f(c['cancelled'] * 100)} per 100 cancelled), so any difference rests on a handful of tickets and should not be over-read."})
        elif c["robust"]:
            direction = "lower" if c["diff"] < 0 else "higher"
            pct = f" ({abs(c['rel_pct']):.0f}% {direction})" if c.get("rel_pct") is not None else ""
            notes.append({"title": c["measure"], "tone": "signal", "text": f"Periods that ended in cancellation averaged {_f(c['cancelled'])} versus {_f(c['renewed'])} for renewed periods{pct}. The 95% interval for the difference ({_f(c['lo'])} to {_f(c['hi'])}) excludes zero "
                                                                       f"and the gap persists within the same billing month ({_f(c['adjusted_diff'])}). This is an association, not proof of cause."})
        elif c["clear"]:
            notes.append({"title": c["measure"], "tone": "caution", "text": f"Cancelled periods averaged {_f(c['cancelled'])} versus {_f(c['renewed'])} for renewed ones, but the gap largely disappears when compared within the same billing month ({_f(c['adjusted_diff']) if c['adjusted_diff'] is not None else 'n/a'}), so it may reflect timing rather than behaviour."})
        else:
            notes.append({"title": c["measure"], "tone": "neutral", "text": f"No clear difference in {name}: {_f(c['cancelled'])} for cancelled versus {_f(c['renewed'])} for renewed periods (interval {_f(c['lo'])} to {_f(c['hi'])} includes zero)."})
    if k["review_queue"]:
        notes.append({"title": "Review groups", "tone": "info", "text": f"{k['review_queue']:,} currently pending subscriptions fall in the high or moderate review groups. Groups are rule-based triage, not predicted cancellations."})
    if caps.get("unavailable"):
        for msg in caps["unavailable"].values():
            notes.append({"title": "Not available", "tone": "caution", "text": msg})
    return notes


# ---------------------------------------------------------------- cohorts
def km_retention(df: pd.DataFrame, group_col: str, max_k: int = 24) -> list[dict[str, Any]]:
    """Kaplan-Meier style retention: share of a cohort still subscribed after k monthly periods,
    using only periods whose outcome is known (so pending/censored periods never count as retained)."""
    e = eligible(df)
    if e.empty:
        return []
    out = []
    for coh, g in e.groupby(group_col):
        n_ct = int(df[df[group_col] == coh].contract_id.nunique())
        at = g.groupby("period_index").size()
        ca = g[g.outcome == "cancelled"].groupby("period_index").size()
        surv, cells = 1.0, []
        for k in range(0, max_k):
            n = int(at.get(k, 0))
            if n == 0:
                break
            c = int(ca.get(k, 0))
            surv *= 1 - c / n
            cells.append({"k": k + 1, "retention": surv, "at_risk": n, "flag": flag_n(n)})
        out.append({"cohort": coh, "contracts": n_ct, "cells": cells})
    return sorted(out, key=lambda r: r["cohort"])


def tenure_hazard(df: pd.DataFrame) -> list[dict[str, Any]]:
    e = eligible(df)
    bins = [(0, 0, "Month 1"), (1, 2, "Months 2-3"), (3, 5, "Months 4-6"), (6, 11, "Months 7-12"), (12, 23, "Months 13-24"), (24, 999, "Month 25+")]
    out = []
    for lo, hi, lab in bins:
        g = e[(e.period_index >= lo) & (e.period_index <= hi)]
        r = rate(int((g.outcome == "cancelled").sum()), len(g))
        out.append({"band": lab, **r})
    return out


def cohorts(df: pd.DataFrame, caps: dict[str, Any]) -> dict[str, Any]:
    comp = []
    if caps.get("usage"):
        obs = df[df.usage_observed]
        for col, lab in (("usage_events", "Usage events per period"), ("active_days", "Active days per period"), ("sessions", "Sessions (logins) per period")):
            if obs[col].notna().any():
                comp.append(compare(obs, col, lab))
    if caps.get("support"):
        comp.append(compare(df, "tickets", "Support tickets per period"))
    comp.append(compare(df, "period_index", "Subscription age at period (months)"))
    return {
        "retention_quarterly": km_retention(df, "cohort_quarter"),
        "retention_overall": (km_retention(df.assign(_all="All subscriptions"), "_all") or [None])[0],
        "by_plan": sorted(by_group(df, "plan"), key=lambda r: -r["eligible"]),
        "by_month": sorted(by_group(df, "period_month"), key=lambda r: r["group"]),
        "hazard": tenure_hazard(df), "comparison": comp,
        "notes": ["Retention uses only periods with a known outcome. Cells with fewer than 30 subscriptions at risk are marked as small-sample.",
                  "Comparison intervals are clustered by contract because periods of one subscription are not independent."],
    }


# ---------------------------------------------------------------- engagement
def _buckets(s: pd.Series, edges: list[float], labels: list[str]) -> pd.Series:
    return pd.cut(s, bins=edges, labels=labels, right=True, include_lowest=True)


def engagement(df: pd.DataFrame, caps: dict[str, Any]) -> dict[str, Any]:
    if not caps.get("usage"):
        return {"available": False, "reason": caps.get("unavailable", {}).get("usage", "No usage data.")}
    obs = df[df.usage_observed]
    if obs.empty:
        return {"available": True, "empty": True, "reason": "No records with observed usage in the current filter."}
    e = eligible(obs)
    # distribution of events per period by outcome
    labels = ["0", "0\u20131", "1\u20132", "2\u20134", "4+"]
    edges = [-0.001, 0.0, 1.0, 2.0, 4.0, 1e9]
    ee = e.assign(bucket=_buckets(e.usage_events, edges, labels))
    dist = []
    for lab in labels:
        row = {"bucket": lab}
        for o in ("renewed", "cancelled"):
            sub = ee[ee.outcome == o]
            row[o] = float((sub.bucket == lab).mean()) if len(sub) else None
        dist.append(row)
    trend = obs.groupby("period_month").agg(avg_events=("usage_events", "mean"), active_share=("usage_events", lambda s: float((s > 0).mean())), n=("usage_events", "size")).reset_index()
    # recency segments
    seg_labels = ["Recent (<30 days)", "Cooling (30-89)", "Quiet (90-179)", "Dormant (180+)"]
    seg = e.assign(seg=_buckets(e.days_since_activity, [-1, 29.99, 89.99, 179.99, 1e9], seg_labels))
    segs = []
    for lab in seg_labels:
        g = seg[seg.seg == lab]
        r = rate(int((g.outcome == "cancelled").sum()), len(g))
        segs.append({"segment": lab, **r})
    # direction of change
    d = e[(e.events_prior >= RULES["decline_min_prior_events"])]
    ratio = d.events_recent / d.events_prior
    dirn = np.where(ratio <= 1 - RULES["decline_ratio"], "Declining (-50% or more)", np.where(ratio >= 1.5, "Growing (+50% or more)", "Stable"))
    changes = []
    for lab in ("Declining (-50% or more)", "Stable", "Growing (+50% or more)"):
        g = d[dirn == lab]
        changes.append({"segment": lab, **rate(int((g.outcome == "cancelled").sum()), len(g))})
    by_outcome = []
    for o in ("renewed", "cancelled", "pending"):
        g = obs[obs.outcome == o]
        if len(g):
            by_outcome.append({"outcome": o, "periods": int(len(g)), "avg_events": float(g.usage_events.mean()), "avg_active_days": float(g.active_days.mean()),
                               "avg_sessions": float(g.sessions.mean()) if g.sessions.notna().any() else None,
                               "avg_api": float(g.api_requests.mean()) if g.api_requests.notna().any() else None,
                               "active_share": float((g.usage_events > 0).mean())})
    return {
        "available": True,
        "totals": {"events": float(obs.usage_events.sum()), "active_days": float(obs.active_days.sum()),
                   "sessions": float(obs.sessions.sum()) if obs.sessions.notna().any() else None,
                   "api_requests": float(obs.api_requests.sum()) if obs.api_requests.notna().any() else None,
                   "records_observed": int(len(obs)), "records_total": int(len(df)),
                   "unobserved_share": float(1 - len(obs) / len(df)) if len(df) else None},
        "by_outcome": by_outcome, "distribution": dist, "trend": trend.to_dict("records"),
        "recency_segments": segs, "activity_change": changes,
        "comparison": [compare(obs, "usage_events", "Usage events per period"), compare(obs, "active_days", "Active days per period"),
                       compare(obs, "days_since_activity", "Days since last activity")],
        "notes": ["Records for customers with no usage telemetry are excluded from usage averages (missing is not zero).",
                  "Usage events are allocated across a customer's concurrent subscriptions, so counts can be fractional.",
                  "Session duration is not present in the source data and is therefore not reported."],
    }


# ---------------------------------------------------------------- support
def support(df: pd.DataFrame, caps: dict[str, Any], tickets: pd.DataFrame | None) -> dict[str, Any]:
    if not caps.get("support"):
        return {"available": False, "reason": caps.get("unavailable", {}).get("support", "No ticket data.")}
    e = eligible(df)
    has = e.assign(bucket=np.where(e.tickets >= 0.5, "1+ tickets", "No tickets"))
    buckets = []
    for lab in ("No tickets", "1+ tickets"):
        g = has[has.bucket == lab]
        buckets.append({"segment": lab, **rate(int((g.outcome == "cancelled").sum()), len(g))})
    by_outcome = []
    for o in ("renewed", "cancelled", "pending"):
        g = df[df.outcome == o]
        if len(g):
            by_outcome.append({"outcome": o, "periods": int(len(g)), "tickets_per_100": float(g.tickets.mean() * 100), "share_with_ticket": float((g.tickets >= 0.5).mean()),
                               "open_per_100": float(g.open_tickets.mean() * 100)})
    # category mix (weights, by outcome)
    cat: dict[str, dict[str, float]] = {}
    for o, cats in zip(df.outcome, df.ticket_cats):
        if isinstance(cats, dict):
            for c, w in cats.items():
                cat.setdefault(c, {"renewed": 0.0, "cancelled": 0.0, "pending": 0.0, "unknown": 0.0})[o] += float(w)
    cats = sorted(({"category": c, **v, "total": sum(v.values())} for c, v in cat.items()), key=lambda r: -r["total"])[:12]
    tot, op = float(df.tickets.sum()), float(df.open_tickets.sum())
    timing = None
    ticket_status = []
    if tickets is not None and len(tickets):
        t = tickets[tickets.customer_id.isin(set(df.customer_id))]
        ticket_status = [{"status": s, "tickets": int(n)} for s, n in t.status.value_counts().items()]
        fr = t.first_response_days.dropna()
        lr = t[t.status.isin(["resolved", "closed", "solved"])].last_response_days.dropna()
        timing = {"tickets": int(len(t)), "with_response": int(len(fr)),
                  "median_first_response_days": float(fr.median()) if len(fr) else None,
                  "p90_first_response_days": float(fr.quantile(0.9)) if len(fr) else None,
                  "median_time_to_last_response_days": float(lr.median()) if len(lr) else None,
                  "note": "Resolution time is approximated by the gap between ticket creation and the last recorded response (no resolved-at timestamp exists)."}
    return {
        "available": True,
        "totals": {"tickets": tot, "open_share": (op / tot) if tot else None, "cancel_requests": float(df.cancel_tickets.sum()) if df.cancel_tickets.notna().any() else None},
        "by_outcome": by_outcome, "ticket_buckets": buckets, "categories": cats, "status": ticket_status, "timing": timing,
        "comparison": [compare(df, "tickets", "Support tickets per period")],
        "notes": ["Ticket counts are allocated across a customer's concurrent subscriptions and may be fractional.",
                  "Cancellation-request tickets are reported but never scored as a risk factor (they are the cancellation intent itself).",
                  "Ticket status is the extract snapshot: an open ticket was necessarily open at earlier cut-offs; a resolved one may have been open then."],
    }


# ---------------------------------------------------------------- risk
def risk(df: pd.DataFrame, caps: dict[str, Any]) -> dict[str, Any]:
    e = eligible(df)
    base_k = int((e.outcome == "cancelled").sum())
    base = rate(base_k, len(e))
    back = []
    for g in RISK_ORDER:
        s = e[e.risk_group == g]
        r = rate(int((s.outcome == "cancelled").sum()), len(s))
        r["lift"] = (r["rate"] / base["rate"]) if (r["rate"] is not None and base["rate"]) else None
        r["share_of_records"] = len(s) / len(e) if len(e) else None
        r["share_of_cancellations"] = (int((s.outcome == "cancelled").sum()) / base_k) if base_k else None
        back.append({"group": g, **r})
    pend = df[df.outcome == "pending"]
    dist = [{"group": g, "pending": int((pend.risk_group == g).sum()), "all": int((df.risk_group == g).sum())} for g in RISK_ORDER]
    hm = e[e.risk_group.isin(["high", "moderate"])]
    sep = None
    if len(hm) and len(e) - len(hm) > 0:
        a = hm.outcome.eq("cancelled").mean()
        b = e[~e.risk_group.isin(["high", "moderate"])].outcome.eq("cancelled").mean()
        sep = {"flagged_cancel_rate": a, "other_cancel_rate": b}
    verdict = "Not enough data to evaluate the groups."
    if sep and sep["other_cancel_rate"]:
        ratio = sep["flagged_cancel_rate"] / sep["other_cancel_rate"]
        verdict = (f"Historically, periods in the high/moderate groups ended in cancellation {sep['flagged_cancel_rate'] * 100:.1f}% of the time versus {sep['other_cancel_rate'] * 100:.1f}% for the rest "
                   f"({ratio:.2f}x). " + ("The separation is modest, so use the groups to prioritise a manual review, not to predict who will leave." if ratio < 1.5 else "The groups separate historical cancellations noticeably, but they remain a triage aid, not a probability."))
    return {"backtest": back, "distribution": dist, "verdict": verdict, "baseline": base, "rules": RULE_DOCS, "groups": GROUP_DOCS, "thresholds": RULES,
            "prediction": {"implemented": False,
                           "reason": "A predictive model was deliberately not shipped. Telemetry in the sample is sparse and the rule groups show only modest historical separation, so a model would add apparent precision the data cannot support. The grain and leakage-safe cut-off already allow one to be added and validated later."},
            "caps": {k: v for k, v in caps.items() if k != "unavailable"}}


def review_queue(df: pd.DataFrame, page: int, size: int, groups: list[str] | None = None) -> dict[str, Any]:
    q = df[(df.outcome == "pending") & df.risk_group.isin(groups or ["high", "moderate"])].copy()
    q["_o"] = q.risk_group.map({"high": 0, "moderate": 1})
    q = q.sort_values(["_o", "risk_score", "days_since_activity"], ascending=[True, False, False])
    total = len(q)
    rows = []
    for r in q.iloc[(page - 1) * size: page * size].to_dict("records"):
        ex = explain(r)
        rows.append({"customer_id": r["customer_id"], "contract_id": r["contract_id"], "plan": r["plan"], "period_start": r["period_start"], "risk_group": r["risk_group"],
                     "risk_score": r["risk_score"], "days_since_activity": r["days_since_activity"], "tickets_90d": r["tickets_90d"],
                     "reasons": [f["text"] for f in ex["factors"]], "shared_signal": r["shared_signal"]})
    return {"total": total, "page": page, "size": size, "rows": rows}


# ---------------------------------------------------------------- explorer
SORTABLE = {"customer_id", "contract_id", "plan", "period_start", "outcome", "risk_group", "usage_events", "tickets", "risk_score", "period_index"}


def explorer(df: pd.DataFrame, page: int, size: int, sort: str = "period_start", desc: bool = True) -> dict[str, Any]:
    sort = sort if sort in SORTABLE else "period_start"
    d = df.sort_values([sort, "customer_id", "period_index"], ascending=[not desc, True, True], kind="stable")
    total = len(d)
    cols = ["customer_id", "contract_id", "plan", "period_index", "period_start", "period_end", "outcome", "risk_group", "risk_score", "usage_events",
            "active_days", "tickets", "invoices", "invoiced_amount", "concurrent_subs", "period_key"]
    return {"total": total, "page": page, "size": size, "rows": d.iloc[(page - 1) * size: page * size][cols].to_dict("records")}


def filter_options(df: pd.DataFrame) -> dict[str, Any]:
    return {"plans": sorted(df.plan.unique().tolist()), "months": sorted(df.period_month.unique().tolist()),
            "outcomes": ["renewed", "cancelled", "pending", "unknown"], "risk_groups": RISK_ORDER}


def customer_detail(periods: list[dict[str, Any]], billing: list[dict[str, Any]], tickets: list[dict[str, Any]], customer_id: str) -> dict[str, Any]:
    periods = sorted(periods, key=lambda r: (r["contract_id"], r["period_index"]))
    contracts = []
    for cid_, g in pd.DataFrame(periods).groupby("contract_id", sort=False) if periods else []:
        last = g.iloc[-1]
        contracts.append({"contract_id": cid_, "source_contract_ids": last["source_contract_ids"], "plan": last["plan"], "start": last["contract_start"],
                          "end": last["contract_end"] or None, "status": last["contract_status"], "periods": int(len(g)),
                          "renewed": int((g.outcome == "renewed").sum()), "cancelled": int((g.outcome == "cancelled").sum()),
                          "latest_outcome": last["outcome"], "latest_risk_group": last["risk_group"]})
    latest = None
    if periods:
        pend = [p for p in periods if p["outcome"] == "pending"] or [max(periods, key=lambda r: r["period_start"])]
        latest = max(pend, key=lambda r: r["period_start"])
    return {
        "customer_id": customer_id, "merged_customer_ids": (periods[0].get("merged_customer_ids") or "").split("|") if periods and periods[0].get("merged_customer_ids") else [],
        "contracts": contracts, "periods": periods,
        "billing": sorted(billing, key=lambda r: r.get("date") or ""), "tickets": sorted(tickets, key=lambda r: r.get("created_date") or ""),
        "latest_explanation": explain(latest) if latest else None, "latest_period_key": latest["period_key"] if latest else None,
    }
