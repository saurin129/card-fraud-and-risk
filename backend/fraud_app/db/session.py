from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

Connection = psycopg.Connection[DictRow]


def open_pool(database_url: str) -> ConnectionPool[Connection]:
    return ConnectionPool(
        database_url,
        min_size=1,
        max_size=10,
        timeout=5,
        open=True,
        check=ConnectionPool.check_connection,  # replaces connections a restart has broken
        kwargs={"row_factory": dict_row, "connect_timeout": 5},
    )


@contextmanager
def acting_as(
    database: str | ConnectionPool[Connection], user_id: int, *, show_risk: bool = False
) -> Iterator[Connection]:
    """One database transaction in which row-level security sees only what user_id may see."""
    opened = (
        psycopg.connect(database, row_factory=dict_row, connect_timeout=5)
        if isinstance(database, str)
        else database.connection()
    )
    with opened as connection:
        # "true" limits both settings to this transaction, so a pooled connection keeps nothing.
        connection.execute(
            "SELECT set_config('app.user_id', %s, true), set_config('app.show_risk', %s, true)",
            [str(user_id), "on" if show_risk else "off"],
        )
        yield connection
