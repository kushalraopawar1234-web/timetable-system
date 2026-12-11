"""Benchmark harness for solver comparison (used by the API and scripts)."""

from __future__ import annotations

import math
import time
from typing import Any

from ..solver import LocalSearchOptimizer, check_hard, prevalidate, score_soft, solve
from ..solver.model import (
    AssignmentSpec,
    Problem,
    RoomSpec,
    SectionSpec,
    SubjectSpec,
    TeacherSpec,
    TimeGrid,
)
from ..solver.ortools_solver import SolverUnavailable


def build_synthetic_problem(departments: int, sections: int, seed: int = 7) -> Problem:
    """Deterministic, feasible instance with a controllable size."""
    departments = max(1, min(6, departments))
    sections = max(2, min(40, sections))
    grid = TimeGrid(days=5, periods=8, breaks_after=(4,))

    per_dept: list[int] = []
    base = sections // departments
    remainder = sections % departments
    for d in range(departments):
        per_dept.append(base + (1 if d < remainder else 0))
    # Guarantee at least one section per department for tiny inputs.
    while sum(per_dept) < sections:
        per_dept[0] += 1

    rooms: dict[int, RoomSpec] = {}
    room_id = 1
    theory_rooms = max(2, math.ceil(sections / 3))
    lab_rooms = max(2, math.ceil(sections / 6))
    for i in range(theory_rooms):
        rooms[room_id] = RoomSpec(room_id, f"T{i + 1}", 90, False, None)
        room_id += 1
    for i in range(lab_rooms):
        rooms[room_id] = RoomSpec(room_id, f"L{i + 1}", 90, True, None)
        room_id += 1

    teachers: dict[int, TeacherSpec] = {}
    subjects: dict[int, SubjectSpec] = {}
    section_specs: dict[int, SectionSpec] = {}
    assignments: list[AssignmentSpec] = []

    teacher_id = 1
    subject_id = 1
    section_id = 1
    assignment_id = 1

    for dept in range(departments):
        count = per_dept[dept]
        dept_subjects: list[int] = []
        for short, ppw in (("T1", 3), ("T2", 3), ("T3", 2), ("T4", 2)):
            subjects[subject_id] = SubjectSpec(
                id=subject_id,
                code=f"D{dept + 1}{short}",
                name=f"Dept {dept + 1} Theory {short}",
                is_lab=False,
                periods_per_week=ppw,
                lab_block_size=1,
                department_id=dept + 1,
            )
            dept_subjects.append(subject_id)
            subject_id += 1
        subjects[subject_id] = SubjectSpec(
            id=subject_id,
            code=f"D{dept + 1}L1",
            name=f"Dept {dept + 1} Lab",
            is_lab=True,
            periods_per_week=2,
            lab_block_size=2,
            department_id=dept + 1,
        )
        dept_subjects.append(subject_id)
        subject_id += 1

        teacher_count = max(4, math.ceil(count * 1.5))
        dept_teachers: list[int] = []
        for _ in range(teacher_count):
            teachers[teacher_id] = TeacherSpec(
                id=teacher_id,
                name=f"Dept {dept + 1} Teacher {teacher_id}",
                department_id=dept + 1,
                max_per_day=6,
                max_per_week=30,
                unavailable=frozenset(),
                preferences={},
            )
            dept_teachers.append(teacher_id)
            teacher_id += 1

        cursor = 0
        for _ in range(count):
            section_specs[section_id] = SectionSpec(
                id=section_id, name=f"D{dept + 1}-S{section_id}", department_id=dept + 1,
                strength=60,
            )
            for sid in dept_subjects:
                teacher = dept_teachers[cursor % len(dept_teachers)]
                cursor += 1
                assignments.append(
                    AssignmentSpec(
                        id=assignment_id,
                        subject_id=sid,
                        section_id=section_id,
                        teacher_id=teacher,
                    )
                )
                assignment_id += 1
            section_id += 1

    return Problem(
        grid=grid,
        teachers=teachers,
        sections=section_specs,
        subjects=subjects,
        rooms=rooms,
        assignments=tuple(assignments),
    )


def run_benchmark(
    sizes: list[dict[str, int]],
    solvers: list[str],
    timeout_s: float,
    seed: int = 7,
    optimize_budget_s: float = 1.0,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    meta: dict[str, Any] = {
        "note": (
            "Soft score is a cost (lower is better). Manual timetabling is typically "
            "30-90 minutes per section per week including clash repair; see README."
        ),
        "timeout_s": timeout_s,
        "seed": seed,
        "rows": 0,
    }
    for size in sizes:
        departments = int(size["departments"])
        sections = int(size["sections"])
        problem = build_synthetic_problem(departments, sections, seed)
        report = prevalidate(problem)
        for solver in solvers:
            started = time.monotonic()
            row: dict[str, Any] = {
                "departments": departments,
                "sections": sections,
                "solver": solver,
                "variables": len(problem.sessions),
                "ok": False,
                "gen_time_ms": 0,
                "hard_violations": None,
                "soft_before": None,
                "soft_after": None,
                "optimize_ms": 0,
                "nodes": None,
                "reason": None,
            }
            if not report["ok"]:
                row["reason"] = report["reasons"][0]["code"]
                rows.append(row)
                continue
            try:
                result = solve(
                    problem, solver=solver, seed=seed, timeout_s=timeout_s
                )
            except SolverUnavailable as exc:
                row["reason"] = f"unavailable: {exc}"
                rows.append(row)
                continue
            except Exception as exc:  # pragma: no cover - defensive
                row["reason"] = f"error: {type(exc).__name__}: {exc}"
                rows.append(row)
                continue

            row["gen_time_ms"] = int((time.monotonic() - started) * 1000)
            row["nodes"] = result.stats.get("nodes")
            if not result.ok:
                row["reason"] = (
                    result.reason.get("code") if result.reason else "INFEASIBLE"
                )
                rows.append(row)
                continue

            violations = check_hard(problem, result.placements)
            row["hard_violations"] = len(violations)
            row["soft_before"] = round(score_soft(problem, result.placements).total, 3)
            row["soft_after"] = row["soft_before"]
            row["ok"] = len(violations) == 0

            if row["ok"] and optimize_budget_s > 0:
                opt = LocalSearchOptimizer(
                    problem,
                    result.placements,
                    seed=seed + 1,
                    time_budget_s=optimize_budget_s,
                ).run()
                if opt.ok:
                    row["soft_after"] = round(opt.score_after, 3)
                    row["optimize_ms"] = opt.stats.get("elapsed_ms", 0)
            rows.append(row)

    meta["rows"] = len(rows)
    meta["manual_effort_estimate_hours"] = round(
        sum(r["sections"] * 0.75 for r in rows) / max(1, len(solvers)), 2
    )
    return {"rows": rows, "meta": meta}
