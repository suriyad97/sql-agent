"""The graph's state (building block 4) and small helpers to read it."""

from __future__ import annotations

from langchain_core.messages import AIMessage, AnyMessage, ToolMessage
from langgraph.graph import MessagesState


class SQLAgentState(MessagesState):
    question: str   # the business question for this run
    dialect: str    # sqlite, postgresql, mysql, ...
    schema: str     # text description produced by inspect_schema
    attempts: int   # SQL executions so far in this run
    sql: str        # the query the summary is based on
    summary: str    # final answer for the user


def trailing_tool_messages(messages: list[AnyMessage]) -> list[ToolMessage]:
    """ToolMessages produced by the most recent execute_sql step."""
    out = []
    for msg in reversed(messages):
        if not isinstance(msg, ToolMessage):
            break
        out.append(msg)
    return list(reversed(out))


def sql_for_tool_message(messages: list[AnyMessage], tool_msg: ToolMessage) -> str:
    """The SQL the model sent in the tool call that produced tool_msg."""
    for msg in reversed(messages):
        if isinstance(msg, AIMessage):
            for call in msg.tool_calls:
                if call["id"] == tool_msg.tool_call_id:
                    return call["args"].get("query", "")
    return ""
