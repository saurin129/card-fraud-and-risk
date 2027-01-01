"""Fill an empty database with the mock people: python -m fraud_app.seed

Runs as the owner to create people, then as the app itself for everything else, so the demo
charges take the same path as a real submission. Running it again adds nothing.
"""

import json
import os
import uuid
from datetime import UTC, date, datetime, timedelta

import boto3
import psycopg

from fraud_app.auth.cognito import add_mock_account
from fraud_app.auth.local import SCHEMA, hash_password
from fraud_app.db.charges import add_history, check_charge
from fraud_app.db.session import acting_as
from fraud_app.scoring.places import find_place
from fraud_app.seed.generate import demos, make_history
from fraud_app.seed.people import Person

ANALYST = ("analyst.demo", "analyst", "Demo analyst", "US", "New York City", "USD")


def add_people(owner_url: str, people: tuple[Person, ...]) -> dict[str, int] | None:
    """Username to id, or None when the people already exist."""
    rows = [ANALYST] + [
        (p.username, "cardholder", p.display_name, p.country, p.city, p.currency) for p in people
    ]
    with psycopg.connect(owner_url) as connection:
        connection.execute("LOCK TABLE users IN EXCLUSIVE MODE")
        if connection.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return None
        return {
            row[0]: connection.execute(
                "INSERT INTO users (username, role, display_name, home_country, home_city, "
                "home_currency, time_zone) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                [*row, find_place(row[3], row[4]).time_zone],
            ).fetchone()[0]
            for row in rows
        }


def seed(owner_url: str, app_url: str, day: date) -> bool:
    all_demos = demos(day)
    ids = add_people(owner_url, tuple(d.person for d in all_demos))
    if ids is None:
        return False
    for demo in all_demos:
        user_id = ids[demo.person.username]
        with acting_as(app_url, user_id) as db:
            past = [*make_history(demo.person, day), *demo.just_before]
            add_history(db, user_id, ((f"seed:{i}", t) for i, t in enumerate(past)), "seed")
            for i, charge in enumerate(demo.charges):
                check_charge(db, user_id, charge, source="seed", dedupe_key=f"demo:{i}")
    return True


def add_local_accounts(owner_url: str, password: str) -> None:
    """Let the mock people sign in on this computer, all with the same password."""
    with psycopg.connect(owner_url) as connection:
        connection.execute(SCHEMA)
        waiting = connection.execute("SELECT id, username FROM users WHERE cognito_sub IS NULL")
        for user_id, username in waiting.fetchall():
            sub = str(uuid.uuid4())
            connection.execute(
                "INSERT INTO local_accounts (sub, username, email, password_hash, confirmed) "
                "VALUES (%s, %s, %s, %s, true)",
                [sub, username, f"{username}@example.com", hash_password(password)],
            )
            connection.execute("UPDATE users SET cognito_sub = %s WHERE id = %s", [sub, user_id])


def add_cognito_accounts(owner_url: str, cognito, pool_id: str, passwords: dict[str, str]) -> None:
    """Let the mock people sign in on AWS, each with their own password."""
    with psycopg.connect(owner_url) as connection:
        for username, password in passwords.items():
            sub = add_mock_account(cognito, pool_id, username, password)
            connection.execute(
                "UPDATE users SET cognito_sub = %s WHERE username = %s", [sub, username]
            )


if __name__ == "__main__":
    yesterday = datetime.now(UTC).date() - timedelta(days=1)
    added = seed(os.environ["OWNER_DATABASE_URL"], os.environ["DATABASE_URL"], yesterday)
    if local_password := os.environ.get("LOCAL_DEMO_PASSWORD"):
        add_local_accounts(os.environ["OWNER_DATABASE_URL"], local_password)
    if pool_id := os.environ.get("COGNITO_POOL_ID"):
        add_cognito_accounts(
            os.environ["OWNER_DATABASE_URL"],
            boto3.client("cognito-idp", region_name=os.environ["AWS_REGION"]),
            pool_id,
            json.loads(os.environ["DEMO_PASSWORDS"]),
        )
    print("Mock data added." if added else "Mock data is already there.")
