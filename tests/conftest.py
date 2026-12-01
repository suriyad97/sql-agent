"""Shared fixtures. Tests run offline: a scripted fake model stands in for the LLM."""

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from sql_agent.config import Settings
from sql_agent.sample_db import create_sample_db
from sql_agent.tools import Database


class ScriptedModel(GenericFakeChatModel):
    """Replays a fixed list of replies; ignores bound tools."""

    def bind_tools(self, tools, **kwargs):
        return self


def sql_call(query: str, call_id: str) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": "execute_sql", "args": {"query": query}, "id": call_id}])


def scripted(*replies) -> ScriptedModel:
    return ScriptedModel(messages=iter(replies))


GOOD_SQL = (
    "SELECT channel, COUNT(*) AS orders FROM orders "
    "WHERE status = 'completed' GROUP BY channel ORDER BY orders DESC"
)


@pytest.fixture()
def db_path(tmp_path):
    return create_sample_db(tmp_path / "test.db")


@pytest.fixture()
def db(db_path):
    return Database(f"sqlite:///{db_path.as_posix()}")


@pytest.fixture()
def settings(db_path):
    return Settings(database_url=f"sqlite:///{db_path.as_posix()}", max_attempts=4)
