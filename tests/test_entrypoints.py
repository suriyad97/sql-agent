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


def test_agentcore_entrypoint_uses_session_as_thread(settings, db, monkeypatch):
    pytest.importorskip("bedrock_agentcore")
    import app.agentcore_main as entry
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


def test_sqlite_checkpointer_persists(tmp_path, settings):
    pytest.importorskip("langgraph.checkpoint.sqlite")
    saver = make_checkpointer(replace(settings, checkpointer="sqlite",
                                      checkpoint_path=str(tmp_path / "cp.db")))
    assert type(saver).__name__ == "SqliteSaver"
    assert (tmp_path / "cp.db").exists()


def test_unknown_checkpointer_is_rejected(settings):
    with pytest.raises(ValueError, match="Unknown CHECKPOINTER"):
        make_checkpointer(replace(settings, checkpointer="redis"))
