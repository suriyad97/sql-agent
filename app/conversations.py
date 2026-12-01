"""Saved conversations for the web UI.

Each turn stores the question and the step events the agent streamed for it
(see app/events.py), so the UI can list past conversations and reopen one
exactly as it looked, by replaying the same events.

Stored in the app's own database (APP_DATABASE_URL): Postgres on RDS in AWS,
or data/app.db locally. That is separate from the database the agent queries
(DATABASE_URL), and from the agent's memory (the checkpointer), which holds
the messages the model sees on follow-up questions.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

TITLE_LENGTH = 80

metadata = MetaData()

conversations = Table(
    "conversations", metadata,
    Column("id", String(200), primary_key=True),        # = the session / thread id
    Column("title", Text, nullable=False),               # the first question
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

turns = Table(
    "turns", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("conversation_id", String(200), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
    Column("question", Text, nullable=False),
    Column("status", String(20), nullable=False),        # done | failed | stopped
    Column("events", JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("ix_turns_conversation", "conversation_id", "id"),
)


def turn_status(events: list[dict]) -> str:
    """done: the agent finished (even if it couldn't answer); failed: the run crashed;
    stopped: the stream ended early, e.g. the user pressed Stop."""
    types = {e.get("type") for e in events}
    if "summary" in types:
        return "done"
    if "failed" in types:
        return "failed"
    return "stopped"


def _title(question: str) -> str:
    text = " ".join(question.split())
    return text if len(text) <= TITLE_LENGTH else text[: TITLE_LENGTH - 1].rstrip() + "…"


def _iso(value: datetime) -> str:
    # SQLite hands timestamps back without a timezone; they were written in UTC.
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()


class ConversationStore:
    def __init__(self, url: str):
        parsed = make_url(url)
        if parsed.get_backend_name() == "sqlite" and parsed.database not in (None, "", ":memory:"):
            Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(url, pool_pre_ping=True)
        metadata.create_all(self.engine)  # creates the two tables if they don't exist

    def save_turn(self, conversation_id: str, question: str, events: list[dict]) -> None:
        now = datetime.now(UTC)
        with self.engine.begin() as conn:
            touched = conn.execute(
                update(conversations).where(conversations.c.id == conversation_id).values(updated_at=now)
            ).rowcount
            if not touched:
                conn.execute(insert(conversations).values(
                    id=conversation_id, title=_title(question), created_at=now, updated_at=now))
            conn.execute(insert(turns).values(
                conversation_id=conversation_id, question=question,
                status=turn_status(events), events=events, created_at=now))

    def list(self, limit: int = 100) -> list[dict]:
        """Most recently used first."""
        count = (
            select(turns.c.conversation_id, func.count().label("turns"))
            .group_by(turns.c.conversation_id).subquery()
        )
        query = (
            select(conversations, func.coalesce(count.c.turns, 0).label("turns"))
            .outerjoin(count, count.c.conversation_id == conversations.c.id)
            .order_by(conversations.c.updated_at.desc())
            .limit(limit)
        )
        with self.engine.connect() as conn:
            return [
                {"id": r.id, "title": r.title, "created_at": _iso(r.created_at),
                 "updated_at": _iso(r.updated_at), "turns": r.turns}
                for r in conn.execute(query)
            ]

    def get(self, conversation_id: str) -> dict | None:
        with self.engine.connect() as conn:
            conv = conn.execute(select(conversations).where(conversations.c.id == conversation_id)).first()
            if conv is None:
                return None
            rows = conn.execute(
                select(turns).where(turns.c.conversation_id == conversation_id).order_by(turns.c.id)
            )
            return {
                "id": conv.id, "title": conv.title,
                "created_at": _iso(conv.created_at), "updated_at": _iso(conv.updated_at),
                "turns": [
                    {"question": t.question, "status": t.status, "events": t.events,
                     "created_at": _iso(t.created_at)}
                    for t in rows
                ],
            }

    def delete(self, conversation_id: str) -> bool:
        with self.engine.begin() as conn:
            conn.execute(delete(turns).where(turns.c.conversation_id == conversation_id))
            return conn.execute(delete(conversations).where(conversations.c.id == conversation_id)).rowcount > 0


def record_turn(store: ConversationStore, conversation_id: str, question: str,
                events: Iterator[dict]) -> Iterator[dict]:
    """Pass the agent's events through unchanged, then save the turn.

    Saving happens in `finally`, so a turn the user stopped midway is kept too
    (with the steps it got through). A storage problem is logged, never shown
    to the user as a failed answer.
    """
    seen: list[dict] = []
    try:
        for event in events:
            seen.append(event)
            yield event
    finally:
        try:
            store.save_turn(conversation_id, question, seen)
        except Exception:
            logger.exception("could not save turn for conversation %s", conversation_id)
