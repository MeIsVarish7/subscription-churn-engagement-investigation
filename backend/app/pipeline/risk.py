"""Rule-based review groups.

IMPORTANT: this is a documented rule score, NOT a validated cancellation probability.
All features are measured strictly *before* each record's cutoff date (period end, or the data
cut-off for the still-open period), so nothing from after the decision point is used."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

RULES: dict[str, Any] = {
    "inactivity_moderate_days": 90,
    "inactivity_high_days": 180,
    "decline_min_prior_events": 3,
    "decline_ratio": 0.5,
    "tickets_moderate_90d": 2,
    "tickets_high_90d": 4,
    "open_ticket_min": 1,
    "billing_adjustment_min": 1,
    "min_history_days": 60,
    "window_days": 90,
    "group_high_min": 3,
    "group_moderate_min": 2,
}

RULE_DOCS = [
    {"id": "inactivity", "name": "Inactivity", "points": "+1 / +2",
     "text": "Days since the customer's last recorded product activity before the cutoff: 90-179 days (about one quarter) adds 1 point, 180+ days adds 2. These cut-offs are wide on purpose: in the sample, recorded activity is sparse (median gap about 60 days), so shorter thresholds would flag most customers. If the customer is instrumented but has no activity since the subscription started, the days since start are used."},
    {"id": "decline", "name": "Declining activity", "points": "+2",
     "text": "Usage events in the 90 days before the cutoff are at least 50% lower than in the 90 days before that, provided the earlier window had at least 3 events."},
    {"id": "support_freq", "name": "Frequent support contact", "points": "+1 / +2",
     "text": "2-3 support tickets in the 90 days before the cutoff adds 1 point, 4 or more adds 2. Cancellation-request tickets are shown but not scored (they are the intent itself, not an early signal)."},
    {"id": "unresolved", "name": "Unresolved tickets", "points": "+1",
     "text": "At least one ticket created before the cutoff is still open in the data extract (so it was necessarily open at the cutoff)."},
    {"id": "billing", "name": "Billing adjustments", "points": "+1",
     "text": "A negative invoice or payment amount (credit/refund) dated in the 90 days before the cutoff."},
]

GROUP_DOCS = [
    {"group": "high", "rule": "score 3 or more (two or more independent signals)"},
    {"group": "moderate", "rule": "score of exactly 2"},
    {"group": "low", "rule": "score 0 to 1"},
    {"group": "insufficient", "rule": "usage telemetry exists in the dataset but not for this customer, fewer than two signal families are available, or the subscription is younger than 60 days at the cutoff - the rules cannot be assessed fairly."},
]


def score_frame(df: pd.DataFrame, caps: dict[str, Any], rules: dict[str, Any] | None = None) -> pd.DataFrame:
    r = {**RULES, **(rules or {})}
    out = df.copy()
    n = len(out)
    pts = np.zeros(n, dtype=int)
    usage_mapped = bool(caps.get("usage"))
    obs = out["usage_observed"].fillna(False).astype(bool).to_numpy() if "usage_observed" in out else np.zeros(n, dtype=bool)

    days = out["days_since_activity"].to_numpy(dtype=float) if "days_since_activity" in out else np.full(n, np.nan)
    inact_hi = (days >= r["inactivity_high_days"]) & obs
    inact_mo = (days >= r["inactivity_moderate_days"]) & (days < r["inactivity_high_days"]) & obs
    pts += np.where(inact_hi, 2, np.where(inact_mo, 1, 0))

    rec = out["events_recent"].to_numpy(dtype=float) if "events_recent" in out else np.full(n, np.nan)
    pri = out["events_prior"].to_numpy(dtype=float) if "events_prior" in out else np.full(n, np.nan)
    with np.errstate(invalid="ignore"):
        decline = (pri >= r["decline_min_prior_events"]) & (rec <= pri * (1 - r["decline_ratio"])) & obs
    pts += np.where(decline, 2, 0)

    t90 = out["tickets_90d"].to_numpy(dtype=float) if "tickets_90d" in out else np.zeros(n)
    t90 = np.nan_to_num(t90)
    pts += np.where(t90 >= r["tickets_high_90d"], 2, np.where(t90 >= r["tickets_moderate_90d"], 1, 0))
    op = np.nan_to_num(out["open_tickets_pre"].to_numpy(dtype=float)) if "open_tickets_pre" in out else np.zeros(n)
    pts += np.where(op >= r["open_ticket_min"], 1, 0)
    adj = np.nan_to_num(out["adjustments_90d"].to_numpy(dtype=float)) if "adjustments_90d" in out else np.zeros(n)
    pts += np.where(adj >= r["billing_adjustment_min"], 1, 0)

    hist = out["history_days"].to_numpy(dtype=float) if "history_days" in out else np.full(n, 9999.0)
    families = (1 if usage_mapped else 0) + (1 if caps.get("support") else 0) + (1 if caps.get("billing") else 0)
    insufficient = (families < 2) | (usage_mapped & ~obs) | (hist < r["min_history_days"])

    group = np.where(pts >= r["group_high_min"], "high", np.where(pts >= r["group_moderate_min"], "moderate", "low"))
    group = np.where(insufficient, "insufficient", group)
    out["risk_score"] = np.where(insufficient, np.nan, pts)
    out["risk_group"] = group
    return out


def explain(row: dict[str, Any], rules: dict[str, Any] | None = None) -> dict[str, Any]:
    """Plain-language explanation for one record. Returns the group, score, contributing factors and caveats."""
    r = {**RULES, **(rules or {})}
    g = row.get("risk_group")
    factors: list[dict[str, Any]] = []
    notes: list[str] = []

    def f(name: str, points: int, text: str) -> None:
        factors.append({"factor": name, "points": points, "text": text})

    obs = bool(row.get("usage_observed"))
    d = row.get("days_since_activity")
    if g == "insufficient":
        why = []
        if not obs:
            why.append("no usage telemetry exists for this customer")
        if (row.get("history_days") or 9999) < r["min_history_days"]:
            why.append(f"the subscription was under {r['min_history_days']} days old at the cutoff")
        return {"group": g, "score": None, "factors": [], "notes": ["Insufficient information: " + ("; ".join(why) or "too few signal families are available") + ". No review group is assigned."]}
    if obs and d is not None and not _nan(d):
        if d >= r["inactivity_high_days"]:
            f("Inactivity", 2, f"No recorded activity for {int(d)} days before the cutoff (threshold {r['inactivity_high_days']} days).")
        elif d >= r["inactivity_moderate_days"]:
            f("Inactivity", 1, f"No recorded activity for {int(d)} days before the cutoff (threshold {r['inactivity_moderate_days']} days).")
    rec, pri = row.get("events_recent"), row.get("events_prior")
    if obs and not _nan(rec) and not _nan(pri) and pri >= r["decline_min_prior_events"] and rec <= pri * (1 - r["decline_ratio"]):
        f("Declining activity", 2, f"{int(rec)} usage events in the last 90 days versus {int(pri)} in the 90 days before that (a drop of {round((1 - rec / pri) * 100)}%).")
    t = row.get("tickets_90d") or 0
    if t >= r["tickets_high_90d"]:
        f("Frequent support contact", 2, f"{int(t)} support tickets in the 90 days before the cutoff.")
    elif t >= r["tickets_moderate_90d"]:
        f("Frequent support contact", 1, f"{int(t)} support tickets in the 90 days before the cutoff.")
    if (row.get("open_tickets_pre") or 0) >= r["open_ticket_min"]:
        f("Unresolved tickets", 1, f"{int(row['open_tickets_pre'])} ticket(s) created before the cutoff are still open.")
    if (row.get("adjustments_90d") or 0) >= r["billing_adjustment_min"]:
        f("Billing adjustments", 1, f"{int(row['adjustments_90d'])} credit/refund amount(s) in the 90 days before the cutoff.")
    if (row.get("cancel_tickets_pre") or 0) > 0:
        notes.append("A cancellation-request ticket exists before the cutoff. It is displayed for context but not scored.")
    if not factors:
        notes.append("No rule was triggered.")
    if row.get("shared_signal"):
        notes.append("This customer held several concurrent subscriptions, so usage and ticket counts are shared across them.")
    notes.append("This is a rule-based review group, not a predicted probability of cancellation.")
    return {"group": g, "score": row.get("risk_score"), "factors": factors, "notes": notes}


def _nan(v: Any) -> bool:
    return v is None or (isinstance(v, float) and np.isnan(v))
