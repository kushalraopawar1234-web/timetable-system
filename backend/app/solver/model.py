"""Solver domain model - deliberately independent of FastAPI/SQLAlchemy.

The web layer converts ORM rows into these frozen dataclasses. The solver and
checkers only ever see this module, which makes them unit-testable and keeps
the algorithm independent from the transport layer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from typing import Iterable, Mapping, Optional


@dataclass(frozen=True)
class RoomSpec:
    id: int
    name: str
    capacity: int
    is_lab: bool
    department_id: Optional[int] = None


@dataclass(frozen=True)
class TeacherSpec:
    id: int
    name: str
    department_id: int
    max_per_day: int = 6
    max_per_week: int = 30
    unavailable: frozenset[tuple[int, int]] = frozenset()
    preferences: Mapping[tuple[int, int], float] = field(default_factory=dict)

    @property
    def preferred_days(self) -> frozenset[int]:
        return frozenset(d for d, _ in self.preferences)


@dataclass(frozen=True)
class SectionSpec:
    id: int
    name: str
    department_id: int
    strength: int


@dataclass(frozen=True)
class SubjectSpec:
    id: int
    code: str
    name: str
    is_lab: bool
    periods_per_week: int
    lab_block_size: int = 2
    department_id: int = 0

    @property
    def unit_size(self) -> int:
        """A lab is solved as one block variable, theory as single periods."""
        return self.lab_block_size if self.is_lab else 1


@dataclass(frozen=True)
class AssignmentSpec:
    id: int
    subject_id: int
    section_id: int
    teacher_id: int


@dataclass(frozen=True)
class Session:
    """One decision variable: a single theory period or one lab block."""

    key: str
    assignment_id: int
    subject_id: int
    section_id: int
    teacher_id: int
    is_lab: bool
    block_size: int
    unit_index: int


@dataclass(frozen=True)
class Slot:
    day: int
    period: int  # start period
    room_id: int


@dataclass(frozen=True)
class Placement:
    session_key: str
    assignment_id: int
    subject_id: int
    section_id: int
    teacher_id: int
    room_id: int
    day: int
    period: int  # start period
    block_size: int
    is_lab: bool = False

    @property
    def periods(self) -> range:
        return range(self.period, self.period + self.block_size)

    @property
    def last_period(self) -> int:
        return self.period + self.block_size - 1

    def slot(self) -> Slot:
        return Slot(self.day, self.period, self.room_id)


@dataclass(frozen=True)
class TimeGrid:
    days: int = 5
    periods: int = 8
    breaks_after: tuple[int, ...] = ()

    def segments(self) -> list[tuple[int, int]]:
        """Contiguous period ranges. ``breaks_after=(4,)`` -> [(1,4),(5,8)]."""
        boundaries = sorted({b for b in self.breaks_after if 1 <= b < self.periods})
        segments: list[tuple[int, int]] = []
        start = 1
        for b in boundaries:
            segments.append((start, b))
            start = b + 1
        if start <= self.periods:
            segments.append((start, self.periods))
        return segments

    def valid_starts(self, block_size: int) -> list[int]:
        starts: list[int] = []
        for seg_start, seg_end in self.segments():
            for s in range(seg_start, seg_end - block_size + 2):
                starts.append(s)
        return starts

    def all_slots(self) -> list[tuple[int, int]]:
        return [(d, p) for d in range(1, self.days + 1) for p in range(1, self.periods + 1)]

    def in_bounds(self, day: int, period: int) -> bool:
        return 1 <= day <= self.days and 1 <= period <= self.periods


@dataclass
class Problem:
    grid: TimeGrid
    teachers: Mapping[int, TeacherSpec]
    sections: Mapping[int, SectionSpec]
    subjects: Mapping[int, SubjectSpec]
    rooms: Mapping[int, RoomSpec]
    assignments: tuple[AssignmentSpec, ...]
    strict_room_ownership: bool = False
    # Optional cap for the CSP node limit (kept here so callers can tune it).
    node_limit: int = 200_000

    # ---- derived data -----------------------------------------------------
    @cached_property
    def sessions(self) -> list[Session]:
        out: list[Session] = []
        for a in sorted(self.assignments, key=lambda x: x.id):
            subject = self.subjects[a.subject_id]
            unit = subject.unit_size
            units = subject.periods_per_week // unit
            for idx in range(units):
                out.append(
                    Session(
                        key=f"a{a.id}-u{idx}",
                        assignment_id=a.id,
                        subject_id=a.subject_id,
                        section_id=a.section_id,
                        teacher_id=a.teacher_id,
                        is_lab=subject.is_lab,
                        block_size=unit,
                        unit_index=idx,
                    )
                )
        return out

    @cached_property
    def sessions_by_key(self) -> dict[str, Session]:
        return {s.key: s for s in self.sessions}

    @cached_property
    def assignments_by_id(self) -> dict[int, AssignmentSpec]:
        return {a.id: a for a in self.assignments}

    def assignment_periods(self) -> dict[int, int]:
        """Total required periods per assignment (labs count their full block)."""
        out: dict[int, int] = {}
        for s in self.sessions:
            out[s.assignment_id] = out.get(s.assignment_id, 0) + s.block_size
        return out

    def compatible_rooms(self, session: Session) -> list[RoomSpec]:
        section = self.sections[session.section_id]
        rooms = []
        for room in self.rooms.values():
            if room.is_lab != session.is_lab:
                continue
            if room.capacity < section.strength:
                continue
            if self.strict_room_ownership and room.department_id not in (
                None,
                section.department_id,
            ):
                continue
            rooms.append(room)
        return sorted(rooms, key=lambda r: (r.capacity, r.id))

    def teacher_available(self, teacher_id: int, day: int, period: int) -> bool:
        return (day, period) not in self.teachers[teacher_id].unavailable

    def teacher_available_slots(self, teacher_id: int) -> int:
        return self.grid.days * self.grid.periods - len(self.teachers[teacher_id].unavailable)

    def teacher_required_periods(self) -> dict[int, int]:
        out: dict[int, int] = {}
        for a in self.assignments:
            ppt = self.subjects[a.subject_id].periods_per_week
            out[a.teacher_id] = out.get(a.teacher_id, 0) + ppt
        return out

    def section_required_periods(self) -> dict[int, int]:
        out: dict[int, int] = {}
        for a in self.assignments:
            ppt = self.subjects[a.subject_id].periods_per_week
            out[a.section_id] = out.get(a.section_id, 0) + ppt
        return out

    def lab_blocks_by_size(self) -> dict[int, int]:
        out: dict[int, int] = {}
        for s in self.sessions:
            if s.is_lab:
                out[s.block_size] = out.get(s.block_size, 0) + 1
        return out

    def theory_periods(self) -> int:
        return sum(
            self.subjects[a.subject_id].periods_per_week
            for a in self.assignments
            if not self.subjects[a.subject_id].is_lab
        )

    def teacher_conflicts_with(self, a: Session, b: Session) -> bool:
        return a.teacher_id == b.teacher_id or a.section_id == b.section_id

    @cached_property
    def static_domains(self) -> dict[str, list[Slot]]:
        """All statically legal (day, start, room) values per session."""
        out: dict[str, list[Slot]] = {}
        for session in self.sessions:
            rooms = self.compatible_rooms(session)
            starts = self.grid.valid_starts(session.block_size)
            values: list[Slot] = []
            for day in range(1, self.grid.days + 1):
                for start in starts:
                    if not all(
                        self.teacher_available(session.teacher_id, day, p)
                        for p in range(start, start + session.block_size)
                    ):
                        continue
                    for room in rooms:
                        values.append((day, start, room.id))
            out[session.key] = values
        return out


def ensure_iterable(values: Iterable[int]) -> list[int]:
    return list(values)
