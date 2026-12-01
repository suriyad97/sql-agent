"""Database access: schema inspection and guarded, read-only query execution.

Works with any SQLAlchemy-supported database. Set DATABASE_URL, e.g.
    postgresql+psycopg://readonly_user:pw@localhost:5432/shop
    mysql+pymysql://readonly_user:pw@localhost:3306/shop
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import MetaData, String, Table, create_engine, inspect, select

from ..config import Settings
from ..guardrails import enforce_read_only_sessions, validate_read_only


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool

    def as_text(self) -> str:
        """Compact pipe-separated table the LLM can read."""
        note = f" (showing the first {len(self.rows)}; more rows exist)" if self.truncated else ""
        lines = [f"{len(self.rows)} row(s){note}", " | ".join(self.columns)]
        lines += [" | ".join(fmt_value(v) for v in row) for row in self.rows]
        return "\n".join(lines)

    def as_artifact(self) -> dict:
        """JSON-safe copy of the result for apps (the UI's table). Never sent to the LLM."""
        return {
            "columns": self.columns,
            "rows": [[json_value(v) for v in row] for row in self.rows],
            "truncated": self.truncated,
        }


def json_value(value):
    """Turn database values (Decimal, dates, bytes, ...) into JSON-safe values."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<{len(bytes(value))} bytes>"
    return str(value)


def fmt_value(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    text = str(value)
    return text if len(text) <= 80 else text[:77] + "..."


class Database:
    def __init__(
        self,
        url: str,
        *,
        max_rows: int = 50,
        sample_rows: int = 3,
        distinct_values_limit: int = 12,
        include_tables: tuple[str, ...] | list[str] = (),
    ):
        self.url = url
        self.max_rows = max_rows
        self.sample_rows = sample_rows
        self.distinct_values_limit = distinct_values_limit
        self.include_tables = tuple(include_tables)
        self.engine = create_engine(url)
        enforce_read_only_sessions(self.engine)

    @classmethod
    def from_settings(cls, settings: Settings) -> "Database":
        return cls(
            settings.resolved_database_url,
            max_rows=settings.max_rows,
            distinct_values_limit=settings.schema_distinct_limit,
            include_tables=settings.include_tables,
        )

    @property
    def dialect(self) -> str:
        return self.engine.dialect.name

    # ------------------------------------------------------------------ schema
    def table_names(self) -> list[str]:
        names = inspect(self.engine).get_table_names()
        if self.include_tables:
            wanted = {t.lower() for t in self.include_tables}
            names = [n for n in names if n.lower() in wanted]
        return names

    def describe(self) -> str:
        """Columns, types, keys, low-cardinality values and sample rows per table."""
        inspector = inspect(self.engine)
        metadata = MetaData()
        blocks = []
        with self.engine.connect() as conn:
            for name in self.table_names():
                table = Table(name, metadata, autoload_with=conn)
                pks = set(inspector.get_pk_constraint(name).get("constrained_columns") or [])
                fks = {}
                for fk in inspector.get_foreign_keys(name):
                    for col, ref in zip(fk["constrained_columns"], fk["referred_columns"]):
                        fks[col] = f"{fk['referred_table']}.{ref}"

                lines = [f"Table: {name}"]
                for col in table.columns:
                    line = f"  - {col.name} {self._type_name(col.type)}"
                    if col.name in pks:
                        line += " PRIMARY KEY"
                    if col.name in fks:
                        line += f" -> {fks[col.name]}"
                    if isinstance(col.type, String) and self.distinct_values_limit > 0:
                        values = conn.execute(
                            select(col).where(col.isnot(None)).distinct()
                            .limit(self.distinct_values_limit + 1)
                        ).scalars().all()
                        if len(values) <= self.distinct_values_limit:
                            line += "  values: " + ", ".join(repr(v) for v in sorted(values))
                    lines.append(line)

                sample = conn.execute(select(table).limit(self.sample_rows)).fetchall()
                if sample:
                    lines.append("  sample rows:")
                    lines.append("    " + " | ".join(c.name for c in table.columns))
                    lines += ["    " + " | ".join(fmt_value(v) for v in row) for row in sample]
                blocks.append("\n".join(lines))
            conn.rollback()
        return "\n\n".join(blocks) if blocks else "(no tables found)"

    def _type_name(self, col_type) -> str:
        try:
            return col_type.compile(dialect=self.engine.dialect)
        except Exception:
            return type(col_type).__name__

    # ------------------------------------------------------------------ query
    def run_query(self, sql: str) -> QueryResult:
        sql = validate_read_only(sql)
        with self.engine.connect() as conn:
            try:
                # no_parameters: run the SQL exactly as written (no ':name' or '%' handling)
                result = conn.execution_options(no_parameters=True).exec_driver_sql(sql)
                columns = list(result.keys())
                rows = result.fetchmany(self.max_rows + 1)
            finally:
                conn.rollback()  # never keep anything, even if a write slipped through
        truncated = len(rows) > self.max_rows
        return QueryResult(columns, [tuple(r) for r in rows[: self.max_rows]], truncated)
