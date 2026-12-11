"""Optional Google OR-Tools CP-SAT baseline (benchmark comparison only).

OR-Tools is not installed by default because it is a ~100 MB wheel and the
Render free tier is 512 MB. Install with ``pip install ortools`` to enable the
``ortools`` solver in /benchmark and /generate.
"""

from __future__ import annotations

import time
from typing import Any

from .backtracking import SolveResult, SolveStats
from .hard import check_hard
from .model import Placement, Problem
from .soft import SoftWeights


class SolverUnavailable(RuntimeError):
    pass


def solve_ortools(
    problem: Problem,
    seed: int = 0,
    timeout_s: float = 30.0,
    weights: SoftWeights | None = None,
) -> SolveResult:
    try:
        from ortools.sat.python import cp_model  # type: ignore
    except Exception as exc:  # pragma: no cover - optional dependency
        raise SolverUnavailable(
            "OR-Tools is not installed. Run `pip install ortools` (not included by default "
            "to stay within Render's free-tier memory)."
        ) from exc

    weights = weights or SoftWeights()
    started = time.monotonic()
    model = cp_model.CpModel()
    sessions = problem.sessions
    domains = problem.static_domains

    x: dict[tuple[int, tuple[int, int, int]], Any] = {}
    for i, session in enumerate(sessions):
        for slot in domains[session.key]:
            x[(i, slot)] = model.NewBoolVar(f"x_{i}_{slot[0]}_{slot[1]}_{slot[2]}")
        model.AddExactlyOne(
            x[(i, slot)] for slot in domains[session.key] if (i, slot) in x
        )

    teacher_slot: dict[tuple[int, int, int], list] = {}
    section_slot: dict[tuple[int, int, int], list] = {}
    room_slot: dict[tuple[int, int, int], list] = {}
    teacher_day: dict[tuple[int, int], list] = {}

    for (i, slot), var in x.items():
        session = sessions[i]
        day, start, room_id = slot
        for p in range(start, start + session.block_size):
            teacher_slot.setdefault((session.teacher_id, day, p), []).append(var)
            section_slot.setdefault((session.section_id, day, p), []).append(var)
            room_slot.setdefault((room_id, day, p), []).append(var)
        teacher_day.setdefault((session.teacher_id, day), []).append(
            (var, session.block_size)
        )

    for vars_ in teacher_slot.values():
        model.AddAtMostOne(vars_)
    for vars_ in section_slot.values():
        model.AddAtMostOne(vars_)
    for vars_ in room_slot.values():
        model.AddAtMostOne(vars_)

    for (teacher_id, _day), pairs in teacher_day.items():
        limit = problem.teachers[teacher_id].max_per_day
        model.Add(
            sum(var * size for var, size in pairs) <= limit
        )

    # Soft objective: prefer teacher-preferred starts and compact days.
    objective_terms = []
    for (i, slot), var in x.items():
        session = sessions[i]
        teacher = problem.teachers[session.teacher_id]
        day, start, _room = slot
        penalty = 0
        if teacher.preferences and (day, start) not in teacher.preferences:
            penalty += 1
        # Mild spread incentive: later starts cost slightly more.
        penalty += 0.01 * (start - 1)
        if penalty:
            objective_terms.append(int(round(penalty * 100)) * var)
    if objective_terms:
        model.Minimize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(1.0, timeout_s)
    solver.parameters.num_search_workers = 4
    solver.parameters.random_seed = seed
    status = solver.Solve(model)

    stats = SolveStats(
        solver="ortools",
        seed=seed,
        nodes=int(getattr(solver, "num_branches", 0) or 0),
        variables=len(sessions),
        initial_domain_total=sum(len(v) for v in domains.values()),
    )
    stats.elapsed_ms = int((time.monotonic() - started) * 1000)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        stats.timed_out = status == cp_model.UNKNOWN
        return SolveResult(
            ok=False,
            placements=[],
            stats=stats.as_dict(),
            reason={
                "code": "ORTOOLS_NO_SOLUTION",
                "message": f"CP-SAT status: {solver.StatusName(status)}",
                "entities": [],
            },
        )

    placements: list[Placement] = []
    for i, session in enumerate(sessions):
        for slot in domains[session.key]:
            var = x.get((i, slot))
            if var is not None and solver.Value(var):
                day, start, room_id = slot
                placements.append(
                    Placement(
                        session_key=session.key,
                        assignment_id=session.assignment_id,
                        subject_id=session.subject_id,
                        section_id=session.section_id,
                        teacher_id=session.teacher_id,
                        room_id=room_id,
                        day=day,
                        period=start,
                        block_size=session.block_size,
                        is_lab=session.is_lab,
                    )
                )
                break

    violations = check_hard(problem, placements)
    stats.extra["hard_violations"] = len(violations)
    if violations:
        return SolveResult(
            ok=False,
            placements=placements,
            stats=stats.as_dict(),
            reason={
                "code": "ORTOOLS_INVALID",
                "message": f"CP-SAT solution had {len(violations)} hard violations.",
                "entities": [v.as_dict() for v in violations[:20]],
            },
        )
    return SolveResult(ok=True, placements=placements, stats=stats.as_dict())
