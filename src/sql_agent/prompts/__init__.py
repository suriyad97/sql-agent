"""Prompt templates live as .md files next to this module so they can be
diffed, reviewed and evaluated like code (building block 2)."""

from functools import cache
from importlib.resources import files


@cache
def load(name: str) -> str:
    """Return the template text for prompts/<name>.md."""
    return files(__package__).joinpath(f"{name}.md").read_text(encoding="utf-8").strip()
