"""The summarizer: turns the final query result into business findings, or
explains honestly why the question could not be answered."""

from __future__ import annotations

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage

from .. import prompts
from ..state import SQLAgentState, sql_for_tool_message, trailing_tool_messages


def make_summarizer(model: BaseChatModel):
    summary_template = prompts.load("summary")
    failure_template = prompts.load("failure")

    def summarize(state: SQLAgentState):
        messages = state["messages"]
        results = trailing_tool_messages(messages)
        succeeded = [m for m in results if m.status != "error"]

        if not results:  # the LLM answered in plain text (unanswerable / genuinely empty)
            return {"summary": messages[-1].text, "sql": ""}

        if succeeded:
            final = succeeded[-1]
            sql = sql_for_tool_message(messages, final)
            prompt = summary_template.format(
                question=state["question"], sql=sql, result=final.content
            )
        else:  # out of attempts
            last = results[-1]
            sql = sql_for_tool_message(messages, last)
            prompt = failure_template.format(
                attempts=state["attempts"], question=state["question"], sql=sql, error=last.content
            )

        summary = model.invoke([HumanMessage(prompt)]).text
        return {"summary": summary, "sql": sql, "messages": [AIMessage(summary)]}

    return summarize
