"""ORM models.

Design notes
------------
* ``timetable_entries`` denormalises ``teacher_id`` / ``section_id`` /
  ``subject_id`` so Postgres itself can reject double booking:
  unique(timetable, teacher, day, period), unique(timetable, section, day,
  period) and unique(timetable, room, day, period).
* A lab block is stored as ``lab_block_size`` consecutive entry rows that share
  a ``block_id``. Every entry still obeys the per-period unique constraints.
* All timestamps are timezone-aware (Supabase runs in UTC).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Department(Base):
    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    code: Mapped[Optional[str]] = mapped_column(String(20), unique=True)

    teachers: Mapped[list["Teacher"]] = relationship(back_populates="department")
    sections: Mapped[list["Section"]] = relationship(back_populates="department")


class Teacher(Base):
    __tablename__ = "teachers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(200), unique=True)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    max_periods_per_day: Mapped[int] = mapped_column(Integer, default=6, nullable=False)
    max_periods_per_week: Mapped[int] = mapped_column(Integer, default=30, nullable=False)

    department: Mapped[Department] = relationship(back_populates="teachers")
    availability: Mapped[list["TeacherAvailability"]] = relationship(
        back_populates="teacher", cascade="all, delete-orphan"
    )
    preferences: Mapped[list["TeacherPreference"]] = relationship(
        back_populates="teacher", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("max_periods_per_day > 0", name="ck_teacher_max_day"),
        CheckConstraint("max_periods_per_week > 0", name="ck_teacher_max_week"),
    )


class TeacherAvailability(Base):
    __tablename__ = "teacher_availability"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    day: Mapped[int] = mapped_column(Integer, nullable=False)
    period: Mapped[int] = mapped_column(Integer, nullable=False)
    available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    teacher: Mapped[Teacher] = relationship(back_populates="availability")

    __table_args__ = (
        UniqueConstraint("teacher_id", "day", "period", name="uq_availability_slot"),
        CheckConstraint("day >= 1", name="ck_availability_day"),
        CheckConstraint("period >= 1", name="ck_availability_period"),
    )


class TeacherPreference(Base):
    __tablename__ = "teacher_preferences"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    day: Mapped[int] = mapped_column(Integer, nullable=False)
    period: Mapped[int] = mapped_column(Integer, nullable=False)
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    teacher: Mapped[Teacher] = relationship(back_populates="preferences")

    __table_args__ = (
        UniqueConstraint("teacher_id", "day", "period", name="uq_preference_slot"),
        CheckConstraint("weight >= 0", name="ck_preference_weight"),
    )


class Section(Base):
    __tablename__ = "sections"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    semester: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    strength: Mapped[int] = mapped_column(Integer, default=60, nullable=False)

    department: Mapped[Department] = relationship(back_populates="sections")

    __table_args__ = (
        CheckConstraint("strength > 0", name="ck_section_strength"),
        CheckConstraint("semester between 1 and 12", name="ck_section_semester"),
    )


class Subject(Base):
    __tablename__ = "subjects"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    is_lab: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    periods_per_week: Mapped[int] = mapped_column(Integer, nullable=False)
    lab_block_size: Mapped[int] = mapped_column(Integer, default=2, nullable=False)

    __table_args__ = (
        CheckConstraint("periods_per_week > 0", name="ck_subject_ppw"),
        CheckConstraint("lab_block_size >= 1", name="ck_subject_block"),
        CheckConstraint(
            "NOT is_lab OR periods_per_week % lab_block_size = 0",
            name="ck_subject_lab_divisible",
        ),
    )


class TeachingAssignment(Base):
    __tablename__ = "teaching_assignments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    section_id: Mapped[int] = mapped_column(
        ForeignKey("sections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("teachers.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    subject: Mapped[Subject] = relationship()
    section: Mapped[Section] = relationship()
    teacher: Mapped[Teacher] = relationship()

    __table_args__ = (
        UniqueConstraint("subject_id", "section_id", name="uq_assignment_subject_section"),
    )


class Room(Base):
    __tablename__ = "rooms"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    is_lab: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    department_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True
    )

    __table_args__ = (CheckConstraint("capacity > 0", name="ck_room_capacity"),)


class TimeConfig(Base):
    __tablename__ = "time_config"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    days_per_week: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    periods_per_day: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    break_after_periods: Mapped[list[int]] = mapped_column(JSONB, default=list, nullable=False)

    __table_args__ = (
        CheckConstraint("days_per_week between 1 and 7", name="ck_time_days"),
        CheckConstraint("periods_per_day between 1 and 12", name="ck_time_periods"),
    )


class Timetable(Base):
    __tablename__ = "timetables"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    status: Mapped[str] = mapped_column(String(30), default="ready", nullable=False)
    solver_used: Mapped[str] = mapped_column(String(30), default="backtracking", nullable=False)
    gen_time_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    hard_violations: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    soft_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    config_snapshot: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text)

    entries: Mapped[list["TimetableEntry"]] = relationship(
        back_populates="timetable", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_timetables_created_at", "created_at"),)


class TimetableEntry(Base):
    __tablename__ = "timetable_entries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    timetable_id: Mapped[int] = mapped_column(
        ForeignKey("timetables.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assignment_id: Mapped[int] = mapped_column(
        ForeignKey("teaching_assignments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # denormalised for DB-level conflict prevention + fast read views
    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("teachers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    section_id: Mapped[int] = mapped_column(
        ForeignKey("sections.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    subject_id: Mapped[int] = mapped_column(
        ForeignKey("subjects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    room_id: Mapped[int] = mapped_column(
        ForeignKey("rooms.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    day: Mapped[int] = mapped_column(Integer, nullable=False)
    period: Mapped[int] = mapped_column(Integer, nullable=False)
    block_id: Mapped[Optional[str]] = mapped_column(String(36), index=True)
    block_index: Mapped[Optional[int]] = mapped_column(Integer)
    block_size: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    timetable: Mapped[Timetable] = relationship(back_populates="entries")
    assignment: Mapped[TeachingAssignment] = relationship()
    teacher: Mapped[Teacher] = relationship()
    section: Mapped[Section] = relationship()
    subject: Mapped[Subject] = relationship()
    room: Mapped[Room] = relationship()

    __table_args__ = (
        UniqueConstraint("timetable_id", "room_id", "day", "period", name="uq_entry_room_slot"),
        UniqueConstraint(
            "timetable_id", "teacher_id", "day", "period", name="uq_entry_teacher_slot"
        ),
        UniqueConstraint(
            "timetable_id", "section_id", "day", "period", name="uq_entry_section_slot"
        ),
        CheckConstraint("day >= 1", name="ck_entry_day"),
        CheckConstraint("period >= 1", name="ck_entry_period"),
        Index("ix_entries_tt_day_period", "timetable_id", "day", "period"),
    )


class Absence(Base):
    __tablename__ = "absences"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    day_from: Mapped[date] = mapped_column(Date, nullable=False)
    day_to: Mapped[date] = mapped_column(Date, nullable=False)
    timetable_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("timetables.id", ondelete="CASCADE"), nullable=True, index=True
    )
    reason: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (CheckConstraint("day_to >= day_from", name="ck_absence_range"),)


class SolverJob(TimestampMixin, Base):
    """Background generation job so HTTP requests never hit Render's timeout."""

    __tablename__ = "solver_jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    kind: Mapped[str] = mapped_column(String(30), default="generate", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    timetable_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("timetables.id", ondelete="SET NULL"), nullable=True
    )
    params: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    result: Mapped[Optional[dict]] = mapped_column(JSONB)
    error: Mapped[Optional[dict]] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)


class User(TimestampMixin, Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="teacher", nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    department_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("departments.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (
        CheckConstraint("role in ('admin','hod','teacher')", name="ck_user_role"),
    )
