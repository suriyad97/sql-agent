"""LangGraph SQL agent with tool-calling error recovery.

Layout (one folder per building block):
    config.py         settings from the environment
    orchestration.py  control flow: the graph            (block 5)
    agents/           LLM steps: query generator, summarizer (blocks 1-2)
    tools/            database access + execute_sql tool (block 3)
    prompts/          prompt templates as .md files      (block 2)
    state.py          typed graph state                  (block 4)
    memory.py         checkpointer for conversation memory (block 4)
    guardrails.py     read-only safety rules             (block 6)
"""

from .config import Settings
from .orchestration import build_graph

__all__ = ["Settings", "build_graph"]
