"""Analytical-correctness tests on tiny datasets with hand-computed answers."""
import numpy as np
import pandas as pd
import pytest

from app.pipeline.clean import QualityLog, clean_id, norm_id_value, parse_amount, parse_dates
from app.pipeline.run import process


def P(res):
    return res.periods.set_index("period_key")


# ------------------------------------------------------------------ cleaning
def test_date_formats_and_day_first_evidence():
    log = QualityLog()
    s = pd.Series(["2024-03-05", "20240305", "05/03/2024", "25/12/2023", "Mar 5, 2024", "", "not a date", "2024-02-30"])
    d = parse_dates(s, log, "t", "d")
    assert d.iloc[0] == d.iloc[1] == d.iloc[2] == d.iloc[4] == pd.Timestamp("2024-03-05")   # 05/03 read day-first
    assert d.iloc[3] == pd.Timestamp("2023-12-25")
    assert pd.isna(d.iloc[5]) and pd.isna(d.iloc[6]) and pd.isna(d.iloc[7])
    f = log.tables["t"]["date_fields"]["d"]
    assert f["missing"] == 1 and f["invalid"] == 2
    assert any("day/month/year" in x for x in log.decisions)


def test_month_first_evidence_flips_interpretation():
    log = QualityLog()
    d = parse_dates(pd.Series(["03/25/2024", "03/05/2024"]), log, "t", "d")
    assert d.iloc[1] == pd.Timestamp("2024-03-05")  # month/day because 25 can only be a day in 2nd position


def test_ambiguous_slash_dates_are_declared():
    log = QualityLog()
    parse_dates(pd.Series(["03/04/2024"]), log, "t", "d")
    assert any("ambiguous" in x for x in log.decisions)


def test_id_normalisation():
    assert norm_id_value(" 007 ") == "7" and norm_id_value("12.0") == "12" and norm_id_value("abc-1") == "ABC-1"
    assert norm_id_value("nan") == "" and norm_id_value(None) == ""


def test_amount_parsing_keeps_negatives():
    log = QualityLog()
    a = parse_amount(pd.Series(["$1,200.50", "-15", "", "abc"]), log, "t", "a")
    assert a.iloc[0] == 1200.5 and a.iloc[1] == -15 and pd.isna(a.iloc[2]) and pd.isna(a.iloc[3])
    assert log.tables["t"]["numeric_fields"]["a"]["negative"] == 1


# ------------------------------------------------------------------ period grain & outcomes
def test_cancelled_and_active_periods(mk):
    files = mk(
        contracts=[(1, 10, 1, "2024-01-15", "2024-04-15", "cancelled"),      # 3 periods: renewed, renewed, cancelled
                   (2, 11, 1, "2024-02-01", "2025-06-01", "active")],        # still running at cut-off
        invoices=[(1, 1, "2024-01-20", "10", "issued"), (2, 2, "2024-05-02", "10", "issued")],
        usage=[(1, 10, "2024-02-10", "login"), (2, 11, "2024-05-20", "login")],
    )
    res = process(files)
    p = res.periods
    c1 = p[p.contract_id == "1"].sort_values("period_index")
    assert list(c1.outcome) == ["renewed", "renewed", "cancelled"]
    assert list(c1.period_start) == ["2024-01-15", "2024-02-15", "2024-03-15"]
    assert c1.period_end.iloc[-1] == "2024-04-15"
    c2 = p[p.contract_id == "2"].sort_values("period_index")
    assert c2.outcome.iloc[-1] == "pending"                                  # never counted as renewed/cancelled
    assert set(c2.outcome.iloc[:-1]) == {"renewed"}
    assert res.as_of == pd.Timestamp("2024-05-20")
    assert (c2.period_start < "2024-05-21").all()                            # no period starts after the data cut-off


def test_unknown_status_final_period_is_unknown(mk):
    res = process(mk(contracts=[(1, 10, 1, "2024-01-01", "2024-03-01", ""), (2, 11, 1, "2024-01-01", "2024-06-01", "active")],
                     usage=[(1, 10, "2024-06-30", "login")]))
    c = res.periods[res.periods.contract_id == "1"].sort_values("period_index")
    assert list(c.outcome) == ["renewed", "unknown"]


def test_status_variants_are_standardised(mk):
    res = process(mk(contracts=[(1, 10, 1, "2024-01-01", "2024-03-01", " Cancelled. "), (2, 11, 1, "2024-01-01", "2024-03-01", "CANCELED"),
                                (3, 12, 1, "2024-01-01", "2025-03-01", "Active ")], usage=[(1, 10, "2024-12-01", "x")]))
    assert set(res.periods[res.periods.contract_id.isin(["1", "2"])].contract_status) == {"cancelled"}


