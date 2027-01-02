"""What differs on AWS: Cognito sign-in and requests that arrive through CloudFront."""

import boto3
import psycopg
import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from moto import mock_aws

from fraud_app.api import main
from fraud_app.auth.identity import (
    NotConfirmed,
    PasswordRefused,
    UsernameTaken,
    WrongCode,
    WrongCredentials,
)
from fraud_app.auth.sessions import TooMany
from fraud_app.config import Settings
from fraud_app.seed.__main__ import add_cognito_accounts
from tests.conftest import ORIGIN, PASSWORD

SECRET = "only-cloudfront-knows"  # noqa: S105


@pytest.fixture
def aws(app_settings, monkeypatch):
    """Settings for a made-up Cognito pool like the one in infra/base."""
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    with mock_aws():
        cognito = boto3.client("cognito-idp", "us-east-1")
        pool = cognito.create_user_pool(
            PoolName="test",
            UsernameConfiguration={"CaseSensitive": False},
            AutoVerifiedAttributes=["email"],
            Policies={
                "PasswordPolicy": {
                    "MinimumLength": 10,
                    "RequireUppercase": False,
                    "RequireLowercase": False,
                    "RequireNumbers": False,
                    "RequireSymbols": False,
                }
            },
        )["UserPool"]["Id"]
        app = cognito.create_user_pool_client(
            UserPoolId=pool,
            ClientName="api",
            GenerateSecret=True,
            ExplicitAuthFlows=["ALLOW_ADMIN_USER_PASSWORD_AUTH"],
        )["UserPoolClient"]
        yield Settings(
            **app_settings.model_dump(exclude={"sign_in", "origin_secret"})
            | {
                "sign_in": "cognito",
                "cognito_pool_id": pool,
                "cognito_client_id": app["ClientId"],
                "cognito_client_secret": app["ClientSecret"],
                "origin_secret": SECRET,
            }
        )


@pytest.fixture
def through_cloudfront(aws, seeded, monkeypatch):
    monkeypatch.setattr(main, "get_settings", lambda: aws)
    headers = {
        "Origin": ORIGIN,
        "X-Origin-Secret": SECRET,
        "CloudFront-Viewer-Address": "198.51.100.10:46532",
    }
    with TestClient(main.app, base_url="https://testserver", headers=headers) as client:
        main.app.state.services.cache.flushdb()
        yield client


def test_sign_up_and_sign_in_with_cognito(through_cloudfront, urls):
    client = through_cloudfront
    available = "/api/auth/username-available?username=nora"
    assert client.get(available).json() == {"available": True}
    account = {"username": "Nora", "email": "nora@example.com", "password": PASSWORD}
    assert client.post("/api/auth/signup", json=account).status_code == 201
    assert client.get(available).json() == {"available": False}
    assert client.post("/api/auth/signup", json=account).status_code == 409
    login = {"username": "nora", "password": PASSWORD}
    code = {"username": "nora", "code": "123456"}
    assert client.post("/api/auth/confirm", json=code).status_code == 204
    assert client.post("/api/auth/login", json=login | {"password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json=login).json()["role"] == "cardholder"
    assert client.get("/api/me").json()["username"] == "nora"
    with psycopg.connect(urls[0]) as db:  # other tests count the people
        db.execute("DELETE FROM users WHERE username = 'nora'")


def test_mock_people_keep_their_data_on_aws(through_cloudfront, aws, urls):
    cognito = main.app.state.services.sign_in.cognito
    with psycopg.connect(urls[0]) as db:
        before = db.execute("SELECT id, cognito_sub FROM users").fetchall()
    try:
        for _ in range(2):  # a second wake changes nothing
            add_cognito_accounts(urls[0], cognito, aws.cognito_pool_id, {"analyst.demo": PASSWORD})
        login = {"username": "analyst.demo", "password": PASSWORD}
        assert through_cloudfront.post("/api/auth/login", json=login).json()["role"] == "analyst"
    finally:
        with psycopg.connect(urls[0]) as db:
            for user_id, sub in before:
                db.execute("UPDATE users SET cognito_sub = %s WHERE id = %s", [sub, user_id])


@pytest.mark.parametrize(
    ("call", "code", "expected"),
    [
        ("sign_up", "UsernameExistsException", UsernameTaken),
        ("sign_up", "InvalidPasswordException", PasswordRefused),
        ("confirm_sign_up", "ExpiredCodeException", WrongCode),
        ("admin_initiate_auth", "UserNotFoundException", WrongCredentials),
        # The stand-in for Cognito lets unconfirmed people in, so this is checked only here.
        ("admin_initiate_auth", "UserNotConfirmedException", NotConfirmed),
        ("admin_initiate_auth", "TooManyRequestsException", TooMany),
        ("admin_initiate_auth", "InternalErrorException", ClientError),
        ("confirm_forgot_password", "CodeMismatchException", WrongCode),
        ("forgot_password", "UserNotFoundException", None),
        ("forgot_password", "InvalidParameterException", None),
        ("forgot_password", "LimitExceededException", TooMany),
    ],
)
def test_cognito_errors(through_cloudfront, monkeypatch, call, code, expected):
    service = main.app.state.services.sign_in

    def fail(**_):
        raise ClientError({"Error": {"Code": code, "Message": ""}}, call)

    monkeypatch.setattr(service.cognito, call, fail)
    run = {
        "sign_up": lambda: service.sign_up("nora", "nora@example.com", PASSWORD),
        "confirm_sign_up": lambda: service.confirm("nora", "123456"),
        "admin_initiate_auth": lambda: service.sign_in("nora", PASSWORD),
        "confirm_forgot_password": lambda: service.reset_password("nora", "123456", PASSWORD),
        "forgot_password": lambda: service.send_reset_code("nora"),
    }[call]
    if expected is None:
        run()
    else:
        with pytest.raises(expected):
            run()


def test_requests_that_skip_cloudfront_are_refused(through_cloudfront):
    client = through_cloudfront
    assert client.get("/api/status").status_code == 200
    assert client.get("/api/status", headers={"X-Origin-Secret": "guess"}).status_code == 403
    del client.headers["X-Origin-Secret"]
    assert client.get("/api/status").status_code == 403
    assert client.get("/healthz").status_code == 200  # the load balancer's check


def test_limits_use_the_address_cloudfront_reports(through_cloudfront):
    path = "/api/auth/username-available?username=nora"
    for i in range(30):
        # A made-up X-Forwarded-For and a new port do not make a new visitor.
        headers = {
            "X-Forwarded-For": f"203.0.113.{i}",
            "CloudFront-Viewer-Address": f"198.51.100.10:{40000 + i}",
        }
        assert through_cloudfront.get(path, headers=headers).status_code == 200
    assert through_cloudfront.get(path).status_code == 429
    other = {"CloudFront-Viewer-Address": "2001:db8::1:46532"}
    assert through_cloudfront.get(path, headers=other).status_code == 200


def test_cognito_needs_its_settings():
    with pytest.raises(ValueError, match="origin secret"):
        Settings(database_url="x", cache_url="x", allowed_origins=[ORIGIN], sign_in="cognito")
