import logging
import re
import time

import psycopg
import pytest
from conftest import ORIGIN, PASSWORD

from fraud_app.auth import sessions

HOME = {"country": "US", "city": "Denver", "currency": "USD"}


@pytest.fixture
def code_for(caplog):
    caplog.set_level(logging.WARNING, logger="uvicorn.error")

    def latest(username):
        return re.findall(rf"code for {re.escape(username)} is (\d{{6}})", caplog.text)[-1]

    return latest


@pytest.fixture
def new_person(browser, code_for, urls):
    """Sign up and confirm someone. They are removed again afterwards."""
    made = []

    def make(username, password="a-long-password"):  # noqa: S107
        visitor = browser()
        body = {"username": username, "email": "someone@example.com", "password": password}
        assert visitor.post("/api/auth/signup", json=body).status_code == 201
        made.append(username.lower())
        return visitor

    yield make
    with psycopg.connect(urls[0]) as owner:
        owner.execute("DELETE FROM local_accounts WHERE username = ANY(%s)", [made])
        owner.execute("DELETE FROM users WHERE username = ANY(%s)", [made])


def test_sign_up_confirm_sign_in_and_choose_a_home(new_person, browser, code_for):
    visitor = new_person("New.Person")
    login = {"username": "NEW.person", "password": "a-long-password"}
    assert visitor.post("/api/auth/login", json=login).status_code == 403
    wrong = {"username": "new.person", "code": "000000"}
    code = code_for("new.person")
    if code != "000000":
        assert visitor.post("/api/auth/confirm", json=wrong).status_code == 400
    good = {"username": "new.person", "code": code}
    assert visitor.post("/api/auth/confirm", json=good).status_code == 204
    assert visitor.post("/api/auth/confirm", json=good).status_code == 400  # works once

    me = visitor.post("/api/auth/login", json=login).json()
    assert (me["username"], me["role"], me["home"]) == ("new.person", "cardholder", None)
    assert visitor.post("/api/imports", content=b"x").status_code == 409
    assert visitor.get("/api/transactions").json()["total"] == 0
    assert visitor.put("/api/me/home", json=HOME | {"city": "Atlantis"}).status_code == 422
    assert visitor.put("/api/me/home", json=HOME).status_code == 204
    assert visitor.get("/api/me").json()["home"]["time_zone"] == "America/Denver"


def test_usernames_are_unique_whatever_the_case(new_person, browser):
    assert browser().get("/api/auth/username-available?username=Maya.R").json() == {
        "available": False
    }
    assert browser().get("/api/auth/username-available?username=free_name").json() == {
        "available": True
    }
    body = {"username": "MAYA.R", "email": "a@example.com", "password": "a-long-password"}
    assert browser().post("/api/auth/signup", json=body).status_code == 409


@pytest.mark.parametrize("name", ["ab", "a" * 21, "has space", "semi;colon", "é_name"])
def test_bad_usernames_are_refused(browser, name):
    body = {"username": name, "email": "a@example.com", "password": "a-long-password"}
    assert browser().post("/api/auth/signup", json=body).status_code == 422


def test_sign_up_cannot_choose_a_role(new_person, browser, code_for):
    visitor = browser()
    body = {"username": "sneaky", "email": "a@example.com", "password": "short", "role": "analyst"}
    response = visitor.post("/api/auth/signup", json=body)
    assert response.status_code == 422
    assert "short" not in response.text  # errors never repeat the password
    new_person("sneaky")
    visitor.post("/api/auth/confirm", json={"username": "sneaky", "code": code_for("sneaky")})
    login = {"username": "sneaky", "password": "a-long-password", "role": "analyst"}
    assert visitor.post("/api/auth/login", json=login).json()["role"] == "cardholder"


def test_wrong_name_and_wrong_password_look_the_same(browser):
    answers = [
        browser().post("/api/auth/login", json={"username": u, "password": "wrong-password"})
        for u in ("maya.r", "nobody.here")
    ]
    assert [a.status_code for a in answers] == [401, 401]
    assert answers[0].json() == answers[1].json()


def test_five_wrong_passwords_block_even_the_right_one(browser):
    for _ in range(5):
        body = {"username": "maya.r", "password": "wrong-password"}
        assert browser().post("/api/auth/login", json=body).status_code == 401
    body = {"username": "Maya.R", "password": PASSWORD}
    response = browser().post("/api/auth/login", json=body)
    assert response.status_code == 429
    assert 0 < int(response.headers["retry-after"]) <= 900
    browser("priya.s")  # someone else can still sign in


def test_session_cookie_is_protected_and_replaced_at_sign_in(browser):
    client = browser("maya.r")
    old = client.cookies["session"]
    response = client.post("/api/auth/login", json={"username": "maya.r", "password": PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert all(part in cookie for part in ("httponly", "secure", "samesite=lax", "path=/api"))
    assert client.cookies["session"] != old
    assert browser().get("/api/me", headers={"Cookie": f"session={old}"}).status_code == 401


def test_sign_out_ends_the_session_on_the_server(browser):
    client = browser("maya.r")
    old = client.cookies["session"]
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/me", headers={"Cookie": f"session={old}"}).status_code == 401


def test_sessions_end_after_eight_hours_however_busy(browser, monkeypatch):
    client = browser("maya.r")
    now = time.time()
    monkeypatch.setattr(sessions.time, "time", lambda: now + 8 * 3600 - 60)
    assert client.get("/api/me").status_code == 200
    monkeypatch.setattr(sessions.time, "time", lambda: now + 8 * 3600 + 1)
    assert client.get("/api/me").status_code == 401


def test_idle_sessions_expire(browser, services):
    browser("maya.r")
    [key] = services.cache.keys("session:*")
    assert 1700 < services.cache.ttl(key) <= 1800


def test_password_reset_signs_out_every_session(new_person, browser, code_for):
    visitor = new_person("forgetful")
    visitor.post("/api/auth/confirm", json={"username": "forgetful", "code": code_for("forgetful")})
    signed_in = browser("forgetful", "a-long-password")
    assert visitor.post("/api/auth/forgot", json={"username": "forgetful"}).status_code == 202
    assert visitor.post("/api/auth/forgot", json={"username": "nobody.here"}).status_code == 202
    body = {"username": "forgetful", "code": code_for("forgetful"), "password": "another-password"}
    assert visitor.post("/api/auth/reset", json=body).status_code == 204
    assert signed_in.get("/api/me").status_code == 401
    browser("forgetful", "another-password")


def test_code_guesses_are_limited(browser):
    body = {"username": "maya.r", "code": "000000"}
    tries = [browser().post("/api/auth/confirm", json=body).status_code for _ in range(6)]
    assert tries == [400] * 5 + [429]


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "", f"{ORIGIN}.evil.example"])
def test_changes_from_other_sites_are_refused(browser, origin):
    client = browser("maya.r")
    response = client.post("/api/auth/logout", headers={"Origin": origin})
    assert response.status_code == 403
    assert client.get("/api/me").status_code == 200
