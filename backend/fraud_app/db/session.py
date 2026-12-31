from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import DictRow, dict_row

Connection = psycopg.Connection[DictRow]


@contextmanager
def acting_as(database_url: str, user_id: int, *, show_risk: bool = False) -> Iterator[Connection]:
    """One database transaction in which row-level security sees only what user_id may see."""
    with psycopg.connect(database_url, row_factory=dict_row, connect_timeout=5) as connection:
        # "true" limits both settings to this transaction.
        connection.execute(
            "SELECT set_config('app.user_id', %s, true), set_config('app.show_risk', %s, true)",
            [str(user_id), "on" if show_risk else "off"],
        )
        yield connection
