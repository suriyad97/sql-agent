"""All settings in one place, read from the environment (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_MODEL = "anthropic:claude-sonnet-5-5"


def data_dir() -> Path:
    """Where the sample database and local checkpoints live."""
    return Path(os.getenv("SQL_AGENT_DATA_DIR", "data")).resolve()


def default_database_path() -> Path:
    return data_dir() / "business.db"


@dataclass(frozen=True)
class Settings:
    model: str = DEFAULT_MODEL
    database_url: str = ""          # empty = bundled sample SQLite database
    max_attempts: int = 4           # SQL executions per question (first try + retries)
    max_rows: int = 50              # rows returned to the LLM per query
    schema_distinct_limit: int = 12 # list text-column values when there are at most this many
    include_tables: tuple[str, ...] = field(default_factory=tuple)
    checkpointer: str = "memory"    # memory | sqlite | postgres
    checkpoint_path: str = ""
    # The app's own database: saved conversations and (CHECKPOINTER=postgres) agent memory.
    # Never the database the agent queries; empty = data/app.db.
    app_database_url: str = ""
    tracing: str = "none"           # none | phoenix | langsmith  (see observability.py)
    tracing_project: str = "sql-agent"

    @property
    def uses_sample_database(self) -> bool:
        return not self.database_url

    @property
    def resolved_database_url(self) -> str:
        return self.database_url or f"sqlite:///{default_database_path().as_posix()}"

    @property
    def resolved_app_database_url(self) -> str:
        return self.app_database_url or f"sqlite:///{(data_dir() / 'app.db').as_posix()}"

    @classmethod
    def from_env(cls) -> "Settings":
        include = os.getenv("INCLUDE_TABLES", "")
        return cls(
            model=os.getenv("MODEL") or DEFAULT_MODEL,
            database_url=os.getenv("DATABASE_URL", "").strip(),
            max_attempts=int(os.getenv("MAX_ATTEMPTS", "4")),
            max_rows=int(os.getenv("MAX_ROWS", "50")),
            schema_distinct_limit=int(os.getenv("SCHEMA_DISTINCT_LIMIT", "12")),
            include_tables=tuple(t.strip() for t in include.split(",") if t.strip()),
            checkpointer=os.getenv("CHECKPOINTER", "memory").strip().lower(),
            checkpoint_path=os.getenv("CHECKPOINT_PATH", "").strip(),
            app_database_url=os.getenv("APP_DATABASE_URL", "").strip(),
            tracing=os.getenv("TRACING", "none").strip().lower(),
            tracing_project=os.getenv("TRACING_PROJECT", "sql-agent").strip() or "sql-agent",
        )
