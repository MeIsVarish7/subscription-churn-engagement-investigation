"""Dataset lifecycle: list, upload+detect, confirm mapping, process (background), delete."""
from __future__ import annotations

import json
import re
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel

from .. import auth, config
from ..db import sqlite, store
from ..pipeline import ingest
from ..pipeline.run import process
from ..pipeline.schema import CANON, PERIOD_FIELDS, _match_fields, capabilities, propose

router = APIRouter(prefix="/api/datasets", tags=["datasets"], dependencies=[Depends(auth.csrf_guard)])


def _public(ds: dict[str, Any]) -> dict[str, Any]:
    m = ds.get("meta") or {}
    return {"id": ds["id"], "name": ds["name"], "kind": ds["kind"], "status": ds["status"], "created_at": ds["created_at"], "rows": ds["row_count"],
            "error": ds.get("error"), "as_of": m.get("as_of"), "counts": m.get("counts"), "caps": m.get("caps"), "source": m.get("source"),
            "storage": m.get("storage"), "progress": m.get("progress"), "read_only": ds["owner_id"] is None, "mode": m.get("mode")}


@router.get("")
def list_datasets(user=Depends(auth.current_user)):
    return {"datasets": [_public(d) for d in sqlite.list_datasets(user["id"] if user else None)]}


@router.get("/{dataset_id}")
def get_one(dataset_id: str, user=Depends(auth.current_user)):
    from ..deps import dataset_for
    return _public(dataset_for(dataset_id, user))


# ------------------------------------------------------------------ upload -> detect
def _stage_dir(user_id: int, upload_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}", upload_id):
        raise HTTPException(400, "Invalid upload id.")
    return config.UPLOAD_DIR / str(user_id) / upload_id


def _read_stage(d: Path) -> dict[str, pd.DataFrame]:
    if not d.exists():
        raise HTTPException(404, "Upload not found or expired. Please upload again.")
    files = [(p.name, p.read_bytes()) for p in sorted(d.iterdir()) if p.is_file()]
    frames, _ = ingest.read_upload(files)
    return frames


@router.post("/upload")
async def upload(files: list[UploadFile] = File(...), user=Depends(auth.require_user)):
    if not files or len(files) > 30:
        raise HTTPException(400, "Upload between 1 and 30 files.")
    uid = uuid.uuid4().hex
    d = _stage_dir(user["id"], uid)
    d.mkdir(parents=True, exist_ok=True)
    try:
        total = 0
        for f in files:
            name = re.sub(r"[^A-Za-z0-9._\- ]", "_", Path(f.filename or "file").name)[:120]
            data = await f.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
            total += len(data)
            if total > config.MAX_UPLOAD_MB * 1024 * 1024:
                raise ingest.UploadError(f"Upload exceeds {config.MAX_UPLOAD_MB} MB.")
            (d / name).write_bytes(data)
        frames, notes = ingest.read_upload([(p.name, p.read_bytes()) for p in sorted(d.iterdir())])
        prop = propose(frames)
    except ingest.UploadError as e:
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(400, str(e))
    except Exception:
        import logging
        logging.getLogger("subscope").exception("Upload analysis failed")
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(400, "These files could not be read. Please check they are valid CSV or ZIP files.")
    # compatibility verdict
    problems: list[str] = []
    if prop["mode"] == "relational" and "contracts" not in prop["tables"]:
        problems.append("No subscription/contract file was recognised. At minimum a file with a customer ID and a start date column is required (an end date and status are strongly recommended).")
    files_out = [{"file": f["file"], "rows": f["rows"], "columns": f["columns"], "table": f["table"], "preview": f["preview"],
                  "confident": f["confident"], "via": f.get("via"),
                  "candidates": {t: _match_fields(f["columns"], spec)[0] for t, spec in CANON.items() if t != "usage"}
                                | {"usage": _match_fields(f["columns"], CANON["usage"])[0]}} for f in prop["files"]]
    return {"upload_id": uid, "notes": notes, "proposal": prop if prop["mode"] == "period" else {k: v for k, v in prop.items() if k != "files"},
            "files": files_out, "problems": problems, "capabilities": capabilities(prop) if not problems else None,
            "schema": {"tables": {t: {f: req for f, (req, _) in s.items()} for t, s in CANON.items()}, "period": {f: req for f, (req, _) in PERIOD_FIELDS.items()}}}


class ProcessBody(BaseModel):
    upload_id: str
    name: str
    mapping: dict[str, Any]


