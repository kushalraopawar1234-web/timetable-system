"""Application settings, loaded from environment variables only (no secrets in code)."""

from __future__ import annotations

from functools import lru_cache
from urllib.parse import urlparse

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Automated Timetable & Classroom Allocation System"
    environment: str = "development"

    database_url: str = ""
    migration_database_url: str = ""
    test_database_url: str = ""

    jwt_secret: str = "dev-only-not-for-production"
    jwt_expires_min: int = 480
    jwt_algorithm: str = "HS256"
    require_auth: bool = False
    demo_admin_email: str = "admin@example.edu"
    demo_admin_password: str = "admin12345"

    cors_origins: str = ""
    solver_timeout_s: float = 30.0
    solver_node_limit: int = 200_000

    # Free-tier friendly defaults. Overridable per request.
    pool_size: int = 3
    soft_weights: dict[str, float] = Field(
        default_factory=lambda: {
            "consecutive": 1.0,
            "preference": 1.0,
            "balance": 0.5,
            "idle_gap": 0.5,
            "same_subject_same_day": 1.0,
        }
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}


@lru_cache
def get_settings() -> Settings:
    return Settings()


def _describe(url: str) -> str:
    try:
        p = urlparse(url)
        return f"scheme={p.scheme} host={p.hostname} port={p.port}"
    except Exception:  # pragma: no cover - defensive
        return "<unparseable>"


def validate_database_url(url: str) -> str:
    """Fail fast with an actionable message instead of a 20-line driver traceback."""
    if not url or not url.strip():
        raise RuntimeError(
            "DATABASE_URL is not set. Set it to your Supabase Supavisor pooler URL, e.g. "
            "postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require"
        )
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme.startswith("sqlite"):
        raise RuntimeError(
            "SQLite is not supported. This project requires hosted Supabase PostgreSQL."
        )
    if parsed.scheme not in {"postgres", "postgresql", "postgresql+psycopg"}:
        raise RuntimeError(
            f"DATABASE_URL must be a PostgreSQL URL, got {_describe(url)}. "
            "SQLite/local databases are intentionally not supported."
        )
    host = (parsed.hostname or "").lower()
    if host in {"localhost", "127.0.0.1", "::1", "host.docker.internal", "0.0.0.0"}:
        raise RuntimeError(
            f"DATABASE_URL points at a local database ({host}). Use the hosted Supabase "
            "pooler URL instead; no local DB is supported, not even for dev."
        )
    if "supabase.co" in host and "pooler" not in host:
        raise RuntimeError(
            "DATABASE_URL uses the direct Supabase host, which is IPv6-only and does not work "
            "on Render. Copy the 'Connection pooling' string from Supabase (host contains "
            "'pooler.supabase.com'). Use port 6543 for the app and 5432 for migrations."
        )
    if "pooler.supabase.com" in host and "sslmode=" not in url:
        raise RuntimeError("Supabase pooler URLs must include ?sslmode=require")
    return url


def normalize_database_url(url: str) -> str:
    """Return a SQLAlchemy URL that uses psycopg 3."""
    url = validate_database_url(url)
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url
