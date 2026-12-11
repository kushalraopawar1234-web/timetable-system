from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..services.problem_builder import load_problem
from ..solver.prevalidate import prevalidate

router = APIRouter(tags=["validate"])


@router.post("/validate")
def validate(db: Session = Depends(get_db)) -> dict:
    """Return a full validation report (HTTP 200 with ok=false for a report).

    Generation returns HTTP 422 with the same reasons when validation fails.
    """
    try:
        problem = load_problem(db)
    except ApiError as exc:
        return {
            "ok": False,
            "reasons": [
                {"code": exc.code, "message": exc.message, "entities": exc.entities}
            ],
            "stats": {},
        }
    return prevalidate(problem)
