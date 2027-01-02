from dataclasses import dataclass
from typing import Annotated, Any

import redis
from fastapi import Depends, HTTPException, Request
from psycopg_pool import ConnectionPool

from fraud_app.auth.cognito import CognitoSignIn
from fraud_app.auth.identity import SignInService
from fraud_app.auth.local import LocalSignIn
from fraud_app.auth.sessions import Limits, Sessions
from fraud_app.config import Settings
from fraud_app.db.session import acting_as, open_pool

COOKIE = "session"


def sign_in_service(settings: Settings, pool: ConnectionPool) -> SignInService:
    if settings.sign_in == "local":
        return LocalSignIn(pool)
    return CognitoSignIn(
        settings.aws_region,
        settings.cognito_pool_id,
        settings.cognito_client_id,
        settings.cognito_client_secret.get_secret_value(),
    )


class Services:
    """Everything a request needs, created once when the app starts."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.pool: ConnectionPool = open_pool(settings.database_url)
        self.cache = redis.Redis.from_url(
            settings.cache_url,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
            health_check_interval=30,
        )
        self.sessions = Sessions(self.cache)
        self.limits = Limits(self.cache)
        self.sign_in: SignInService = sign_in_service(settings, self.pool)

    def close(self) -> None:
        self.pool.close()
        self.cache.close()


def get_services(request: Request) -> Services:
    return request.app.state.services


Svc = Annotated[Services, Depends(get_services)]


def client_address(request: Request, services: Svc) -> str:
    # Never X-Forwarded-For, because visitors can send their own. CloudFront replaces this header,
    # and the origin secret proves that the request came through CloudFront.
    if services.settings.origin_secret:
        viewer = request.headers.get("cloudfront-viewer-address", "unknown")
        return viewer.rpartition(":")[0] or "unknown"  # without the port
    return request.client.host if request.client else "unknown"


Address = Annotated[str, Depends(client_address)]


@dataclass(frozen=True)
class User:
    id: int
    username: str
    role: str
    row: dict[str, Any]

    @property
    def is_analyst(self) -> bool:
        return self.role == "analyst"


def current_user(request: Request, services: Svc) -> User:
    session_id = request.cookies.get(COOKIE)
    user_id = services.sessions.user_id(session_id) if session_id else None
    if user_id is not None:
        # The role is read from the database every time, never from the browser or session.
        with acting_as(services.pool, user_id) as db:
            row = db.execute("SELECT * FROM users WHERE id = %s", [user_id]).fetchone()
        if row is not None:
            return User(row["id"], row["username"], row["role"], row)
    raise HTTPException(401, "Please sign in.")


SignedIn = Annotated[User, Depends(current_user)]


def current_cardholder(user: SignedIn) -> User:
    if user.role != "cardholder":
        raise HTTPException(403, "Only a cardholder can do this.")
    return user


def cardholder_with_home(user: Annotated[User, Depends(current_cardholder)]) -> User:
    if user.row["home_city"] is None:
        raise HTTPException(409, "Choose your home city first.")
    return user


def current_analyst(user: SignedIn) -> User:
    # 404, so cardholders cannot tell that these pages exist.
    if not user.is_analyst:
        raise HTTPException(404, "Not Found")
    return user


Cardholder = Annotated[User, Depends(cardholder_with_home)]
Analyst = Annotated[User, Depends(current_analyst)]


def database_for(services: Services, user: User):
    """The database as this person may see it, for one request."""
    return acting_as(services.pool, user.id, show_risk=services.settings.demo_show_risk)
