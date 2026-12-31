"""Bring the database up to date: python -m fraud_app.db.migrate

Connects as the owner (OWNER_DATABASE_URL), creates the app's login role from DATABASE_URL,
then runs each file in migrations/ once, in name order.
"""

import os
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

MIGRATIONS = Path(__file__).parent / "migrations"
APP_ROLE = "fraud_app"


def migrate(owner_url: str, app_url: str) -> list[str]:
    app = conninfo_to_dict(app_url)
    if app["user"] != APP_ROLE:
        raise ValueError(f"DATABASE_URL must sign in as {APP_ROLE}")
    done = []
    with psycopg.connect(owner_url) as connection:
        # Two copies starting together must not both apply the same file.
        connection.execute("SELECT pg_advisory_xact_lock(7261)")
        exists = connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [APP_ROLE])
        verb = "ALTER" if exists.fetchone() else "CREATE"
        connection.execute(
            sql.SQL(verb + " ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(APP_ROLE), sql.Literal(app["password"])
            )
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations "
            "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        applied = {row[0] for row in connection.execute("SELECT name FROM schema_migrations")}
        for file in sorted(MIGRATIONS.glob("*.sql")):
            if file.name not in applied:
                connection.execute(file.read_text(encoding="utf-8"))
                connection.execute("INSERT INTO schema_migrations (name) VALUES (%s)", [file.name])
                done.append(file.name)
    return done


if __name__ == "__main__":
    print(
        "Applied:", migrate(os.environ["OWNER_DATABASE_URL"], os.environ["DATABASE_URL"]) or "none"
    )
