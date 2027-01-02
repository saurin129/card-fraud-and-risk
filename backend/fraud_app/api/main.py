import hmac
import logging
from contextlib import asynccontextmanager

import psycopg
import redis
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout

from fraud_app.api import accounts, analyst, charges
from fraud_app.api.deps import Services, Svc
from fraud_app.auth.identity import PasswordRefused
from fraud_app.auth.sessions import TooMany
from fraud_app.config import get_settings

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.services = Services(get_settings())
    yield
    app.state.services.close()


app = FastAPI(
    title="Card fraud and risk demo",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
app.include_router(accounts.router)
app.include_router(charges.router)
app.include_router(analyst.router)


@app.middleware("http")
async def protect(request: Request, call_next) -> Response:
    """Refuse requests that skip CloudFront and changes that come from another website, and
    never let answers be stored."""
    settings = request.app.state.services.settings
    # The load balancer checks /healthz directly, so only the API needs the secret.
    if settings.origin_secret and request.url.path.startswith("/api"):
        given = request.headers.get("x-origin-secret", "").encode()
        if not hmac.compare_digest(given, settings.origin_secret.get_secret_value().encode()):
            return JSONResponse({"detail": "Use the demo's own address."}, 403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("origin") not in settings.allowed_origins:
            return JSONResponse({"detail": "This request came from another site."}, 403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(TooMany)
async def too_many(request: Request, error: TooMany) -> Response:
    return JSONResponse(
        {"detail": "Too many tries. Please wait and try again."},
        429,
        {"Retry-After": str(error.retry_after)},
    )


@app.exception_handler(PasswordRefused)
async def password_refused(request: Request, error: PasswordRefused) -> Response:
    problem = {"field": "password", "message": "Choose another password, without outer spaces."}
    return JSONResponse({"detail": [problem]}, 422)


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, error: RequestValidationError) -> Response:
    # The standard answer repeats what was sent, which could be a password.
    problems = [
        {"field": str(e["loc"][-1]), "message": e["msg"].removeprefix("Value error, ")}
        for e in error.errors()
    ]
    return JSONResponse({"detail": problems}, 422)


@app.exception_handler(redis.ConnectionError)
@app.exception_handler(redis.TimeoutError)
@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(PoolTimeout)
async def unavailable(request: Request, error: Exception) -> Response:
    log.error("Database or cache unavailable: %s", type(error).__name__)
    return JSONResponse({"detail": "The demo is not ready. Please try again soon."}, 503)


def database_ready(services: Services) -> bool:
    try:
        with services.pool.connection(timeout=2) as connection:
            connection.execute("SELECT 1")
        return True
    except (psycopg.Error, PoolTimeout):
        log.exception("Database check failed")
        return False


def cache_ready(services: Services) -> bool:
    try:
        return bool(services.cache.ping())
    except redis.RedisError:
        log.exception("Cache check failed")
        return False


@app.get("/healthz")
def healthz() -> dict[str, str]:
    """Load balancer check. It must not touch the database or cache: a brief outage there
    would otherwise make the auto scaling group replace every healthy server."""
    return {"status": "ok"}


@app.get("/api/status")
def status(response: Response, services: Svc) -> dict[str, bool]:
    """What the web page uses to tell whether the app is ready."""
    result = {"database": database_ready(services), "cache": cache_ready(services)}
    if not all(result.values()):
        response.status_code = 503
    return result
