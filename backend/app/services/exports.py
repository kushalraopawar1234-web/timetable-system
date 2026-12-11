"""Server-side Excel (openpyxl) and PDF (reportlab) timetable exports."""

from __future__ import annotations

from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import Section, Teacher, Timetable, TimetableEntry
from .timetable_ops import get_timetable_or_404

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SUBJECT_COLORS = [
    "DBEAFE",
    "DCFCE7",
    "FEF3C7",
    "FCE7F3",
    "E0E7FF",
    "CCFBF1",
    "FFE4E6",
    "EDE9FE",
    "FEF9C3",
    "E2E8F0",
]


def _entries(db: Session, timetable_id: int) -> list[TimetableEntry]:
    return list(
        db.scalars(
            select(TimetableEntry)
            .where(TimetableEntry.timetable_id == timetable_id)
            .order_by(TimetableEntry.day, TimetableEntry.period, TimetableEntry.section_id)
        )
    )


def _config(tt: Timetable) -> tuple[int, int, list[int]]:
    cfg = tt.config_snapshot or {}
    return (
        int(cfg.get("days_per_week", 5)),
        int(cfg.get("periods_per_day", 8)),
        list(cfg.get("break_after_periods", [])),
    )


def _subject_color(subject_id: int) -> str:
    return SUBJECT_COLORS[subject_id % len(SUBJECT_COLORS)]


def export_xlsx(db: Session, timetable_id: int) -> tuple[bytes, str]:
    tt = get_timetable_or_404(db, timetable_id)
    entries = _entries(db, timetable_id)
    days, periods, breaks = _config(tt)

    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    summary["A1"] = tt.name
    summary["A1"].font = Font(bold=True, size=16)
    summary["A3"] = "Generated"
    summary["B3"] = tt.created_at.strftime("%Y-%m-%d %H:%M UTC")
    summary["A4"] = "Solver"
    summary["B4"] = tt.solver_used
    summary["A5"] = "Seed"
    summary["B5"] = tt.seed
    summary["A6"] = "Generation time (ms)"
    summary["B6"] = tt.gen_time_ms
    summary["A7"] = "Hard violations"
    summary["B7"] = tt.hard_violations
    summary["A8"] = "Soft score (lower is better)"
    summary["B8"] = round(tt.soft_score, 3)
    summary["A9"] = "Entries"
    summary["B9"] = len(entries)
    summary.column_dimensions["A"].width = 32
    summary.column_dimensions["B"].width = 34

    all_sheet = wb.create_sheet("All Entries")
    headers = ["Day", "Period", "Section", "Subject", "Teacher", "Room", "Type", "Block"]
    for col, header in enumerate(headers, start=1):
        cell = all_sheet.cell(row=1, column=col, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F2937")
    for row, e in enumerate(entries, start=2):
        all_sheet.cell(row=row, column=1, value=DAY_NAMES[(e.day - 1) % 7])
        all_sheet.cell(row=row, column=2, value=e.period)
        all_sheet.cell(row=row, column=3, value=e.section.name)
        all_sheet.cell(row=row, column=4, value=f"{e.subject.code} - {e.subject.name}")
        all_sheet.cell(row=row, column=5, value=e.teacher.name)
        all_sheet.cell(row=row, column=6, value=e.room.name)
        all_sheet.cell(row=row, column=7, value="Lab" if e.subject.is_lab else "Theory")
        all_sheet.cell(row=row, column=8, value=e.block_id[:8] if e.block_id else "")
    for col in range(1, 9):
        all_sheet.column_dimensions[get_column_letter(col)].width = [12, 8, 12, 36, 22, 16, 10, 10][col - 1]
    all_sheet.freeze_panes = "A2"

    by_section: dict[int, list[TimetableEntry]] = {}
    for e in entries:
        by_section.setdefault(e.section_id, []).append(e)
    for section_id in sorted(by_section):
        section = db.get(Section, section_id)
        if section is None:
            continue
        ws = wb.create_sheet(section.name[:31])
        ws.cell(row=1, column=1, value=f"{section.name} - Semester {section.semester}").font = Font(
            bold=True, size=13
        )
        ws.cell(row=2, column=1, value="Period →").font = Font(italic=True, color="6B7280")
        for period in range(1, periods + 1):
            cell = ws.cell(row=2, column=period + 1, value=period)
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal="center")
        for day in range(1, days + 1):
            ws.cell(row=day + 2, column=1, value=DAY_NAMES[(day - 1) % 7]).font = Font(bold=True)
            for period in range(1, periods + 1):
                cell = ws.cell(row=day + 2, column=period + 1)
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        for e in by_section[section_id]:
            cell = ws.cell(
                row=e.day + 2,
                column=e.period + 1,
                value=f"{e.subject.code}\n{e.teacher.name}\n{e.room.name}",
            )
            cell.fill = PatternFill("solid", fgColor=_subject_color(e.subject_id))
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if e.block_id:
                thin = Side(style="medium", color="1F2937")
                cell.border = Border(
                    left=thin if e.block_index == 0 else Side(),
                    right=thin if e.block_index == e.block_size - 1 else Side(),
                )
        ws.column_dimensions["A"].width = 13
        for period in range(1, periods + 1):
            ws.column_dimensions[get_column_letter(period + 1)].width = 24

    buffer = BytesIO()
    wb.save(buffer)
    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in tt.name)[:50]
    return buffer.getvalue(), f"{safe or 'timetable'}.xlsx"


