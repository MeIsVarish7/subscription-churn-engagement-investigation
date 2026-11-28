import mongomock
import pandas as pd
import pytest

from app import config
from app.db import mongo, sqlite, store
from app.pipeline.run import content_hash, process
from .helpers import synthetic_files


@pytest.fixture
def env():
    sqlite.init()
    db = mongomock.MongoClient().subscope_test
    # a pre-existing source collection that must never be touched
    db["users"].insert_many([{"user_id": i} for i in range(5)])
    mongo.set_test_db(db)
    yield db
    mongo.set_test_db(None)


@pytest.fixture(scope="module")
def result():
    return process(synthetic_files())


def test_dual_write_is_verified_and_identical(env, result):
    out = store.persist("t-dual", None, "T", "demo", result, "test")
    assert out["mongodb"] and out["sqlite"] and out["status"] == "ready"
    ds = sqlite.get_dataset("t-dual")
    a = mongo.read_periods("t-dual")
    b = sqlite.read_fallback_periods("t-dual")
    assert len(a) == len(b) == len(result.periods) == ds["row_count"]
    assert content_hash(store._bool_fix(a)) == content_hash(store._bool_fix(b)) == ds["content_hash"]


def test_source_collections_untouched_and_prefix_respected(env, result):
    store.persist("t-src", None, "T", "demo", result, "test")
    assert env["users"].count_documents({}) == 5
    new = {n for n in env.list_collection_names()} - {"users"}
    assert new and all(n.startswith(config.MONGO_PREFIX) for n in new)


def test_reads_come_from_mongo_when_available(env, result):
    store.persist("t-read", None, "T", "demo", result, "test")
    df, info = store.get_frame(sqlite.get_dataset("t-read"))
    assert info["mode"] == "mongodb" and not info["degraded"] and len(df) == len(result.periods)


def test_fallback_is_labelled_when_mongo_is_down(env, result, monkeypatch):
    store.persist("t-down", None, "T", "demo", result, "test")
    store.invalidate()
    monkeypatch.setattr(mongo, "ping", lambda force=False: {"ok": False, "configured": True, "error": "connection refused"})
    df, info = store.get_frame(sqlite.get_dataset("t-down"))
    assert info["mode"] == "sqlite-fallback" and info["degraded"] and "unavailable" in info["label"].lower()
    assert len(df) == len(result.periods)


def test_unverified_fallback_is_never_served(env, result, monkeypatch):
    store.persist("t-bad", None, "T", "demo", result, "test")
    store.invalidate()
    with sqlite.connect() as con:
        con.execute("DELETE FROM fb_periods WHERE dataset_id='t-bad' AND rowid IN (SELECT rowid FROM fb_periods WHERE dataset_id='t-bad' LIMIT 3)")
    monkeypatch.setattr(mongo, "ping", lambda force=False: {"ok": False, "configured": True, "error": "down"})
    with pytest.raises(store.Unavailable):
        store.get_frame(sqlite.get_dataset("t-bad"))


def test_corrupted_mongo_copy_falls_back_to_sqlite(env, result):
    store.persist("t-corrupt", None, "T", "demo", result, "test")
    store.invalidate()
    env[mongo.collection_names()["periods"]].delete_many({"dataset_id": "t-corrupt", "outcome": "pending"})
    df, info = store.get_frame(sqlite.get_dataset("t-corrupt"))
    assert info["mode"] == "sqlite-fallback" and len(df) == len(result.periods)


def test_sqlite_only_mode_label(result):
    mongo.set_test_db(None)
    sqlite.init()
    store.persist("t-local", None, "T", "demo", result, "test")
    df, info = store.get_frame(sqlite.get_dataset("t-local"))
    assert info["mode"] == "sqlite-local" and not info["degraded"]


def test_reprocessing_is_idempotent(env, result):
    store.persist("t-idem", None, "T", "demo", result, "test")
    store.persist("t-idem", None, "T", "demo", result, "test")
    assert mongo.count_periods("t-idem") == len(result.periods)
    assert sqlite.count_fallback("t-idem") == len(result.periods)


def test_delete_removes_both_copies(env, result):
    with sqlite.connect() as con:
        con.execute("INSERT OR IGNORE INTO users(id,name,email,password_hash) VALUES (900,'x','x@x.com','h')")
    store.persist("t-del", 900, "T", "upload", result, "test")
    assert store.delete("t-del", 900)
    assert mongo.count_periods("t-del") == 0 and sqlite.count_fallback("t-del") == 0 and sqlite.get_dataset("t-del") is None
    assert not store.delete("t-del", 900)


def test_delete_requires_ownership(env, result):
    with sqlite.connect() as con:
        con.execute("INSERT OR IGNORE INTO users(id,name,email,password_hash) VALUES (901,'x','x1@x.com','h'),(902,'y','y1@x.com','h')")
    store.persist("t-own", 901, "T", "upload", result, "test")
    assert not store.delete("t-own", 902)
    assert sqlite.get_dataset("t-own") is not None


def test_customer_records_from_both_backends(env, result, monkeypatch):
    store.persist("t-cust", None, "T", "demo", result, "test")
    ds = sqlite.get_dataset("t-cust")
    a = store.customer_records(ds, "1")
    store.invalidate()
    monkeypatch.setattr(mongo, "ping", lambda force=False: {"ok": False, "configured": True, "error": "down"})
    b = store.customer_records(ds, "1")
    assert len(a["periods"]) == len(b["periods"]) > 0 and len(a["billing"]) == len(b["billing"])
