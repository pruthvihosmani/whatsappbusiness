"""Integration test rig: real Postgres, isolated test database.

Points DATABASE_URL at whatsapp_hub_test BEFORE any engine is created,
resets the lazy engine/settings caches, creates the schema, and truncates
every table between tests. Skips the whole package when Postgres is down.
"""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy.exc import OperationalError

import core.db as core_db
from app.aisensy import models as aisensy_models  # noqa: F401
from app.archive import models as archive_models  # noqa: F401
from app.verification import models as verification_models  # noqa: F401
from core.config import get_settings
from core.db import Base

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://whatsapp:whatsapp@localhost:5432/whatsapp_hub_test",
)


@pytest.fixture(scope="session", autouse=True)
def _test_db() -> Iterator[None]:
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL
    # Never inherit live-provider behavior or credentials from the developer
    # .env. Individual integration tests opt into explicit test values.
    os.environ["BOT_AUTOREPLY_ENABLED"] = "false"
    os.environ["META_ACCESS_TOKEN"] = ""
    os.environ["META_APP_SECRET"] = ""
    get_settings.cache_clear()
    core_db._engine = None
    core_db._session_factory = None
    try:
        engine = core_db.get_engine()
        with engine.connect():
            pass
    except OperationalError:
        pytest.skip(f"Postgres unavailable at {TEST_DATABASE_URL}")
    # drop first: create_all never ALTERs, so a schema that predates new
    # columns (e.g. webhook_events.signature_ok) would silently go stale
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _clean_tables(_test_db: None) -> Iterator[None]:
    yield
    engine = core_db.get_engine()
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
