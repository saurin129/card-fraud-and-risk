import pytest
from fastapi.testclient import TestClient

from fraud_app.api import main
from fraud_app.config import get_settings

client = TestClient(main.app)


@pytest.fixture
def nothing_running(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret-value@127.0.0.1:1/none")
    monkeypatch.setenv("CACHE_URL", "redis://127.0.0.1:1/0")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_status_is_ok_when_everything_is_ready(monkeypatch):
    monkeypatch.setattr(main, "database_ready", lambda: True)
    monkeypatch.setattr(main, "cache_ready", lambda: True)

    response = client.get("/api/status")

    assert response.status_code == 200
    assert response.json() == {"database": True, "cache": True}
    assert response.headers["cache-control"] == "no-store"


def test_status_reports_outage_without_leaking_details(nothing_running):
    response = client.get("/api/status")

    assert response.status_code == 503
    assert response.json() == {"database": False, "cache": False}


def test_healthz_stays_ok_when_database_and_cache_are_down(nothing_running):
    assert client.get("/healthz").status_code == 200
