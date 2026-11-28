"""Check your MongoDB connection and what Subscope will do with it.   python -m scripts.verify_mongo
Read-only except for one short-lived document in the `subscope_healthcheck` collection (created and deleted)."""
from __future__ import annotations

import sys

from app import config
from app.db import mongo
from app.pipeline import ingest


def main() -> int:
    print("Subscope MongoDB check\n")
    if not config.MONGODB_URI or not config.MONGODB_DATABASE:
        print("MONGODB_URI / MONGODB_DATABASE are empty in .env, so Subscope runs in local SQLite mode.")
        print("Fill both in (see .env.example) and run this check again.")
        return 0
    host = config.MONGODB_URI.split("@")[-1].split("/")[0]
    print(f"Connecting to {host}, database '{config.MONGODB_DATABASE}' ...")
    st = mongo.ping(force=True)
    if not st["ok"]:
        print(f"\nFAILED: {st['error']}\n")
        print("Common causes: wrong password (URL-encode special characters), your IP is not in the Atlas Network Access list,")
        print("or the cluster is paused. Subscope will keep working from its SQLite fallback meanwhile.")
        return 1
    print("  connection OK")
    d = mongo.db()
    info = mongo.inspect_source()
    print(f"\nCollections in '{config.MONGODB_DATABASE}':")
    for n, v in info.items():
        tag = "  (written by Subscope)" if n.startswith(config.MONGO_PREFIX) else ""
        print(f"  {n:34s} {v['count']:>10,} documents{tag}")
    frames, meta = ingest.read_mongo_source(d)
    print("\nSource collections recognised for the demo dataset:")
    for t, v in meta["collections"].items():
        print(f"  {t:22s} <- collection '{v['collection']}' ({v['documents']:,} documents)")
    if ingest.mongo_source_complete(frames):
        print("\nThe demo dataset will be built from YOUR MongoDB collections (read-only).")
    else:
        print("\nNo complete sample schema found in this database; the demo will be built from the bundled ZIP and then stored in MongoDB.")
        print("(To copy the sample CSVs into this database as source collections: python -m scripts.import_source)")
    try:
        c = d["subscope_healthcheck"]
        c.insert_one({"check": True})
        c.delete_many({"check": True})
        print("\nWrite permission for subscope_* collections: OK")
    except Exception as e:  # noqa: BLE001
        print(f"\nFAILED to write: {e}\nThe database user needs readWrite permission on this database.")
        return 1
    print("\nAll good. Run rebuild-demo.bat to (re)build the demo into MongoDB, then start.bat.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
