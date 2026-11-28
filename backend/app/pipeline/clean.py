"""Cleaning primitives. Every change is counted and sampled in a QualityLog so nothing is silent."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

_WS = re.compile(r"\s+")
_ZW = re.compile(r"[\u200b\u200c\u200d\ufeff\u00a0]")
_INT_LIKE = re.compile(r"^\d+(\.0+)?$")

MAX_EXAMPLES = 5
MAX_QUARANTINE_ROWS = 20000  # stored rows; true counts are always kept in the summary


@dataclass
class QualityLog:
    """Collects counts, before/after examples and quarantined rows during processing."""

    tables: dict[str, dict[str, Any]] = field(default_factory=dict)
    corrections: dict[tuple, dict[str, Any]] = field(default_factory=dict)
    quarantine: list[dict[str, Any]] = field(default_factory=list)
    quarantine_counts: dict[tuple, int] = field(default_factory=dict)
    decisions: list[str] = field(default_factory=list)
    checks: list[dict[str, Any]] = field(default_factory=list)

    def table(self, name: str, **kv: Any) -> None:
        self.tables.setdefault(name, {}).update(kv)

    def decide(self, text: str) -> None:
        if text not in self.decisions:
            self.decisions.append(text)

    def correction(self, table: str, field_: str, kind: str, before: pd.Series, after: pd.Series, note: str = "") -> None:
        n = int(len(before))
        if n == 0:
            return
        key = (table, field_, kind)
        rec = self.corrections.setdefault(
            key, {"table": table, "field": field_, "kind": kind, "count": 0, "examples": [], "note": note}
        )
        rec["count"] += n
        for b, a in list(zip(before.tolist(), after.tolist()))[: MAX_EXAMPLES * 3]:
            if len(rec["examples"]) >= MAX_EXAMPLES:
                break
            ex = {"before": _s(b), "after": _s(a)}
            if ex not in rec["examples"]:
                rec["examples"].append(ex)

    def quarantine_rows(self, table: str, reason: str, df: pd.DataFrame, id_col: str, detail: str = "", suggestion: pd.Series | None = None) -> None:
        if len(df) == 0:
            return
        key = (table, reason)
        self.quarantine_counts[key] = self.quarantine_counts.get(key, 0) + len(df)
        room = MAX_QUARANTINE_ROWS - len(self.quarantine)
        if room <= 0:
            return
        sub = df.head(room)
        raw_cols = [c for c in sub.columns if not c.startswith("_")][:8]
        for i, (_, row) in enumerate(sub.iterrows()):
            rec = {
                "table": table,
                "reason": reason,
                "source_id": _s(row.get(id_col, "")),
                "detail": detail,
                "raw": {c: _s(row[c]) for c in raw_cols},
            }
            if suggestion is not None:
                rec["suggestion"] = _s(suggestion.iloc[i]) if i < len(suggestion) else ""
            self.quarantine.append(rec)

    def check(self, name: str, passed: bool, detail: str) -> None:
        self.checks.append({"name": name, "passed": bool(passed), "detail": detail})

    def to_report(self) -> dict[str, Any]:
        q_summary: dict[str, dict[str, int]] = {}
        for (t, r), c in self.quarantine_counts.items():
            q_summary.setdefault(t, {})[r] = c
        return {
            "tables": self.tables,
            "corrections": sorted(self.corrections.values(), key=lambda r: -r["count"]),
            "quarantine_summary": q_summary,
            "quarantine_total": int(sum(self.quarantine_counts.values())),
            "decisions": self.decisions,
            "checks": self.checks,
        }


def _s(v: Any) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return ""
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d")
    return str(v)


def to_str_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Read-everything-as-text: None/NaN -> ''. Preserves originals for audit."""
    out = df.copy()
    for c in out.columns:
        out[c] = out[c].map(lambda v: "" if v is None or (isinstance(v, float) and np.isnan(v)) else str(v))
    return out


