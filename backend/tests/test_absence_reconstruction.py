"""Absence patching rebuilds solver placements from persisted rows.

`handle_absence` is DB-bound, but its riskiest step is pure: turning
`timetable_entries` rows back into `Placement`s whose synthetic session keys
line up with `Problem.sessions`. A mismatch would make the hard checker report
`UNKNOWN_SESSION` and wrongly refuse every absence. These tests lock that down
without needing a database.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.services.absence_service import (
    Occupancy,
    Unit,
    _candidate_slots,
    _group_units,
    _placements,
)
from app.solver.hard import check_hard
from app.solver.model import Problem, TeacherSpec
from tests.helpers import make_problem, solved


@dataclass
class FakeEntry:
    id: int
    block_id: Optional[str]
    block_index: Optional[int]
    block_size: int
    assignment_id: int
    subject_id: int
    section_id: int
    teacher_id: int
    room_id: int
    day: int
    period: int


def entries_from_placements(placements) -> list[FakeEntry]:
    """Mirror how timetable_ops persists placements (labs keep one block id)."""
    out: list[FakeEntry] = []
    next_id = 1
    for p in placements:
        block_id = f"blk-{p.assignment_id}-{p.period}-{p.day}" if p.block_size > 1 else None
        for offset in range(p.block_size):
            out.append(
                FakeEntry(
                    id=next_id,
                    block_id=block_id,
                    block_index=offset if block_id else None,
                    block_size=p.block_size,
                    assignment_id=p.assignment_id,
                    subject_id=p.subject_id,
                    section_id=p.section_id,
                    teacher_id=p.teacher_id,
                    room_id=p.room_id,
                    day=p.day,
                    period=p.period + offset,
                )
            )
            next_id += 1
    return out


def test_rebuilt_placements_match_problem_sessions():
    problem, placements = solved()
    units = _group_units(entries_from_placements(placements), problem)
    rebuilt = _placements(units)

    # Every decision variable is represented exactly once, with a known key.
    assert {p.session_key for p in rebuilt} == set(problem.sessions_by_key)
    assert len(rebuilt) == len(problem.sessions)
    assert check_hard(problem, rebuilt) == []

    # Block geometry survives the round trip.
    for p in rebuilt:
        assert p.block_size == problem.sessions_by_key[p.session_key].block_size
        assert p.is_lab == problem.sessions_by_key[p.session_key].is_lab


def test_rebuilt_placements_detect_a_missing_period():
    problem, placements = solved()
    entries = entries_from_placements(placements)
    # Drop one theory period: the hard checker must catch the missing quota.
    entries = [e for e in entries if not (e.block_size == 1 and e.period == 1)]
    units = _group_units(entries, problem)
    violations = check_hard(problem, _placements(units))
    assert any(v.code == "ASSIGNMENT_PERIOD_COUNT" for v in violations)


def test_candidate_slots_skip_unavailable_teacher_periods():
    base = make_problem()
    unavailable = frozenset({(1, 1), (1, 2)})
    teachers = dict(base.teachers)
    t2 = teachers[2]
    teachers[2] = TeacherSpec(
        t2.id,
        t2.name,
        t2.department_id,
        max_per_day=t2.max_per_day,
        max_per_week=t2.max_per_week,
        unavailable=unavailable,
    )
    problem = Problem(
        base.grid,
        teachers,
        base.sections,
        base.subjects,
        base.rooms,
        base.assignments,
    )
    slots = _candidate_slots(problem, section_id=1, subject_id=1, teacher_id=2, original=(1, 1, 1))
    assert slots
    assert all((day, start) != (1, 1) for day, start, _ in slots)
    # The original slot is attempted first when it is legal.
    assert slots[0] != (1, 1, 1)


def test_occupancy_rejects_overload_and_clashes():
    problem, placements = solved()
    units = _group_units(entries_from_placements(placements), problem)
    occupancy = Occupancy()
    for u in units:
        occupancy.add(u)

    victim = units[0]
    clone = Unit(
        key="clone",
        entry_ids=(),
        assignment_id=victim.assignment_id,
        subject_id=victim.subject_id,
        section_id=victim.section_id,
        teacher_id=victim.teacher_id,
        room_id=victim.room_id,
        day=victim.day,
        period=victim.period,
        block_size=victim.block_size,
        is_lab=victim.is_lab,
    )
    assert occupancy.fits(clone, problem) is False

    # Same slot but a different section cannot rescue a teacher clash.
    other_section = Unit(
        key="other",
        entry_ids=(),
        assignment_id=998,
        subject_id=victim.subject_id,
        section_id=2 if victim.section_id == 1 else 1,
        teacher_id=victim.teacher_id,
        room_id=2 if victim.room_id == 1 else 1,
        day=victim.day,
        period=victim.period,
        block_size=victim.block_size,
        is_lab=victim.is_lab,
    )
    assert occupancy.fits(other_section, problem) is False
