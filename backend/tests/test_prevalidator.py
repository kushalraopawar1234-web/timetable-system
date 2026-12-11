from __future__ import annotations

from dataclasses import replace

from app.services.demo_problem import build_demo_problem
from app.solver.model import RoomSpec, SubjectSpec
from app.solver.prevalidate import prevalidate

from .helpers import make_problem


def reason_codes(problem) -> set[str]:
    return {r["code"] for r in prevalidate(problem)["reasons"]}


def test_demo_dataset_is_valid():
    report = prevalidate(build_demo_problem())
    assert report["ok"] is True
    assert report["reasons"] == []
    assert report["stats"]["sessions"] > 0
    assert report["stats"]["lab_blocks"]


def test_detects_no_rooms():
    problem = make_problem()
    problem.rooms = {}
    found = reason_codes(problem)
    assert "NO_ROOMS" in found
    assert "SECTION_CAPACITY" in found


def test_detects_no_theory_rooms():
    problem = make_problem()
    problem.rooms = {9: problem.rooms[9]}
    assert "NO_THEORY_ROOMS" in reason_codes(problem)


def test_detects_missing_lab_rooms():
    problem = make_problem()
    problem.rooms = {1: problem.rooms[1], 2: problem.rooms[2]}
    found = reason_codes(problem)
    assert "NO_LAB_ROOMS" in found


def test_detects_section_overload():
    problem = make_problem()
    problem.subjects[1] = replace(problem.subjects[1], periods_per_week=40)
    assert "SECTION_OVERLOAD" in reason_codes(problem)


def test_detects_teacher_availability_shortfall():
    problem = make_problem()
    teacher = problem.teachers[1]
    all_slots = {
        (d, p) for d in range(1, problem.grid.days + 1) for p in range(1, problem.grid.periods + 1)
    }
    problem.teachers[1] = replace(
        teacher, unavailable=frozenset(all_slots - {(1, 1)})
    )
    assert "TEACHER_AVAILABILITY" in reason_codes(problem)


def test_detects_teacher_weekly_limit():
    problem = make_problem()
    problem.teachers[1] = replace(problem.teachers[1], max_per_week=2)
    assert "TEACHER_WEEKLY_LIMIT" in reason_codes(problem)


def test_detects_capacity_shortfall():
    problem = make_problem(section_strength=100)
    for rid, room in list(problem.rooms.items()):
        problem.rooms[rid] = replace(room, capacity=40)
    assert "SECTION_CAPACITY" in reason_codes(problem)


def test_detects_non_divisible_lab():
    problem = make_problem()
    problem.subjects[3] = replace(problem.subjects[3], periods_per_week=3)
    assert "LAB_PERIODS_NOT_DIVISIBLE" in reason_codes(problem)


def test_detects_lab_block_too_long_for_grid():
    problem = make_problem(days=1, periods=4, breaks=(3,))
    problem.subjects[3] = replace(problem.subjects[3], periods_per_week=2, lab_block_size=4)
    assert "LAB_BLOCK_TOO_LONG" in reason_codes(problem)
