"""Conversation memory (building block 4): which checkpointer keeps each
thread's history so follow-up questions have context.

    CHECKPOINTER=memory   in-process, lost on restart (default)
    CHECKPOINTER=sqlite   saved to a file; needs: pip install -e ".[sqlite-memory]"
On AWS, swap this for AgentCore Memory or a Postgres checkpointer.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from .config import Settings, data_dir


def make_checkpointer(settings: Settings):
    if settings.checkpointer == "memory":
        return InMemorySaver()
    if settings.checkpointer == "sqlite":
        try:
            from langgraph.checkpoint.sqlite import SqliteSaver
        except ImportError as e:
            raise RuntimeError(
                'CHECKPOINTER=sqlite needs the extra package: pip install -e ".[sqlite-memory]"'
            ) from e
        path = Path(settings.checkpoint_path or data_dir() / "checkpoints.db")
        path.parent.mkdir(parents=True, exist_ok=True)
        return SqliteSaver(sqlite3.connect(path, check_same_thread=False))
    raise ValueError(f"Unknown CHECKPOINTER={settings.checkpointer!r} (use memory or sqlite)")
