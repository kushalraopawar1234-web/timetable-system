"""Excel template generation and import.

The import is all-or-nothing: any row error aborts the transaction and returns
HTTP 422 with structured reasons (sheet, row, message). Rows are upserted by
natural keys (department name, teacher email, subject code, section name,
room name), so re-importing a corrected sheet is safe.
"""

from __future__ import annotations

from io import BytesIO
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import (
    Department,
    Room,
    Section,
    Subject,
    Teacher,
    TeacherAvailability,
    TeacherPreference,
    TeachingAssignment,
    TimeConfig,
)

HEADER_FILL = PatternFill("solid", fgColor="1F2937")
HEADER_FONT = Font(color="FFFFFF", bold=True)
NOTE_FONT = Font(italic=True, color="6B7280")

COLUMNS: dict[str, list[str]] = {
    "Departments": ["name", "code"],
    "Teachers": [
        "name",
        "email",
        "department",
        "max_periods_per_day",
        "max_periods_per_week",
    ],
    "Sections": ["name", "department", "semester", "strength"],
    "Subjects": [
        "code",
        "name",
        "department",
        "is_lab",
        "periods_per_week",
        "lab_block_size",
    ],
    "Rooms": ["name", "capacity", "is_lab", "department"],
    "Assignments": ["subject_code", "section", "teacher_email"],
    "TimeConfig": ["days_per_week", "periods_per_day", "break_after_periods"],
    "Availability": ["teacher_email", "day", "period", "available"],
    "Preferences": ["teacher_email", "day", "period", "weight"],
}

SAMPLE_ROWS: dict[str, list[Any]] = {
    "Departments": ["Computer Science & Engineering", "CSE"],
    "Teachers": ["Dr. Ananya Rao", "ananya.rao@example.edu", "CSE", 6, 24],
    "Sections": ["CS-3A", "CSE", 3, 60],
    "Subjects": ["CS301", "Data Structures", "CSE", "no", 4, 1],
    "Rooms": ["C-101", 70, "no", "CSE"],
    "Assignments": ["CS301", "CS-3A", "ananya.rao@example.edu"],
    "TimeConfig": [5, 8, "4"],
    "Availability": ["ananya.rao@example.edu", 1, 7, "no"],
    "Preferences": ["ananya.rao@example.edu", 1, 1, 1],
}


def build_template_workbook() -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    instructions = wb.create_sheet("Instructions")
    instructions["A1"] = "Timetable import template"
    instructions["A1"].font = Font(bold=True, size=14)
    lines = [
        "1. Fill the sheets below. Do not rename the sheets or the header columns.",
        "2. Required: Departments, Teachers, Sections, Subjects, Rooms, Assignments, TimeConfig.",
        "3. Availability and Preferences are optional. Unavailable slots should use available=no.",
        "4. Reference departments by NAME, sections by NAME, teachers by EMAIL, subjects by CODE.",
        "5. boolean cells accept yes/no, true/false, 1/0.",
        "6. break_after_periods accepts a comma separated list, e.g. 4 or 2,5.",
        "7. Import is all-or-nothing; any bad row returns a row-level error list.",
        "8. Upload with POST /api/v1/import/excel (multipart field name: file).",
    ]
    for i, line in enumerate(lines, start=3):
        instructions.cell(row=i, column=1, value=line)
    instructions.column_dimensions["A"].width = 110
    instructions["A12"] = "Tip: POST /api/v1/seed/demo gives you a working dataset instantly."
    instructions["A12"].font = NOTE_FONT

    for sheet, columns in COLUMNS.items():
        ws = wb.create_sheet(sheet)
        for col_idx, header in enumerate(columns, start=1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="center")
            ws.column_dimensions[get_column_letter(col_idx)].width = max(
                14, min(32, len(header) + 6)
            )
        for col_idx, value in enumerate(SAMPLE_ROWS[sheet], start=1):
            ws.cell(row=2, column=col_idx, value=value)
        ws.freeze_panes = "A2"

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _norm(value: Any) -> str:
    return str(value or "").strip().lower().replace(" ", "_")


def _bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"yes", "y", "true", "1", "available"}


def _int(value: Any, default: int | None = None) -> int:
    if value is None or str(value).strip() == "":
        if default is None:
            raise ValueError("value is required")
        return default
    return int(float(str(value).strip()))


def _sheets(wb) -> dict[str, list[dict[str, Any]]]:
    """Return {sheet: [{_row: n, col: value}]} using normalized headers."""
    out: dict[str, list[dict[str, Any]]] = {}
    for name in COLUMNS:
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        rows_iter = ws.iter_rows(values_only=True)
        try:
            headers = [_norm(h) for h in next(rows_iter)]
        except StopIteration:
            continue
        rows: list[dict[str, Any]] = []
        for row_number, values in enumerate(rows_iter, start=2):
            if all(v is None or str(v).strip() == "" for v in values):
                continue
            data: dict[str, Any] = {"_row": row_number}
            for header, value in zip(headers, values):
                if header:
                    data[header] = value
            rows.append(data)
        out[name] = rows
    return out


