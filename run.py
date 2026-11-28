"""Start Subscope:  python run.py   (or double-click start.bat)."""
from __future__ import annotations

import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")


def free_port(start: int) -> int:
    for p in range(start, start + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise SystemExit("No free port found between %d and %d." % (start, start + 19))


def main() -> None:
    if sys.version_info < (3, 10):
        raise SystemExit("Subscope needs Python 3.10 or newer.")
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        print("WARNING: frontend/dist was not found. The API will run, but the web app needs the built frontend (see README).")
    from app import config  # noqa: E402  (after sys.path setup)
    import uvicorn

    port = free_port(int(os.getenv("PORT", "8000")))
    url = f"http://127.0.0.1:{port}"
    mode = "MongoDB + SQLite fallback" if config.MONGODB_URI and config.MONGODB_DATABASE else "local SQLite mode (MongoDB not configured)"
    print(f"\n  Subscope is starting in {mode}\n  Open {url}\n  Press Ctrl+C to stop.\n")
    if os.getenv("SUBSCOPE_NO_BROWSER") != "1":
        threading.Timer(2.0, lambda: webbrowser.open(url)).start()
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