def export_pdf(db: Session, timetable_id: int) -> tuple[bytes, str]:
    tt = get_timetable_or_404(db, timetable_id)
    entries = _entries(db, timetable_id)
    days, periods, _breaks = _config(tt)
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=24,
        rightMargin=24,
        topMargin=28,
        bottomMargin=24,
        title=tt.name,
    )
    styles = getSampleStyleSheet()
    story: list[Any] = [
        Paragraph(escape(tt.name), styles["Title"]),
        Paragraph(
            f"Solver: {tt.solver_used} &nbsp;|&nbsp; Seed: {tt.seed} &nbsp;|&nbsp; "
            f"Gen time: {tt.gen_time_ms} ms &nbsp;|&nbsp; Hard violations: "
            f"{tt.hard_violations} &nbsp;|&nbsp; Soft score: {tt.soft_score:.2f}",
            styles["Normal"],
        ),
        Spacer(1, 12),
    ]

    by_section: dict[int, dict[tuple[int, int], TimetableEntry]] = {}
    sections: dict[int, Section] = {}
    for e in entries:
        by_section.setdefault(e.section_id, {})[(e.day, e.period)] = e
        sections[e.section_id] = e.section

    day_headers = [DAY_NAMES[(d) % 7][:3] for d in range(days)]
    header = ["Day / Period"] + [str(p) for p in range(1, periods + 1)]
    for section_id in sorted(by_section):
        section = sections[section_id]
        story.append(
            Paragraph(
                f"{escape(section.name)} &nbsp;·&nbsp; Semester {section.semester} "
                f"&nbsp;·&nbsp; Strength {section.strength}",
                styles["Heading3"],
            )
        )
        data = [header]
        for day in range(1, days + 1):
            row = [day_headers[day - 1]]
            for period in range(1, periods + 1):
                e = by_section[section_id].get((day, period))
                if e is None:
                    row.append("")
                else:
                    row.append(
                        f"<b>{escape(e.subject.code)}</b><br/>{escape(e.teacher.name)}"
                        f"<br/><font size=7>{escape(e.room.name)}</font>"
                    )
            data.append(row)
        table = Table(data, repeatRows=1, colWidths=[42] + [70] * periods)
        style = [
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F2937")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ALIGN", (1, 0), (-1, 0), "CENTER"),
        ]
        for day in range(1, days + 1):
            for period in range(1, periods + 1):
                e = by_section[section_id].get((day, period))
                if e is not None:
                    style.append(
                        (
                            "BACKGROUND",
                            (period, day),
                            (period, day),
                            colors.HexColor(f"#{_subject_color(e.subject_id)}"),
                        )
                    )
        table.setStyle(TableStyle(style))
        story.append(table)
        story.append(Spacer(1, 14))

    doc.build(story)
    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in tt.name)[:50]
    return buffer.getvalue(), f"{safe or 'timetable'}.pdf"