def import_workbook(db: Session, content: bytes) -> dict[str, Any]:
    try:
        wb = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise ApiError(
            "INVALID_WORKBOOK", f"Could not read the .xlsx file: {exc}", status_code=422
        ) from exc

    sheets = _sheets(wb)
    if not sheets:
        raise ApiError(
            "EMPTY_WORKBOOK",
            "No recognised sheets. Download the template with GET /api/v1/import/template.",
            status_code=422,
        )

    errors: list[dict[str, Any]] = []
    summary: dict[str, int] = {}

    def fail(sheet: str, row: dict[str, Any], message: str) -> None:
        errors.append(
            {
                "code": "IMPORT_ROW_ERROR",
                "message": f"{sheet} row {row.get('_row', '?')}: {message}",
                "entities": [{"sheet": sheet, "row": row.get("_row")}],
            }
        )

    departments: dict[str, Department] = {
        d.name.lower(): d for d in db.scalars(select(Department))
    }
    teachers: dict[str, Teacher] = {
        (t.email or f"name:{t.name.lower()}"): t for t in db.scalars(select(Teacher))
    }
    sections: dict[str, Section] = {
        s.name.lower(): s for s in db.scalars(select(Section))
    }
    subjects: dict[str, Subject] = {s.code.lower(): s for s in db.scalars(select(Subject))}
    rooms: dict[str, Room] = {r.name.lower(): r for r in db.scalars(select(Room))}

    # ------------------------------------------------------------- departments
    for row in sheets.get("Departments", []):
        try:
            name = str(row.get("name") or "").strip()
            if not name:
                raise ValueError("name is required")
            code = str(row.get("code") or "").strip() or None
            existing = departments.get(name.lower())
            if existing:
                existing.code = code or existing.code
            else:
                dept = Department(name=name, code=code)
                db.add(dept)
                db.flush()
                departments[name.lower()] = dept
                summary["departments"] = summary.get("departments", 0) + 1
        except Exception as exc:
            fail("Departments", row, str(exc))

    def dept_for(row: dict[str, Any], sheet: str) -> Department:
        key = str(row.get("department") or "").strip()
        if not key:
            raise ValueError("department is required")
        if key.lower() not in departments:
            raise ValueError(f"unknown department '{key}' (add it to the Departments sheet)")
        return departments[key.lower()]

    # ----------------------------------------------------------------- teachers
    for row in sheets.get("Teachers", []):
        try:
            name = str(row.get("name") or "").strip()
            email = str(row.get("email") or "").strip().lower() or None
            if not name:
                raise ValueError("name is required")
            dept = dept_for(row, "Teachers")
            key = email or f"name:{name.lower()}"
            existing = teachers.get(key)
            if existing:
                existing.name = name
                existing.department_id = dept.id
                existing.max_periods_per_day = _int(row.get("max_periods_per_day"), 6)
                existing.max_periods_per_week = _int(row.get("max_periods_per_week"), 30)
            else:
                teacher = Teacher(
                    name=name,
                    email=email,
                    department_id=dept.id,
                    max_periods_per_day=_int(row.get("max_periods_per_day"), 6),
                    max_periods_per_week=_int(row.get("max_periods_per_week"), 30),
                )
                db.add(teacher)
                db.flush()
                teachers[key] = teacher
                summary["teachers"] = summary.get("teachers", 0) + 1
        except Exception as exc:
            fail("Teachers", row, str(exc))

    # ----------------------------------------------------------------- sections
    for row in sheets.get("Sections", []):
        try:
            name = str(row.get("name") or "").strip()
            if not name:
                raise ValueError("name is required")
            dept = dept_for(row, "Sections")
            existing = sections.get(name.lower())
            if existing:
                existing.department_id = dept.id
                existing.semester = _int(row.get("semester"), 1)
                existing.strength = _int(row.get("strength"), 60)
            else:
                section = Section(
                    name=name,
                    department_id=dept.id,
                    semester=_int(row.get("semester"), 1),
                    strength=_int(row.get("strength"), 60),
                )
                db.add(section)
                db.flush()
                sections[name.lower()] = section
                summary["sections"] = summary.get("sections", 0) + 1
        except Exception as exc:
            fail("Sections", row, str(exc))

    # ----------------------------------------------------------------- subjects
    for row in sheets.get("Subjects", []):
        try:
            code = str(row.get("code") or "").strip()
            name = str(row.get("name") or "").strip()
            if not code or not name:
                raise ValueError("code and name are required")
            dept = dept_for(row, "Subjects")
            is_lab = _bool(row.get("is_lab"))
            ppw = _int(row.get("periods_per_week"))
            block = _int(row.get("lab_block_size"), 2 if is_lab else 1)
            if is_lab and ppw % block != 0:
                raise ValueError(
                    f"periods_per_week ({ppw}) must be a multiple of lab_block_size ({block})"
                )
            existing = subjects.get(code.lower())
            if existing:
                existing.name = name
                existing.department_id = dept.id
                existing.is_lab = is_lab
                existing.periods_per_week = ppw
                existing.lab_block_size = block
            else:
                subject = Subject(
                    code=code,
                    name=name,
                    department_id=dept.id,
                    is_lab=is_lab,
                    periods_per_week=ppw,
                    lab_block_size=block,
                )
                db.add(subject)
                db.flush()
                subjects[code.lower()] = subject
                summary["subjects"] = summary.get("subjects", 0) + 1
        except Exception as exc:
            fail("Subjects", row, str(exc))

    # -------------------------------------------------------------------- rooms
    for row in sheets.get("Rooms", []):
        try:
            name = str(row.get("name") or "").strip()
            if not name:
                raise ValueError("name is required")
            department = str(row.get("department") or "").strip()
            dept_id = None
            if department:
                if department.lower() not in departments:
                    raise ValueError(f"unknown department '{department}'")
                dept_id = departments[department.lower()].id
            capacity = _int(row.get("capacity"))
            is_lab = _bool(row.get("is_lab"))
            existing = rooms.get(name.lower())
            if existing:
                existing.capacity = capacity
                existing.is_lab = is_lab
                existing.department_id = dept_id
            else:
                room = Room(
                    name=name, capacity=capacity, is_lab=is_lab, department_id=dept_id
                )
                db.add(room)
                db.flush()
                rooms[name.lower()] = room
                summary["rooms"] = summary.get("rooms", 0) + 1
        except Exception as exc:
            fail("Rooms", row, str(exc))

    # -------------------------------------------------------------- assignments
    for row in sheets.get("Assignments", []):
        try:
            subject_code = str(row.get("subject_code") or "").strip().lower()
            section_name = str(row.get("section") or "").strip().lower()
            teacher_email = str(row.get("teacher_email") or "").strip().lower()
            if subject_code not in subjects:
                raise ValueError(f"unknown subject_code '{subject_code}'")
            if section_name not in sections:
                raise ValueError(f"unknown section '{section_name}'")
            teacher = teachers.get(teacher_email)
            if teacher is None:
                raise ValueError(f"unknown teacher_email '{teacher_email}'")
            existing = db.scalar(
                select(TeachingAssignment).where(
                    TeachingAssignment.subject_id == subjects[subject_code].id,
                    TeachingAssignment.section_id == sections[section_name].id,
                )
            )
            if existing:
                existing.teacher_id = teacher.id
            else:
                db.add(
                    TeachingAssignment(
                        subject_id=subjects[subject_code].id,
                        section_id=sections[section_name].id,
                        teacher_id=teacher.id,
                    )
                )
                summary["assignments"] = summary.get("assignments", 0) + 1
        except Exception as exc:
            fail("Assignments", row, str(exc))

    # -------------------------------------------------------------- time config
    for row in sheets.get("TimeConfig", []):
        try:
            breaks_raw = row.get("break_after_periods")
            if isinstance(breaks_raw, str):
                breaks = [
                    int(x.strip()) for x in breaks_raw.split(",") if x.strip()
                ]
            elif breaks_raw is None or str(breaks_raw).strip() == "":
                breaks = []
            else:
                breaks = [_int(breaks_raw)]
            days = _int(row.get("days_per_week"), 5)
            periods = _int(row.get("periods_per_day"), 8)
            if not (1 <= days <= 7 and 1 <= periods <= 12):
                raise ValueError("days_per_week must be 1-7 and periods_per_day 1-12")
            cfg = db.get(TimeConfig, 1)
            if cfg is None:
                cfg = TimeConfig(id=1)
                db.add(cfg)
            cfg.days_per_week = days
            cfg.periods_per_day = periods
            cfg.break_after_periods = sorted(set(breaks))
            summary["time_config"] = 1
        except Exception as exc:
            fail("TimeConfig", row, str(exc))

    # ------------------------------------------------------- availability/prefs
    for sheet, model, value_field in (
        ("Availability", TeacherAvailability, "available"),
        ("Preferences", TeacherPreference, "weight"),
    ):
        for row in sheets.get(sheet, []):
            try:
                email = str(row.get("teacher_email") or "").strip().lower()
                teacher = teachers.get(email)
                if teacher is None:
                    raise ValueError(f"unknown teacher_email '{email}'")
                day = _int(row.get("day"))
                period = _int(row.get("period"))
                data = {
                    "teacher_id": teacher.id,
                    "day": day,
                    "period": period,
                    value_field: (
                        _bool(row.get(value_field))
                        if value_field == "available"
                        else float(row.get(value_field) or 1)
                    ),
                }
                existing = db.scalar(
                    select(model).where(
                        model.teacher_id == teacher.id,
                        model.day == day,
                        model.period == period,
                    )
                )
                if existing:
                    setattr(existing, value_field, data[value_field])
                else:
                    db.add(model(**data))
                    summary[sheet.lower()] = summary.get(sheet.lower(), 0) + 1
            except Exception as exc:
                fail(sheet, row, str(exc))

    if errors:
        db.rollback()
        raise ApiError(
            "IMPORT_VALIDATION_FAILED",
            f"{len(errors)} row(s) failed validation; nothing was imported.",
            status_code=422,
            entities=errors,
        )

    db.commit()
    return {"ok": True, "summary": summary}
