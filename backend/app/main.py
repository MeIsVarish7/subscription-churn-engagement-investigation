from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth, config
from .api import analytics_routes, auth_routes, datasets
from .db import mongo, sqlite, store

_demo_state = {"building": False, "error": None}


def ensure_demo(blocking: bool = False) -> None:
    """Make sure the shared demo dataset exists and is servable. Runs in the background so the server starts instantly."""
    if _demo_state["building"]:
        return

    def job():
        _demo_state["building"] = True
        try:
            ds = sqlite.get_dataset(config.DEMO_DATASET_ID)
            if ds and ds["status"] == "ready":
                try:
                    store.get_frame(ds)       # verified load (also warms the cache)
                    return
                except Exception:  # noqa: BLE001
                    pass                       # cached copy missing/mismatched -> rebuild
            from scripts.build_demo import build
            build(verbose=False)
            _demo_state["error"] = None
        except Exception as e:  # noqa: BLE001
            _demo_state["error"] = f"{type(e).__name__}: {e}"
        finally:
            _demo_state["building"] = False
    if blocking:
        job()
    else:
        threading.Thread(target=job, daemon=True).start()


@asynccontextmanager
async def lifespan(app: FastAPI):
    sqlite.init()
    ensure_demo()
    yield


app = FastAPI(title="Subscope", version="1.0.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                               "script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    # never leak stack traces / internals to the browser
    import logging
    logging.getLogger("subscope").exception("Unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Something went wrong on the server. Please try again."})


@app.get("/api/health")
def health(user=Depends(auth.current_user)):
    ds = sqlite.get_dataset(config.DEMO_DATASET_ID)
    info = store.mode_info(ds)
    return {"ok": True, "mode": info, "demo": {"status": ds["status"] if ds else ("building" if _demo_state["building"] else "missing"),
                                               "building": _demo_state["building"], "error": _demo_state["error"]},
            "mongo": {"configured": mongo.configured(), "ok": bool(mongo.ping().get("ok"))}, "user": user}


app.include_router(auth_routes.router)
app.include_router(datasets.router)
app.include_router(analytics_routes.router)

dist = config.FRONTEND_DIST
if dist.exists():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404, "Not found")
        f = (dist / full_path).resolve()
        if full_path and f.is_file() and dist.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(dist / "index.html")
else:
    @app.get("/", include_in_schema=False)
    def no_frontend():
        return JSONResponse({"message": "Frontend build not found. Run the build (see README) or use /api/docs."})
