from dataclasses import replace

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from sql_agent import observability
from sql_agent.observability import run_config, setup_tracing
from sql_agent.orchestration import build_graph

from .conftest import GOOD_SQL, scripted, sql_call


@pytest.fixture(autouse=True)
def fresh_tracing(monkeypatch):
    """Each test starts with tracing not yet set up and a clean environment."""
    monkeypatch.setattr(observability, "_active", None)
    for var in ("LANGSMITH_TRACING", "LANGSMITH_API_KEY", "LANGSMITH_PROJECT",
                "LANGCHAIN_CALLBACKS_BACKGROUND", "PHOENIX_COLLECTOR_ENDPOINT"):
        monkeypatch.delenv(var, raising=False)


def test_none_keeps_langsmith_off(settings, monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")  # set elsewhere by mistake
    assert setup_tracing(settings) == "none"
    import os
    assert os.environ["LANGSMITH_TRACING"] == "false"


def test_unknown_backend_is_rejected(settings):
    with pytest.raises(ValueError, match="Unknown TRACING"):
        setup_tracing(replace(settings, tracing="datadog"))


def test_langsmith_needs_an_api_key(settings):
    with pytest.raises(RuntimeError, match="LANGSMITH_API_KEY"):
        setup_tracing(replace(settings, tracing="langsmith"))


def test_langsmith_turns_on_tracing(settings, monkeypatch):
    import os
    monkeypatch.setenv("LANGSMITH_API_KEY", "lsv2_test")
    assert setup_tracing(replace(settings, tracing="langsmith", tracing_project="demo")) == "langsmith"
    assert os.environ["LANGSMITH_TRACING"] == "true"
    assert os.environ["LANGSMITH_PROJECT"] == "demo"
    assert os.environ["LANGCHAIN_CALLBACKS_BACKGROUND"] == "false"


def test_setup_runs_once(settings):
    assert setup_tracing(settings) == "none"
    assert setup_tracing(replace(settings, tracing="langsmith")) == "none"  # no second setup, no error


def test_run_config_labels_runs():
    cfg = run_config("t-1", source="eval", case="revenue-2025")
    assert cfg["configurable"] == {"thread_id": "t-1"}
    assert cfg["run_name"] == "sql-agent:eval"
    assert cfg["tags"] == ["sql-agent", "eval"]
    assert cfg["metadata"] == {"thread_id": "t-1", "source": "eval", "case": "revenue-2025"}


def test_run_config_keeps_conversation_memory(settings, db):
    app = build_graph(settings, db=db, checkpointer=InMemorySaver(), model=scripted(
        sql_call(GOOD_SQL, "1"), AIMessage("a"), sql_call(GOOD_SQL, "2"), AIMessage("b")))
    app.invoke({"question": "first"}, run_config("t", source="test"))
    state = app.invoke({"question": "second"}, run_config("t", source="test"))
    assert state["summary"] == "b" and len(state["messages"]) == 8  # both turns kept


def test_phoenix_records_graph_llm_and_tool_spans(settings, db, monkeypatch):
    pytest.importorskip("phoenix.otel")
    from openinference.instrumentation.langchain import LangChainInstrumentor
    from opentelemetry import trace
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    monkeypatch.setenv("PHOENIX_COLLECTOR_ENDPOINT", "http://127.0.0.1:9/v1/traces")  # nothing listens
    assert setup_tracing(replace(settings, tracing="phoenix")) == "phoenix"
    captured = InMemorySpanExporter()
    trace.get_tracer_provider().add_span_processor(SimpleSpanProcessor(captured))
    try:
        app = build_graph(settings, db=db, model=scripted(
            sql_call("SELECT chanel FROM orders", "1"), sql_call(GOOD_SQL, "2"), AIMessage("Web leads.")))
        app.invoke({"question": "Orders by channel?"}, run_config("t", source="test", case="demo"))
    finally:
        LangChainInstrumentor().uninstrument()

    spans = captured.get_finished_spans()
    names = [s.name for s in spans]
    for step in ("inspect_schema", "query_generator", "execute_sql", "summarize"):
        assert step in names, f"no span for {step}: {names}"
    assert names.count("query_generator") == 2  # the retry is visible in the trace
    kinds = {s.attributes.get("openinference.span.kind") for s in spans}
    assert {"CHAIN", "LLM", "TOOL"} <= kinds
    root = next(s for s in spans if s.parent is None)
    assert root.name == "sql-agent:test"
    assert '"case": "demo"' in root.attributes.get("metadata", "")
