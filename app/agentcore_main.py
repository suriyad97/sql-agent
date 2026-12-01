"""Entry point for Amazon Bedrock AgentCore Runtime (and any container host).

Serves POST /invocations and GET /ping on port 8080.

    uv run python -m app.agentcore_main          # run locally
    curl -X POST localhost:8080/invocations -H "Content-Type: application/json" \
         -d '{"prompt": "Top 5 categories by revenue in 2025?"}'

Ask a question:
    Request:  {"prompt": "<business question>", "stream": false}
    Response: {"summary": "...", "sql": "...", "attempts": 2}
    With "stream": true the response is Server-Sent Events, one step at a time
    (the web UI uses this). Event shapes are documented in app/events.py.

Calls with the same session id (header X-Amzn-Bedrock-AgentCore-Runtime-Session-Id)
are one conversation: they share the agent's memory, so follow-up questions work,
and every question is saved (app/conversations.py).

Saved conversations (the UI's history). AgentCore Runtime exposes only
/invocations, so these are actions on the same endpoint:
    {"action": "list_conversations"}                            -> {"conversations": [...]}
    {"action": "get_conversation", "conversation_id": "..."}    -> {"id", "title", "turns": [...]}
    {"action": "delete_conversation", "conversation_id": "..."} -> {"deleted": true}

There is no sign-in yet: anyone who can reach this endpoint can read and
delete every saved conversation. Add authentication before exposing it.
"""

from __future__ import annotations

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from dotenv import load_dotenv

load_dotenv()

from app.conversations import ConversationStore, record_turn  # noqa: E402
from app.events import stream_events  # noqa: E402
from sql_agent.config import Settings  # noqa: E402
from sql_agent.memory import make_checkpointer  # noqa: E402
from sql_agent.observability import run_config, setup_tracing  # noqa: E402
from sql_agent.orchestration import build_graph  # noqa: E402
from sql_agent.sample_db import ensure_sample_db  # noqa: E402

app = BedrockAgentCoreApp()
_settings: Settings | None = None
_graph = None
_store: ConversationStore | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings.from_env()
    return _settings


def get_graph():
    """Build the graph on first use, so the server starts fast and /ping answers."""
    global _graph
    if _graph is None:
        settings = get_settings()
        setup_tracing(settings)
        ensure_sample_db(settings)
        _graph = build_graph(settings, checkpointer=make_checkpointer(settings))
    return _graph


def get_store() -> ConversationStore:
    global _store
    if _store is None:
        _store = ConversationStore(get_settings().resolved_app_database_url)
    return _store


def handle_action(action: str, payload: dict) -> dict:
    if action not in ("list_conversations", "get_conversation", "delete_conversation"):
        return {"error": f"Unknown action {action!r}"}
    store = get_store()
    if action == "list_conversations":
        return {"conversations": store.list()}

    conversation_id = str(payload.get("conversation_id") or "").strip()
    if not conversation_id:
        return {"error": f"{action} needs a conversation_id"}
    if action == "get_conversation":
        return store.get(conversation_id) or {"error": f"No saved conversation {conversation_id!r}"}
    deleted = store.delete(conversation_id)
    checkpointer = get_graph().checkpointer
    if checkpointer is not None:
        checkpointer.delete_thread(conversation_id)  # the agent forgets it too
    return {"deleted": deleted}


@app.entrypoint
def invoke(payload, context=None):
    payload = payload or {}
    if payload.get("action"):
        return handle_action(str(payload["action"]), payload)

    question = str(payload.get("prompt", "")).strip()
    if not question:
        return {"error": 'Send a JSON body like {"prompt": "<business question>"}'}
    conversation_id = getattr(context, "session_id", None) or "default"
    config = run_config(conversation_id, source="agentcore", streaming=bool(payload.get("stream")))
    events = record_turn(get_store(), conversation_id, question,
                         stream_events(get_graph(), question, config))

    if payload.get("stream"):
        # A generator: AgentCore sends each event to the client as it happens (SSE).
        return events

    final = None
    for event in events:
        if event["type"] in ("summary", "failed"):
            final = event
    if final is None or final["type"] == "failed":
        return {"error": final["message"] if final else "The agent finished without an answer."}
    return {"summary": final["summary"], "sql": final["sql"], "attempts": final["attempts"]}


if __name__ == "__main__":
    app.run()
