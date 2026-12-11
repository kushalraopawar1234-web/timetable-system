from __future__ import annotations

from fastapi import APIRouter

from ..config import get_settings
from ..db import check_database

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    settings = get_settings()
    db_ok, db_message = check_database()
    return {
        "status": "ok" if db_ok else "degraded",
        "service": settings.app_name,
        "environment": settings.environment,
        "database": {"ok": db_ok, "message": db_message},
    }
