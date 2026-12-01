"""The query generator: an LLM with the execute_sql tool attached.

It writes SQL for the question, and rewrites it when the tool reports an
error or an empty result (the message history carries that feedback).
"""

from __future__ import annotations

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage
from langchain_core.tools import BaseTool

from .. import prompts
from ..state import SQLAgentState


def make_query_generator(
    model: BaseChatModel, tools: list[BaseTool], *, max_rows: int, max_attempts: int
):
    # One query per turn keeps the retry loop easy to follow.
    try:
        llm = model.bind_tools(tools, parallel_tool_calls=False)
    except (TypeError, ValueError, NotImplementedError):
        llm = model.bind_tools(tools)
    template = prompts.load("query_generator")

    def query_generator(state: SQLAgentState):
        system = SystemMessage(
            template.format(
                dialect=state["dialect"],
                schema=state["schema"],
                max_rows=max_rows,
                attempt=state["attempts"] + 1,
                max_attempts=max_attempts,
            )
        )
        response = llm.invoke([system, *state["messages"]])
        update: dict = {"messages": [response]}
        if response.tool_calls:
            update["attempts"] = state["attempts"] + 1
        return update

    return query_generator
