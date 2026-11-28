"""OPTIONAL: copy the sample CSVs into MongoDB source collections (only if they do not exist yet).
Never overwrites or drops an existing collection.  Usage: python -m scripts.import_source"""
from __future__ import annotations

from app.db import mongo
from app.pipeline import ingest

if __name__ == "__main__":
    st = mongo.ping(force=True)
    if not st.get("ok"):
        raise SystemExit(f"MongoDB not reachable: {st.get('error')}")
    d = mongo.db()
    existing = set(d.list_collection_names())
    frames = ingest.read_sample_zip()
    for t in ingest.SAMPLE_TABLES:
        name = t
        if name in existing:
            print(f"skip   {name}: collection already exists (left untouched)")
            continue
        df = frames[f"{t}.csv"]
        d[name].insert_many(df.to_dict("records"), ordered=False)
        print(f"loaded {name}: {len(df):,} documents")
