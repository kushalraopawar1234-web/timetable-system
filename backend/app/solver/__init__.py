from __future__ import annotations

from .backtracking import BacktrackingSolver, SolveResult, SolveStats, solve_backtracking
from .genetic import GAConfig, GeneticSolver, solve_ga
from .hard import Violation, check_hard, hard_violation_count, violation_counts
from .model import (
    AssignmentSpec,
    Placement,
    Problem,
    RoomSpec,
    SectionSpec,
    Session,
    SubjectSpec,
    TeacherSpec,
    TimeGrid,
)
from .optimizer import LocalSearchOptimizer, OptimizeResult
from .prevalidate import prevalidate
from .soft import SoftScore, SoftWeights, score_soft

__all__ = [
    "AssignmentSpec",
    "BacktrackingSolver",
    "GAConfig",
    "GeneticSolver",
    "LocalSearchOptimizer",
    "OptimizeResult",
    "Placement",
    "Problem",
    "RoomSpec",
    "SectionSpec",
    "Session",
    "SoftScore",
    "SoftWeights",
    "SolveResult",
    "SolveStats",
    "SubjectSpec",
    "TeacherSpec",
    "TimeGrid",
    "Violation",
    "check_hard",
    "hard_violation_count",
    "prevalidate",
    "score_soft",
    "solve",
    "solve_backtracking",
    "solve_ga",
    "violation_counts",
]


def solve(
    problem: Problem,
    solver: str = "backtracking",
    seed: int = 0,
    timeout_s: float = 30.0,
    weights: SoftWeights | None = None,
    node_limit: int | None = None,
) -> SolveResult:
    """Dispatch to the requested solver.

    The GA falls back to backtracking when it cannot produce a hard-feasible
    timetable, so a generated timetable always has zero hard violations.
    """
    if solver == "ga":
        result = solve_ga(problem, seed=seed, timeout_s=timeout_s, weights=weights)
        if result.ok:
            return result
        fallback = solve_backtracking(
            problem, seed=seed, timeout_s=timeout_s, node_limit=node_limit
        )
        fallback.stats["fallback_to_backtracking"] = True
        fallback.stats["ga_failure"] = result.reason
        fallback.stats["ga_stats"] = result.stats
        return fallback

    if solver == "ortools":
        from .ortools_solver import solve_ortools

        return solve_ortools(problem, seed=seed, timeout_s=timeout_s, weights=weights)

    return solve_backtracking(
        problem, seed=seed, timeout_s=timeout_s, node_limit=node_limit
    )
