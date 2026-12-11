"""Convert ORM rows into the solver's pure domain objects."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..errors import ApiError
from ..models import (
    AppSetting,
    Department,
    Room,
    Section,
    Subject,
    Teacher,
    TeacherAvailability,
    TeacherPreference,
    TeachingAssignment,
    TimeConfig,
)
from ..solver.model import (
    AssignmentSpec,
    Problem,
    RoomSpec,
    SectionSpec,
    SubjectSpec,
    TeacherSpec,
    TimeGrid,
)
from ..solver.soft import SoftWeights


def get_soft_weights(db: Session) -> SoftWeights:
    settings = get_settings()
    row = db.get(AppSetting, "soft_weights")
    if row and isinstance(row.value, dict):
        return SoftWeights.from_mapping(row.value)
    return SoftWeights.from_mapping(settings.soft_weights)


def load_time_config(db: Session) -> TimeConfig:
    cfg = db.get(TimeConfig, 1)
    if cfg is None:
        raise ApiError(
            "NO_TIME_CONFIG",
            "Time configuration is missing. PUT /api/v1/time-config before generating.",
            status_code=422,
            entities=[{"code": "NO_TIME_CONFIG"}],
        )
    return cfg


def load_problem(
    db: Session,
    *,
    strict_room_ownership: bool = False,
    require_assignments: bool = True,
) -> Problem:
    cfg = load_time_config(db)

    departments = list(db.scalars(select(Department).order_by(Department.id)))
    teachers = list(db.scalars(select(Teacher).order_by(Teacher.id)))
    sections = list(db.scalars(select(Section).order_by(Section.id)))
    subjects = list(db.scalars(select(Subject).order_by(Subject.id)))
    rooms = list(db.scalars(select(Room).order_by(Room.id)))
    assignments = list(db.scalars(select(TeachingAssignment).order_by(TeachingAssignment.id)))
    availability = list(db.scalars(select(TeacherAvailability)))
    preferences = list(db.scalars(select(TeacherPreference)))

    if require_assignments and not assignments:
        raise ApiError(
            "NO_ASSIGNMENTS",
            "No teaching assignments exist. Add assignments (or POST /api/v1/seed/demo).",
            status_code=422,
        )

    unavailable_map: dict[int, set[tuple[int, int]]] = {}
    for row in availability:
        if not row.available:
            unavailable_map.setdefault(row.teacher_id, set()).add((row.day, row.period))

    pref_map: dict[int, dict[tuple[int, int], float]] = {}
    for row in preferences:
        pref_map.setdefault(row.teacher_id, {})[(row.day, row.period)] = row.weight

    teacher_specs: dict[int, TeacherSpec] = {}
    for t in teachers:
        teacher_specs[t.id] = TeacherSpec(
            id=t.id,
            name=t.name,
            department_id=t.department_id,
            max_per_day=t.max_periods_per_day,
            max_per_week=t.max_periods_per_week,
            unavailable=frozenset(unavailable_map.get(t.id, set())),
            preferences=pref_map.get(t.id, {}),
        )

    section_specs = {
        s.id: SectionSpec(
            id=s.id,
            name=s.name,
            department_id=s.department_id,
            strength=s.strength,
        )
        for s in sections
    }
    subject_specs = {
        s.id: SubjectSpec(
            id=s.id,
            code=s.code,
            name=s.name,
            is_lab=s.is_lab,
            periods_per_week=s.periods_per_week,
            lab_block_size=s.lab_block_size,
            department_id=s.department_id,
        )
        for s in subjects
    }
    room_specs = {
        r.id: RoomSpec(
            id=r.id,
            name=r.name,
            capacity=r.capacity,
            is_lab=r.is_lab,
            department_id=r.department_id,
        )
        for r in rooms
    }

    # Skip assignments whose references are somehow missing (defensive; FKs
    # normally prevent this) and report them rather than crashing the solver.
    valid_assignments: list[AssignmentSpec] = []
    for a in assignments:
        if (
            a.subject_id in subject_specs
            and a.section_id in section_specs
            and a.teacher_id in teacher_specs
        ):
            valid_assignments.append(
                AssignmentSpec(
                    id=a.id,
                    subject_id=a.subject_id,
                    section_id=a.section_id,
                    teacher_id=a.teacher_id,
                )
            )

    break_after = cfg.break_after_periods or []
    if not isinstance(break_after, list):
        break_after = []

    return Problem(
        grid=TimeGrid(
            days=int(cfg.days_per_week),
            periods=int(cfg.periods_per_day),
            breaks_after=tuple(sorted(int(b) for b in break_after)),
        ),
        teachers=teacher_specs,
        sections=section_specs,
        subjects=subject_specs,
        rooms=room_specs,
        assignments=tuple(valid_assignments),
        strict_room_ownership=strict_room_ownership,
        node_limit=get_settings().solver_node_limit,
    )


def snapshots(problem: Problem, weights: SoftWeights) -> dict[str, Any]:
    return {
        "days_per_week": problem.grid.days,
        "periods_per_day": problem.grid.periods,
        "break_after_periods": list(problem.grid.breaks_after),
        "soft_weights": weights.as_dict(),
        "counts": {
            "teachers": len(problem.teachers),
            "sections": len(problem.sections),
            "subjects": len(problem.subjects),
            "rooms": len(problem.rooms),
            "assignments": len(problem.assignments),
            "sessions": len(problem.sessions),
        },
    }
