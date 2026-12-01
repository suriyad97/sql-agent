from dataclasses import replace
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from sql_agent.memory import make_checkpointer
from sql_agent.orchestration import build_graph

from .conftest import GOOD_SQL, scripted, sql_call


def test_cli_prints_each_step(settings, db, capsys):
    from app.cli import ask

    model = scripted(sql_call("SELECT chanel FROM orders", "1"), sql_call(GOOD_SQL, "2"), AIMessage("Done."))
    final = ask(build_graph(settings, db=db, model=model), "Completed orders by channel?", {})
    out = capsys.readouterr().out
    assert "[inspect_schema] read 4 tables (sqlite)" in out
    assert "SQL_ERROR: no such column: chanel" in out
    assert "[execute_sql] OK: 3 row(s)" in out
    assert final["summary"] == "Done."


def test_agentcore_entrypoint_uses_session_as_thread(entry, settings, db, monkeypatch):
    from langgraph.checkpoint.memory import InMemorySaver

    model = scripted(sql_call(GOOD_SQL, "1"), AIMessage("first"),
                     sql_call("SELECT 1 AS one", "2"), AIMessage("second"))
    monkeypatch.setattr(entry, "_graph", build_graph(settings, db=db, model=model,
                                                     checkpointer=InMemorySaver()))
    ctx = SimpleNamespace(session_id="session-123")
    first = entry.invoke({"prompt": "Orders by channel?"}, ctx)
    assert first == {"summary": "first", "sql": GOOD_SQL, "attempts": 1}
    second = entry.invoke({"prompt": "And now?"}, ctx)
    assert second["summary"] == "second"
    assert entry.invoke({}, ctx)["error"].startswith("Send a JSON body")
    saved = entry.invoke({"action": "get_conversation", "conversation_id": "session-123"})
    assert [t["question"] for t in saved["turns"]] == ["Orders by channel?", "And now?"]


def test_streamed_turns_are_saved_and_can_be_listed_opened_and_deleted(entry, settings, db, monkeypatch):
    from langgraph.checkpoint.memory import InMemorySaver

    saver = InMemorySaver()
    model = scripted(sql_call(GOOD_SQL, "1"), AIMessage("Web leads."))
    monkeypatch.setattr(entry, "_graph", build_graph(settings, db=db, model=model, checkpointer=saver))
    ctx = SimpleNamespace(session_id="ui-session-abc")

    streamed = list(entry.invoke({"prompt": "Orders by channel?", "stream": True}, ctx))
    assert streamed[-1]["type"] == "summary"

    listed = entry.invoke({"action": "list_conversations"})["conversations"]
    assert [(c["id"], c["title"], c["turns"]) for c in listed] == [("ui-session-abc", "Orders by channel?", 1)]

    conv = entry.invoke({"action": "get_conversation", "conversation_id": "ui-session-abc"})
    assert conv["turns"][0]["status"] == "done"
    assert conv["turns"][0]["events"] == streamed            # the UI replays exactly what it saw

    thread = {"configurable": {"thread_id": "ui-session-abc"}}
    assert saver.get_tuple(thread) is not None
    assert entry.invoke({"action": "delete_conversation", "conversation_id": "ui-session-abc"}) == {"deleted": True}
    assert saver.get_tuple(thread) is None                   # the agent forgets it too
    assert entry.invoke({"action": "list_conversations"}) == {"conversations": []}


def test_conversation_actions_reject_bad_requests(entry):
    assert "needs a conversation_id" in entry.invoke({"action": "get_conversation"})["error"]
    assert "No saved conversation" in entry.invoke({"action": "get_conversation", "conversation_id": "nope"})["error"]
    assert "Unknown action" in entry.invoke({"action": "drop_everything"})["error"]


def test_sqlite_checkpointer_persists(tmp_path, settings):
    pytest.importorskip("langgraph.checkpoint.sqlite")
    saver = make_checkpointer(replace(settings, checkpointer="sqlite",
                                      checkpoint_path=str(tmp_path / "cp.db")))
    assert type(saver).__name__ == "SqliteSaver"
    assert (tmp_path / "cp.db").exists()


def test_postgres_checkpointer_needs_a_postgres_url(settings):
    with pytest.raises(RuntimeError, match="APP_DATABASE_URL"):
        make_checkpointer(replace(settings, checkpointer="postgres"))
    with pytest.raises(RuntimeError, match="APP_DATABASE_URL"):
        make_checkpointer(replace(settings, checkpointer="postgres", app_database_url="sqlite:///x.db"))


def test_unknown_checkpointer_is_rejected(settings):
    with pytest.raises(ValueError, match="Unknown CHECKPOINTER"):
        make_checkpointer(replace(settings, checkpointer="redis"))
