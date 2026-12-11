from __future__ import annotations

import pytest

from app.config import normalize_database_url, validate_database_url


def test_rejects_missing_url():
    with pytest.raises(RuntimeError, match="DATABASE_URL is not set"):
        validate_database_url("")


def test_rejects_sqlite():
    with pytest.raises(RuntimeError, match="SQLite"):
        validate_database_url("sqlite:///./test.db")


def test_rejects_localhost():
    with pytest.raises(RuntimeError, match="local database"):
        validate_database_url("postgresql://u:p@localhost:5432/db")


def test_rejects_direct_supabase_host():
    with pytest.raises(RuntimeError, match="IPv6"):
        validate_database_url("postgresql://u:p@db.abcdefg.supabase.co:5432/postgres")


def test_normalizes_psycopg_pooler_url():
    url = normalize_database_url(
        "postgresql://postgres.ref:pw@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require"
    )
    assert url.startswith("postgresql+psycopg://")
    assert ":6543" in url


def test_metadata_and_migration_are_consistent():
    from app.models import Base

    expected = {
        "departments",
        "teachers",
        "teacher_availability",
        "teacher_preferences",
        "sections",
        "subjects",
        "teaching_assignments",
        "rooms",
        "time_config",
        "timetables",
        "timetable_entries",
        "absences",
        "solver_jobs",
        "app_settings",
        "users",
    }
    assert set(Base.metadata.tables) == expected
    url = "postgresql+psycopg://u:p@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require"
    normalized = normalize_database_url(url)
    assert normalized == url


def test_excel_template_structure():
    from io import BytesIO

    from openpyxl import load_workbook

    from app.services.excel_import import COLUMNS, build_template_workbook

    wb = load_workbook(BytesIO(build_template_workbook()))
    for sheet in COLUMNS:
        assert sheet in wb.sheetnames
    assert wb["Teachers"]["A1"].value == "name"
    assert wb["TimeConfig"]["A1"].value == "days_per_week"
