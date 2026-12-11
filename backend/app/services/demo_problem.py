"""In-memory version of the demo dataset.

Used by the benchmark, the property tests and ``scripts/benchmark.py`` so the
solver can be evaluated without a database. The ORM seed in ``demo_data.py``
uses exactly the same numbers.
"""

from __future__ import annotations

from .demo_data import DEPARTMENT_NAMES, DEMO_ROOMS, DEMO_SECTIONS, DEMO_SUBJECTS, DEMO_TEACHERS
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


def build_demo_problem(weights: SoftWeights | None = None) -> Problem:
    dept_ids = {code: i + 1 for i, code in enumerate(DEPARTMENT_NAMES)}

    teachers: dict[int, TeacherSpec] = {}
    by_dept: dict[str, list[int]] = {"CSE": [], "ECE": []}
    teacher_id = 1
    for code, people in DEMO_TEACHERS.items():
        for index, (name, _email) in enumerate(people):
            unavailable = frozenset({((index % 5) + 1, 7 + (index % 2))})
            preferences = {
                ((index + offset) % 5 + 1, period): 1.0
                for offset, period in enumerate((1, 2, 3, 5, 6))
            }
            teachers[teacher_id] = TeacherSpec(
                id=teacher_id,
                name=name,
                department_id=dept_ids[code],
                max_per_day=6,
                max_per_week=24,
                unavailable=unavailable,
                preferences=preferences,
            )
            by_dept[code].append(teacher_id)
            teacher_id += 1

    rooms: dict[int, RoomSpec] = {}
    for index, (name, capacity, is_lab, dept_code) in enumerate(DEMO_ROOMS, start=1):
        rooms[index] = RoomSpec(
            id=index,
            name=name,
            capacity=capacity,
            is_lab=is_lab,
            department_id=dept_ids[dept_code] if dept_code else None,
        )

    subjects: dict[int, SubjectSpec] = {}
    subject_by_code: dict[str, int] = {}
    subject_id = 1
    for code, rows in DEMO_SUBJECTS.items():
        for subject_code, name, is_lab, ppw, block in rows:
            subjects[subject_id] = SubjectSpec(
                id=subject_id,
                code=subject_code,
                name=name,
                is_lab=is_lab,
                periods_per_week=ppw,
                lab_block_size=block,
                department_id=dept_ids[code],
            )
            subject_by_code[subject_code] = subject_id
            subject_id += 1

    sections: dict[int, SectionSpec] = {}
    section_rows: list[tuple[int, str, int, list[str]]] = []
    for index, (name, dept_code, semester, strength, codes) in enumerate(
        DEMO_SECTIONS, start=1
    ):
        sections[index] = SectionSpec(
            id=index, name=name, department_id=dept_ids[dept_code], strength=strength
        )
        section_rows.append((index, dept_code, semester, codes))

    loads = {tid: 0 for tid in teachers}
    cursor = {"CSE": 0, "ECE": 0}
    assignments: list[AssignmentSpec] = []
    assignment_id = 1
    for section_id, dept_code, _semester, codes in section_rows:
        pool = by_dept[dept_code]
        for code in codes:
            subject = subjects[subject_by_code[code]]
            ordered = sorted(
                pool,
                key=lambda t: (
                    loads[t],
                    (pool.index(t) - cursor[dept_code]) % len(pool),
                ),
            )
            teacher_id2 = ordered[0]
            loads[teacher_id2] += subject.periods_per_week
            cursor[dept_code] = (cursor[dept_code] + 1) % len(pool)
            assignments.append(
                AssignmentSpec(
                    id=assignment_id,
                    subject_id=subject_by_code[code],
                    section_id=section_id,
                    teacher_id=teacher_id2,
                )
            )
            assignment_id += 1

    return Problem(
        grid=TimeGrid(days=5, periods=8, breaks_after=(4,)),
        teachers=teachers,
        sections=sections,
        subjects=subjects,
        rooms=rooms,
        assignments=tuple(assignments),
    )
