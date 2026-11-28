"""Runs only when TEST_MONGODB_URI is set (a REAL MongoDB server). Uses a throw-away database and drops it afterwards."""
import os
import uuid

import pytest

URI = os.getenv("TEST_MONGODB_URI")
pytestmark = pytest.mark.skipif(not URI, reason="TEST_MONGODB_URI not set")


@pytest.fixture
def live(monkeypatch):
    from app import config
    from app.db import mongo, sqlite
    name = "subscope_pytest_" + uuid.uuid4().hex[:8]
    monkeypatch.setattr(config, "MONGODB_URI", URI)
    monkeypatch.setattr(config, "MONGODB_DATABASE", name)
    monkeypatch.setattr(mongo, "_client", None)
    mongo._health.update({"ok": False, "checked": 0.0})
    sqlite.init()
    assert mongo.ping(force=True)["ok"]
    yield mongo.db()
    mongo._client.drop_database(name)


def test_roundtrip_on_real_server(live):
    from app.db import mongo, sqlite, store
    from app.pipeline.run import content_hash, process
    from .helpers import synthetic_files
    live["users"].insert_many([{"user_id": 1}, {"user_id": 2}])      # pre-existing source data must survive
    res = process(synthetic_files(60, 5))
    out = store.persist("live-1", None, "Live", "demo", res, "test")
    assert out["mongodb"] and out["sqlite"]
    ds = sqlite.get_dataset("live-1")
    df, info = store.get_frame(ds)
    assert info["mode"] == "mongodb" and content_hash(df) == ds["content_hash"] == content_hash(res.periods)
    assert live["users"].count_documents({}) == 2
    idx = {i["name"] for i in live[mongo.collection_names()["periods"]].list_indexes()}
    assert any("period_key" in n for n in idx)
    rec = store.customer_records(ds, "1")
    assert rec["periods"]
    assert store.delete("live-1", 1) is False       # demo (no owner) is not deletable through the owner path
    mongo.delete_dataset("live-1")
    assert mongo.count_periods("live-1") == 0
