from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Absence
from ..schemas import AbsenceRequest
from ..services.absence_service import handle_absence

router = APIRouter(prefix="/timetables", tags=["absence"])


@router.post("/{timetable_id}/absence")
def mark_absence(
    timetable_id: int,
    payload: AbsenceRequest,
    db: Session = Depends(get_db),
) -> dict:
    return handle_absence(
        db,
        timetable_id,
        teacher_id=payload.teacher_id,
        day_from=payload.day_from,
        day_to=payload.day_to,
        reason=payload.reason,
        dry_run=payload.dry_run,
    )


@router.get("/{timetable_id}/absences")
def list_absences(timetable_id: int, db: Session = Depends(get_db)) -> list[dict]:
    rows = list(
        db.scalars(
            select(Absence)
            .where(Absence.timetable_id == timetable_id)
            .order_by(Absence.created_at.desc())
        )
    )
    return [
        {
            "id": a.id,
            "teacher_id": a.teacher_id,
            "day_from": a.day_from,
            "day_to": a.day_to,
            "reason": a.reason,
            "created_at": a.created_at,
        }
        for a in rows
    ]
