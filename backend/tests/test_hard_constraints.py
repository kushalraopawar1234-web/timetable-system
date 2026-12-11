from __future__ import annotations

from dataclasses import replace

from app.solver.hard import check_hard
from app.solver.model import (
    AssignmentSpec,
    Placement,
    Problem,
    RoomSpec,
    SectionSpec,
    SubjectSpec,
    TeacherSpec,
    TimeGrid,
)

from .helpers import codes, labs, make_problem, solved, theory


def test_clean_solution_has_zero_violations():
    problem, placements = solved()
    assert check_hard(problem, placements) == []


def test_teacher_double_booking_detected():
    problem, placements = solved()
    p = theory(placements)[0]
    q = next(x for x in theory(placements) if x.teacher_id != p.teacher_id)
    broken = [replace(x, teacher_id=p.teacher_id, day=p.day, period=p.period) if x is q else x for x in placements]
    assert "TEACHER_CLASH" in codes(problem, broken)


def test_room_double_booking_detected():
    problem, placements = solved()
    p = theory(placements)[0]
    q = next(x for x in theory(placements) if x.room_id != p.room_id and x.section_id != p.section_id)
    broken = [replace(x, room_id=p.room_id, day=p.day, period=p.period) if x is q else x for x in placements]
    assert "ROOM_CLASH" in codes(problem, broken)


def test_section_double_booking_detected():
    problem, placements = solved()
    p = theory(placements)[0]
    q = next(x for x in theory(placements) if x.teacher_id != p.teacher_id)
    broken = [replace(x, section_id=p.section_id, day=p.day, period=p.period) if x is q else x for x in placements]
    assert "SECTION_CLASH" in codes(problem, broken)


def test_lab_must_use_lab_room():
    problem, placements = solved()
    lab = labs(placements)[0]
    broken = [replace(x, room_id=1) if x is lab else x for x in placements]
    assert "WRONG_ROOM_TYPE" in codes(problem, broken)


def test_theory_cannot_use_lab_room():
    problem, placements = solved()
    p = theory(placements)[0]
    broken = [replace(x, room_id=9) if x is p else x for x in placements]
    assert "WRONG_ROOM_TYPE" in codes(problem, broken)


def test_room_capacity_enforced():
    problem, placements = solved()
    problem.rooms[3] = RoomSpec(3, "Tiny", 10, False)
    p = theory(placements)[0]
    broken = [replace(x, room_id=3) if x is p else x for x in placements]
    assert "ROOM_CAPACITY" in codes(problem, broken)


def test_teacher_availability_enforced():
    problem, placements = solved()
    p = theory(placements)[0]
    teacher = problem.teachers[p.teacher_id]
    problem.teachers[p.teacher_id] = replace(
        teacher, unavailable=teacher.unavailable | {(p.day, p.period)}
    )
    assert "TEACHER_UNAVAILABLE" in codes(problem, placements)


def test_lab_block_must_not_cross_break():
    problem, placements = solved()
    lab = labs(placements)[0]
    broken = [replace(x, day=1, period=3) if x is lab else x for x in placements]
    found = codes(problem, broken)
    assert "BLOCK_CROSSES_BREAK" in found


def test_exact_period_count_enforced():
    problem, placements = solved()
    assert "ASSIGNMENT_PERIOD_COUNT" in codes(problem, placements[:-1])


def test_duplicate_session_detected():
    problem, placements = solved()
    assert "DUPLICATE_SESSION" in codes(problem, placements + [placements[0]])


def test_teacher_daily_limit_is_hard():
    grid = TimeGrid(days=1, periods=4, breaks_after=())
    problem = Problem(
        grid=grid,
        teachers={1: TeacherSpec(1, "T1", 1, max_per_day=1, max_per_week=20)},
        sections={1: SectionSpec(1, "S1", 1, 30)},
        subjects={1: SubjectSpec(1, "A", "A", False, 1, 1, 1), 2: SubjectSpec(2, "B", "B", False, 1, 1, 1)},
        rooms={1: RoomSpec(1, "R1", 40, False)},
        assignments=(AssignmentSpec(1, 1, 1, 1), AssignmentSpec(2, 2, 1, 1)),
    )
    placements = [
        Placement("a1-u0", 1, 1, 1, 1, 1, 1, 1, 1),
        Placement("a2-u0", 2, 2, 1, 1, 1, 1, 2, 1),
    ]
    assert "TEACHER_DAILY_LIMIT" in codes(problem, placements)
