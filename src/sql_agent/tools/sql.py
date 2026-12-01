"""The execute_sql tool (building block 3) and the error messages that drive
self-correction.

The tool *raises* on database errors and on empty results. The ToolNode in
orchestration.py catches the exception, turns it into a ToolMessage with
status="error", and the conditional edge sends it back to the query generator.
"""

from __future__ import annotations

from langchain_core.tools import tool
from sqlalchemy.exc import SQLAlchemyError

from ..guardrails import UnsafeQueryError
from .database import Database


class SQLQueryError(Exception):
    """The database (or the safety check) rejected the query."""


class EmptyResultError(Exception):
    """The query ran but returned no rows."""


def _clean_db_error(error: SQLAlchemyError) -> str:
    # e.orig is the driver's own message, without SQLAlchemy's boilerplate
    original = getattr(error, "orig", None)
    return str(original) if original else str(error).split("\n(Background")[0]


def make_execute_sql_tool(db: Database):
    # content_and_artifact: the LLM sees the text table; apps (the UI) also get
    # the structured rows on ToolMessage.artifact, which never goes to the LLM.
    @tool(response_format="content_and_artifact")
    def execute_sql(query: str) -> tuple[str, dict]:
        """Run ONE read-only SQL query (SELECT, or WITH ... SELECT) against the
        connected database and return the result rows.

        Args:
            query: A complete SQL query written in the database's dialect.
        """
        try:
            result = db.run_query(query)
        except UnsafeQueryError as e:
            raise SQLQueryError(f"Query rejected by the read-only safety check: {e}") from e
        except SQLAlchemyError as e:
            raise SQLQueryError(_clean_db_error(e)) from e
        if not result.rows:
            raise EmptyResultError(
                "The query ran successfully but returned 0 rows "
                f"(columns: {', '.join(result.columns)})."
            )
        return result.as_text(), result.as_artifact()

    return execute_sql


def make_error_handler(dialect: str):
    """Turn a tool exception into feedback the LLM can act on."""

    def handle(error: Exception) -> str:
        if isinstance(error, EmptyResultError):
            return (
                f"EMPTY_RESULT: {error}\n"
                "If you expected data, a filter is probably wrong. Check: exact string values "
                "and letter case (compare with the 'values' listed in the schema), date formats "
                "(look at the sample rows), JOIN keys, and overly strict WHERE/HAVING clauses. "
                "Fix the query and call execute_sql again. If 0 rows really is the correct "
                "answer, reply in plain text instead of calling the tool."
            )
        if isinstance(error, SQLQueryError):
            return (
                f"SQL_ERROR: {error}\n"
                "Read the error, fix its cause (table and column names must match the schema "
                f"exactly; use {dialect} syntax and functions), then call execute_sql again "
                "with the corrected query. Do not resend the same query."
            )
        return f"TOOL_ERROR: {type(error).__name__}: {error}\nFix the query and try again."

    return handle
