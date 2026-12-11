"""Pydantic v2 request/response models. Every write endpoint validates here."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --------------------------------------------------------------------------- CRUD
class DepartmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    code: Optional[str] = Field(default=None, max_length=20)


class DepartmentRead(ORMModel):
    id: int
    name: str
    code: Optional[str] = None


class TeacherIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    email: Optional[str] = Field(default=None, max_length=200)
    department_id: int
    max_periods_per_day: int = Field(default=6, ge=1, le=12)
    max_periods_per_week: int = Field(default=30, ge=1, le=60)


class TeacherRead(ORMModel):
    id: int
    name: str
    email: Optional[str] = None
    department_id: int
    max_periods_per_day: int
    max_periods_per_week: int


class TeacherAvailabilityIn(BaseModel):
    teacher_id: int
    day: int = Field(ge=1, le=7)
    period: int = Field(ge=1, le=12)
    available: bool = True


class TeacherAvailabilityRead(ORMModel):
    id: int
    teacher_id: int
    day: int
    period: int
    available: bool


class TeacherPreferenceIn(BaseModel):
    teacher_id: int
    day: int = Field(ge=1, le=7)
    period: int = Field(ge=1, le=12)
    weight: float = Field(default=1.0, ge=0, le=100)


class TeacherPreferenceRead(ORMModel):
    id: int
    teacher_id: int
    day: int
    period: int
    weight: float


class SectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    department_id: int
    semester: int = Field(default=1, ge=1, le=12)
    strength: int = Field(default=60, ge=1, le=2000)


class SectionRead(ORMModel):
    id: int
    name: str
    department_id: int
    semester: int
    strength: int


class SubjectIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    department_id: int
    is_lab: bool = False
    periods_per_week: int = Field(ge=1, le=40)
    lab_block_size: int = Field(default=2, ge=1, le=6)

    @model_validator(mode="after")
    def _lab_divisible(self) -> "SubjectIn":
        if self.is_lab and self.periods_per_week % self.lab_block_size != 0:
            raise ValueError(
                f"lab periods_per_week ({self.periods_per_week}) must be a multiple of "
                f"lab_block_size ({self.lab_block_size})"
            )
        return self


class SubjectRead(ORMModel):
    id: int
    code: str
    name: str
    department_id: int
    is_lab: bool
    periods_per_week: int
    lab_block_size: int


class AssignmentIn(BaseModel):
    subject_id: int
    section_id: int
    teacher_id: int


class AssignmentRead(ORMModel):
    id: int
    subject_id: int
    section_id: int
    teacher_id: int


class RoomIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    capacity: int = Field(ge=1, le=5000)
    is_lab: bool = False
    department_id: Optional[int] = None


class RoomRead(ORMModel):
    id: int
    name: str
    capacity: int
    is_lab: bool
    department_id: Optional[int] = None


class TimeConfigIn(BaseModel):
    days_per_week: int = Field(default=5, ge=1, le=7)
    periods_per_day: int = Field(default=8, ge=1, le=12)
    break_after_periods: list[int] = Field(default_factory=list)

    @field_validator("break_after_periods")
    @classmethod
    def _valid_breaks(cls, v: list[int]) -> list[int]:
        if any(b < 1 for b in v):
            raise ValueError("break_after_periods must be positive")
        return sorted(set(v))


class TimeConfigRead(ORMModel):
    days_per_week: int
    periods_per_day: int
    break_after_periods: list[int]


class SoftWeights(BaseModel):
    consecutive: float = Field(default=1.0, ge=0)
    preference: float = Field(default=1.0, ge=0)
    balance: float = Field(default=0.5, ge=0)
    idle_gap: float = Field(default=0.5, ge=0)
    same_subject_same_day: float = Field(default=1.0, ge=0)


class SettingsRead(BaseModel):
    soft_weights: SoftWeights


# --------------------------------------------------------------------------- solver
class Reason(BaseModel):
    code: str
    message: str
    entities: list[dict[str, Any]] = Field(default_factory=list)


class ValidationResponse(BaseModel):
    ok: bool
    reasons: list[Reason] = Field(default_factory=list)
    stats: dict[str, Any] = Field(default_factory=dict)


SolverName = Literal["backtracking", "ga", "ortools"]


class GenerateRequest(BaseModel):
    solver: SolverName = "backtracking"
    seed: int = Field(default=0, ge=0, le=2**31 - 1)
    timeout_s: Optional[float] = Field(default=None, gt=0, le=300)
    name: Optional[str] = Field(default=None, max_length=200)
    optimize: bool = True
    optimize_budget_s: float = Field(default=3.0, ge=0, le=60)
    run_in_background: bool = False
    reset_demo: bool = False


class OptimizeRequest(BaseModel):
    time_budget_s: float = Field(default=5.0, gt=0, le=120)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)


class AbsenceRequest(BaseModel):
    teacher_id: int
    day_from: date
    day_to: date
    reason: Optional[str] = Field(default=None, max_length=500)
    dry_run: bool = False

    @model_validator(mode="after")
    def _order(self) -> "AbsenceRequest":
        if self.day_to < self.day_from:
            raise ValueError("day_to must be on or after day_from")
        return self


class BenchmarkSize(BaseModel):
    departments: int = Field(ge=1, le=6)
    sections: int = Field(ge=2, le=40)


class BenchmarkRequest(BaseModel):
    sizes: list[BenchmarkSize] = Field(
        default_factory=lambda: [BenchmarkSize(departments=1, sections=2)]
    )
    solvers: list[SolverName] = Field(default_factory=lambda: ["backtracking", "ga"])
    timeout_s: float = Field(default=15.0, gt=0, le=120)
    seed: int = 7


# --------------------------------------------------------------------------- read models
class EntryRead(BaseModel):
    id: int
    assignment_id: int
    teacher_id: int
    teacher_name: str
    section_id: int
    section_name: str
    subject_id: int
    subject_code: str
    subject_name: str
    is_lab: bool
    room_id: int
    room_name: str
    day: int
    period: int
    block_id: Optional[str] = None
    block_index: Optional[int] = None
    block_size: int = 1


class TimetableSummary(ORMModel):
    id: int
    name: str
    created_at: datetime
    status: str
    solver_used: str
    gen_time_ms: int
    hard_violations: int
    soft_score: float
    seed: int


class TimetableDetail(TimetableSummary):
    config_snapshot: dict[str, Any] = Field(default_factory=dict)
    notes: Optional[str] = None
    entry_count: int = 0


class TimetableView(BaseModel):
    timetable: TimetableSummary
    mode: Literal["section", "teacher", "room"]
    entity_id: int
    days_per_week: int
    periods_per_day: int
    break_after_periods: list[int]
    grid: list[list[Optional[EntryRead]]]
    subjects: list[dict[str, Any]] = Field(default_factory=list)
    conflicts: list[dict[str, Any]] = Field(default_factory=list)


class JobRead(BaseModel):
    id: str
    kind: str
    status: str
    timetable_id: Optional[int] = None
    result: Optional[dict[str, Any]] = None
    error: Optional[dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime


class DiffEntry(BaseModel):
    assignment_id: int
    subject_id: int
    subject_code: str
    section_id: int
    section_name: str
    teacher_id: int
    teacher_name: str
    day: int
    period: int
    room_id: int
    room_name: str
    block_id: Optional[str] = None


class AbsenceDiff(BaseModel):
    removed: list[DiffEntry]
    added: list[DiffEntry]
    unresolved: list[dict[str, Any]]
    substituted: list[dict[str, Any]]
    reason: Optional[str] = None


class AbsenceResponse(BaseModel):
    ok: bool
    dry_run: bool
    timetable_id: int
    diff: AbsenceDiff
    hard_violations: int
    soft_score_before: float
    soft_score_after: float


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    name: str
    email: str


class UserIn(BaseModel):
    email: str
    name: str
    password: str = Field(min_length=8, max_length=200)
    role: Literal["admin", "hod", "teacher"] = "teacher"
    department_id: Optional[int] = None


class UserRead(ORMModel):
    id: int
    email: str
    name: str
    role: str
    department_id: Optional[int] = None
    is_active: bool
