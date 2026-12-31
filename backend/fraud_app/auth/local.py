"""Accounts for development on one computer. Never used on AWS, where Cognito holds passwords.

There is no email here: codes are written to the API log. See them with: make logs
"""

import hashlib
import hmac
import logging
import secrets
import uuid

from psycopg_pool import ConnectionPool

from fraud_app.auth.identity import (
    Identity,
    NotConfirmed,
    UsernameTaken,
    WrongCode,
    WrongCredentials,
)

log = logging.getLogger("uvicorn.error")

# Created by the local seed script, not by a migration, so it never exists on AWS.
SCHEMA = """
    CREATE TABLE IF NOT EXISTS local_accounts (
        sub             text PRIMARY KEY,
        username        text NOT NULL UNIQUE,
        email           text NOT NULL,
        password_hash   text NOT NULL,
        confirmed       boolean NOT NULL DEFAULT false,
        code_hash       text,
        code_expires_at timestamptz
    );
    GRANT SELECT, INSERT, UPDATE ON local_accounts TO fraud_app;
"""


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=2**26)
    return f"{salt.hex()}:{key.hex()}"


def password_matches(password: str, saved: str) -> bool:
    salt = bytes.fromhex(saved.split(":")[0])
    return hmac.compare_digest(hash_password(password, salt), saved)


# Checked when the username does not exist, so both cases take the same time.
_NOBODY = hash_password(secrets.token_hex())


def _code_hash(username: str, code: str) -> str:
    return hashlib.sha256(f"{username}:{code}".encode()).hexdigest()


class LocalSignIn:
    def __init__(self, pool: ConnectionPool) -> None:
        self.pool = pool

    def is_taken(self, username: str) -> bool:
        with self.pool.connection() as db:
            found = db.execute("SELECT 1 FROM local_accounts WHERE username = %s", [username])
            return found.fetchone() is not None

    def sign_up(self, username: str, email: str, password: str) -> None:
        with self.pool.connection() as db:
            added = db.execute(
                "INSERT INTO local_accounts (sub, username, email, password_hash) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT (username) DO NOTHING",
                [str(uuid.uuid4()), username, email, hash_password(password)],
            )
            if added.rowcount == 0:
                raise UsernameTaken
        self._send_code(username)

    def _send_code(self, username: str) -> None:
        code = f"{secrets.randbelow(10**6):06}"
        with self.pool.connection() as db:
            saved = db.execute(
                "UPDATE local_accounts SET code_hash = %s, "
                "code_expires_at = now() + interval '15 minutes' WHERE username = %s",
                [_code_hash(username, code), username],
            )
        if saved.rowcount:
            log.warning("LOCAL DEVELOPMENT ONLY: the code for %s is %s", username, code)

    def _use_code(self, username: str, code: str, password: str | None) -> Identity:
        with self.pool.connection() as db:
            row = db.execute(
                "UPDATE local_accounts SET confirmed = true, code_hash = NULL, "
                "password_hash = coalesce(%s, password_hash) "
                "WHERE username = %s AND code_hash = %s AND code_expires_at > now() RETURNING sub",
                [password and hash_password(password), username, _code_hash(username, code)],
            ).fetchone()
        if row is None:
            raise WrongCode
        return Identity(row["sub"], username)

    def confirm(self, username: str, code: str) -> None:
        self._use_code(username, code, None)

    def sign_in(self, username: str, password: str) -> Identity:
        with self.pool.connection() as db:
            row = db.execute(
                "SELECT sub, password_hash, confirmed FROM local_accounts WHERE username = %s",
                [username],
            ).fetchone()
        if not password_matches(password, row["password_hash"] if row else _NOBODY) or not row:
            raise WrongCredentials
        if not row["confirmed"]:
            raise NotConfirmed
        return Identity(row["sub"], username)

    def send_reset_code(self, username: str) -> None:
        self._send_code(username)

    def reset_password(self, username: str, code: str, password: str) -> Identity:
        return self._use_code(username, code, password)
