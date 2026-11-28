"""Ingest: read CSV/ZIP safely, or read the *existing* MongoDB source collections (read-only)."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

import pandas as pd

from .. import config

SAMPLE_TABLES = [
    "users", "user_subscriptions", "subscriptions", "billing_invoices", "payments",
    "support_tickets", "ticket_responses", "activity_log", "apikeys", "apirequests",
]


class UploadError(ValueError):
    """Raised with a user-readable message when an upload is rejected."""


def _read_csv_bytes(name: str, data: bytes) -> pd.DataFrame:
    if not data.strip():
        raise UploadError(f"'{name}' is empty.")
    last: Exception | None = None
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError as e:  # pragma: no cover - fallthrough
            last = e
    else:  # pragma: no cover
        raise UploadError(f"'{name}' could not be decoded as text: {last}")
    head = text[:4096]
    sep = max([",", ";", "\t", "|"], key=lambda s: head.count(s))
    try:
        df = pd.read_csv(io.StringIO(text), sep=sep, dtype=str, keep_default_na=False, on_bad_lines="skip", skipinitialspace=False)
    except Exception as e:
        raise UploadError(f"'{name}' is not a readable CSV ({e}).") from e
    if df.shape[1] < 2:
        raise UploadError(f"'{name}' has fewer than two columns; is it a CSV?")
    df.columns = [str(c).strip() for c in df.columns]
    if df.columns.duplicated().any():
        raise UploadError(f"'{name}' has duplicate column names.")
    return df


def read_csv_path(path: Path) -> pd.DataFrame:
    return _read_csv_bytes(path.name, path.read_bytes())


def read_zip_bytes(zname: str, data: bytes, out: dict[str, pd.DataFrame], notes: list[str]) -> None:
    """Read CSVs straight out of a ZIP in memory (never extracts to disk -> no path traversal)."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise UploadError(f"'{zname}' is not a valid ZIP file.") from e
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > config.MAX_ZIP_FILES:
        raise UploadError(f"'{zname}' contains {len(infos)} files; the limit is {config.MAX_ZIP_FILES}.")
    total = sum(i.file_size for i in infos)
    if total > config.MAX_ZIP_EXPANDED_MB * 1024 * 1024:
        raise UploadError(f"'{zname}' expands to {total / 1e6:.0f} MB; the limit is {config.MAX_ZIP_EXPANDED_MB} MB.")
    for i in infos:
        p = PurePosixPath(i.filename.replace("\\", "/"))
        if p.is_absolute() or ".." in p.parts:
            raise UploadError(f"'{zname}' contains an unsafe path ({i.filename}) and was rejected.")
        if i.compress_size and i.file_size / max(i.compress_size, 1) > config.MAX_ZIP_RATIO and i.file_size > 5_000_000:
            raise UploadError(f"'{zname}' looks like a compression bomb ({i.filename}) and was rejected.")
        base = p.name
        if "__MACOSX" in p.parts or base.startswith("."):
            continue
        if not base.lower().endswith(".csv"):
            notes.append(f"Ignored non-CSV file inside ZIP: {base}")
            continue
        out[base] = _read_csv_bytes(base, zf.read(i))


def read_upload(files: Iterable[tuple[str, bytes]]) -> tuple[dict[str, pd.DataFrame], list[str]]:
    total = 0
    out: dict[str, pd.DataFrame] = {}
    notes: list[str] = []
    for name, data in files:
        total += len(data)
        if total > config.MAX_UPLOAD_MB * 1024 * 1024:
            raise UploadError(f"Upload exceeds {config.MAX_UPLOAD_MB} MB.")
        lower = name.lower()
        base = PurePosixPath(name.replace("\\", "/")).name
        if lower.endswith(".zip"):
            read_zip_bytes(base, data, out, notes)
        elif lower.endswith(".csv"):
            out[base] = _read_csv_bytes(base, data)
        else:
            raise UploadError(f"'{base}' is not a CSV or ZIP file.")
    if not out:
        raise UploadError("No CSV files were found in the upload.")
    return out, notes


def read_sample_zip(path: Path | None = None) -> dict[str, pd.DataFrame]:
    path = path or config.SAMPLE_ZIP
    if not path.exists():
        raise FileNotFoundError(f"Sample archive not found at {path}")
    out: dict[str, pd.DataFrame] = {}
    read_zip_bytes(path.name, path.read_bytes(), out, [])
    return out


# ------------------------------------------------------------------ MongoDB source (read-only)
def _coll_for(table: str, names: list[str]) -> str | None:
    low = {n.lower(): n for n in names}
    for cand in (table, table.replace("_", ""), f"{table}s"):
        if cand in low:
            return low[cand]
    return None


def inspect_mongo_source(db: Any) -> dict[str, Any]:
    """Report what the connected database offers: collection names, doc counts and field samples."""
    names = sorted(n for n in db.list_collection_names() if not n.startswith("system."))
    info = {}
    for n in names:
        c = db[n]
        sample = c.find_one() or {}
        info[n] = {"count": c.estimated_document_count(), "fields": [k for k in sample.keys()]}
    return info


def read_mongo_source(db: Any) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    """Read source collections that match the sample schema. Never writes. Returns (frames, meta)."""
    names = [n for n in db.list_collection_names() if not n.startswith(config.MONGO_PREFIX) and not n.startswith("system.")]
    frames: dict[str, pd.DataFrame] = {}
    meta: dict[str, Any] = {"collections": {}}
    for t in SAMPLE_TABLES:
        coll = _coll_for(t, names)
        if not coll:
            continue
        docs = list(db[coll].find({}, {"_id": 0}))
        if not docs:
            continue
        df = pd.DataFrame(docs)
        frames[f"{t}.csv"] = df
        meta["collections"][t] = {"collection": coll, "documents": len(df), "fields": list(df.columns)}
    # plans table: collection called "subscriptions"
    return frames, meta


def mongo_source_complete(frames: dict[str, pd.DataFrame]) -> bool:
    need = {"user_subscriptions.csv", "subscriptions.csv", "users.csv"}
    return need.issubset(frames)
