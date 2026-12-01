"""Turn a graph run into simple, JSON-safe step events.

One source of truth for "what happened": the CLI prints these events and the
web UI receives them over Server-Sent Events from app/agentcore_main.py.
The TypeScript types for these events live in ui/src/types.ts; keep them in sync.

    {"type": "schema",  "tables": 4, "dialect": "sqlite"}
    {"type": "attempt", "attempt": 1, "sql": "SELECT ..."}
    {"type": "error",   "attempt": 1, "kind": "sql_error" | "empty_result" | "tool_error", "message": "..."}
    {"type": "rows",    "attempt": 2, "columns": [...], "rows": [[...]], "truncated": false}
    {"type": "no_sql",  "message": "..."}       the LLM answered without running SQL
    {"type": "summary", "summary": "...", "sql": "...", "attempts": 2}
    {"type": "failed",  "message": "..."}       the run itself crashed
"""

from __future__ import annotations

from collections.abc import Iterator

_ERROR_KINDS = {"SQL_ERROR": "sql_error", "EMPTY_RESULT": "empty_result", "TOOL_ERROR": "tool_error"}


def _error_event(attempt: int, content: str) -> dict:
    first_line = content.splitlines()[0] if content else ""
    prefix, _, rest = first_line.partition(":")
    kind = _ERROR_KINDS.get(prefix.strip())
    if kind is None:
        return {"type": "error", "attempt": attempt, "kind": "tool_error", "message": first_line}
    return {"type": "error", "attempt": attempt, "kind": kind, "message": rest.strip()}


def stream_events(graph, question: str, config: dict) -> Iterator[dict]:
    attempt = 0
    try:
        for step in graph.stream({"question": question}, config, stream_mode="updates"):
            for node, update in step.items():
                if not update:
                    continue

                if node == "inspect_schema" and "schema" in update:
                    yield {
                        "type": "schema",
                        "tables": update["schema"].count("Table: "),
                        "dialect": update["dialect"],
                    }

                elif node == "query_generator":
                    msg = update["messages"][-1]
                    if msg.tool_calls:
                        attempt = update.get("attempts", attempt + 1)
                        for call in msg.tool_calls:
                            yield {"type": "attempt", "attempt": attempt,
                                   "sql": call["args"].get("query", "")}
                    else:
                        yield {"type": "no_sql", "message": msg.text}

                elif node == "execute_sql":
                    for msg in update["messages"]:
                        if msg.status == "error":
                            yield _error_event(attempt, msg.content)
                        else:
                            data = msg.artifact or {"columns": [], "rows": [], "truncated": False}
                            yield {"type": "rows", "attempt": attempt, **data}

                elif node == "summarize":
                    yield {"type": "summary", "summary": update["summary"],
                           "sql": update.get("sql", ""), "attempts": attempt}
    except Exception as e:  # report instead of cutting the stream off mid-way
        yield {"type": "failed", "message": f"{type(e).__name__}: {e}"}
