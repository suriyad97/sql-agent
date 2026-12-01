"""Evaluate the agent on known questions (building block 8).

    python -m evals.run_evals                 # all cases, real model (needs an API key)
    python -m evals.run_evals --limit 3

Scoring is "execution match": the agent's final SQL and the reference SQL
are both run, and the agent passes when every reference row appears in its
result. Extra columns, column order, row order and small rounding
differences are allowed. Cases with "expect": "no_answer" pass when the
agent declines to run a query.

Results are printed and saved to evals/results/<timestamp>.json.
"""

from __future__ import annotations

import argparse
import json
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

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


def results_match(expected_rows: list[tuple], actual_rows: list[tuple]) -> bool:
    if len(expected_rows) != len(actual_rows):
        return False
    remaining = list(actual_rows)
    for expected in expected_rows:
        hit = next((i for i, a in enumerate(remaining) if _row_contains(a, expected)), None)
        if hit is None:
            return False
        remaining.pop(hit)
    return True


# ---------------------------------------------------------------- running
def evaluate_case(app, db, case: dict) -> CaseResult:
    start = time.perf_counter()
    config = run_config(f"eval-{case['id']}-{uuid.uuid4().hex[:6]}", source="eval", case=case["id"])
    try:
        state = app.invoke({"question": case["question"]}, config)
    except Exception as e:  # a crash is a failed case, not a failed eval run
        return CaseResult(case["id"], False, 0, time.perf_counter() - start, "", f"crashed: {e}")
    seconds = round(time.perf_counter() - start, 2)
    sql, attempts = state.get("sql", ""), state.get("attempts", 0)

    if case.get("expect") == "no_answer":
        passed = not sql
        return CaseResult(case["id"], passed, attempts, seconds, sql,
                          "declined as expected" if passed else "ran a query for an unanswerable question")
    if not sql:
        return CaseResult(case["id"], False, attempts, seconds, sql, "no successful query")
    try:
        actual = db.run_query(sql).rows
    except Exception as e:
        return CaseResult(case["id"], False, attempts, seconds, sql, f"final SQL failed: {e}")
    expected = db.run_query(case["reference_sql"]).rows
    passed = results_match(expected, actual)
    detail = "result matches" if passed else f"expected {expected[:3]}... got {actual[:3]}..."
    return CaseResult(case["id"], passed, attempts, seconds, sql, detail)


def run(app, db, cases: list[dict]) -> list[CaseResult]:
    return [evaluate_case(app, db, case) for case in cases]


def report(results: list[CaseResult]) -> str:
    lines = [f"{'case':<26} {'result':<6} {'tries':>5} {'secs':>6}  detail"]
    for r in results:
        lines.append(f"{r.id:<26} {'PASS' if r.passed else 'FAIL':<6} {r.attempts:>5} {r.seconds:>6}  {r.detail}")
    passed = sum(r.passed for r in results)
    avg_tries = sum(r.attempts for r in results) / max(len(results), 1)
    lines.append(f"\n{passed}/{len(results)} passed | average attempts {avg_tries:.2f}")
    return "\n".join(lines)


def main() -> None:
    load_dotenv()
    from sql_agent.config import Settings
    from sql_agent.orchestration import build_graph
    from sql_agent.sample_db import ensure_sample_db
    from sql_agent.tools import Database

    parser = argparse.ArgumentParser(description="Run the SQL agent evals")
    parser.add_argument("--cases", type=Path, default=EVALS_DIR / "cases.jsonl")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    settings = Settings.from_env()
    print(f"tracing: {setup_tracing(settings)}")
    ensure_sample_db(settings)
    db = Database.from_settings(settings)
    app = build_graph(settings, db=db)
    cases = load_cases(args.cases)[: args.limit]

    results = run(app, db, cases)
    print(report(results))

    out_dir = EVALS_DIR / "results"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps({"model": settings.model, "results": [asdict(r) for r in results]},
                              indent=2, default=str), encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
