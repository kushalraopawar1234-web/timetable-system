from __future__ import annotations

from dataclasses import replace
from typing import Iterable

from app.solver.backtracking import solve_backtracking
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


def make_problem(
    *,
    days: int = 5,
    periods: int = 6,
    breaks: tuple[int, ...] = (3,),
    section_strength: int = 50,
) -> Problem:
    grid = TimeGrid(days=days, periods=periods, breaks_after=breaks)
    rooms = {
        1: RoomSpec(1, "R1", 60, False),
        2: RoomSpec(2, "R2", 60, False),
        9: RoomSpec(9, "Lab1", 60, True),
    }
    teachers = {
        i: TeacherSpec(i, f"T{i}", 1, max_per_day=6, max_per_week=30)
        for i in range(1, 5)
    }
    sections = {
        1: SectionSpec(1, "S1", 1, section_strength),
        2: SectionSpec(2, "S2", 1, section_strength),
    }
    subjects = {
        1: SubjectSpec(1, "TH1", "Theory 1", False, 3, 1, 1),
        2: SubjectSpec(2, "TH2", "Theory 2", False, 2, 1, 1),
        3: SubjectSpec(3, "LAB1", "Lab 1", True, 2, 2, 1),
    }
    assignments = (
        AssignmentSpec(1, 1, 1, 1),
        AssignmentSpec(2, 2, 1, 2),
        AssignmentSpec(3, 3, 1, 3),
        AssignmentSpec(4, 1, 2, 4),
        AssignmentSpec(5, 2, 2, 3),
        AssignmentSpec(6, 3, 2, 2),
    )
    return Problem(grid, teachers, sections, subjects, rooms, assignments)


def solved(problem: Problem | None = None) -> tuple[Problem, list[Placement]]:
    problem = problem or make_problem()
    result = solve_backtracking(problem, seed=1, timeout_s=10)
    assert result.ok, result.reason
    assert check_hard(problem, result.placements) == []
    return problem, result.placements


def codes(problem: Problem, placements: Iterable[Placement]) -> set[str]:
    return {v.code for v in check_hard(problem, placements)}


def theory(placements: Iterable[Placement]) -> list[Placement]:
    return [p for p in placements if p.block_size == 1]


def labs(placements: Iterable[Placement]) -> list[Placement]:
    return [p for p in placements if p.block_size > 1]


def overlap_slots(placements: Iterable[Placement]) -> bool:
    seen: set[tuple[int, int, int, int]] = set()
    for p in placements:
        for period in range(p.period, p.last_period + 1):
            for key in (
                (0, p.teacher_id, p.day, period),
                (1, p.section_id, p.day, period),
                (2, p.room_id, p.day, period),
            ):
                if key in seen:
                    return True
                seen.add(key)
    return False
