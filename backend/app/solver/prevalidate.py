"""Pre-validation: fail with structured reasons *before* generation starts.

These are necessary-condition checks (counting arguments). Passing them does
not guarantee feasibility; the CSP solver may still prove the instance
infeasible, in which case it returns the most constrained variable and a
reason within the timeout.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .model import Problem


def _reason(code: str, message: str, entities: list[dict[str, Any]] | None = None) -> dict:
    return {"code": code, "message": message, "entities": entities or []}


def prevalidate(problem: Problem) -> dict[str, Any]:
    reasons: list[dict[str, Any]] = []
    grid = problem.grid

    # ------------------------------------------------------------------ rooms
    theory_rooms = [r for r in problem.rooms.values() if not r.is_lab]
    lab_rooms = [r for r in problem.rooms.values() if r.is_lab]
    if not problem.rooms:
        reasons.append(_reason("NO_ROOMS", "No rooms are defined."))
    if not theory_rooms:
        reasons.append(_reason("NO_THEORY_ROOMS", "No non-lab (theory) rooms are defined."))
    if not lab_rooms:
        lab_subjects = [s for s in problem.subjects.values() if s.is_lab]
        if lab_subjects:
            reasons.append(
                _reason(
                    "NO_LAB_ROOMS",
                    "Lab subjects exist but no lab rooms are defined.",
                    [{"subject_id": s.id, "code": s.code} for s in lab_subjects],
                )
            )

    # ------------------------------------------------------------- per subject
    for subject in problem.subjects.values():
        if subject.is_lab and subject.periods_per_week % subject.lab_block_size != 0:
            reasons.append(
                _reason(
                    "LAB_PERIODS_NOT_DIVISIBLE",
                    f"{subject.code}: {subject.periods_per_week} periods/week is not a multiple "
                    f"of lab block size {subject.lab_block_size}.",
                    [{"subject_id": subject.id, "code": subject.code}],
                )
            )
        starts = len(grid.valid_starts(subject.unit_size))
        if starts == 0 and subject.is_lab:
            reasons.append(
                _reason(
                    "LAB_BLOCK_TOO_LONG",
                    f"{subject.code}: a block of {subject.lab_block_size} periods does not fit "
                    "between breaks.",
                    [{"subject_id": subject.id}],
                )
            )

    # ---------------------------------------------------------------- sections
    section_required = problem.section_required_periods()
    capacity_slots = grid.days * grid.periods
    for section in problem.sections.values():
        required = section_required.get(section.id, 0)
        if required > capacity_slots:
            reasons.append(
                _reason(
                    "SECTION_OVERLOAD",
                    f"Section {section.name} needs {required} periods but only "
                    f"{capacity_slots} slots exist ({grid.days} days x {grid.periods} periods).",
                    [
                        {
                            "section_id": section.id,
                            "required": required,
                            "capacity": capacity_slots,
                        }
                    ],
                )
            )
        # Compatible room existence per kind actually used by this section.
        assignments = [a for a in problem.assignments if a.section_id == section.id]
        for is_lab in {problem.subjects[a.subject_id].is_lab for a in assignments}:
            compatible = [
                r
                for r in problem.rooms.values()
                if r.is_lab == is_lab
                and r.capacity >= section.strength
                and (
                    not problem.strict_room_ownership
                    or r.department_id in (None, section.department_id)
                )
            ]
            if not compatible:
                reasons.append(
                    _reason(
                        "SECTION_CAPACITY",
                        f"Section {section.name} (strength {section.strength}) has no "
                        f"{'lab' if is_lab else 'theory'} room big enough.",
                        [
                            {
                                "section_id": section.id,
                                "strength": section.strength,
                                "room_kind": "lab" if is_lab else "theory",
                            }
                        ],
                    )
                )
        # Per-section lab block starts cannot exceed available start slots.
        blocks_by_size: dict[int, int] = defaultdict(int)
        for a in assignments:
            subject = problem.subjects[a.subject_id]
            if subject.is_lab:
                blocks_by_size[subject.lab_block_size] += subject.periods_per_week // subject.lab_block_size
        for size, count in blocks_by_size.items():
            starts = grid.days * len(grid.valid_starts(size))
            if count > starts:
                reasons.append(
                    _reason(
                        "SECTION_LAB_OVERLOAD",
                        f"Section {section.name} needs {count} lab blocks of {size} periods but "
                        f"only {starts} non-overlapping start slots exist.",
                        [{"section_id": section.id, "blocks": count, "starts": starts}],
                    )
                )

    # ---------------------------------------------------------------- teachers
    all_slots = grid.all_slots()
    teacher_required = problem.teacher_required_periods()
    for teacher in problem.teachers.values():
        required = teacher_required.get(teacher.id, 0)
        if required == 0:
            continue
        unavailable_in_grid = {
            (d, p) for (d, p) in teacher.unavailable if grid.in_bounds(d, p)
        }
        available_slots = len(all_slots) - len(unavailable_in_grid)
        if required > teacher.max_per_week:
            reasons.append(
                _reason(
                    "TEACHER_WEEKLY_LIMIT",
                    f"{teacher.name} is assigned {required} periods/week but their max is "
                    f"{teacher.max_per_week}.",
                    [
                        {
                            "teacher_id": teacher.id,
                            "required": required,
                            "max_per_week": teacher.max_per_week,
                        }
                    ],
                )
            )
        if required > available_slots:
            reasons.append(
                _reason(
                    "TEACHER_AVAILABILITY",
                    f"{teacher.name} needs {required} periods/week but is only available for "
                    f"{available_slots} slots.",
                    [
                        {
                            "teacher_id": teacher.id,
                            "required": required,
                            "available": available_slots,
                        }
                    ],
                )
            )
        available_days = {
            d for (d, p) in all_slots if (d, p) not in unavailable_in_grid
        }
        if required > teacher.max_per_day * max(1, len(available_days)):
            reasons.append(
                _reason(
                    "TEACHER_DAILY_LIMIT",
                    f"{teacher.name} needs {required} periods/week but max_per_day "
                    f"{teacher.max_per_day} across {len(available_days)} available days gives "
                    f"only {teacher.max_per_day * max(1, len(available_days))}.",
                    [
                        {
                            "teacher_id": teacher.id,
                            "required": required,
                            "max_per_day": teacher.max_per_day,
                            "available_days": len(available_days),
                        }
                    ],
                )
            )
        # Blocks must fit in the teacher's available windows.
        blocks_by_size: dict[int, int] = defaultdict(int)
        for a in problem.assignments:
            if a.teacher_id != teacher.id:
                continue
            subject = problem.subjects[a.subject_id]
            if subject.is_lab:
                blocks_by_size[subject.lab_block_size] += subject.periods_per_week // subject.lab_block_size
        for size, count in blocks_by_size.items():
            fits = 0
            for day in range(1, grid.days + 1):
                for start in grid.valid_starts(size):
                    if all(
                        (day, p) not in unavailable_in_grid
                        for p in range(start, start + size)
                    ):
                        fits += 1
            if count > fits:
                reasons.append(
                    _reason(
                        "TEACHER_LAB_AVAILABILITY",
                        f"{teacher.name} needs {count} lab blocks of {size} periods but only "
                        f"{fits} starting slots have them fully available.",
                        [{"teacher_id": teacher.id, "blocks": count, "slots": fits}],
                    )
                )

    # ------------------------------------------------------- aggregate room load
    total_theory = problem.theory_periods()
    if total_theory and theory_rooms:
        theory_capacity = len(theory_rooms) * capacity_slots
        if total_theory > theory_capacity:
            reasons.append(
                _reason(
                    "THEORY_ROOM_OVERLOAD",
                    f"{total_theory} theory periods needed but theory rooms provide "
                    f"{theory_capacity} slots.",
                    [{"required": total_theory, "capacity": theory_capacity}],
                )
            )
    if lab_rooms:
        lab_blocks = problem.lab_blocks_by_size()
        for size, count in lab_blocks.items():
            capacity = len(lab_rooms) * grid.days * len(grid.valid_starts(size))
            if count > capacity:
                reasons.append(
                    _reason(
                        "LAB_ROOM_OVERLOAD",
                        f"{count} lab blocks of {size} periods needed but lab rooms provide "
                        f"{capacity} slots.",
                        [{"blocks": count, "capacity": capacity, "block_size": size}],
                    )
                )
    elif any(s.is_lab for s in problem.subjects.values()):
        # already reported NO_LAB_ROOMS
        pass

    # ------------------------------------------------------------------- stats
    stats = {
        "sections": len(problem.sections),
        "teachers": len(problem.teachers),
        "rooms": len(problem.rooms),
        "lab_rooms": len(lab_rooms),
        "theory_rooms": len(theory_rooms),
        "assignments": len(problem.assignments),
        "sessions": len(problem.sessions),
        "required_periods": sum(section_required.values()),
        "section_capacity": len(problem.sections) * capacity_slots,
        "lab_blocks": dict(problem.lab_blocks_by_size()),
        "theory_periods": total_theory,
        "days": grid.days,
        "periods": grid.periods,
        "breaks_after": list(grid.breaks_after),
    }
    return {"ok": not reasons, "reasons": reasons, "stats": stats}
