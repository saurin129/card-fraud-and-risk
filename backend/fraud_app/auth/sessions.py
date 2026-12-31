"""Sessions and rate limits, in the cache so that every server shares them."""

import hashlib
import json
import secrets
import time

import redis

IDLE_SECONDS = 30 * 60
MAX_SECONDS = 8 * 60 * 60


def _key(session_id: str) -> str:
    # Only a hash is kept, so reading the cache does not let anyone take over a session.
    return "session:" + hashlib.sha256(session_id.encode()).hexdigest()


def _signed_out_key(sub: str) -> str:
    return f"signed-out:{sub}"


class Sessions:
    def __init__(self, cache: redis.Redis) -> None:
        self.cache = cache

    def start(self, user_id: int, sub: str) -> str:
        session_id = secrets.token_urlsafe(32)
        data = json.dumps({"user_id": user_id, "sub": sub, "started": time.time()})
        self.cache.set(_key(session_id), data, ex=IDLE_SECONDS)
        return session_id

    def user_id(self, session_id: str) -> int | None:
        """Who is signed in. Each use restarts the idle time, up to the 8-hour maximum."""
        saved = self.cache.get(_key(session_id))
        if saved is None:
            return None
        data = json.loads(saved)
        left = data["started"] + MAX_SECONDS - time.time()
        signed_out = float(self.cache.get(_signed_out_key(data["sub"])) or 0)
        if left < 1 or data["started"] <= signed_out:
            self.end(session_id)
            return None
        self.cache.expire(_key(session_id), int(min(IDLE_SECONDS, left)))
        return data["user_id"]

    def end(self, session_id: str) -> None:
        self.cache.delete(_key(session_id))

    def end_all(self, sub: str) -> None:
        """After a password reset, every earlier session stops working."""
        self.cache.set(_signed_out_key(sub), time.time(), ex=MAX_SECONDS)


class TooMany(Exception):
    def __init__(self, retry_after: int) -> None:
        self.retry_after = retry_after


class Limits:
    def __init__(self, cache: redis.Redis) -> None:
        self.cache = cache

    def use(self, name: str, allowed: int, seconds: int) -> None:
        """Count one attempt. Raises TooMany above `allowed` in the time window."""
        key = f"limit:{name}"
        # One step, so a crash cannot leave a counter that never expires.
        with self.cache.pipeline(transaction=True) as steps:
            steps.set(key, 0, ex=seconds, nx=True)
            steps.incr(key)
            steps.ttl(key)
            _, count, left = steps.execute()
        if count > allowed:
            raise TooMany(max(left, 1))

    def reset(self, name: str) -> None:
        self.cache.delete(f"limit:{name}")
