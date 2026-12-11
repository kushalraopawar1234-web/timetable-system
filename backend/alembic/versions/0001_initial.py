"""initial schema: departments, teachers, sections, subjects, assignments,
rooms, time config, timetables, entries, absences, jobs, settings, users.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "departments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=160), nullable=False, unique=True),
        sa.Column("code", sa.String(length=20), nullable=True, unique=True),
    )

    op.create_table(
        "teachers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("email", sa.String(length=200), nullable=True, unique=True),
        sa.Column(
            "department_id",
            sa.Integer(),
            sa.ForeignKey("departments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("max_periods_per_day", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("max_periods_per_week", sa.Integer(), nullable=False, server_default="30"),
        sa.CheckConstraint("max_periods_per_day > 0", name="ck_teacher_max_day"),
        sa.CheckConstraint("max_periods_per_week > 0", name="ck_teacher_max_week"),
    )
    op.create_index("ix_teachers_department_id", "teachers", ["department_id"])

    op.create_table(
        "teacher_availability",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "teacher_id",
            sa.Integer(),
            sa.ForeignKey("teachers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("day", sa.Integer(), nullable=False),
        sa.Column("period", sa.Integer(), nullable=False),
        sa.Column("available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("teacher_id", "day", "period", name="uq_availability_slot"),
        sa.CheckConstraint("day >= 1", name="ck_availability_day"),
        sa.CheckConstraint("period >= 1", name="ck_availability_period"),
    )
    op.create_index("ix_teacher_availability_teacher_id", "teacher_availability", ["teacher_id"])

    op.create_table(
        "teacher_preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "teacher_id",
            sa.Integer(),
            sa.ForeignKey("teachers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("day", sa.Integer(), nullable=False),
        sa.Column("period", sa.Integer(), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False, server_default="1"),
        sa.UniqueConstraint("teacher_id", "day", "period", name="uq_preference_slot"),
        sa.CheckConstraint("weight >= 0", name="ck_preference_weight"),
    )
    op.create_index("ix_teacher_preferences_teacher_id", "teacher_preferences", ["teacher_id"])

    op.create_table(
        "sections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False, unique=True),
        sa.Column(
            "department_id",
            sa.Integer(),
            sa.ForeignKey("departments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("semester", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("strength", sa.Integer(), nullable=False, server_default="60"),
        sa.CheckConstraint("strength > 0", name="ck_section_strength"),
        sa.CheckConstraint("semester between 1 and 12", name="ck_section_semester"),
    )
    op.create_index("ix_sections_department_id", "sections", ["department_id"])

    op.create_table(
        "subjects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=40), nullable=False, unique=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column(
            "department_id",
            sa.Integer(),
            sa.ForeignKey("departments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("is_lab", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("periods_per_week", sa.Integer(), nullable=False),
        sa.Column("lab_block_size", sa.Integer(), nullable=False, server_default="2"),
        sa.CheckConstraint("periods_per_week > 0", name="ck_subject_ppw"),
        sa.CheckConstraint("lab_block_size >= 1", name="ck_subject_block"),
        sa.CheckConstraint(
            "NOT is_lab OR periods_per_week % lab_block_size = 0",
            name="ck_subject_lab_divisible",
        ),
    )
    op.create_index("ix_subjects_department_id", "subjects", ["department_id"])

    op.create_table(
        "rooms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False, unique=True),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("is_lab", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "department_id",
            sa.Integer(),
            sa.ForeignKey("departments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.CheckConstraint("capacity > 0", name="ck_room_capacity"),
    )
    op.create_index("ix_rooms_department_id", "rooms", ["department_id"])

    op.create_table(
        "teaching_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "subject_id",
            sa.Integer(),
            sa.ForeignKey("subjects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "section_id",
            sa.Integer(),
            sa.ForeignKey("sections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "teacher_id",
            sa.Integer(),
            sa.ForeignKey("teachers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.UniqueConstraint("subject_id", "section_id", name="uq_assignment_subject_section"),
    )
    op.create_index("ix_teaching_assignments_subject_id", "teaching_assignments", ["subject_id"])
    op.create_index("ix_teaching_assignments_section_id", "teaching_assignments", ["section_id"])
    op.create_index("ix_teaching_assignments_teacher_id", "teaching_assignments", ["teacher_id"])

    op.create_table(
        "time_config",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("days_per_week", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("periods_per_day", sa.Integer(), nullable=False, server_default="8"),
        sa.Column(
            "break_after_periods",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.CheckConstraint("days_per_week between 1 and 7", name="ck_time_days"),
        sa.CheckConstraint("periods_per_day between 1 and 12", name="ck_time_periods"),
    )

    op.create_table(
        "timetables",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="ready"),
        sa.Column("solver_used", sa.String(length=30), nullable=False, server_default="backtracking"),
        sa.Column("gen_time_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hard_violations", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("soft_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("seed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "config_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("notes", sa.Text(), nullable=True),
    )
    op.create_index("ix_timetables_created_at", "timetables", ["created_at"])

    op.create_table(
        "timetable_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "timetable_id",
            sa.Integer(),
            sa.ForeignKey("timetables.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "assignment_id",
            sa.Integer(),
            sa.ForeignKey("teaching_assignments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "teacher_id",
            sa.Integer(),
            sa.ForeignKey("teachers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "section_id",
            sa.Integer(),
            sa.ForeignKey("sections.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "subject_id",
            sa.Integer(),
            sa.ForeignKey("subjects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "room_id",
            sa.Integer(),
            sa.ForeignKey("rooms.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("day", sa.Integer(), nullable=False),
        sa.Column("period", sa.Integer(), nullable=False),
        sa.Column("block_id", sa.String(length=36), nullable=True),
        sa.Column("block_index", sa.Integer(), nullable=True),
        sa.Column("block_size", sa.Integer(), nullable=False, server_default="1"),
        sa.UniqueConstraint("timetable_id", "room_id", "day", "period", name="uq_entry_room_slot"),
        sa.UniqueConstraint(
            "timetable_id", "teacher_id", "day", "period", name="uq_entry_teacher_slot"
        ),
        sa.UniqueConstraint(
            "timetable_id", "section_id", "day", "period", name="uq_entry_section_slot"
        ),
        sa.CheckConstraint("day >= 1", name="ck_entry_day"),
        sa.CheckConstraint("period >= 1", name="ck_entry_period"),
    )
    op.create_index("ix_timetable_entries_timetable_id", "timetable_entries", ["timetable_id"])
    op.create_index("ix_timetable_entries_assignment_id", "timetable_entries", ["assignment_id"])
    op.create_index("ix_timetable_entries_teacher_id", "timetable_entries", ["teacher_id"])
    op.create_index("ix_timetable_entries_section_id", "timetable_entries", ["section_id"])
    op.create_index("ix_timetable_entries_subject_id", "timetable_entries", ["subject_id"])
    op.create_index("ix_timetable_entries_room_id", "timetable_entries", ["room_id"])
    op.create_index("ix_timetable_entries_block_id", "timetable_entries", ["block_id"])
    op.create_index("ix_entries_tt_day_period", "timetable_entries", ["timetable_id", "day", "period"])

    op.create_table(
        "absences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "teacher_id",
            sa.Integer(),
            sa.ForeignKey("teachers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("day_from", sa.Date(), nullable=False),
        sa.Column("day_to", sa.Date(), nullable=False),
        sa.Column(
            "timetable_id",
            sa.Integer(),
            sa.ForeignKey("timetables.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("day_to >= day_from", name="ck_absence_range"),
    )
    op.create_index("ix_absences_teacher_id", "absences", ["teacher_id"])
    op.create_index("ix_absences_timetable_id", "absences", ["timetable_id"])

    op.create_table(
        "solver_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("kind", sa.String(length=30), nullable=False, server_default="generate"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column(
            "timetable_id",
            sa.Integer(),
            sa.ForeignKey("timetables.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "params",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )

    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(length=60), primary_key=True),
        sa.Column(
            "value",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=200), nullable=False, unique=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False, server_default="teacher"),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "department_id",
            sa.Integer(),
            sa.ForeignKey("departments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("role in ('admin','hod','teacher')", name="ck_user_role"),
    )


def downgrade() -> None:
    op.drop_table("users")
    op.drop_table("app_settings")
    op.drop_table("solver_jobs")
    op.drop_table("absences")
    op.drop_table("timetable_entries")
    op.drop_table("timetables")
    op.drop_table("time_config")
    op.drop_table("teaching_assignments")
    op.drop_table("rooms")
    op.drop_table("subjects")
    op.drop_table("sections")
    op.drop_table("teacher_preferences")
    op.drop_table("teacher_availability")
    op.drop_table("teachers")
    op.drop_table("departments")
