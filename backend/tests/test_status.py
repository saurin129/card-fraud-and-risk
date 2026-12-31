import pytest
from fastapi.testclient import TestClient

from fraud_app.api import main
from fraud_app.config import Settings


@pytest.fixture
def outage(monkeypatch):
    settings = Settings(
        database_url="postgresql://user:secret-value@127.0.0.1:1/none",
        cache_url="redis://127.0.0.1:1/0",
        allowed_origins=["https://example.com"],
        sign_in="local",
    )
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    with TestClient(main.app, cookies={"session": "anything"}) as client:
        yield client


def test_status_is_ok_when_everything_is_ready(browser):
    response = browser().get("/api/status")
    assert response.status_code == 200
    assert response.json() == {"database": True, "cache": True}
    assert response.headers["cache-control"] == "no-store"


def test_an_outage_is_reported_without_details(outage):
    response = outage.get("/api/status")
    assert response.status_code == 503
    assert response.json() == {"database": False, "cache": False}
    response = outage.get("/api/me")
    assert response.status_code == 503
    assert "secret-value" not in response.text and "127.0.0.1" not in response.text


def test_healthz_stays_ok_when_database_and_cache_are_down(outage):
    assert outage.get("/healthz").status_code == 200
