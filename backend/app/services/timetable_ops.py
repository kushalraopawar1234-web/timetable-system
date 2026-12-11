"""Timetable persistence, generation orchestration and read views."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..errors import ApiError
from ..models import (
    Room,
    Section,
    Subject,
    Teacher,
    Timetable,
    TimetableEntry,
)
from ..schemas import EntryRead
from ..solver import LocalSearchOptimizer, check_hard, prevalidate, score_soft, solve
from ..solver.model import Placement, Problem
from ..solver.soft import SoftWeights
from .problem_builder import get_soft_weights, load_problem, snapshots


class PrevalidationFailure(Exception):
    def __init__(self, report: dict[str, Any]) -> None:
        self.report = report


class GenerationFailure(Exception):
    def __init__(self, reason: dict[str, Any], stats: dict[str, Any]) -> None:
        self.reason = reason
        self.stats = stats


def _entry_rows(timetable_id: int, placements: list[Placement]) -> list[TimetableEntry]:
    rows: list[TimetableEntry] = []
    for p in placements:
        block_id = str(uuid.uuid4()) if p.block_size > 1 else None
        for offset in range(p.block_size):
            rows.append(
                TimetableEntry(
                    timetable_id=timetable_id,
                    assignment_id=p.assignment_id,
                    teacher_id=p.teacher_id,
                    section_id=p.section_id,
                    subject_id=p.subject_id,
                    room_id=p.room_id,
                    day=p.day,
                    period=p.period + offset,
                    block_id=block_id,
                    block_index=offset if block_id else None,
                    block_size=p.block_size,
                )
            )
    return rows


def _snapshot(problem: Problem, weights: SoftWeights, stats: dict[str, Any]) -> dict:
    data = snapshots(problem, weights)
    data["solver_stats"] = stats
    return data


def generate_timetable(
    db: Session,
    *,
    solver: str,
    seed: int,
    timeout_s: Optional[float],
    name: Optional[str],
    optimize: bool,
    optimize_budget_s: float,
) -> tuple[Timetable, dict[str, Any]]:
    settings = get_settings()
    problem = load_problem(db)
    report = prevalidate(problem)
    if not report["ok"]:
        raise PrevalidationFailure(report)

    weights = get_soft_weights(db)
    budget = float(timeout_s or settings.solver_timeout_s)
    result = solve(
        problem,
        solver=solver,
        seed=seed,
        timeout_s=budget,
        weights=weights,
        node_limit=settings.solver_node_limit,
    )
    if not result.ok:
        raise GenerationFailure(result.reason or {}, result.stats)

    stats = dict(result.stats)
    solve_ms = int(stats.get("elapsed_ms", 0))
    optimize_ms = 0
    if optimize and optimize_budget_s > 0:
        opt = LocalSearchOptimizer(
            problem,
            result.placements,
            weights=weights,
            seed=seed + 1,
            time_budget_s=optimize_budget_s,
        ).run()
        if opt.ok:
            result.placements = opt.placements
            optimize_ms = int(opt.stats.get("elapsed_ms", 0))
            stats["optimization"] = {
                "score_before": round(opt.score_before, 4),
                "score_after": round(opt.score_after, 4),
                **opt.stats,
            }
    stats["solve_ms"] = solve_ms
    stats["optimize_ms"] = optimize_ms
    stats["total_ms"] = solve_ms + optimize_ms

    violations = check_hard(problem, result.placements)
    if violations:  # defensive: never persist an invalid timetable
        raise ApiError(
            "SOLVER_PRODUCED_INVALID_RESULT",
            f"Internal solver check failed with {len(violations)} hard violations.",
            status_code=500,
            entities=[v.as_dict() for v in violations[:25]],
        )

    soft = score_soft(problem, result.placements, weights)
    tt = Timetable(
        name=name
        or f"Timetable {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        status="ready",
        solver_used=solver,
        gen_time_ms=int(stats.get("total_ms", 0)),
        hard_violations=0,
        soft_score=float(soft.total),
        seed=seed,
        config_snapshot=_snapshot(problem, weights, stats),
        notes=(
            "GA fell back to backtracking for feasibility."
            if stats.get("fallback_to_backtracking")
            else None
        ),
    )
    db.add(tt)
    db.flush()
    db.add_all(_entry_rows(tt.id, result.placements))
    db.commit()
    db.refresh(tt)

    metrics = {
        "hard_violations": 0,
        "soft_score": round(soft.total, 4),
        "soft_breakdown": soft.as_dict(),
        "gen_time_ms": tt.gen_time_ms,
        "solver": solver,
        "seed": seed,
        "stats": stats,
        "entries": sum(p.block_size for p in result.placements),
    }
    return tt, metrics


def replace_entries(
    db: Session,
    timetable: Timetable,
    problem: Problem,
    placements: list[Placement],
    weights: SoftWeights,
    *,
    extra_stats: Optional[dict[str, Any]] = None,
) -> Timetable:
    violations = check_hard(problem, placements)
    if violations:
        raise ApiError(
            "INVALID_UPDATE",
            f"Refusing to save: {len(violations)} hard violations.",
            status_code=409,
            entities=[v.as_dict() for v in violations[:25]],
        )
    soft = score_soft(problem, placements, weights)
    db.execute(delete(TimetableEntry).where(TimetableEntry.timetable_id == timetable.id))
    db.flush()
    db.add_all(_entry_rows(timetable.id, placements))
    timetable.soft_score = float(soft.total)
    timetable.hard_violations = 0
    if extra_stats:
        snapshot = dict(timetable.config_snapshot or {})
        snapshot["last_update"] = extra_stats
        timetable.config_snapshot = snapshot
    db.commit()
    db.refresh(timetable)
    return timetable


def get_timetable_or_404(db: Session, timetable_id: int) -> Timetable:
    tt = db.get(Timetable, timetable_id)
    if tt is None:
        raise ApiError(
            "NOT_FOUND",
            f"Timetable {timetable_id} not found",
            status_code=404,
            entities=[{"timetable_id": timetable_id}],
        )
    return tt


def load_placements(db: Session, timetable_id: int, problem: Problem) -> list[Placement]:
    """Reconstruct solver placements (one per lab block) from entry rows."""
    entries = list(
        db.scalars(
            select(TimetableEntry)
            .where(TimetableEntry.timetable_id == timetable_id)
            .order_by(TimetableEntry.assignment_id, TimetableEntry.block_id, TimetableEntry.period)
        )
    )
    blocks: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        key = e.block_id or f"entry-{e.id}"
        blocks.setdefault(key, []).append(
            {
                "assignment_id": e.assignment_id,
                "subject_id": e.subject_id,
                "section_id": e.section_id,
                "teacher_id": e.teacher_id,
                "room_id": e.room_id,
                "day": e.day,
                "period": e.period,
                "block_size": e.block_size,
                "is_lab": bool(problem.subjects[e.subject_id].is_lab),
            }
        )

    # Assign deterministic unit indices per assignment so session keys match
    # the solver's opaque-but-consistent naming scheme.
    counters: dict[int, int] = {}
    placements: list[Placement] = []
    for key in sorted(blocks):
        rows = blocks[key]
        first = rows[0]
        assignment_id = first["assignment_id"]
        index = counters.get(assignment_id, 0)
        counters[assignment_id] = index + 1
        placements.append(
            Placement(
                session_key=f"a{assignment_id}-u{index}",
                assignment_id=assignment_id,
                subject_id=first["subject_id"],
                section_id=first["section_id"],
                teacher_id=first["teacher_id"],
                room_id=first["room_id"],
                day=first["day"],
                period=min(r["period"] for r in rows),
                block_size=first["block_size"],
                is_lab=first["is_lab"],
            )
        )
    return placements


def _entry_read(e: TimetableEntry) -> EntryRead:
    return EntryRead(
        id=e.id,
        assignment_id=e.assignment_id,
        teacher_id=e.teacher_id,
        teacher_name=e.teacher.name,
        section_id=e.section_id,
        section_name=e.section.name,
        subject_id=e.subject_id,
        subject_code=e.subject.code,
        subject_name=e.subject.name,
        is_lab=e.subject.is_lab,
        room_id=e.room_id,
        room_name=e.room.name,
        day=e.day,
        period=e.period,
        block_id=e.block_id,
        block_index=e.block_index,
        block_size=e.block_size,
    )


def build_view(
    db: Session, timetable: Timetable, mode: str, entity_id: int
) -> dict[str, Any]:
    model_map = {"section": Section, "teacher": Teacher, "room": Room}
    if mode not in model_map:
        raise ApiError("INVALID_MODE", "mode must be section, teacher or room.", 422)
    if db.get(model_map[mode], entity_id) is None:
        raise ApiError("NOT_FOUND", f"{mode} {entity_id} not found", 404)
    cfg = timetable.config_snapshot or {}
    days = int(cfg.get("days_per_week", 5))
    periods = int(cfg.get("periods_per_day", 8))
    breaks = list(cfg.get("break_after_periods", []))

    column = {
        "section": TimetableEntry.section_id,
        "teacher": TimetableEntry.teacher_id,
        "room": TimetableEntry.room_id,
    }[mode]
    entries = list(
        db.scalars(
            select(TimetableEntry)
            .where(TimetableEntry.timetable_id == timetable.id, column == entity_id)
            .order_by(TimetableEntry.day, TimetableEntry.period)
        )
    )

    grid: list[list[Optional[EntryRead]]] = [
        [None for _ in range(periods)] for _ in range(days)
    ]
    for e in entries:
        if 1 <= e.day <= days and 1 <= e.period <= periods:
            grid[e.day - 1][e.period - 1] = _entry_read(e)

    # Detect any residual double booking in this timetable (normally impossible
    # because of DB constraints, but surfaced for UI highlighting).
    all_entries = list(
        db.scalars(
            select(TimetableEntry).where(TimetableEntry.timetable_id == timetable.id)
        )
    )
    seen: dict[tuple[str, int, int, int], list[int]] = {}
    for e in all_entries:
        for kind, ident in (
            ("teacher", e.teacher_id),
            ("section", e.section_id),
            ("room", e.room_id),
        ):
            seen.setdefault((kind, ident, e.day, e.period), []).append(e.id)
    conflicts = [
        {"kind": k, "entity_id": i, "day": d, "period": p, "entry_ids": ids}
        for (k, i, d, p), ids in seen.items()
        if len(ids) > 1
    ]

    subjects: dict[int, dict[str, Any]] = {}
    for e in entries:
        subjects.setdefault(
            e.subject_id,
            {"id": e.subject_id, "code": e.subject.code, "name": e.subject.name},
        )

    return {
        "timetable": timetable,
        "mode": mode,
        "entity_id": entity_id,
        "days_per_week": days,
        "periods_per_day": periods,
        "break_after_periods": breaks,
        "grid": grid,
        "subjects": list(subjects.values()),
        "conflicts": conflicts,
    }


def timetable_counts(db: Session, timetable_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(TimetableEntry.id)).where(
                TimetableEntry.timetable_id == timetable_id
            )
        )
        or 0
    )
