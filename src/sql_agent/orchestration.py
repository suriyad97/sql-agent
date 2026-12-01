"""Control flow (building block 5): the LangGraph graph with tool-calling
error recovery.

    START
      |
    inspect_schema            read tables, columns, keys, sample rows (code)
      |
    query_generator  <-----+  LLM writes SQL and calls the execute_sql tool
      |                    |
      | tool call?         | SQL_ERROR / EMPTY_RESULT and attempts left:
      v                    | the error ToolMessage goes back to the LLM
    execute_sql  ----------+
      |
      | rows returned (or out of attempts, or LLM answered without SQL)
      v
    summarize                 LLM turns the rows into business findings
      |
     END
"""

from __future__ import annotations

from typing import Literal

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from .agents import make_query_generator, make_summarizer
from .config import Settings
from .state import SQLAgentState, trailing_tool_messages
from .tools import Database, make_error_handler, make_execute_sql_tool


def create_model(settings: Settings) -> BaseChatModel:
    return init_chat_model(settings.model, temperature=0)


def build_graph(
    settings: Settings | None = None,
    *,
    db: Database | None = None,
    model: BaseChatModel | None = None,
    checkpointer=None,
):
    settings = settings or Settings.from_env()
    db = db or Database.from_settings(settings)
    model = model or create_model(settings)
    max_attempts = settings.max_attempts

    execute_sql = make_execute_sql_tool(db)

    # ---------------------------------------------------------------- nodes
    def inspect_schema(state: SQLAgentState):
        question = state.get("question") or ""
        update: dict = {"attempts": 0, "sql": "", "summary": ""}
        if question:
            update["messages"] = [HumanMessage(question)]
        else:  # e.g. started from LangGraph Studio with only a message
            last_human = next(m for m in reversed(state["messages"]) if isinstance(m, HumanMessage))
            update["question"] = last_human.text
        if not state.get("schema"):  # inspect once per thread
            update["schema"] = db.describe()
            update["dialect"] = db.dialect
        return update

    query_generator = make_query_generator(
        model, [execute_sql], max_rows=db.max_rows, max_attempts=max_attempts
    )
    # When the tool raises, handle_tool_errors turns the exception into a
    # ToolMessage(status="error") instead of crashing the run.
    execute_sql_node = ToolNode(
        [execute_sql], name="execute_sql", handle_tool_errors=make_error_handler(db.dialect)
    )
    summarize = make_summarizer(model)

    # ---------------------------------------------------------------- edges
    def route_after_generator(state: SQLAgentState) -> Literal["execute_sql", "summarize"]:
        return "execute_sql" if state["messages"][-1].tool_calls else "summarize"

    def route_after_execution(state: SQLAgentState) -> Literal["query_generator", "summarize"]:
        results = trailing_tool_messages(state["messages"])
        if any(m.status != "error" for m in results):
            return "summarize"           # got data
        if state["attempts"] >= max_attempts:
            return "summarize"           # give up gracefully
        return "query_generator"         # send the error back for self-correction

    builder = StateGraph(SQLAgentState)
    builder.add_node("inspect_schema", inspect_schema)
    builder.add_node("query_generator", query_generator)
    builder.add_node("execute_sql", execute_sql_node)
    builder.add_node("summarize", summarize)

    builder.add_edge(START, "inspect_schema")
    builder.add_edge("inspect_schema", "query_generator")
    builder.add_conditional_edges("query_generator", route_after_generator)
    builder.add_conditional_edges("execute_sql", route_after_execution)
    builder.add_edge("summarize", END)

    return builder.compile(checkpointer=checkpointer)
