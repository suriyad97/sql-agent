"""Ask business questions from the command line.

    python -m app.cli                                    # interactive, follow-ups keep context
    python -m app.cli "Top 5 categories by revenue in 2025?"
"""

from __future__ import annotations

import argparse
import sys
import uuid

from dotenv import load_dotenv

load_dotenv()

from app.events import stream_events  # noqa: E402
from sql_agent.config import Settings  # noqa: E402
from sql_agent.memory import make_checkpointer  # noqa: E402
from sql_agent.observability import run_config, setup_tracing  # noqa: E402
from sql_agent.orchestration import build_graph  # noqa: E402
from sql_agent.sample_db import ensure_sample_db  # noqa: E402
from sql_agent.tools import Database  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles


def indent(text: str, prefix: str = "    ") -> str:
    return "\n".join(prefix + line for line in text.strip().splitlines())


def ask(app, question: str, config: dict) -> dict:
    """Run one question, printing each step. Returns the final summary event."""
    final: dict = {}
    for event in stream_events(app, question, config):
        kind = event["type"]
        if kind == "schema":
            print(f"[inspect_schema] read {event['tables']} tables ({event['dialect']})")
        elif kind == "attempt":
            print(f"\n[query_generator] attempt {event['attempt']}:")
            print(indent(event["sql"]))
        elif kind == "no_sql":
            print("[query_generator] answered without running SQL")
        elif kind == "error":
            print(f"[execute_sql] {event['kind'].upper()}: {event['message']}")
            print("              -> sending the error back to query_generator")
        elif kind == "rows":
            note = " (truncated)" if event["truncated"] else ""
            print(f"[execute_sql] OK: {len(event['rows'])} row(s){note}")
        elif kind == "summary":
            final = event
            print("\n" + "=" * 70)
            print(event["summary"].strip())
            print("=" * 70 + "\n")
        elif kind == "failed":
            print(f"[error] {event['message']}")
    return final


def main() -> None:
    parser = argparse.ArgumentParser(description="LangGraph SQL agent")
    parser.add_argument("question", nargs="*", help="business question (omit for interactive mode)")
    args = parser.parse_args()

    settings = Settings.from_env()
    tracing = setup_tracing(settings)
    if ensure_sample_db(settings):
        print("No DATABASE_URL set - created the sample database in data/business.db")

    db = Database.from_settings(settings)
    app = build_graph(settings, db=db, checkpointer=make_checkpointer(settings))
    config = run_config(str(uuid.uuid4()), source="cli")
    print(f"SQL agent | model: {settings.model} | database: {db.engine.url!r} | tracing: {tracing}")

    if args.question:
        ask(app, " ".join(args.question), config)
        return

    print("Ask a business question (or 'exit').\n")
    while True:
        try:
            question = input("question> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question.lower() in {"exit", "quit"}:
            break
        if question:
            ask(app, question, config)


if __name__ == "__main__":
    main()