def test_month_end_start_dates(mk):
    res = process(mk(contracts=[(1, 10, 1, "2024-01-31", "2024-06-30", "cancelled")], usage=[(1, 10, "2024-06-30", "x")]))
    starts = list(res.periods.sort_values("period_index").period_start)
    assert starts[:3] == ["2024-01-31", "2024-02-29", "2024-03-31"]


def test_rates_exclude_pending_and_unknown(mk, ):
    from app.analytics import core
    res = process(mk(contracts=[(1, 10, 1, "2024-01-01", "2024-03-01", "cancelled"), (2, 11, 1, "2024-01-01", "2025-01-01", "active"),
                                (3, 12, 1, "2024-01-01", "2024-03-01", "")], usage=[(1, 10, "2024-03-20", "x")]))
    k = core.kpis(res.periods, {"usage": True, "support": False})
    assert k["eligible"] == k["renewed"] + k["cancelled"]
    assert k["pending"] + k["unknown"] + k["eligible"] == k["periods"]
    assert k["cancelled"] == 1


# ------------------------------------------------------------------ duplicates, IDs, orphans
def test_duplicate_customers_merged_only_with_matching_email_and_name(mk):
    customers = [(1, "a@x.com", "Ann", "2023-01-01"), (2, "A@X.com ", "ann", "2023-01-01"),     # same person
                 (3, "b@x.com", "Bob", "2023-01-01"), (4, "b@x.com", "Robert", "2023-01-01"),  # shared email, different people
                 (5, "c@x.com", "Cy", "2023-01-01"), (6, "c@x.com", "Cy", "2022-05-05")]       # conflicting registration dates
    contracts = [(i, i, 1, "2024-01-01", "2024-02-01", "cancelled") for i in range(1, 7)]
    res = process(mk(contracts=contracts, customers=customers, usage=[(1, 1, "2024-03-01", "x")]))
    ids = set(res.periods.customer_id)
    assert "2" not in ids and "1" in ids                     # Ann merged into the earliest ID
    assert {"3", "4", "5", "6"} <= ids                       # none of the others merged
    assert res.periods[res.periods.customer_id == "1"].merged_customer_ids.iloc[0] == "2"


def test_normalisation_collision_not_merged(mk):
    customers = [(7, "x@x.com", "X", "2023-01-01"), ("007", "y@x.com", "Y", "2023-01-01")]
    contracts = [(1, 7, 1, "2024-01-01", "2024-02-01", "cancelled"), (2, "007", 1, "2024-01-01", "2024-02-01", "cancelled")]
    res = process(mk(contracts=contracts, customers=customers, usage=[(1, 7, "2024-03-01", "x")]))
    assert res.periods.customer_id.nunique() == 2
    assert any("collided" in d for d in res.log.decisions)


def test_orphan_customer_quarantined_with_suggestion_not_repaired(mk):
    customers = [(694, "a@x.com", "A", "2023-01-01")]
    contracts = [(1, 694, 1, "2024-01-01", "2024-02-01", "cancelled"), (2, 10694, 1, "2024-01-01", "2024-02-01", "cancelled")]
    res = process(mk(contracts=contracts, customers=customers, usage=[(1, 694, "2024-03-01", "x")]))
    assert set(res.periods.customer_id) == {"694"}
    q = [r for r in res.log.quarantine if r["reason"] == "orphan_customer_id"]
    assert len(q) == 1 and "694" in q[0]["suggestion"] and "not applied" in q[0]["suggestion"]


def test_duplicate_contracts_merged_and_invoices_not_inflated(mk):
    contracts = [(1, 10, 1, "2024-01-01", "2024-06-01", "cancelled"), (2, 10, 1, "2024-01-01", "2024-06-01", "cancelled")]   # exact duplicate
    invoices = [(1, 1, "2024-01-10", "10", "issued"), (2, 2, "2024-01-10", "10", "issued"), (3, 2, "2024-02-10", "10", "issued")]
    res = process(mk(contracts=contracts, invoices=invoices, usage=[(1, 10, "2024-07-01", "x")]))
    assert res.periods.contract_id.nunique() == 1
    assert res.periods.invoiced_amount.sum() == 20                  # 1 duplicate invoice removed, not double counted
    assert res.periods.source_contract_ids.iloc[0] == "1|2"


