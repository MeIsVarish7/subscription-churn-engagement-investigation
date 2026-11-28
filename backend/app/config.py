"""Central configuration. Everything secret comes from environment variables (.env)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA_DIR = Path(os.getenv("SUBSCOPE_DATA_DIR", ROOT / "data"))
SAMPLE_ZIP = Path(os.getenv("SUBSCOPE_SAMPLE_ZIP", ROOT / "data" / "sample" / "subscription-sample-database-100k-v2-dirty-csv.zip"))
RUNTIME_DIR = DATA_DIR / "runtime"
UPLOAD_DIR = RUNTIME_DIR / "uploads"
SQLITE_PATH = Path(os.getenv("SUBSCOPE_SQLITE_PATH", RUNTIME_DIR / "subscope.sqlite"))
FRONTEND_DIST = ROOT / "frontend" / "dist"

MONGODB_URI = os.getenv("MONGODB_URI", "").strip()
MONGODB_DATABASE = os.getenv("MONGODB_DATABASE", "").strip()
MONGO_TIMEOUT_MS = int(os.getenv("MONGODB_TIMEOUT_MS", "4000"))
# Prefix for analytical collections written by Subscope. Source collections are never touched.
MONGO_PREFIX = os.getenv("SUBSCOPE_COLLECTION_PREFIX", "subscope_")

SESSION_COOKIE = "subscope_session"
SESSION_DAYS = int(os.getenv("SESSION_DAYS", "7"))
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"

MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "60"))          # total per upload
MAX_ZIP_EXPANDED_MB = int(os.getenv("MAX_ZIP_EXPANDED_MB", "300"))
MAX_ZIP_FILES = int(os.getenv("MAX_ZIP_FILES", "60"))
MAX_ZIP_RATIO = 200                                             # compression-bomb guard

DEMO_DATASET_ID = "demo-sample"

for d in (RUNTIME_DIR, UPLOAD_DIR):
    d.mkdir(parents=True, exist_ok=True)