# ---------------------------------------------------------------- text / categories
def clean_text(s: pd.Series, log: QualityLog, table: str, field_: str) -> pd.Series:
    raw = s.fillna("").astype(str)
    out = raw.map(lambda v: _WS.sub(" ", _ZW.sub("", v)).strip())
    changed = raw != out
    if changed.any():
        log.correction(table, field_, "whitespace trimmed", raw[changed], out[changed])
    return out


def clean_category(s: pd.Series, log: QualityLog, table: str, field_: str, to_lower: bool = True) -> pd.Series:
    """Trim, collapse spaces, drop trailing punctuation, harmonise case."""
    raw = s.fillna("").astype(str)
    out = raw.map(lambda v: _WS.sub(" ", _ZW.sub("", v)).strip().rstrip(".,;"))
    if to_lower:
        out = out.str.lower()
    changed = raw != out
    if changed.any():
        log.correction(table, field_, "category standardised (trim/case/punctuation)", raw[changed], out[changed])
    return out


# ---------------------------------------------------------------- identifiers
def norm_id_value(v: Any) -> str:
    t = _WS.sub("", _ZW.sub("", str(v if v is not None else ""))).strip()
    if t == "" or t.lower() in {"nan", "none", "null", "na", "n/a"}:
        return ""
    if _INT_LIKE.match(t):
        return str(int(float(t)))
    return t.upper()


def clean_id(s: pd.Series, log: QualityLog, table: str, field_: str) -> pd.Series:
    raw = s.fillna("").astype(str)
    out = raw.map(norm_id_value)
    changed = (raw != out) & (raw.str.strip() != "")
    if changed.any():
        log.correction(table, field_, "identifier normalised (whitespace/zero-padding/case)", raw[changed], out[changed])
    return out


# ---------------------------------------------------------------- dates
_PAT = {
    "iso": re.compile(r"^\d{4}-\d{1,2}-\d{1,2}$"),
    "iso_time": re.compile(r"^\d{4}-\d{1,2}-\d{1,2}[T ]\d{1,2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$"),
    "compact": re.compile(r"^\d{8}$"),
    "slash": re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$"),
    "dash_dmy": re.compile(r"^\d{1,2}-\d{1,2}-\d{4}$"),
    "dot_dmy": re.compile(r"^\d{1,2}\.\d{1,2}\.\d{4}$"),
    "mon_text": re.compile(r"^[A-Za-z]{3,9}\.? \d{1,2},? \d{4}$"),
    "day_mon": re.compile(r"^\d{1,2} [A-Za-z]{3,9}\.? \d{4}$"),
}
_BLANKS = {"", "nan", "none", "null", "na", "n/a", "nat", "-"}


