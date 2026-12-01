import pytest
from sqlalchemy import text

from sql_agent.guardrails import UnsafeQueryError, validate_read_only


@pytest.mark.parametrize("sql", [
    "SELECT 1",
    "with t as (select 1) select * from t",
    "SELECT 'drop table x' AS note;",
    "SELECT REPLACE(status, '_', ' ') FROM orders",
    "SELECT created_at, updated_by FROM t",
])
def test_allows_reads(sql):
    validate_read_only(sql)


@pytest.mark.parametrize("sql", [
    "DROP TABLE orders",
    "SELECT 1; DELETE FROM orders",
    "UPDATE orders SET status='x'",
    "WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d",
    "PRAGMA table_info(orders)",
    "",
])
def test_blocks_writes(sql):
    with pytest.raises(UnsafeQueryError):
        validate_read_only(sql)


def test_database_session_refuses_writes_even_without_the_check(db):
    with pytest.raises(Exception, match="readonly|read-only|query_only"):
        with db.engine.connect() as conn:
            conn.execute(text("DELETE FROM orders"))
