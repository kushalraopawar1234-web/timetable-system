from __future__ import annotations

from io import BytesIO
from urllib.parse import quote

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..db import get_db
from ..services.exports import export_pdf, export_xlsx

router = APIRouter(prefix="/timetables", tags=["exports"])


@router.get("/{timetable_id}/export/xlsx")
def download_xlsx(timetable_id: int, db: Session = Depends(get_db)):
    content, filename = export_xlsx(db, timetable_id)
    return StreamingResponse(
        BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@router.get("/{timetable_id}/export/pdf")
def download_pdf(timetable_id: int, db: Session = Depends(get_db)):
    content, filename = export_pdf(db, timetable_id)
    return StreamingResponse(
        BytesIO(content),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )
