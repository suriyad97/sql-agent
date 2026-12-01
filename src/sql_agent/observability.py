"""Tracing (building block 8): record every LLM call, tool call and graph step
so you can see exactly what the agent did and why.

One switch in .env:

    TRACING=none        nothing is recorded (default)
    TRACING=phoenix     Arize Phoenix: open source, can run on your own machine
                        uv sync --extra phoenix; start the server first (see README)
    TRACING=langsmith   LangSmith: hosted by LangChain; needs LANGSMITH_API_KEY

TRACING is the only switch: with TRACING=none, LangSmith stays off even if
LANGSMITH_TRACING is set elsewhere. Call setup_tracing() once at startup,
before the graph runs (every entrypoint in app/ does).
"""

from __future__ import annotations

import os

from .config import Settings

DEFAULT_PHOENIX_ENDPOINT = "http://localhost:6006/v1/traces"

_active: str | None = None


def setup_tracing(settings: Settings) -> str:
    """Turn on the tracing backend chosen in settings. Returns its name. Safe to call twice."""
    global _active
    if _active is not None:
        return _active

    backend = settings.tracing
    if backend == "none":
        os.environ["LANGSMITH_TRACING"] = "false"
    elif backend == "langsmith":
        _setup_langsmith(settings)
    elif backend == "phoenix":
        _setup_phoenix(settings)
    else:
        raise ValueError(f"Unknown TRACING={backend!r} (use none, phoenix or langsmith)")

    _active = backend
    return backend


def _setup_langsmith(settings: Settings) -> None:
    if not os.getenv("LANGSMITH_API_KEY"):
        raise RuntimeError("TRACING=langsmith needs LANGSMITH_API_KEY in .env")
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ.setdefault("LANGSMITH_PROJECT", settings.tracing_project)
    # Send traces before a request finishes, so none are lost when a
    # serverless runtime (AgentCore, Lambda) pauses the process afterwards.
    os.environ.setdefault("LANGCHAIN_CALLBACKS_BACKGROUND", "false")


def _setup_phoenix(settings: Settings) -> None:
    try:
        from openinference.instrumentation.langchain import LangChainInstrumentor
        from phoenix.otel import register
    except ImportError as e:
        raise RuntimeError(
            "TRACING=phoenix needs the phoenix extra: uv sync --extra phoenix "
            "(add --extra for every other extra you use)"
        ) from e

    os.environ["LANGSMITH_TRACING"] = "false"  # one tracer at a time
    tracer_provider = register(
        project_name=settings.tracing_project,
        endpoint=os.getenv("PHOENIX_COLLECTOR_ENDPOINT") or DEFAULT_PHOENIX_ENDPOINT,
        batch=True,       # send spans in the background, not one HTTP call per span
        verbose=False,
    )
    # One instrumentor covers LangChain and LangGraph: nodes, LLM calls, tools.
    LangChainInstrumentor().instrument(tracer_provider=tracer_provider)


def run_config(thread_id: str, *, source: str, **metadata) -> dict:
    """Graph config with labels that make runs easy to find and filter in a trace viewer."""
    return {
        "configurable": {"thread_id": thread_id},
        "run_name": f"sql-agent:{source}",
        "tags": ["sql-agent", source],
        "metadata": {"thread_id": thread_id, "source": source, **metadata},
    }
