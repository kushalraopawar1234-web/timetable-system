from __future__ import annotations

import os

import pytest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
if TEST_DATABASE_URL:
    # The whole app must run against hosted Postgres. Point the app at the test
    # project/schema so nothing ever touches a local database.
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL

requires_db = pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to a hosted Supabase Postgres project to run DB-backed tests.",
)


@pytest.fixture(scope="session")
def db_engine():
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL not set")
    from sqlalchemy import create_engine

    from app.config import normalize_database_url
    from app.models import Base

    engine = create_engine(
        normalize_database_url(TEST_DATABASE_URL),
        pool_pre_ping=True,
        connect_args={"prepare_threshold": None},
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine):
    from sqlalchemy.orm import Session

    from app.db import get_db
    from app.main import app

    connection = db_engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )

    def override():
        yield session

    app.dependency_overrides[get_db] = override
    try:
        yield session
    finally:
        app.dependency_overrides.clear()
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(db_session):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def seeded_client(client):
    response = client.post("/api/v1/seed/demo")
    assert response.status_code == 200, response.text
    return client
