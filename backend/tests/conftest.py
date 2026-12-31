import os
from datetime import date

import psycopg
import pytest
from fastapi.testclient import TestClient

from fraud_app.api import main
from fraud_app.config import Settings
from fraud_app.db.migrate import migrate
from fraud_app.seed.__main__ import add_local_accounts, seed

DAY = date(2026, 12, 1)  # in the past, because the API refuses future dates
PASSWORD = "a-test-password"  # noqa: S105
ORIGIN = "https://example.com"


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
    assert len(migrate(*urls)) == 2
    assert seed(*urls, DAY)
    add_local_accounts(urls[0], PASSWORD)
    with psycopg.connect(urls[0]) as connection:
        return dict(connection.execute("SELECT username, id FROM users").fetchall())


@pytest.fixture(scope="session")
def app_settings(urls):
    cache_url = os.environ.get("TEST_CACHE_URL")
    if not cache_url:
        pytest.fail("API tests need a test cache. Run them with: make test")
    return Settings(
        database_url=urls[1],
        cache_url=cache_url,
        allowed_origins=[ORIGIN],
        sign_in="local",
        demo_show_risk=False,
    )


@pytest.fixture
def services(app_settings, seeded, monkeypatch):
    monkeypatch.setattr(main, "get_settings", lambda: app_settings)
    with TestClient(main.app):
        main.app.state.services.cache.flushdb()
        yield main.app.state.services


@pytest.fixture
def browser(services):
    """Call browser() for a new visitor, or browser("maya.r") for one who has signed in."""

    def new(username: str | None = None, password: str = PASSWORD) -> TestClient:
        # https, because the session cookie is marked Secure.
        client = TestClient(main.app, base_url="https://testserver", headers={"Origin": ORIGIN})
        if username:
            body = {"username": username, "password": password}
            assert client.post("/api/auth/login", json=body).status_code == 200
        return client

    return new
