"""Shared request helpers: dataset access control (ownership) and filter parsing."""
from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException, Query

from . import config
from .analytics.core import Filters
from .auth import current_user
from .db import sqlite


def dataset_for(dataset_id: str, user: dict[str, Any] | None = Depends(current_user)) -> dict[str, Any]:
    """The demo dataset is shared and read-only. Any other dataset is visible ONLY to its owner.
    Anything else returns 404 (not 403) so the existence of other users' datasets is not revealed."""
    ds = sqlite.get_dataset(dataset_id)
    if not ds:
        raise HTTPException(404, "Dataset not found.")
    if ds["owner_id"] is None:
        return ds
    if user and ds["owner_id"] == user["id"]:
        return ds
    raise HTTPException(404, "Dataset not found.")


def filters(date_from: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"), date_to: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"),
            period: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"), plan: list[str] = Query([]), outcome: list[str] = Query([]),
            risk_group: list[str] = Query([]), q: str | None = Query(None, max_length=60), exclude_shared: bool = False) -> Filters:
    return Filters(date_from, date_to, period, plan[:20], [o for o in outcome if o in ("renewed", "cancelled", "pending", "unknown")][:4],
                   [r for r in risk_group if r in ("high", "moderate", "low", "insufficient")][:4], q, exclude_shared)