def parse_dates(s: pd.Series, log: QualityLog, table: str, field_: str) -> pd.Series:
    """Parse mixed date formats. Slash/dash/dot dates are resolved per column from evidence
    (a value whose first part exceeds 12 proves day-first). Unparseable text becomes NaT and is
    counted as invalid; blanks are counted as missing. Nothing is dropped here."""
    raw = s.fillna("").astype(str).str.strip()
    blank = raw.str.lower().isin(_BLANKS)
    out = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns]")
    kinds = pd.Series("", index=raw.index)
    for k, pat in _PAT.items():
        kinds[(~blank) & raw.str.match(pat)] = k

    # ambiguity resolution for a/b/yyyy style
    amb_mask = kinds.isin(["slash", "dash_dmy", "dot_dmy"])
    dayfirst = True
    if amb_mask.any():
        parts = raw[amb_mask].str.extract(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.]\d{4}$").astype(float)
        first_gt12 = int((parts[0] > 12).sum())
        second_gt12 = int((parts[1] > 12).sum())
        if first_gt12 and not second_gt12:
            dayfirst = True
            log.decide(f"{table}.{field_}: slash dates read as day/month/year ({first_gt12} values have a day above 12 in first position, none in second).")
        elif second_gt12 and not first_gt12:
            dayfirst = False
            log.decide(f"{table}.{field_}: slash dates read as month/day/year ({second_gt12} values have a day above 12 in second position, none in first).")
        elif first_gt12 and second_gt12:
            dayfirst = True
            log.decide(f"{table}.{field_}: slash dates contain both day-first and month-first evidence; day-first assumed and conflicting values reported invalid.")
        else:
            log.decide(f"{table}.{field_}: slash dates are ambiguous (all parts <= 12); day/month/year assumed.")

    def _p(mask: pd.Series, fmt: str | None, **kw: Any) -> None:
        if mask.any():
            out.loc[mask] = pd.to_datetime(raw[mask], format=fmt, errors="coerce", **kw)

    _p(kinds == "iso", "%Y-%m-%d")
    _p(kinds == "iso_time", None, utc=False)
    if (kinds == "iso_time").any():
        t = pd.to_datetime(raw[kinds == "iso_time"], errors="coerce", utc=True)
        out.loc[kinds == "iso_time"] = t.dt.tz_convert(None).dt.normalize()
    _p(kinds == "compact", "%Y%m%d")
    for k in ("slash", "dash_dmy", "dot_dmy"):
        m = kinds == k
        if m.any():
            sep = {"slash": "/", "dash_dmy": "-", "dot_dmy": "."}[k]
            out.loc[m] = pd.to_datetime(raw[m], format=f"%d{sep}%m{sep}%Y" if dayfirst else f"%m{sep}%d{sep}%Y", errors="coerce")
    m = kinds == "mon_text"
    if m.any():
        cleaned = raw[m].str.replace(".", "", regex=False).str.replace(",", "", regex=False)
        out.loc[m] = pd.to_datetime(cleaned, format="%b %d %Y", errors="coerce").fillna(pd.to_datetime(cleaned, format="%B %d %Y", errors="coerce"))
    m = kinds == "day_mon"
    if m.any():
        cleaned = raw[m].str.replace(".", "", regex=False)
        out.loc[m] = pd.to_datetime(cleaned, format="%d %b %Y", errors="coerce").fillna(pd.to_datetime(cleaned, format="%d %B %Y", errors="coerce"))

    nonstd = (~blank) & (kinds != "iso") & out.notna()
    if nonstd.any():
        log.correction(table, field_, "date format standardised to ISO (YYYY-MM-DD)", raw[nonstd], out[nonstd].dt.strftime("%Y-%m-%d"))
    invalid = (~blank) & out.isna()
    n_missing = int(blank.sum())
    n_invalid = int(invalid.sum())
    rec = log.tables.setdefault(table, {}).setdefault("date_fields", {})
    rec[field_] = {"missing": n_missing, "invalid": n_invalid, "total": int(len(raw))}
    if n_invalid:
        log.correction(table, field_, "invalid date -> treated as missing", raw[invalid], pd.Series([""] * int(invalid.sum())))
    return out


# ---------------------------------------------------------------- numbers
_NUM_JUNK = re.compile(r"[^\d.\-]")


def parse_amount(s: pd.Series, log: QualityLog, table: str, field_: str) -> pd.Series:
    raw = s.fillna("").astype(str).str.strip()
    blank = raw.str.lower().isin(_BLANKS)
    cleaned = raw.str.replace(",", "", regex=False).map(lambda v: _NUM_JUNK.sub("", v))
    out = pd.to_numeric(cleaned.where(~blank, ""), errors="coerce")
    changed = (~blank) & out.notna() & (raw != out.map(lambda v: "" if pd.isna(v) else (str(int(v)) if float(v).is_integer() else str(v))))
    if changed.any():
        log.correction(table, field_, "currency/number formatting removed", raw[changed], out[changed])
    invalid = (~blank) & out.isna()
    rec = log.tables.setdefault(table, {}).setdefault("numeric_fields", {})
    rec[field_] = {"missing": int(blank.sum()), "invalid": int(invalid.sum()), "negative": int((out < 0).sum()), "total": int(len(raw))}
    return out
