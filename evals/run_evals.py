"""Evaluate the agent on known questions (building block 8).

    uv run python -m evals.run_evals                 # all cases, real model
    uv run python -m evals.run_evals --limit 3
    uv run python -m evals.run_evals --no-judge      # skip the LLM judge (faster, cheaper)

Metrics
    Execution accuracy   the agent's final SQL and the reference SQL are both run; the case
                         passes when the results match. Extra columns, column order, row
                         order and small rounding differences are allowed.
    Row precision/recall partial credit on answerable cases. Precision: share of the agent's
                         rows that are correct (low = extra rows, e.g. a missing filter).
                         Recall: share of the correct rows it returned (low = missing rows).
    Refusal precision/   cases with "expect": "no_answer" pass when the agent declines to run
    recall               a query. Precision: when it declined, was that right? Recall: of the
                         unanswerable questions, how many did it decline?
    Judge                an LLM grades the written answer against the rows (evals/judge.py):
                         faithful, answers_question, no_overclaiming. JUDGE_MODEL picks the
                         model (default: the agent's MODEL).
    Attempts, seconds    efficiency.

Results are printed and saved to evals/results/<timestamp>.json.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

from evals.judge import CRITERIA, Judge
from sql_agent.observability import run_config, setup_tracing

EVALS_DIR = Path(__file__).resolve().parent


@dataclass
class CaseResult:
    id: str
    passed: bool
    attempts: int
    seconds: float
    sql: str
    detail: str
    answerable: bool = True
    declined: bool = False                # the run finished without running a query
    precision: float | None = None        # row-level, answerable cases only
    recall: float | None = None
    f1: float | None = None
    summary: str = ""                     # the agent's written answer
    judge: dict[str, bool] | None = None  # criterion -> passed; None when not judged
    judge_notes: str = ""                 # the judge's reasons for failed criteria, or its error


def load_cases(path: Path = EVALS_DIR / "cases.jsonl") -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---------------------------------------------------------------- matching
def _same_value(expected, actual) -> bool:
    numeric = (int, float, Decimal)
    if isinstance(expected, numeric) and isinstance(actual, numeric):
        e, a = float(expected), float(actual)
        return abs(e - a) <= max(0.01, abs(e) * 0.005)  # allow rounding differences
    return str(expected).strip().lower() == str(actual).strip().lower()


def _row_contains(actual_row: tuple, expected_row: tuple) -> bool:
    """True if every expected value appears in the actual row (each used once)."""
    unused = list(actual_row)
    for value in expected_row:
        hit = next((i for i, a in enumerate(unused) if _same_value(value, a)), None)
        if hit is None:
            return False
        unused.pop(hit)
    return True


def _matched_rows(expected_rows: list[tuple], actual_rows: list[tuple]) -> int:
    """How many expected rows have their own matching actual row."""
    remaining, matched = list(actual_rows), 0
    for expected in expected_rows:
        hit = next((i for i, a in enumerate(remaining) if _row_contains(a, expected)), None)
        if hit is not None:
            matched += 1
            remaining.pop(hit)
    return matched


def results_match(expected_rows: list[tuple], actual_rows: list[tuple]) -> bool:
    return len(expected_rows) == len(actual_rows) == _matched_rows(expected_rows, actual_rows)


def row_scores(expected_rows: list[tuple], actual_rows: list[tuple]) -> tuple[float, float, float]:
    """Row-level (precision, recall, F1) of the agent's rows against the reference rows."""
    if not expected_rows and not actual_rows:
        return 1.0, 1.0, 1.0
    matched = _matched_rows(expected_rows, actual_rows)
    precision = matched / len(actual_rows) if actual_rows else 0.0
    recall = matched / len(expected_rows) if expected_rows else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return round(precision, 3), round(recall, 3), round(f1, 3)


# ---------------------------------------------------------------- running
def evaluate_case(app, db, case: dict, judge: Judge | None = None) -> CaseResult:
    start = time.perf_counter()
    answerable = case.get("expect") != "no_answer"
    config = run_config(f"eval-{case['id']}-{uuid.uuid4().hex[:6]}", source="eval", case=case["id"])
    try:
        state = app.invoke({"question": case["question"]}, config)
    except Exception as e:  # a crash is a failed case, not a failed eval run
        seconds = round(time.perf_counter() - start, 2)
        return CaseResult(case["id"], False, 0, seconds, "", f"crashed: {e}", answerable=answerable)

    sql = state.get("sql", "")
    result = CaseResult(
        case["id"], False, state.get("attempts", 0), round(time.perf_counter() - start, 2), sql, "",
        answerable=answerable, declined=not sql, summary=state.get("summary", ""),
    )

    actual, sql_error = None, ""  # the rows the agent's answer was based on
    if sql:
        try:
            actual = db.run_query(sql)
        except Exception as e:
            sql_error = f"final SQL failed: {e}"

    if not answerable:
        result.passed = result.declined
        result.detail = "declined as expected" if result.passed else "ran a query for an unanswerable question"
    elif actual is None:
        result.precision = result.recall = result.f1 = 0.0
        result.detail = sql_error or "no successful query"
    else:
        expected = db.run_query(case["reference_sql"]).rows
        result.passed = results_match(expected, actual.rows)
        result.precision, result.recall, result.f1 = row_scores(expected, actual.rows)
        result.detail = "result matches" if result.passed else f"expected {expected[:3]}... got {actual.rows[:3]}..."

    if judge is not None:
        shown = actual.as_text() if actual is not None else "No usable result: no query ran successfully."
        verdict = judge.grade(case["question"], shown, result.summary)
        if verdict.error:
            result.judge_notes = verdict.error
        else:
            result.judge = verdict.scores
            result.judge_notes = " | ".join(f"{c}: {verdict.reasons[c]}" for c in verdict.failed)
    return result


