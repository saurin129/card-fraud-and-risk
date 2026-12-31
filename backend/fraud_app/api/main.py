import logging

import psycopg
import redis
from fastapi import FastAPI, Response

from fraud_app.config import get_settings

log = logging.getLogger(__name__)

app = FastAPI(
    title="Card fraud and risk demo", docs_url="/api/docs", openapi_url="/api/openapi.json"
)


def database_ready() -> bool:
    try:
        with psycopg.connect(get_settings().database_url, connect_timeout=2) as connection:
            connection.execute("SELECT 1")
        return True
    except psycopg.Error:
        log.exception("Database check failed")
        return False


def cache_ready() -> bool:
    try:
        with redis.Redis.from_url(
            get_settings().cache_url, socket_connect_timeout=2, socket_timeout=2
        ) as client:
            return bool(client.ping())
    except redis.RedisError:
        log.exception("Cache check failed")
        return False


@app.get("/healthz")
def healthz() -> dict[str, str]:
    """Load balancer check. It must not touch the database or cache: a brief outage there
    would otherwise make the auto scaling group replace every healthy server."""
    return {"status": "ok"}


@app.get("/api/status")
def status(response: Response) -> dict[str, bool]:
    """What the web page uses to tell whether the app is ready. Never cached."""
    response.headers["Cache-Control"] = "no-store"
    result = {"database": database_ready(), "cache": cache_ready()}
    if not all(result.values()):
        response.status_code = 503
    return result
