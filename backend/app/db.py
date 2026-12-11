"""SQLAlchemy engine/session wiring tuned for Supabase Supavisor.

Supavisor transaction mode (port 6543) multiplexes many clients onto a few
server connections, which breaks server-side prepared statements. We disable
psycopg's prepared statement cache (prepare_threshold=None), keep the client
pool small (free tier), recycle stale connections and pre-ping.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings, normalize_database_url

_engine = None
_SessionLocal: sessionmaker[Session] | None = None


def _connect_args(url: str) -> dict:
    args: dict = {"prepare_threshold": None}
    if "sslmode=" not in url:
        args["sslmode"] = "require"
    return args


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        url = normalize_database_url(settings.database_url)
        _engine = create_engine(
            url,
            pool_size=settings.pool_size,
            max_overflow=2,
            pool_pre_ping=True,
            pool_recycle=300,
            pool_timeout=15,
            connect_args=_connect_args(url),
            future=True,
        )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), expire_on_commit=False, autoflush=False)
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    db = get_session_factory()()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    db = get_session_factory()()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_database() -> tuple[bool, str]:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("select 1"))
        return True, "ok"
    except Exception as exc:  # pragma: no cover - depends on network
        return False, str(exc).splitlines()[0][:300]
