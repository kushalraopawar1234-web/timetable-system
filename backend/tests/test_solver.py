from __future__ import annotations

import random
import time

from app.services.benchmark_service import build_synthetic_problem
from app.services.demo_problem import build_demo_problem
from app.solver.backtracking import solve_backtracking
from app.solver.genetic import solve_ga
from app.solver.hard import check_hard
from app.solver.model import (
    AssignmentSpec,
    Problem,
    RoomSpec,
    SectionSpec,
    SubjectSpec,
    TeacherSpec,
    TimeGrid,
)
from app.solver.optimizer import LocalSearchOptimizer
from app.solver.soft import score_soft

from .helpers import overlap_slots


def random_feasible_problem(seed: int) -> Problem:
    rng = random.Random(seed)
    sections_n = rng.randint(1, 4)
    grid = TimeGrid(days=5, periods=6, breaks_after=(3,))
    rooms = {
        1: RoomSpec(1, "R1", 70, False),
        2: RoomSpec(2, "R2", 70, False),
        9: RoomSpec(9, "L1", 70, True),
    }
    teachers = {
        i: TeacherSpec(i, f"T{i}", 1, max_per_day=6, max_per_week=30)
        for i in range(1, 2 * sections_n + 2)
    }
    sections = {
        i: SectionSpec(i, f"S{i}", 1, rng.randint(30, 60)) for i in range(1, sections_n + 1)
    }
    subjects = {
        1: SubjectSpec(1, "TH1", "Theory 1", False, 3, 1, 1),
        2: SubjectSpec(2, "TH2", "Theory 2", False, 2, 1, 1),
        3: SubjectSpec(3, "LAB1", "Lab 1", True, 2, 2, 1),
    }
    assignments = []
    aid = 1
    teacher_ids = list(teachers)
    for section_id in sections:
        for subject_id in (1, 2, 3):
            assignments.append(
                AssignmentSpec(
                    id=aid,
                    subject_id=subject_id,
                    section_id=section_id,
                    teacher_id=rng.choice(teacher_ids),
                )
            )
            aid += 1
    return Problem(grid, teachers, sections, subjects, rooms, tuple(assignments))


def test_property_random_feasible_inputs_have_zero_hard_violations():
    for seed in range(12):
        problem = random_feasible_problem(seed)
        result = solve_backtracking(problem, seed=seed, timeout_s=10)
        assert result.ok, (seed, result.reason)
        violations = check_hard(problem, result.placements)
        assert violations == [], (seed, [v.as_dict() for v in violations])
        assert len(result.placements) == len(problem.sessions)
        assert not overlap_slots(result.placements)


def test_deterministic_with_same_seed():
    problem = build_demo_problem()
    a = solve_backtracking(problem, seed=99, timeout_s=20)
    b = solve_backtracking(problem, seed=99, timeout_s=20)
    assert a.ok and b.ok
    assert [(p.session_key, p.day, p.period, p.room_id) for p in a.placements] == [
        (p.session_key, p.day, p.period, p.room_id) for p in b.placements
    ]
    c = solve_backtracking(problem, seed=100, timeout_s=20)
    assert c.ok
    assert [p.room_id for p in a.placements] != [p.room_id for p in c.placements] or [
        p.day for p in a.placements
    ] != [p.day for p in c.placements]


def test_node_limit_returns_reason_instead_of_hanging():
    problem = build_demo_problem()
    started = time.monotonic()
    result = solve_backtracking(problem, seed=1, timeout_s=10, node_limit=1)
    assert time.monotonic() - started < 5
    assert result.ok is False
    assert result.stats["node_limit_hit"] is True
    assert result.reason and result.reason["code"] == "SOLVER_NODE_LIMIT"


def test_timeout_returns_reason_instead_of_hanging():
    problem = build_synthetic_problem(4, 20)
    started = time.monotonic()
    result = solve_backtracking(problem, seed=1, timeout_s=0.2)
    assert time.monotonic() - started < 5
    if not result.ok:
        assert result.reason is not None
        assert result.reason["code"] in {"SOLVER_TIMEOUT", "SOLVER_NODE_LIMIT", "NO_FEASIBLE_SCHEDULE"}


def test_optimizer_never_breaks_hard_constraints_and_improves_soft_score():
    problem = build_demo_problem()
    result = solve_backtracking(problem, seed=5, timeout_s=20)
    assert result.ok
    before = score_soft(problem, result.placements).total
    opt = LocalSearchOptimizer(problem, result.placements, seed=6, time_budget_s=1.0).run()
    assert opt.ok
    assert check_hard(problem, opt.placements) == []
    assert opt.score_after <= before + 1e-6


def test_ga_produces_hard_feasible_timetable():
    problem = build_synthetic_problem(2, 4)
    result = solve_ga(problem, seed=7, timeout_s=3.0)
    assert result.ok, result.reason
    assert check_hard(problem, result.placements) == []
