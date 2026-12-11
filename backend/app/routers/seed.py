from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..services.demo_data import seed_demo

router = APIRouter(tags=["seed"])


@router.post("/seed/demo")
def seed_demo_data(
    reset: bool = Query(default=True, description="Delete existing academic data first"),
    db: Session = Depends(get_db),
) -> dict:
    return seed_demo(db, reset=reset)
