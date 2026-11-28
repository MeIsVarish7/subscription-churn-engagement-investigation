"""Build (or rebuild) the shared demo dataset.

Source priority: existing MongoDB source collections (read-only) -> bundled sample ZIP.
Results are written to MongoDB `subscope_*` collections (if configured) and to the SQLite fallback.
Usage:  python -m scripts.build_demo [--zip]      (run from the backend folder)"""
from __future__ import annotations

import argparse
import sys
import time

from app import config
from app.db import mongo, sqlite, store
from app.pipeline import ingest
from app.pipeline.run import process


def build(force_zip: bool = False, verbose: bool = True) -> dict:
    sqlite.init()
    log = print if verbose else (lambda *a, **k: None)
    files, source = None, ""
    st = mongo.ping(force=True)
    if st.get("configured"):
        log(f"MongoDB: {'reachable' if st['ok'] else 'NOT reachable (' + st.get('error', '') + ')'}")
    if st.get("ok") and not force_zip:
        frames, meta = ingest.read_mongo_source(mongo.db())
        if ingest.mongo_source_complete(frames):
            files = frames
            source = "mongodb source collections: " + ", ".join(f"{v['collection']} ({v['documents']:,})" for v in meta["collections"].values())
            log("Source: existing MongoDB collections (read-only)")
        else:
            log("Source: MongoDB has no complete sample schema; using the bundled sample archive.")
    if files is None:
        files = ingest.read_sample_zip()
        source = f"bundled sample archive ({config.SAMPLE_ZIP.name})"
        log("Source: bundled sample ZIP")
    t0 = time.time()
    res = process(files)
    log(f"Processed {len(res.periods):,} customer-periods in {time.time() - t0:.1f}s")
    out = store.persist(config.DEMO_DATASET_ID, None, "Subscription sample (demo)", "demo", res, source)
    log(f"Stored: {out}")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", action="store_true", help="ignore MongoDB source collections and use the bundled ZIP")
    a = ap.parse_args()
    r = build(a.zip)
    sys.exit(0 if r["status"] == "ready" else 1)