def test_orphan_and_quarantine_reasons(mk):
    contracts = [(1, 10, 1, "", "2024-02-01", "cancelled"),            # missing start
                 (2, 10, 1, "2024-01-01", "", "cancelled"),            # cancelled, no end
                 (3, 10, 1, "2024-03-01", "2024-02-01", "cancelled"),  # end before start
                 (4, 10, 1, "2024-01-01", "2024-04-01", "cancelled")]
    invoices = [(1, 99, "2024-01-10", "10", "issued"), (2, 1, "2024-01-10", "10", "issued"), (3, 4, "2024-01-10", "10", "issued")]
    res = process(mk(contracts=contracts, invoices=invoices, usage=[(1, 10, "2024-05-01", "x")]))
    reasons = {r["reason"] for r in res.log.quarantine}
    assert {"missing_or_invalid_start_date", "cancelled_without_end_date", "end_date_not_after_start_date",
            "unknown_contract_id", "references_quarantined_contract"} <= reasons
    assert set(res.periods.contract_id) == {"4"}
    assert res.periods.invoiced_amount.sum() == 10


def test_unknown_plan_kept_not_dropped(mk):
    res = process(mk(contracts=[(1, 10, 588, "2024-01-01", "2024-03-01", "cancelled")], plans=[(1, "Pro", 10)], usage=[(1, 10, "2024-04-01", "x")]))
    assert len(res.periods) == 2 and res.periods.plan.iloc[0].startswith("Unknown plan")


# ------------------------------------------------------------------ allocation / join inflation / missingness
def test_concurrent_subscriptions_split_events_and_conserve_totals(mk):
    contracts = [(1, 10, 1, "2024-01-01", "2024-06-01", "cancelled"), (2, 10, 2, "2024-01-01", "2024-06-01", "cancelled")]   # different plans -> both kept
    usage = [(i, 10, f"2024-02-{i:02d}", "api") for i in range(1, 5)]
    res = process(mk(contracts=contracts, usage=usage))
    p = res.periods
    assert p.concurrent_subs.max() == 2 and p.shared_signal.any()
    assert abs(p.usage_events.sum() - 4.0) < 1e-6                    # 4 events in, 4.0 allocated: no duplication
    assert all(abs(g.usage_events.sum() - 2.0) < 1e-6 for _, g in p.groupby("contract_id"))


def test_missing_usage_is_not_zero(mk):
    res = process(mk(contracts=[(1, 10, 1, "2024-01-01", "2024-03-01", "cancelled"), (2, 11, 1, "2024-01-01", "2024-03-01", "cancelled")],
                     usage=[(1, 10, "2024-01-20", "login")]))
    a = res.periods[res.periods.customer_id == "10"]
    b = res.periods[res.periods.customer_id == "11"]
    assert a.usage_events.notna().all() and a.usage_events.sum() == 1
    assert b.usage_events.isna().all() and not b.usage_observed.any()
    assert (b.risk_group == "insufficient").all()


def test_events_outside_contract_window_excluded_from_period_usage(mk):
    res = process(mk(contracts=[(1, 10, 1, "2024-03-01", "2024-05-01", "cancelled")],
                     usage=[(1, 10, "2024-01-05", "x"), (2, 10, "2024-03-10", "x"), (3, 10, "2024-09-01", "x")]))
    assert res.periods.usage_events.sum() == 1
    assert res.log.tables["usage"]["events_outside_any_contract_window"] == 2


def test_invoices_outside_term_or_undated_not_in_periods(mk):
    res = process(mk(contracts=[(1, 10, 1, "2024-03-01", "2024-05-01", "cancelled")],
                     invoices=[(1, 1, "2024-02-01", "10", "issued"), (2, 1, "2024-03-05", "10", "issued"), (3, 1, "", "10", "issued")],
                     usage=[(1, 10, "2024-06-01", "x")]))
    assert res.periods.invoiced_amount.sum() == 10
    assert set(res.billing.placement) == {"outside_contract_term", "in_period", "undated"}


def test_negative_amount_is_adjustment_not_revenue(mk):
    res = process(mk(contracts=[(1, 10, 1, "2024-01-01", "2024-03-01", "cancelled")],
                     invoices=[(1, 1, "2024-01-05", "10", "issued"), (2, 1, "2024-01-06", "-10", "issued")], usage=[(1, 10, "2024-04-01", "x")]))
    assert res.periods.invoiced_amount.sum() == 10 and res.periods.billing_adjustments.sum() == 1


