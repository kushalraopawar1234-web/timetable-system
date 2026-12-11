"""Export generation with synthetic rows (no database required).

The real API reads entries through SQLAlchemy, but the formatting logic only
needs objects with the right attributes. A tiny fake session lets us assert the
workbook/PDF content and catch layout regressions without Supabase.
"""

from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace

from openpyxl import load_workbook

from app.models import Section, Timetable
from app.services.exports import export_pdf, export_xlsx


def make_entities():
    physics = SimpleNamespace(id=1, code="PH101", name="Physics", is_lab=False)
    lab = SimpleNamespace(id=2, code="PH102", name="Physics Lab", is_lab=True)
    alice = SimpleNamespace(id=1, name="Dr. Alice")
    bob = SimpleNamespace(id=2, name="Dr. Bob")
    room_a = SimpleNamespace(id=1, name="Room A")
    lab_room = SimpleNamespace(id=9, name="Lab 1")
    section = SimpleNamespace(
        id=1, name="CS-1A", semester=1, strength=40, department_id=1
    )
    entries = [
        SimpleNamespace(
            id=1,
            timetable_id=7,
            assignment_id=1,
            teacher_id=1,
            section_id=1,
            subject_id=1,
            room_id=1,
            day=1,
            period=1,
            block_id=None,
            block_index=None,
            block_size=1,
            section=section,
            subject=physics,
            teacher=alice,
            room=room_a,
        ),
        SimpleNamespace(
            id=2,
            timetable_id=7,
            assignment_id=2,
            teacher_id=2,
            section_id=1,
            subject_id=2,
            room_id=9,
            day=2,
            period=5,
            block_id="block-1",
            block_index=0,
            block_size=2,
            section=section,
            subject=lab,
            teacher=bob,
            room=lab_room,
        ),
        SimpleNamespace(
            id=3,
            timetable_id=7,
            assignment_id=2,
            teacher_id=2,
            section_id=1,
            subject_id=2,
            room_id=9,
            day=2,
            period=6,
            block_id="block-1",
            block_index=1,
            block_size=2,
            section=section,
            subject=lab,
            teacher=bob,
            room=lab_room,
        ),
    ]
    tt = SimpleNamespace(
        id=7,
        name="Demo / Plan: 2026",
        created_at=datetime(2026, 1, 5, 9, 30, tzinfo=timezone.utc),
        solver_used="backtracking",
        seed=11,
        gen_time_ms=42,
        hard_violations=0,
        soft_score=3.5,
        config_snapshot={"days_per_week": 5, "periods_per_day": 8, "break_after_periods": [4]},
    )
    return tt, section, entries


class FakeDB:
    def __init__(self, tt, section, entries):
        self.tt = tt
        self.section = section
        self.entries = entries

    def scalars(self, _stmt):
        return list(self.entries)

    def get(self, model, pk):
        if model is Timetable:
            return self.tt if pk == self.tt.id else None
        if model is Section:
            return self.section if pk == self.section.id else None
        return None


def test_xlsx_export_contains_summary_and_section_grid():
    tt, section, entries = make_entities()
    payload, filename = export_xlsx(FakeDB(tt, section, entries), tt.id)

    assert payload.startswith(b"PK")
    assert filename == "Demo _ Plan_ 2026.xlsx"

    wb = load_workbook(BytesIO(payload))
    assert wb.sheetnames == ["Summary", "All Entries", "CS-1A"]

    summary = wb["Summary"]
    assert summary["A1"].value == tt.name
    assert summary["B4"].value == "backtracking"
    assert summary["B9"].value == len(entries)

    all_entries = wb["All Entries"]
    assert all_entries["A1"].value == "Day"
    assert all_entries["E2"].value == "Dr. Alice"
    assert all_entries["G3"].value == "Lab"
    assert all_entries["H3"].value == "block-1"[:8]

    grid = wb["CS-1A"]
    # Monday period 1 and Tuesday periods 5-6 are filled.
    assert grid.cell(row=3, column=2).value.startswith("PH101")
    assert grid.cell(row=4, column=6).value.startswith("PH102")
    assert grid.cell(row=4, column=7).value.startswith("PH102")


def test_pdf_export_is_a_valid_pdf():
    tt, section, entries = make_entities()
    payload, filename = export_pdf(FakeDB(tt, section, entries), tt.id)

    assert payload.startswith(b"%PDF")
    assert payload.rstrip().endswith(b"%%EOF")
    assert len(payload) > 1000
    assert filename == "Demo _ Plan_ 2026.pdf"
    # Landscape A4 page geometry is baked in by reportlab.
    assert b"/MediaBox" in payload
