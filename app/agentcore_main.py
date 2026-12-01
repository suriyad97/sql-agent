"""Entry point for Amazon Bedrock AgentCore Runtime (and any container host).

Serves POST /invocations and GET /ping on port 8080.

    python -m app.agentcore_main                 # run locally
    curl -X POST localhost:8080/invocations -H "Content-Type: application/json" \
         -d '{"prompt": "Top 5 categories by revenue in 2025?"}'

Request:  {"prompt": "<business question>", "stream": false}
Response: {"summary": "...", "sql": "...", "attempts": 2}

With "stream": true the response is Server-Sent Events, one step at a time
(the web UI uses this). Event shapes are documented in app/events.py.

Calls with the same session id (header X-Amzn-Bedrock-AgentCore-Runtime-Session-Id)
share conversation memory, so follow-up questions work.
"""

from __future__ import annotations

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from dotenv import load_dotenv

load_dotenv()

from app.events import stream_events  # noqa: E402
from sql_agent.config import Settings  # noqa: E402
from sql_agent.memory import make_checkpointer  # noqa: E402
from sql_agent.observability import run_config, setup_tracing  # noqa: E402
from sql_agent.orchestration import build_graph  # noqa: E402
from sql_agent.sample_db import ensure_sample_db  # noqa: E402

app = BedrockAgentCoreApp()
_graph = None


def get_graph():
    """Build the graph on first use, so the server starts fast and /ping answers."""
    global _graph
    if _graph is None:
        settings = Settings.from_env()
        setup_tracing(settings)
        ensure_sample_db(settings)
        _graph = build_graph(settings, checkpointer=make_checkpointer(settings))
    return _graph


@app.entrypoint
def invoke(payload, context=None):
    payload = payload or {}
    question = str(payload.get("prompt", "")).strip()
    if not question:
        return {"error": 'Send a JSON body like {"prompt": "<business question>"}'}
    thread_id = getattr(context, "session_id", None) or "default"
    config = run_config(thread_id, source="agentcore", streaming=bool(payload.get("stream")))

    if payload.get("stream"):
        # A generator: AgentCore sends each event to the client as it happens (SSE).
        return stream_events(get_graph(), question, config)

    state = get_graph().invoke({"question": question}, config)
    return {"summary": state["summary"], "sql": state["sql"], "attempts": state["attempts"]}


if __name__ == "__main__":
    app.run()