def run(app, db, cases: list[dict], judge: Judge | None = None) -> list[CaseResult]:
    return [evaluate_case(app, db, case, judge) for case in cases]


# ---------------------------------------------------------------- reporting
def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def aggregate(results: list[CaseResult]) -> dict:
    """Run-level metrics."""
    scored = [r for r in results if r.answerable and r.f1 is not None]
    correct_refusals = sum(1 for r in results if not r.answerable and r.declined)
    wrong_refusals = sum(1 for r in results if r.answerable and r.declined)
    missed_refusals = sum(1 for r in results if not r.answerable and not r.declined)
    judged = [r for r in results if r.judge is not None]
    passed = sum(r.passed for r in results)
    declined_total = correct_refusals + wrong_refusals
    unanswerable_total = correct_refusals + missed_refusals
    return {
        "cases": len(results),
        "passed": passed,
        "accuracy": round(passed / len(results), 3) if results else None,
        "row_precision": _mean([r.precision for r in scored]),
        "row_recall": _mean([r.recall for r in scored]),
        "row_f1": _mean([r.f1 for r in scored]),
        "row_scored_cases": len(scored),
        "refusal_precision": round(correct_refusals / declined_total, 3) if declined_total else None,
        "refusal_recall": round(correct_refusals / unanswerable_total, 3) if unanswerable_total else None,
        "refusals": {"correct": correct_refusals, "wrong": wrong_refusals, "missed": missed_refusals},
        "judged_cases": len(judged),
        "judge_passed": {c: sum(r.judge[c] for r in judged) for c in CRITERIA},
        # Unanswerable questions run no SQL (0 attempts), so they'd drag this down: answerable only.
        "avg_attempts": _mean([r.attempts for r in results if r.answerable]),
        "avg_seconds": _mean([r.seconds for r in results]),
    }


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}"


def report(results: list[CaseResult]) -> str:
    lines = [f"{'case':<26} {'result':<6} {'P':>5} {'R':>5} {'F1':>5} {'tries':>5} {'secs':>6} {'judge':>5}  detail"]
    for r in results:
        judge = f"{sum(r.judge.values())}/{len(r.judge)}" if r.judge else "-"
        detail = r.detail + (f"  [judge: {r.judge_notes}]" if r.judge_notes else "")
        lines.append(
            f"{r.id:<26} {'PASS' if r.passed else 'FAIL':<6} {_fmt(r.precision):>5} {_fmt(r.recall):>5} "
            f"{_fmt(r.f1):>5} {r.attempts:>5} {r.seconds:>6} {judge:>5}  {detail}"
        )

    m = aggregate(results)
    ref = m["refusals"]
    refusal_p = _fmt(m["refusal_precision"]) if m["refusal_precision"] is not None else "n/a (never declined)"
    refusal_r = _fmt(m["refusal_recall"]) if m["refusal_recall"] is not None else "n/a (no unanswerable cases)"
    judge_line = (
        " | ".join(f"{c} {m['judge_passed'][c]}/{m['judged_cases']}" for c in CRITERIA)
        if m["judged_cases"] else "not run"
    )
    lines += [
        "",
        f"Execution accuracy  {m['passed']}/{m['cases']} passed ({m['accuracy']:.0%})",
        f"Row P / R / F1      {_fmt(m['row_precision'])} / {_fmt(m['row_recall'])} / {_fmt(m['row_f1'])}"
        f"   (mean over {m['row_scored_cases']} answerable cases)",
        f"Refusals            precision {refusal_p} ({ref['correct']} correct, {ref['wrong']} wrong)"
        f" | recall {refusal_r} ({ref['missed']} missed)",
        f"Judge (answers)     {judge_line}",
        f"Efficiency          average attempts {_fmt(m['avg_attempts'])} (answerable cases)"
        f" | average {_fmt(m['avg_seconds'])} s per question",
    ]
    return "\n".join(lines)


def main() -> None:
    # Windows consoles can't print every character a model writes (e.g. arrows): show '?' instead of crashing.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    load_dotenv()
    from langchain.chat_models import init_chat_model

    from sql_agent.config import Settings
    from sql_agent.orchestration import build_graph
    from sql_agent.sample_db import ensure_sample_db
    from sql_agent.tools import Database

    parser = argparse.ArgumentParser(description="Run the SQL agent evals")
    parser.add_argument("--cases", type=Path, default=EVALS_DIR / "cases.jsonl")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--no-judge", action="store_true", help="skip the LLM judge")
    args = parser.parse_args()

    settings = Settings.from_env()
    print(f"tracing: {setup_tracing(settings)}")
    ensure_sample_db(settings)
    db = Database.from_settings(settings)
    app = build_graph(settings, db=db)
    cases = load_cases(args.cases)[: args.limit]

    judge, judge_model = None, None
    if not args.no_judge:
        judge_model = os.getenv("JUDGE_MODEL") or settings.model
        judge = Judge(init_chat_model(judge_model, temperature=0))
        same = "  (same model as the agent: scores may be generous)" if judge_model == settings.model else ""
        print(f"judge: {judge_model}{same}")

    results = run(app, db, cases, judge)

    # Save before printing, so a display problem can never lose a (paid) run.
    out_dir = EVALS_DIR / "results"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    payload = {
        "model": settings.model,
        "judge_model": judge_model,
        "database": db.dialect,
        "summary": aggregate(results),
        "results": [asdict(r) for r in results],
    }
    out.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(report(results))
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
