from __future__ import annotations

from io import BytesIO

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..services.excel_import import build_template_workbook, import_workbook

router = APIRouter(tags=["import"])

MAX_UPLOAD_BYTES = 8 * 1024 * 1024


@router.get("/import/template")
def download_template() -> StreamingResponse:
    content = build_template_workbook()
    return StreamingResponse(
        BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="timetable_import_template.xlsx"'
        },
    )


@router.post("/import/excel")
async def upload_excel(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict:
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise ApiError(
            "INVALID_FILE_TYPE",
            "Upload an .xlsx workbook (get one from GET /api/v1/import/template).",
            status_code=422,
        )
    content = await file.read()
    if not content:
        raise ApiError("EMPTY_FILE", "The uploaded file is empty.", status_code=422)
    if len(content) > MAX_UPLOAD_BYTES:
        raise ApiError(
            "FILE_TOO_LARGE", "Workbook exceeds the 8 MB upload limit.", status_code=413
        )
    return import_workbook(db, content)
