import json
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.events import stream_events
from sql_agent.orchestration import build_graph

from .conftest import GOOD_SQL, scripted, sql_call


def run(settings, db, *replies, question="q", checkpointer=None, thread="t"):
    app = build_graph(settings, db=db, model=scripted(*replies), checkpointer=checkpointer)
    return list(stream_events(app, question, {"configurable": {"thread_id": thread}}))


def test_events_describe_the_recovery_loop(settings, db):
    events = run(settings, db,
                 sql_call("SELECT chanel FROM orders", "1"),
                 sql_call("SELECT * FROM orders WHERE status = 'Completed'", "2"),
                 sql_call(GOOD_SQL, "3"),
                 AIMessage("Web leads."))
    assert [e["type"] for e in events] == [
        "schema", "attempt", "error", "attempt", "error", "attempt", "rows", "summary"]
    assert events[0] == {"type": "schema", "tables": 4, "dialect": "sqlite"}
    assert events[2] == {"type": "error", "attempt": 1, "kind": "sql_error",
                         "message": "no such column: chanel"}
    assert events[4]["kind"] == "empty_result"
    rows = events[6]
    assert rows["attempt"] == 3 and rows["columns"] == ["channel", "orders"]
    assert len(rows["rows"]) == 3 and rows["truncated"] is False
    assert events[-1] == {"type": "summary", "summary": "Web leads.", "sql": GOOD_SQL, "attempts": 3}
    json.dumps(events)  # everything must be JSON-safe for the UI


def test_answer_without_sql(settings, db):
    events = run(settings, db, AIMessage("No marketing data here."))
    assert [e["type"] for e in events] == ["schema", "no_sql", "summary"]
    assert events[-1]["sql"] == "" and events[-1]["attempts"] == 0


def test_follow_up_skips_schema_event(settings, db):
    saver = InMemorySaver()
    run(settings, db, sql_call(GOOD_SQL, "1"), AIMessage("a"), checkpointer=saver)
    events = run(settings, db, sql_call(GOOD_SQL, "2"), AIMessage("b"), checkpointer=saver)
    assert events[0]["type"] == "attempt"  # schema is cached per conversation


def test_crash_becomes_failed_event(settings, db):
    class Boom:
        def stream(self, *args, **kwargs):
            raise RuntimeError("model unavailable")
            yield  # pragma: no cover

    assert list(stream_events(Boom(), "q", {})) == [
        {"type": "failed", "message": "RuntimeError: model unavailable"}]


def test_agentcore_streams_when_asked(settings, db, monkeypatch):
    pytest.importorskip("bedrock_agentcore")
    import app.agentcore_main as entry

    monkeypatch.setattr(entry, "_graph", build_graph(
        settings, db=db, model=scripted(sql_call(GOOD_SQL, "1"), AIMessage("done")),
        checkpointer=InMemorySaver()))
    result = entry.invoke({"prompt": "Orders?", "stream": True}, SimpleNamespace(session_id="s"))
    events = list(result)
    assert events[-1]["type"] == "summary" and events[-1]["summary"] == "done"