# ------------------------------------------------------------------ leakage
def test_risk_features_ignore_events_after_the_cutoff(mk):
    base = dict(contracts=[(1, 10, 1, "2024-01-01", "2024-07-01", "cancelled")])
    early = [(i, 10, f"2024-01-{i:02d}", "x") for i in range(1, 6)]
    future = [(100 + i, 10, f"2024-08-{i:02d}", "x") for i in range(1, 10)] + [(200, 10, "2024-07-01", "x")]   # at/after the end date
    cutoff_tix = [(1, 10, "2024-07-15", "open", "cancel my plan")]
    r1 = process(mk(**base, usage=early + [(999, 10, "2024-09-30", "x")]))   # extend as_of beyond the end, keep events early
    r2 = process(mk(**base, usage=early + future + [(999, 10, "2024-09-30", "x")], tickets=cutoff_tix))
    cols = ["days_since_activity", "events_recent", "events_prior"]
    a = r1.periods.set_index("period_key")[cols]
    b = r2.periods.set_index("period_key")[cols]
    last = a.index[-1]
    assert a.loc[last].equals(b.loc[last]) and b.loc[last, "events_recent"] == a.loc[last, "events_recent"]
    assert r2.periods.set_index("period_key").loc[last, "open_tickets_pre"] == 0       # ticket created after the cancellation


def test_cancellation_request_ticket_not_scored(mk):
    from app.pipeline.risk import score_frame
    df = pd.DataFrame({"usage_observed": [True], "days_since_activity": [5.0], "events_recent": [5.0], "events_prior": [5.0], "tickets_90d": [1.0],
                       "open_tickets_pre": [0.0], "adjustments_90d": [0.0], "history_days": [300.0], "cancel_tickets_pre": [3.0]})
    out = score_frame(df, {"usage": True, "support": True, "billing": True})
    assert out.risk_score.iloc[0] == 0 and out.risk_group.iloc[0] == "low"


def test_risk_rules_points_and_groups():
    from app.pipeline.risk import explain, score_frame
    df = pd.DataFrame({"usage_observed": [True, True, True, False, True], "days_since_activity": [200.0, 100.0, 10.0, np.nan, 200.0],
                       "events_recent": [0.0, 0.0, 0.0, np.nan, 0.0], "events_prior": [0.0, 0.0, 0.0, np.nan, 0.0],
                       "tickets_90d": [0.0, 0.0, 4.0, 0.0, 2.0], "open_tickets_pre": [0.0, 0.0, 1.0, 0.0, 0.0], "adjustments_90d": [0.0, 0.0, 0.0, 0.0, 0.0],
                       "history_days": [400.0, 400.0, 400.0, 400.0, 30.0]})
    out = score_frame(df, {"usage": True, "support": True, "billing": True})
    assert list(out.risk_score.fillna(-1)) == [2, 1, 3, -1, -1]
    assert list(out.risk_group) == ["moderate", "low", "high", "insufficient", "insufficient"]
    ex = explain({**df.iloc[2].to_dict(), "risk_group": "high", "risk_score": 3})
    assert {f["factor"] for f in ex["factors"]} == {"Frequent support contact", "Unresolved tickets"}


# ------------------------------------------------------------------ flattened period file
def test_period_mode_ingestion():
    from app.pipeline.schema import propose
    df = pd.DataFrame({"customer_id": ["1", "1", "2", "2", "2"], "period_start": ["2024-01-01", "2024-02-01", "2024-01-01", "2024-02-01", "2024-02-01"],
                       "outcome": ["renewed", "cancelled", "renewed", "renewed", "renewed"], "usage_events": [5, 0, 3, 4, 4], "plan": ["A", "A", "B", "B", "B"]})
    files = {"flat.csv": df}
    prop = propose(files)
    assert prop["mode"] == "period"
    res = process(files, prop)
    assert len(res.periods) == 4                                   # exact duplicate removed
    assert list(res.periods[res.periods.customer_id == "1"].outcome) == ["renewed", "cancelled"]
    assert res.caps["usage"] and not res.caps["support"]


# ------------------------------------------------------------------ sample dataset ground truth
def test_sample_reconciliation(sample_result):
    r, p = sample_result, sample_result.periods
    assert p.period_key.is_unique and len(p) > 100_000
    assert all(c["passed"] for c in r.log.checks)
    t = r.log.tables
    assert t["customers"]["duplicate_records_merged"] >= 80
    assert t["contracts"]["exact_duplicates_merged"] == 119 and t["contracts"]["retained"] + t["contracts"]["quarantined"] + 119 == 6122
    assert not (p.period_start > str(r.as_of.date())).any()
    assert set(p.outcome) <= {"renewed", "cancelled", "pending", "unknown"}
    assert abs(p.usage_events.sum() - t["usage"]["allocated_weight_sum"]) < 2e-4 * t["usage"]["allocated_weight_sum"]   # 2-decimal rounding only
    assert p.usage_events.isna().any() and (p.usage_events.dropna() >= 0).all()
    inv = r.billing[(r.billing.kind == "invoice") & (r.billing.placement == "in_period")]
    assert abs(p.invoiced_amount.sum() - inv[inv.amount > 0].amount.sum()) < 0.01
