"""Pipeline entry point shared by the demo build and user uploads."""
from __future__ import annotations

import hashlib
import time
from typing import Any

import pandas as pd

from .clean import QualityLog
from .reconcile import Result, run_period_mode, run_relational
from .risk import GROUP_DOCS, RULE_DOCS, RULES
from .schema import build_canonical, capabilities, propose


def process(files: dict[str, pd.DataFrame], mapping: dict[str, Any] | None = None, as_of: str | None = None) -> Result:
    t0 = time.time()
    mapping = mapping or propose(files)
    log = QualityLog()
    for name, df in files.items():
        log.table(f"file:{name}", raw_rows=int(len(df)), columns=int(df.shape[1]))
    canon = build_canonical(files, mapping)
    if mapping["mode"] == "period":
        res = run_period_mode(canon, mapping, log)
    else:
        res = run_relational(canon, mapping, log, as_of)
    res.meta["seconds"] = round(time.time() - t0, 1)
    res.meta["mapping"] = mapping
    return res


def content_hash(periods: pd.DataFrame) -> str:
    """Order-independent fingerprint used to verify that Mongo and SQLite hold the same analytical data.
    Numbers are normalised (NaN / None / all-null columns hash identically) so storage round-trips match."""
    def num(s: pd.Series) -> pd.Series:
        v = pd.to_numeric(s, errors="coerce").round(2)
        return v.map(lambda x: "" if pd.isna(x) else f"{x:.2f}")

    d = pd.DataFrame({"period_key": periods["period_key"].astype(str), "customer_id": periods["customer_id"].astype(str),
                      "outcome": periods["outcome"].astype(str), "risk_group": periods["risk_group"].astype(str),
                      "usage_events": num(periods["usage_events"]), "tickets": num(periods["tickets"])})
    h = hashlib.sha256()
    h.update(d.sort_values("period_key").to_csv(index=False).encode())
    return h.hexdigest()[:20]


def rules_payload() -> dict[str, Any]:
    return {"thresholds": RULES, "rules": RULE_DOCS, "groups": GROUP_DOCS}
