"""Teacher absence patching.

Only the sessions of the absent teacher on the affected weekdays are re-solved;
every other entry is locked. Substitutes come from the same department, must be
available, within their daily/weekly load limits, and clash-free. Everything is
verified with the same hard checker before it is persisted.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import Absence, Section, Subject, Teacher, Timetable, TimetableEntry
from ..solver import check_hard, score_soft
from ..solver.model import Placement, Problem, Session as SolverSession
from ..services.problem_builder import get_soft_weights, load_problem
from ..services.timetable_ops import get_timetable_or_404


@dataclass(frozen=True)
class Unit:
    key: str
    entry_ids: tuple[int, ...]
    assignment_id: int
    subject_id: int
    section_id: int
    teacher_id: int
    room_id: int
    day: int
    period: int
    block_size: int
    is_lab: bool


class Occupancy:
    def __init__(self) -> None:
        self.teacher: set[tuple[int, int, int]] = set()
        self.section: set[tuple[int, int, int]] = set()
        self.room: set[tuple[int, int, int]] = set()
        self.teacher_day: dict[tuple[int, int], int] = {}
        self.teacher_week: dict[int, int] = {}

    def add(self, u: Unit) -> None:
        for p in range(u.period, u.period + u.block_size):
            self.teacher.add((u.teacher_id, u.day, p))
            self.section.add((u.section_id, u.day, p))
            self.room.add((u.room_id, u.day, p))
        self.teacher_day[(u.teacher_id, u.day)] = (
            self.teacher_day.get((u.teacher_id, u.day), 0) + u.block_size
        )
        self.teacher_week[u.teacher_id] = (
            self.teacher_week.get(u.teacher_id, 0) + u.block_size
        )

    def fits(self, u: Unit, problem: Problem) -> bool:
        teacher = problem.teachers[u.teacher_id]
        if self.teacher_day.get((u.teacher_id, u.day), 0) + u.block_size > teacher.max_per_day:
            return False
        if self.teacher_week.get(u.teacher_id, 0) + u.block_size > teacher.max_per_week:
            return False
        for p in range(u.period, u.period + u.block_size):
            if (u.teacher_id, u.day, p) in self.teacher:
                return False
            if (u.section_id, u.day, p) in self.section:
                return False
            if (u.room_id, u.day, p) in self.room:
                return False
        return True


def _group_units(entries: list[TimetableEntry], problem: Problem) -> list[Unit]:
    grouped: dict[str, list[TimetableEntry]] = {}
    for e in entries:
        grouped.setdefault(e.block_id or f"entry-{e.id}", []).append(e)
    units: list[Unit] = []
    for key, rows in grouped.items():
        rows.sort(key=lambda r: r.period)
        first = rows[0]
        subject = problem.subjects.get(first.subject_id)
        units.append(
            Unit(
                key=key,
                entry_ids=tuple(r.id for r in rows),
                assignment_id=first.assignment_id,
                subject_id=first.subject_id,
                section_id=first.section_id,
                teacher_id=first.teacher_id,
                room_id=first.room_id,
                day=first.day,
                period=first.period,
                block_size=first.block_size,
                is_lab=bool(subject and subject.is_lab),
            )
        )
    return units


def _placements(units: list[Unit]) -> list[Placement]:
    counters: dict[int, int] = {}
    out: list[Placement] = []
    for u in sorted(units, key=lambda x: (x.assignment_id, x.day, x.period)):
        index = counters.get(u.assignment_id, 0)
        counters[u.assignment_id] = index + 1
        out.append(
            Placement(
                session_key=f"a{u.assignment_id}-u{index}",
                assignment_id=u.assignment_id,
                subject_id=u.subject_id,
                section_id=u.section_id,
                teacher_id=u.teacher_id,
                room_id=u.room_id,
                day=u.day,
                period=u.period,
                block_size=u.block_size,
                is_lab=u.is_lab,
            )
        )
    return out


def _candidate_slots(
    problem: Problem,
    section_id: int,
    subject_id: int,
    teacher_id: int,
    original: tuple[int, int, int],
) -> list[tuple[int, int, int]]:
    subject = problem.subjects[subject_id]
    section = problem.sections[section_id]
    session = SolverSession(
        key="tmp",
        assignment_id=0,
        subject_id=subject_id,
        section_id=section_id,
        teacher_id=teacher_id,
        is_lab=subject.is_lab,
        block_size=subject.lab_block_size if subject.is_lab else 1,
        unit_index=0,
    )
    rooms = problem.compatible_rooms(session)
    starts = problem.grid.valid_starts(session.block_size)
    teacher = problem.teachers[teacher_id]
    out: list[tuple[int, int, int]] = []
    for day in range(1, problem.grid.days + 1):
        for start in starts:
            if any((day, p) in teacher.unavailable for p in range(start, start + session.block_size)):
                continue
            for room in rooms:
                out.append((day, start, room.id))
    orig_day, orig_period, orig_room = original

    def key(slot: tuple[int, int, int]) -> tuple:
        day, start, room = slot
        return (
            0 if (day, start, room) == original else 1,
            0 if (day, start) == (orig_day, orig_period) else 1,
            0 if day == orig_day else 1,
            abs(start - orig_period),
            0 if room == orig_room else 1,
            day,
            start,
            room,
        )

    return sorted(out, key=key)


def _diff_entry(unit: Unit, problem: Problem) -> dict[str, Any]:
    subject = problem.subjects[unit.subject_id]
    section = problem.sections[unit.section_id]
    teacher = problem.teachers[unit.teacher_id]
    room = problem.rooms[unit.room_id]
    return {
        "assignment_id": unit.assignment_id,
        "subject_id": unit.subject_id,
        "subject_code": subject.code,
        "section_id": unit.section_id,
        "section_name": section.name,
        "teacher_id": unit.teacher_id,
        "teacher_name": teacher.name,
        "day": unit.day,
        "period": unit.period,
        "room_id": unit.room_id,
        "room_name": room.name,
        "block_id": unit.key if unit.block_size > 1 else None,
    }


def handle_absence(
    db: Session,
    timetable_id: int,
    *,
    teacher_id: int,
    day_from: date,
    day_to: date,
    reason: Optional[str],
    dry_run: bool,
) -> dict[str, Any]:
    tt = get_timetable_or_404(db, timetable_id)
    problem = load_problem(db)
    weights = get_soft_weights(db)
    absent_teacher = problem.teachers.get(teacher_id)
    if absent_teacher is None:
        raise ApiError("NOT_FOUND", f"Teacher {teacher_id} not found", 404)

    days = {
        (day_from + timedelta(days=i)).weekday() + 1
        for i in range((day_to - day_from).days + 1)
    }
    absent_days = {d for d in days if 1 <= d <= problem.grid.days}

    entries = list(
        db.scalars(
            select(TimetableEntry).where(TimetableEntry.timetable_id == timetable_id)
        )
    )
    units = _group_units(entries, problem)
    affected = [
        u for u in units if u.teacher_id == teacher_id and u.day in absent_days
    ]
    soft_before = score_soft(problem, _placements(units), weights).total

    if not affected:
        return {
            "ok": True,
            "dry_run": dry_run,
            "timetable_id": timetable_id,
            "diff": {
                "removed": [],
                "added": [],
                "unresolved": [],
                "substituted": [],
                "reason": "No sessions of this teacher fall on the affected weekdays.",
            },
            "hard_violations": 0,
            "soft_score_before": round(soft_before, 4),
            "soft_score_after": round(soft_before, 4),
        }

    affected_keys = {u.key for u in affected}
    locked = [u for u in units if u.key not in affected_keys]
    occupancy = Occupancy()
    for u in locked:
        occupancy.add(u)

    # Prefer teachers who already teach the subject, then the least loaded.
    qualified = {a.teacher_id for a in problem.assignments if a.subject_id in {u.subject_id for u in affected}}
    substitutes = [
        t
        for t in problem.teachers.values()
        if t.department_id == absent_teacher.department_id and t.id != teacher_id
    ]

    ordered_affected = sorted(affected, key=lambda u: (-u.block_size, u.day, u.period))
    new_units: list[Unit] = []
    substitutions: list[tuple[Unit, Unit]] = []
    unresolved: list[dict[str, Any]] = []

    for u in ordered_affected:
        placed = False
        candidates = sorted(
            substitutes,
            key=lambda t: (
                0 if t.id in qualified else 1,
                occupancy.teacher_week.get(t.id, 0),
                t.id,
            ),
        )
        for teacher in candidates:
            for slot in _candidate_slots(
                problem, u.section_id, u.subject_id, teacher.id, (u.day, u.period, u.room_id)
            ):
                day, start, room_id = slot
                candidate = Unit(
                    key=str(uuid.uuid4()) if u.block_size > 1 else f"new-{uuid.uuid4()}",
                    entry_ids=(),
                    assignment_id=u.assignment_id,
                    subject_id=u.subject_id,
                    section_id=u.section_id,
                    teacher_id=teacher.id,
                    room_id=room_id,
                    day=day,
                    period=start,
                    block_size=u.block_size,
                    is_lab=u.is_lab,
                )
                if occupancy.fits(candidate, problem):
                    occupancy.add(candidate)
                    new_units.append(candidate)
                    substitutions.append((u, candidate))
                    placed = True
                    break
            if placed:
                break
        if not placed:
            unresolved.append(
                {
                    "assignment_id": u.assignment_id,
                    "subject_id": u.subject_id,
                    "section_id": u.section_id,
                    "day": u.day,
                    "period": u.period,
                    "block_size": u.block_size,
                    "reason": "no_substitute",
                    "message": (
                        "No same-department substitute is available and free at any legal "
                        "slot for this session."
                    ),
                }
            )

    final_units = locked + new_units
    final_placements = _placements(final_units)
    violations = check_hard(problem, final_placements)
    soft_after = score_soft(problem, final_placements, weights).total

    diff = {
        "removed": [_diff_entry(u, problem) for u in sorted(affected, key=lambda x: (x.day, x.period))],
        "added": [_diff_entry(u, problem) for u in sorted(new_units, key=lambda x: (x.day, x.period))],
        "unresolved": unresolved,
        "substituted": [
            {
                "assignment_id": new.assignment_id,
                "subject_code": problem.subjects[new.subject_id].code,
                "section_id": new.section_id,
                "section_name": problem.sections[new.section_id].name,
                "from_teacher_id": old.teacher_id,
                "from_teacher": problem.teachers[old.teacher_id].name,
                "to_teacher_id": new.teacher_id,
                "to_teacher": problem.teachers[new.teacher_id].name,
                "day": new.day,
                "period": new.period,
            }
            for old, new in substitutions
        ],
        "reason": reason,
    }

    if violations or unresolved:
        reasons = [v.as_dict() for v in violations[:20]]
        if unresolved:
            reasons.append(
                {
                    "code": "UNRESOLVED_SESSIONS",
                    "message": (
                        f"{len(unresolved)} session(s) could not be covered by a "
                        "same-department substitute; no changes were applied."
                    ),
                    "entities": unresolved,
                }
            )
        return {
            "ok": False,
            "dry_run": dry_run,
            "timetable_id": timetable_id,
            "diff": diff,
            "hard_violations": len(violations),
            "soft_score_before": round(soft_before, 4),
            "soft_score_after": round(soft_after, 4),
            "reasons": reasons,
        }

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "timetable_id": timetable_id,
            "diff": diff,
            "hard_violations": 0,
            "soft_score_before": round(soft_before, 4),
            "soft_score_after": round(soft_after, 4),
        }

    # ---- apply ----
    affected_entry_ids = [eid for u in affected for eid in u.entry_ids]
    if affected_entry_ids:
        db.execute(
            delete(TimetableEntry).where(TimetableEntry.id.in_(affected_entry_ids))
        )
    for u in new_units:
        block_id = str(uuid.uuid4()) if u.block_size > 1 else None
        for offset in range(u.block_size):
            db.add(
                TimetableEntry(
                    timetable_id=timetable_id,
                    assignment_id=u.assignment_id,
                    teacher_id=u.teacher_id,
                    section_id=u.section_id,
                    subject_id=u.subject_id,
                    room_id=u.room_id,
                    day=u.day,
                    period=u.period + offset,
                    block_id=block_id,
                    block_index=offset if block_id else None,
                    block_size=u.block_size,
                )
            )
    db.add(
        Absence(
            teacher_id=teacher_id,
            day_from=day_from,
            day_to=day_to,
            timetable_id=timetable_id,
            reason=reason,
        )
    )
    tt.soft_score = float(soft_after)
    tt.hard_violations = 0
    snapshot = dict(tt.config_snapshot or {})
    snapshot["last_absence"] = {
        "teacher_id": teacher_id,
        "teacher_name": absent_teacher.name,
        "day_from": day_from.isoformat(),
        "day_to": day_to.isoformat(),
        "substituted": len(new_units),
        "unresolved": len(unresolved),
        "soft_before": round(soft_before, 4),
        "soft_after": round(soft_after, 4),
    }
    tt.config_snapshot = snapshot
    db.commit()

    return {
        "ok": True,
        "dry_run": False,
        "timetable_id": timetable_id,
        "diff": diff,
        "hard_violations": 0,
        "soft_score_before": round(soft_before, 4),
        "soft_score_after": round(soft_after, 4),
    }
