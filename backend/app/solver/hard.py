"""Independent hard-constraint checker.

The solver has its own incremental occupancy bookkeeping; this module is the
authoritative, side-effect-free verifier used by tests, the API and the
benchmark. A timetable is only persisted if this returns an empty list.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from .model import Placement, Problem, Session


@dataclass(frozen=True)
class Violation:
    code: str
    message: str
    entities: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "entities": self.entities}


def _entity(p: Placement, extra: Optional[dict] = None) -> dict[str, Any]:
    data = {
        "session": p.session_key,
        "assignment_id": p.assignment_id,
        "teacher_id": p.teacher_id,
        "section_id": p.section_id,
        "room_id": p.room_id,
        "day": p.day,
        "period": p.period,
    }
    if extra:
        data.update(extra)
    return data


def check_hard(problem: Problem, placements: Iterable[Placement]) -> list[Violation]:
    placements = list(placements)
    violations: list[Violation] = []
    seen_sessions: dict[str, Placement] = {}

    teacher_slot: dict[tuple[int, int, int], list[Placement]] = defaultdict(list)
    section_slot: dict[tuple[int, int, int], list[Placement]] = defaultdict(list)
    room_slot: dict[tuple[int, int, int], list[Placement]] = defaultdict(list)
    teacher_periods: dict[tuple[int, int], int] = defaultdict(int)
    teacher_week: dict[int, int] = defaultdict(int)
    assignment_periods: dict[int, int] = defaultdict(int)

    for p in placements:
        session = problem.sessions_by_key.get(p.session_key)
        subject = problem.subjects.get(p.subject_id)
        section = problem.sections.get(p.section_id)
        room = problem.rooms.get(p.room_id)
        teacher = problem.teachers.get(p.teacher_id)

        if session is None:
            violations.append(
                Violation(
                    "UNKNOWN_SESSION",
                    f"Placement references unknown session {p.session_key}",
                    [_entity(p)],
                )
            )
            continue
        if subject is None or section is None or room is None or teacher is None:
            violations.append(
                Violation("UNKNOWN_REFERENCE", "Placement references a missing entity", [_entity(p)])
            )
            continue
        if p.session_key in seen_sessions:
            violations.append(
                Violation(
                    "DUPLICATE_SESSION",
                    f"Session {p.session_key} was placed more than once",
                    [_entity(p)],
                )
            )
            continue
        seen_sessions[p.session_key] = p

        # Variable geometry must match the subject definition.
        expected_block = subject.lab_block_size if subject.is_lab else 1
        if p.block_size != expected_block or session.block_size != expected_block:
            violations.append(
                Violation(
                    "BAD_BLOCK_SIZE",
                    f"Subject {subject.code} needs block size {expected_block}, "
                    f"got {p.block_size}",
                    [_entity(p)],
                )
            )
        if p.is_lab != subject.is_lab:
            violations.append(
                Violation(
                    "SUBJECT_KIND_MISMATCH",
                    f"Placement lab flag {p.is_lab} does not match subject {subject.code}",
                    [_entity(p)],
                )
            )

        # Bounds.
        if not problem.grid.in_bounds(p.day, p.period) or p.last_period > problem.grid.periods:
            violations.append(
                Violation(
                    "OUT_OF_BOUNDS",
                    f"Placement outside {problem.grid.days} days x {problem.grid.periods} periods",
                    [_entity(p)],
                )
            )
            continue

        # Lab blocks must sit inside one contiguous segment (not cross a break).
        if p.block_size > 1 and p.period not in problem.grid.valid_starts(p.block_size):
            violations.append(
                Violation(
                    "BLOCK_CROSSES_BREAK",
                    f"Block of {p.block_size} starting at period {p.period} crosses a break",
                    [_entity(p)],
                )
            )

        # Room kind + capacity.
        if room.is_lab != subject.is_lab:
            violations.append(
                Violation(
                    "WRONG_ROOM_TYPE",
                    f"{subject.code} ({'lab' if subject.is_lab else 'theory'}) placed in "
                    f"{room.name} ({'lab' if room.is_lab else 'theory'} room)",
                    [_entity(p, {"room_name": room.name, "subject_code": subject.code})],
                )
            )
        if room.capacity < section.strength:
            violations.append(
                Violation(
                    "ROOM_CAPACITY",
                    f"{room.name} capacity {room.capacity} < section {section.name} "
                    f"strength {section.strength}",
                    [
                        _entity(
                            p,
                            {
                                "room_name": room.name,
                                "capacity": room.capacity,
                                "strength": section.strength,
                            },
                        )
                    ],
                )
            )
        if problem.strict_room_ownership and room.department_id not in (
            None,
            section.department_id,
        ):
            violations.append(
                Violation(
                    "ROOM_OWNERSHIP",
                    f"{room.name} belongs to another department",
                    [_entity(p)],
                )
            )

        for period in range(p.period, p.last_period + 1):
            teacher_slot[(p.teacher_id, p.day, period)].append(p)
            section_slot[(p.section_id, p.day, period)].append(p)
            room_slot[(p.room_id, p.day, period)].append(p)
            teacher_periods[(p.teacher_id, p.day)] += 1
            teacher_week[p.teacher_id] += 1
            if not problem.teacher_available(p.teacher_id, p.day, period):
                violations.append(
                    Violation(
                        "TEACHER_UNAVAILABLE",
                        f"{teacher.name} is unavailable on day {p.day} period {period}",
                        [_entity(p, {"teacher_name": teacher.name})],
                    )
                )

        assignment_periods[p.assignment_id] += p.block_size

    def _clashes(
        table: dict[tuple[int, int, int], list[Placement]], code: str, label: str
    ) -> None:
        for (entity_id, day, period), items in table.items():
            if len(items) > 1:
                violations.append(
                    Violation(
                        code,
                        f"{label} {entity_id} double booked on day {day} period {period}",
                        [
                            _entity(p, {"entity_id": entity_id})
                            for p in items
                        ],
                    )
                )

    _clashes(teacher_slot, "TEACHER_CLASH", "Teacher")
    _clashes(section_slot, "SECTION_CLASH", "Section")
    _clashes(room_slot, "ROOM_CLASH", "Room")

    # Exact weekly quota per assignment.
    for a in problem.assignments:
        subject = problem.subjects[a.subject_id]
        got = assignment_periods.get(a.id, 0)
        if got != subject.periods_per_week:
            violations.append(
                Violation(
                    "ASSIGNMENT_PERIOD_COUNT",
                    f"{subject.code} for section {problem.sections[a.section_id].name} needs "
                    f"{subject.periods_per_week} periods, scheduled {got}",
                    [
                        {
                            "assignment_id": a.id,
                            "subject_id": a.subject_id,
                            "section_id": a.section_id,
                            "required": subject.periods_per_week,
                            "scheduled": got,
                        }
                    ],
                )
            )

    # Teacher load limits (part of the contract, not a soft preference).
    for (teacher_id, day), count in teacher_periods.items():
        limit = problem.teachers[teacher_id].max_per_day
        if count > limit:
            violations.append(
                Violation(
                    "TEACHER_DAILY_LIMIT",
                    f"Teacher {problem.teachers[teacher_id].name} has {count} periods on day "
                    f"{day} (max {limit})",
                    [{"teacher_id": teacher_id, "day": day, "count": count, "limit": limit}],
                )
            )
    for teacher_id, count in teacher_week.items():
        limit = problem.teachers[teacher_id].max_per_week
        if count > limit:
            violations.append(
                Violation(
                    "TEACHER_WEEKLY_LIMIT",
                    f"Teacher {problem.teachers[teacher_id].name} has {count} periods in the "
                    f"week (max {limit})",
                    [{"teacher_id": teacher_id, "count": count, "limit": limit}],
                )
            )

    return violations


def violation_counts(violations: Iterable[Violation]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for v in violations:
        counts[v.code] = counts.get(v.code, 0) + 1
    return counts


def hard_violation_count(problem: Problem, placements: Iterable[Placement]) -> int:
    return len(check_hard(problem, placements))


def occupancy_of(
    problem: Problem, placements: Iterable[Placement]
) -> tuple[set[tuple[int, int, int]], set[tuple[int, int, int]], set[tuple[int, int, int]]]:
    teachers: set[tuple[int, int, int]] = set()
    sections: set[tuple[int, int, int]] = set()
    rooms: set[tuple[int, int, int]] = set()
    for p in placements:
        for period in range(p.period, p.last_period + 1):
            teachers.add((p.teacher_id, p.day, period))
            sections.add((p.section_id, p.day, period))
            rooms.add((p.room_id, p.day, period))
    return teachers, sections, rooms


def most_constrained_failure(problem: Problem, session: Session, reason: str) -> dict[str, Any]:
    """Human readable failure descriptor returned by the solver/API."""
    subject = problem.subjects[session.subject_id]
    section = problem.sections[session.section_id]
    teacher = problem.teachers[session.teacher_id]
    return {
        "code": "NO_FEASIBLE_SCHEDULE",
        "message": (
            f"Could not place {subject.code} ({subject.name}) for section {section.name} "
            f"with teacher {teacher.name}. {reason}"
        ),
        "entities": [
            {
                "session": session.key,
                "assignment_id": session.assignment_id,
                "subject_id": subject.id,
                "section_id": section.id,
                "teacher_id": teacher.id,
                "block_size": session.block_size,
            }
        ],
    }
