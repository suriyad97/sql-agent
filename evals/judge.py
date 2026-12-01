"""LLM as a judge: grades the agent's written answer against the rows it was based on.

Execution match (run_evals.py) checks the SQL result. This checks the words
around it: a correct query with a summary that misreads the numbers passes
execution match but fails here.

The judge replies in JSON, which is parsed here, so any chat model works
(including the scripted fake model in the tests). Use temperature 0, and
preferably a different model from the agent's (JUDGE_MODEL), since models
tend to grade their own writing too kindly.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage

CRITERIA = ("faithful", "answers_question", "no_overclaiming")
PROMPT = (Path(__file__).resolve().parent / "judge.md").read_text(encoding="utf-8")


@dataclass
class Verdict:
    scores: dict[str, bool] = field(default_factory=dict)   # criterion -> passed
    reasons: dict[str, str] = field(default_factory=dict)   # criterion -> judge's reasoning
    error: str = ""                                          # set when the reply couldn't be used

    @property
    def failed(self) -> list[str]:
        return [c for c in CRITERIA if not self.scores.get(c, False)]


class Judge:
    def __init__(self, model: BaseChatModel):
        self.model = model

    def grade(self, question: str, result: str, answer: str) -> Verdict:
        prompt = PROMPT.format(question=question, result=result, answer=answer)
        try:
            reply = self.model.invoke([HumanMessage(prompt)]).text
        except Exception as e:  # a judge failure must not stop the eval run
            return Verdict(error=f"judge call failed: {e}")
        return parse_verdict(reply)


def parse_verdict(reply: str) -> Verdict:
    """Read the judge's JSON, tolerating code fences or text around it."""
    match = re.search(r"\{.*\}", reply, re.DOTALL)
    if not match:
        return Verdict(error="judge reply had no JSON")
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError as e:
        return Verdict(error=f"judge reply was not valid JSON: {e}")

    verdict = Verdict()
    for criterion in CRITERIA:
        item = data.get(criterion)
        if not isinstance(item, dict) or not isinstance(item.get("pass"), bool):
            return Verdict(error=f"judge reply missing a true/false verdict for {criterion!r}")
        verdict.scores[criterion] = item["pass"]
        verdict.reasons[criterion] = str(item.get("reasoning", ""))
    return verdict
