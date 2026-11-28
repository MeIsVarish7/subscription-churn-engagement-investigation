import io
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import auth, config
from app.db import mongo, sqlite, store
from app.pipeline.run import process
from .helpers import synthetic_files, to_csv_bytes, zip_bytes

H = {"X-Requested-With": "subscope"}


@pytest.fixture(scope="module")
def client():
    import app.main as m
    m.ensure_demo = lambda blocking=False: None
    mongo.set_test_db(None)
    with TestClient(m.app) as c:
        store.persist(config.DEMO_DATASET_ID, None, "Demo", "demo", process(synthetic_files(120, 3)), "test")
        yield c


def new_client(app):
    return TestClient(app)


def register(c, email, pw="password123", name="Tester"):
    r = c.post("/api/auth/register", json={"name": name, "email": email, "password": pw}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def upload_and_process(c, files, name="Mine", mapping_edit=None):
    r = c.post("/api/datasets/upload", files=[("files", (k, v)) for k, v in files.items()], headers=H)
    assert r.status_code == 200, r.text
    up = r.json()
    mapping = up["proposal"] if up["proposal"]["mode"] == "period" else up["proposal"]
    if mapping_edit:
        mapping_edit(mapping)
    mapping = {"mode": up["proposal"]["mode"], **{k: v for k, v in up["proposal"].items() if k in ("tables", "period")}}
    r = c.post("/api/datasets/process", json={"upload_id": up["upload_id"], "name": name, "mapping": mapping}, headers=H)
    assert r.status_code == 200, r.text
    ds_id = r.json()["id"]
    for _ in range(120):
        d = c.get(f"/api/datasets/{ds_id}").json()
        if d["status"] != "processing":
            return ds_id, d
        time.sleep(0.25)
    raise AssertionError("processing timed out")


# ------------------------------------------------------------------ auth
def test_demo_is_public_and_health_reports_mode(client):
    assert client.get("/api/d/demo-sample/overview").status_code == 200
    h = client.get("/api/health").json()
    assert h["ok"] and h["mode"]["mode"] in ("sqlite-local", "mongodb", "sqlite-fallback")


def test_registration_validation(client):
    c = new_client(client.app)
    for body, frag in [({"name": "A", "email": "bad", "password": "password123"}, "valid email"), ({"name": "A", "email": "a@b.co", "password": "short"}, "8 characters"),
                       ({"name": "", "email": "a@b.co", "password": "password123"}, "name")]:
        r = c.post("/api/auth/register", json=body, headers=H)
        assert r.status_code == 400 and frag in r.json()["detail"]
    register(c, "dup@example.com")
    r = new_client(client.app).post("/api/auth/register", json={"name": "B", "email": "DUP@example.com", "password": "password123"}, headers=H)
    assert r.status_code == 409


def test_passwords_hashed_and_cookie_flags(client):
    c = new_client(client.app)
    r = c.post("/api/auth/register", json={"name": "H", "email": "hash@example.com", "password": "password123"}, headers=H)
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc
    with sqlite.connect() as con:
        pw = con.execute("SELECT password_hash FROM users WHERE email='hash@example.com'").fetchone()[0]
        tok = con.execute("SELECT token_hash FROM sessions ORDER BY created_at DESC LIMIT 1").fetchone()[0]
    assert pw.startswith("$2") and "password123" not in pw
    assert c.cookies.get(config.SESSION_COOKIE) not in (tok,)          # only a hash of the token is stored


def test_login_logout_and_protected_routes(client):
    c = new_client(client.app)
    register(c, "flow@example.com")
    assert c.get("/api/auth/me").json()["user"]["email"] == "flow@example.com"
    c.post("/api/auth/logout", headers=H)
    assert c.get("/api/auth/me").json()["user"] is None
    assert c.post("/api/datasets/upload", files=[("files", ("a.csv", b"a,b\n1,2"))], headers=H).status_code == 401
    assert c.post("/api/auth/login", json={"email": "flow@example.com", "password": "wrongpass1"}, headers=H).status_code == 401
    assert c.post("/api/auth/login", json={"email": "flow@example.com", "password": "password123"}, headers=H).status_code == 200


def test_login_throttle(client):
    c = new_client(client.app)
    for _ in range(auth.THROTTLE_MAX):
        c.post("/api/auth/login", json={"email": "ghost@example.com", "password": "wrongpass1"}, headers=H)
    assert c.post("/api/auth/login", json={"email": "ghost@example.com", "password": "wrongpass1"}, headers=H).status_code == 429


def test_csrf_header_required(client):
    c = new_client(client.app)
    assert c.post("/api/auth/register", json={"name": "A", "email": "csrf@example.com", "password": "password123"}).status_code == 403
    assert c.post("/api/auth/register", json={"name": "A", "email": "csrf@example.com", "password": "password123"},
                  headers={**H, "Origin": "http://evil.example"}).status_code == 403


# ------------------------------------------------------------------ upload safety
def test_upload_rejections(client):
    c = new_client(client.app); register(c, "up@example.com")
    def up(name, data): return c.post("/api/datasets/upload", files=[("files", (name, data))], headers=H)
    assert up("notes.txt", b"hello").status_code == 400
    assert up("empty.csv", b"").status_code == 400
    assert up("fake.zip", b"not a zip").status_code == 400
    assert up("one.csv", b"onlycolumn\n1\n2").status_code == 400
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../../evil.csv", "a,b\n1,2\n")
    r = up("evil.zip", evil.getvalue())
    assert r.status_code == 400 and "unsafe" in r.json()["detail"]
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("big.csv", "a,b\n" + ("0,0\n" * 3_000_000))
    assert up("bomb.zip", bomb.getvalue()).status_code == 400


def test_oversize_upload_rejected(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 1)
    c = new_client(client.app); register(c, "big@example.com")
    r = c.post("/api/datasets/upload", files=[("files", ("x.csv", b"a,b\n" + b"1,2\n" * 400_000))], headers=H)
    assert r.status_code == 400 and "exceeds" in r.json()["detail"]


def test_incompatible_dataset_is_explained(client):
    c = new_client(client.app); register(c, "inc@example.com")
    r = c.post("/api/datasets/upload", files=[("files", ("random.csv", b"colour,size\nred,1\nblue,2\n"))], headers=H)
    assert r.status_code == 200 and r.json()["problems"]
    up = r.json()
    r = c.post("/api/datasets/process", json={"upload_id": up["upload_id"], "name": "x", "mapping": {"mode": "relational", "tables": {}}}, headers=H)
    assert r.status_code == 400


def test_mapping_validation_rejects_unknown_columns(client):
    c = new_client(client.app); register(c, "map@example.com")
    files = to_csv_bytes(synthetic_files(30))
    up = c.post("/api/datasets/upload", files=[("files", (k, v)) for k, v in files.items()], headers=H).json()
    m = {"mode": "relational", "tables": up["proposal"]["tables"]}
    m["tables"]["contracts"]["fields"]["start_date"] = "no_such_column"
    r = c.post("/api/datasets/process", json={"upload_id": up["upload_id"], "name": "x", "mapping": m}, headers=H)
    assert r.status_code == 400 and "no_such_column" in r.json()["detail"]


# ------------------------------------------------------------------ end-to-end upload + isolation
def test_relational_upload_end_to_end_and_isolation(client):
    a, b, anon = new_client(client.app), new_client(client.app), new_client(client.app)
    register(a, "owner@example.com"); register(b, "other@example.com")
    ds_id, d = upload_and_process(a, {"bundle.zip": zip_bytes(synthetic_files(60, 11))}, "Owner data")
    assert d["status"] == "ready" and d["counts"]["unique_customers"] > 20
    assert a.get(f"/api/d/{ds_id}/overview").status_code == 200
    assert a.get(f"/api/d/{ds_id}/export/periods").headers["content-type"].startswith("text/csv")
    for who in (b, anon):                                         # other users and anonymous: existence not revealed
        for path in ("overview", "cohorts", "records", "quality", "export/periods", "customers/1", "review-queue"):
            assert who.get(f"/api/d/{ds_id}/{path}").status_code == 404
        assert who.get(f"/api/datasets/{ds_id}").status_code == 404
    assert ds_id not in [x["id"] for x in b.get("/api/datasets").json()["datasets"]]
    assert b.delete(f"/api/datasets/{ds_id}", headers=H).status_code == 404
    assert ds_id in [x["id"] for x in a.get("/api/datasets").json()["datasets"]]
    assert a.delete(f"/api/datasets/{ds_id}", headers=H).status_code == 200
    assert a.get(f"/api/d/{ds_id}/overview").status_code == 404


def test_demo_cannot_be_deleted(client):
    c = new_client(client.app); register(c, "nodemo@example.com")
    assert c.delete("/api/datasets/demo-sample", headers=H).status_code == 404


def test_flattened_csv_with_missing_optional_data(client):
    import pandas as pd
    flat = pd.DataFrame({"customer_id": ["a", "a", "b", "b", "b"], "period_start": ["2024-01-01", "2024-02-01", "2024-01-01", "2024-02-01", "2024-03-01"],
                         "outcome": ["renewed", "cancelled", "renewed", "renewed", "renewed"], "plan": ["P", "P", "Q", "Q", "Q"]})
    c = new_client(client.app); register(c, "flat@example.com")
    ds_id, d = upload_and_process(c, {"flat.csv": flat.to_csv(index=False).encode()})
    assert d["status"] == "ready"
    sup = c.get(f"/api/d/{ds_id}/support").json()
    assert sup["available"] is False and "ticket" in sup["reason"].lower()
    assert c.get(f"/api/d/{ds_id}/engagement").json()["available"] is False
    assert c.get(f"/api/d/{ds_id}/overview").status_code == 200


def test_processing_failure_is_reported(client):
    c = new_client(client.app); register(c, "fail@example.com")
    bad = b"customer_id,start_date,end_date,status\n1,garbage,garbage,active\n2,,,\n"
    ds_id, d = upload_and_process(c, {"contracts.csv": bad})
    assert d["status"] == "failed" and d["error"]


# ------------------------------------------------------------------ analytics API behaviour
def test_filters_apply_consistently(client):
    all_ = client.get("/api/d/demo-sample/overview").json()
    plan = all_["plans"][0]["group"]
    f = client.get("/api/d/demo-sample/overview", params={"plan": plan}).json()
    assert 0 < f["kpis"]["periods"] < all_["kpis"]["periods"] and f["_meta"]["records"] == f["kpis"]["periods"]
    rec = client.get("/api/d/demo-sample/records", params={"plan": plan, "size": 100}).json()
    assert rec["total"] == f["kpis"]["periods"] and all(r["plan"] == plan for r in rec["rows"])
    assert client.get("/api/d/demo-sample/overview", params={"plan": "Nope"}).json()["empty"] is True
    assert client.get("/api/d/demo-sample/overview", params={"date_from": "bad"}).status_code == 422


def test_pagination_and_sorting(client):
    p1 = client.get("/api/d/demo-sample/records", params={"page": 1, "size": 10, "sort": "customer_id", "desc": "false"}).json()
    p2 = client.get("/api/d/demo-sample/records", params={"page": 2, "size": 10, "sort": "customer_id", "desc": "false"}).json()
    assert len(p1["rows"]) == 10 and p1["rows"][0]["period_key"] != p2["rows"][0]["period_key"]
    assert client.get("/api/d/demo-sample/records", params={"size": 1000}).status_code == 422


def test_customer_detail_and_input_validation(client):
    r = client.get("/api/d/demo-sample/customers/1")
    assert r.status_code == 200 and r.json()["contracts"] and r.json()["periods"]
    assert client.get("/api/d/demo-sample/customers/99999").status_code == 404
    assert client.get("/api/d/demo-sample/customers/..%2F..%2Fetc").status_code in (400, 404)
    assert client.get("/api/d/demo-sample/customers/%27%20OR%201%3D1").status_code in (400, 404)


def test_exports_follow_filters_and_neutralise_formulas(client):
    from app.api.analytics_routes import _safe
    import pandas as pd
    out = _safe(pd.DataFrame({"a": ["=1+1", "+cmd", "@x", "ok"], "n": [-1, 2, 3, 4]}))
    assert list(out.a) == ["'=1+1", "'+cmd", "'@x", "ok"] and list(out.n) == [-1, 2, 3, 4]
    full = client.get("/api/d/demo-sample/export/periods").text.count("\n")
    part = client.get("/api/d/demo-sample/export/periods", params={"outcome": "cancelled"}).text.count("\n")
    assert 1 < part < full
    for k in ("review", "quality", "quarantine"):
        assert client.get(f"/api/d/demo-sample/export/{k}").status_code == 200
    assert client.get("/api/d/demo-sample/export/nothing").status_code == 404


def test_security_headers_and_no_stack_traces(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY" and "frame-ancestors" in r.headers["content-security-policy"]
    assert "Traceback" not in client.get("/api/d/demo-sample/customers/%00").text
