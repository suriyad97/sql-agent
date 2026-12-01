"""Safety rules (building block 6): the agent may only read data.

Two layers:
1. validate_read_only() rejects anything but a single SELECT before it is sent.
2. enforce_read_only_sessions() asks the database itself to refuse writes.
Every query is also rolled back (tools/database.py). Still connect as a
read-only database user: that is the real guarantee.
"""

from __future__ import annotations

import re

from sqlalchemy import event
from sqlalchemy.engine import Engine


class UnsafeQueryError(ValueError):
    """Raised when a query is not a single read-only SELECT."""


# Checked after comments and string literals are stripped, so a value like
# 'deleted' or 'update pending' does not trip it.
_WRITE_KEYWORDS = re.compile(
    r"\b(insert|update|delete|merge|upsert|drop|create|alter|truncate|grant|"
    r"revoke|attach|detach|pragma|vacuum|reindex|exec|execute|call)\b",
    re.IGNORECASE,
)
_COMMENTS = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)
_STRINGS = re.compile(r"'(?:[^']|'')*'")


def validate_read_only(sql: str) -> str:
    """Return the cleaned query, or raise UnsafeQueryError."""
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise UnsafeQueryError("The query is empty.")
    bare = _STRINGS.sub("''", _COMMENTS.sub(" ", cleaned))
    if ";" in bare:
        raise UnsafeQueryError("Only one statement is allowed per call.")
    if not re.match(r"^\s*\(?\s*(select|with)\b", bare, re.IGNORECASE):
        raise UnsafeQueryError("Only SELECT queries (optionally starting with WITH) are allowed.")
    match = _WRITE_KEYWORDS.search(bare)
    if match:
        raise UnsafeQueryError(f"'{match.group(1).upper()}' is not allowed in a read-only query.")
    return cleaned


READ_ONLY_SESSION_STATEMENTS = {
    "sqlite": "PRAGMA query_only = ON",
    "postgresql": "SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY",
    "mysql": "SET SESSION TRANSACTION READ ONLY",
    "mariadb": "SET SESSION TRANSACTION READ ONLY",
}


def enforce_read_only_sessions(engine: Engine) -> None:
    statement = READ_ONLY_SESSION_STATEMENTS.get(engine.dialect.name)
    if not statement:
        return

    @event.listens_for(engine, "connect")
    def _set_read_only(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute(statement)
        cursor.close()
        dbapi_connection.commit()
