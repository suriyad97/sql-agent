import sqlite3
from dataclasses import replace

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from sql_agent.orchestration import build_graph

from .conftest import GOOD_SQL, scripted, sql_call


def tool_messages(state):
    return [m for m in state["messages"] if isinstance(m, ToolMessage)]


def test_graph_shape(settings, db):
    graph = build_graph(settings, db=db, model=scripted()).get_graph()
    edges = {(e.source, e.target) for e in graph.edges}
    assert ("execute_sql", "query_generator") in edges   # the recovery loop
    assert ("execute_sql", "summarize") in edges
    assert ("query_generator", "summarize") in edges


def test_recovers_from_syntax_error_and_empty_result(settings, db):
    model = scripted(
        sql_call("SELECT chanel, COUNT(*) FROM orders GROUP BY chanel", "1"),          # bad column
        sql_call("SELECT channel, COUNT(*) FROM orders WHERE status = 'Completed' "
                 "GROUP BY channel", "2"),                                            # wrong case -> 0 rows
        sql_call(GOOD_SQL, "3"),                                                      # fixed
        AIMessage("Web leads completed orders."),                                     # summary
    )
    state = build_graph(settings, db=db, model=model).invoke({"question": "Completed orders by channel?"})

    results = tool_messages(state)
    assert [m.status for m in results] == ["error", "error", "success"]
    assert results[0].content.startswith("SQL_ERROR:") and "chanel" in results[0].content
    assert results[1].content.startswith("EMPTY_RESULT:")
    assert results[2].content.startswith("3 row(s)")
    assert state["attempts"] == 3
    assert state["sql"] == GOOD_SQL
    assert state["summary"] == "Web leads completed orders."


def test_gives_up_after_max_attempts(settings, db):
    model = scripted(
        sql_call("SELECT * FROM missing_table", "1"),
        sql_call("SELECT * FROM missing_table", "2"),
        AIMessage("Sorry, I could not answer that."),
    )
    app = build_graph(replace(settings, max_attempts=2), db=db, model=model)
    state = app.invoke({"question": "Anything?"})
    assert [m.status for m in tool_messages(state)] == ["error", "error"]
    assert state["attempts"] == 2
    assert state["summary"] == "Sorry, I could not answer that."


def test_answer_without_sql_goes_straight_to_summary(settings, db):
    model = scripted(AIMessage("The schema has no marketing spend data."))
    state = build_graph(settings, db=db, model=model).invoke({"question": "What was our ROAS?"})
    assert tool_messages(state) == []
    assert state["sql"] == ""
    assert state["summary"] == "The schema has no marketing spend data."


def test_writes_are_blocked_end_to_end(settings, db, db_path):
    model = scripted(sql_call("DELETE FROM orders", "1"), AIMessage("I can only read data."))
    state = build_graph(replace(settings, max_attempts=1), db=db, model=model).invoke({"question": "Delete orders"})
    assert "safety check" in tool_messages(state)[0].content
    assert sqlite3.connect(db_path).execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 2500


def test_follow_up_question_keeps_context(settings, db):
    model = scripted(
        sql_call(GOOD_SQL, "1"), AIMessage("first"),
        sql_call("SELECT COUNT(*) AS n FROM orders WHERE channel = 'web'", "2"), AIMessage("second"),
    )
    app = build_graph(settings, db=db, model=model, checkpointer=InMemorySaver())
    cfg = {"configurable": {"thread_id": "t"}}
    app.invoke({"question": "Orders by channel?"}, cfg)
    state = app.invoke({"question": "Just web?"}, cfg)
    assert state["summary"] == "second" and state["attempts"] == 1
    assert len(tool_messages(state)) == 2  # history from both turns


def test_prompts_load_from_files():
    from sql_agent import prompts
    assert "{schema}" in prompts.load("query_generator")
    assert "{result}" in prompts.load("summary")
    assert "{error}" in prompts.load("failure")


class _RecordingModel:
    """Records the options bind_tools receives."""

    def __init__(self):
        self.options = None

    def invoke(self, messages):
        return AIMessage("done")


class _DeclaresParallel(_RecordingModel):
    def bind_tools(self, tools, tool_choice=None, parallel_tool_calls=None, **kwargs):
        self.options = {"parallel_tool_calls": parallel_tool_calls, **kwargs}
        return self


class _KwargsOnly(_RecordingModel):  # like ChatBedrockConverse: unknown options fail at call time
    def bind_tools(self, tools, tool_choice=None, **kwargs):
        self.options = kwargs
        return self


def test_parallel_tool_calls_only_sent_to_models_that_declare_it():
    from sql_agent.agents.query_generator import make_query_generator

    declares, kwargs_only = _DeclaresParallel(), _KwargsOnly()
    make_query_generator(declares, [], max_rows=5, max_attempts=2)
    make_query_generator(kwargs_only, [], max_rows=5, max_attempts=2)
    assert declares.options == {"parallel_tool_calls": False}
    assert kwargs_only.options == {}
