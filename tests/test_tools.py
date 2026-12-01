import pytest

from sql_agent.tools import EmptyResultError, SQLQueryError, make_error_handler, make_execute_sql_tool


def test_schema_lists_tables_keys_values_and_samples(db):
    schema = db.describe()
    for table in ("customers", "orders", "order_items", "products"):
        assert f"Table: {table}" in schema
    assert "customer_id INTEGER -> customers.customer_id" in schema
    assert "values: 'cancelled', 'completed', 'refunded', 'shipped'" in schema
    assert "sample rows:" in schema


def test_execute_sql_returns_rows(db):
    out = make_execute_sql_tool(db).invoke({"query": "SELECT channel FROM orders GROUP BY channel"})
    assert out.startswith("3 row(s)")


def test_execute_sql_raises_on_db_error(db):
    with pytest.raises(SQLQueryError, match="no such column: chanel"):
        make_execute_sql_tool(db).invoke({"query": "SELECT chanel FROM orders"})


def test_execute_sql_raises_on_empty_result(db):
    with pytest.raises(EmptyResultError):
        make_execute_sql_tool(db).invoke({"query": "SELECT * FROM orders WHERE status = 'Completed'"})


def test_execute_sql_rejects_writes(db):
    with pytest.raises(SQLQueryError, match="safety check"):
        make_execute_sql_tool(db).invoke({"query": "DELETE FROM orders"})


def test_results_are_capped(db):
    db.max_rows = 5
    out = make_execute_sql_tool(db).invoke({"query": "SELECT order_id FROM orders"})
    assert out.startswith("5 row(s) (showing the first 5; more rows exist)")


def test_error_messages_tell_the_model_how_to_fix(db):
    handle = make_error_handler("sqlite")
    assert handle(SQLQueryError("x")).startswith("SQL_ERROR: x")
    assert "sqlite syntax" in handle(SQLQueryError("x"))
    assert handle(EmptyResultError("y")).startswith("EMPTY_RESULT: y")
    assert handle(ValueError("z")).startswith("TOOL_ERROR: ValueError")
