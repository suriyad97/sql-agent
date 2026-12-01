"""Entry point for LangGraph Studio (`langgraph dev`, see langgraph.json).
Studio supplies its own persistence, so the graph has no checkpointer here."""

from dotenv import load_dotenv

load_dotenv()

from sql_agent.config import Settings  # noqa: E402
from sql_agent.observability import setup_tracing  # noqa: E402
from sql_agent.orchestration import build_graph  # noqa: E402
from sql_agent.sample_db import ensure_sample_db  # noqa: E402

settings = Settings.from_env()
setup_tracing(settings)
ensure_sample_db(settings)
graph = build_graph(settings)