def validate_mapping(mapping: dict[str, Any], frames: dict[str, pd.DataFrame]) -> None:
    mode = mapping.get("mode")
    if mode not in ("relational", "period"):
        raise HTTPException(400, "Mapping mode must be 'relational' or 'period'.")

    def chk(file: str, fields: dict[str, str], spec: dict[str, tuple[bool, list[str]]], label: str):
        if file not in frames:
            raise HTTPException(400, f"{label}: file '{file}' was not uploaded.")
        for f, col in fields.items():
            if f not in spec:
                raise HTTPException(400, f"{label}: unknown field '{f}'.")
            if col not in frames[file].columns:
                raise HTTPException(400, f"{label}: column '{col}' does not exist in {file}.")
        missing = [f for f, (req, _) in spec.items() if req and f not in fields]
        if missing:
            raise HTTPException(400, f"{label}: required field(s) not mapped: {', '.join(missing)}.")

    if mode == "period":
        p = mapping.get("period") or {}
        chk(p.get("file", ""), p.get("fields", {}), PERIOD_FIELDS, "Customer-period file")
        return
    tables = mapping.get("tables") or {}
    if "contracts" not in tables:
        raise HTTPException(400, "A subscription/contract file must be mapped.")
    for t, spec in tables.items():
        if t not in CANON:
            raise HTTPException(400, f"Unknown table '{t}'.")
        if t == "usage":
            for s in spec.get("sources", []):
                fields = s.get("fields", {})
                if "via" in s:
                    v = s["via"]
                    for fn, col in ((v.get("key_file"), v.get("key_field")), (v.get("key_file"), v.get("customer_column")), (s["file"], v.get("key_column"))):
                        if fn not in frames or col not in frames[fn].columns:
                            raise HTTPException(400, "Usage key mapping references a missing file or column.")
                    spec_u = {k: v_ for k, v_ in CANON["usage"].items() if k != "customer_id"}
                    chk(s["file"], fields, {**spec_u, "customer_id": (False, [])}, "Usage")
                else:
                    chk(s["file"], fields, CANON["usage"], "Usage")
        else:
            chk(spec.get("file", ""), spec.get("fields", {}), CANON[t], t.replace("_", " ").title())


_running: dict[str, threading.Thread] = {}


def _run_job(dataset_id: str, user_id: int, name: str, frames: dict[str, pd.DataFrame], mapping: dict[str, Any], stage: Path) -> None:
    try:
        res = process(frames, mapping)
        if len(res.periods) == 0:
            raise ValueError("No valid customer-period records could be built from these files. See the quality notes: every row may have failed validation.")
        store.persist(dataset_id, user_id, name, "upload", res, "user upload: " + ", ".join(sorted(frames)))
    except Exception as e:  # noqa: BLE001
        sqlite.upsert_dataset({"id": dataset_id, "owner_id": user_id, "name": name, "kind": "upload", "status": "failed",
                               "meta": {"source": "user upload"}, "error": f"{type(e).__name__}: {str(e)[:400]}"})
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        _running.pop(dataset_id, None)


@router.post("/process")
def process_upload(body: ProcessBody, user=Depends(auth.require_user)):
    name = body.name.strip()[:80]
    if not name:
        raise HTTPException(400, "Give the dataset a name.")
    stage = _stage_dir(user["id"], body.upload_id)
    try:
        frames = _read_stage(stage)
    except ingest.UploadError as e:
        raise HTTPException(400, str(e))
    validate_mapping(body.mapping, frames)
    if len([d for d in sqlite.list_datasets(user["id"]) if d["owner_id"] == user["id"]]) >= 20:
        raise HTTPException(400, "You have reached the limit of 20 datasets. Delete one first.")
    dataset_id = "ds-" + uuid.uuid4().hex[:12]
    sqlite.upsert_dataset({"id": dataset_id, "owner_id": user["id"], "name": name, "kind": "upload", "status": "processing",
                           "meta": {"source": "user upload", "progress": "Reconciling records and building customer periods..."}})
    t = threading.Thread(target=_run_job, args=(dataset_id, user["id"], name, frames, body.mapping, stage), daemon=True)
    _running[dataset_id] = t
    t.start()
    return {"id": dataset_id, "status": "processing"}


@router.delete("/{dataset_id}")
def delete(dataset_id: str, user=Depends(auth.require_user)):
    ds = sqlite.get_dataset(dataset_id)
    if not ds or ds["owner_id"] != user["id"]:
        raise HTTPException(404, "Dataset not found.")
    if dataset_id in _running:
        raise HTTPException(409, "This dataset is still processing.")
    store.delete(dataset_id, user["id"])
    return {"ok": True}
