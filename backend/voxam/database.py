from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import create_engine, text


class Database:
    def __init__(self, settings):
        self.engine = create_engine(settings.database_url(), pool_pre_ping=True, hide_parameters=True)

    @contextmanager
    def begin(self):
        callbacks = {"after_commit": [], "after_rollback": []}
        try:
            with self.engine.begin() as connection:
                connection.info.update(callbacks)
                try:
                    yield connection
                finally:
                    for name in callbacks:
                        connection.info.pop(name, None)
        except BaseException:
            for callback in callbacks["after_rollback"]:
                callback()
            raise
        else:
            for callback in callbacks["after_commit"]:
                callback()


def execute(connection, query: str, *args: Any, **params: Any):
    if args:
        parts = query.split("?")
        if len(parts) != len(args) + 1:
            raise ValueError("Incorrect number of SQL parameters")
        query = "".join(f"{part}:p{i}" for i, part in enumerate(parts[:-1])) + parts[-1]
        params = {f"p{i}": value for i, value in enumerate(args)}
    return connection.execute(text(query), params)


def jdbc_row(value):
    # Spring JDBC exposes timestamps in map responses at millisecond precision.
    return {
        key: item.astimezone(timezone.utc).isoformat(timespec="milliseconds")
        if isinstance(item, datetime) else item
        for key, item in value.items()
    }


def rows(connection, query, *args, **params):
    return [jdbc_row(value) for value in execute(connection, query, *args, **params).mappings()]


def row(connection, query, *args, **params):
    value = execute(connection, query, *args, **params).mappings().first()
    return jdbc_row(value) if value is not None else None


def scalar(connection, query, *args, **params):
    return execute(connection, query, *args, **params).scalar()
