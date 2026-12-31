import os
from datetime import date

import psycopg
import pytest

from fraud_app.db.migrate import migrate
from fraud_app.seed.__main__ import seed

DAY = date(2027, 1, 15)


@pytest.fixture(scope="session")
def urls() -> tuple[str, str]:
    """Owner and app addresses of a throwaway database. Its contents are deleted."""
    owner, app = os.environ.get("TEST_OWNER_DATABASE_URL"), os.environ.get("TEST_DATABASE_URL")
    if not owner or not app:
        pytest.fail("Database tests need a test database. Run them with: make test")
    if not psycopg.conninfo.conninfo_to_dict(owner)["dbname"].endswith("_test"):
        pytest.fail("Refusing to clear a database whose name does not end in _test")
    with psycopg.connect(owner) as connection:
        connection.execute("DROP SCHEMA public CASCADE")
        connection.execute("CREATE SCHEMA public")
    return owner, app


@pytest.fixture(scope="session")
def seeded(urls) -> dict[str, int]:
    """Migrated and filled with the mock people. Returns username to id."""
    assert migrate(*urls) == ["001_core.sql"]
    assert seed(*urls, DAY)
    with psycopg.connect(urls[0]) as connection:
        return dict(connection.execute("SELECT username, id FROM users").fetchall())
