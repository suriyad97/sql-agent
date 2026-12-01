"""Conversation memory (building block 4): which checkpointer keeps each
thread's history so follow-up questions have context.

    CHECKPOINTER=memory     in-process, lost on restart (default)
    CHECKPOINTER=sqlite     saved to a file; needs: uv sync --extra sqlite-memory
    CHECKPOINTER=postgres   saved in the app's Postgres database (APP_DATABASE_URL),
                            e.g. on Amazon RDS; needs: uv sync --extra postgres-memory
"""

from __future__ import annotations

import atexit
import sqlite3
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy.engine import make_url

from .config import Settings, data_dir


def make_checkpointer(settings: Settings):
    if settings.checkpointer == "memory":
        return InMemorySaver()
    if settings.checkpointer == "sqlite":
        try:
            from langgraph.checkpoint.sqlite import SqliteSaver
        except ImportError as e:
            raise RuntimeError(
                "CHECKPOINTER=sqlite needs the sqlite-memory extra: uv sync --extra sqlite-memory "
                "(add --extra for every other extra you use)"
            ) from e
        path = Path(settings.checkpoint_path or data_dir() / "checkpoints.db")
        path.parent.mkdir(parents=True, exist_ok=True)
        return SqliteSaver(sqlite3.connect(path, check_same_thread=False))
    if settings.checkpointer == "postgres":
        return _postgres_checkpointer(settings.app_database_url)
    raise ValueError(f"Unknown CHECKPOINTER={settings.checkpointer!r} (use memory, sqlite or postgres)")


def _postgres_checkpointer(app_database_url: str):
    if not app_database_url.startswith("postgresql"):
        raise RuntimeError("CHECKPOINTER=postgres needs APP_DATABASE_URL set to a Postgres database")
    try:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
    except ImportError as e:
        raise RuntimeError(
            "CHECKPOINTER=postgres needs the postgres-memory extra: uv sync --extra postgres-memory "
            "(add --extra for every other extra you use)"
        ) from e

    # psycopg wants a plain postgresql:// URL, not SQLAlchemy's postgresql+psycopg://
    conninfo = make_url(app_database_url).set(drivername="postgresql").render_as_string(hide_password=False)
    pool = ConnectionPool(
        conninfo,
        max_size=10,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=True,
    )
    atexit.register(pool.close)  # otherwise shutdown waits ~5 s per pool thread
    saver = PostgresSaver(pool)
    saver.setup()  # creates or migrates its tables; safe to run every start
    return saver
