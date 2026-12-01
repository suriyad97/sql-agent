import json

from langchain_core.messages import AIMessage

from evals.judge import Judge, parse_verdict
from evals.run_evals import (
    CaseResult,
    aggregate,
    evaluate_case,
    load_cases,
    report,
    results_match,
    row_scores,
)
from sql_agent.orchestration import build_graph

from .conftest import scripted, sql_call


class FakeJudgeModel:
    """Stands in for the judge LLM: records the prompt, replies with a fixed verdict."""

    def __init__(self, reply: str = "", error: Exception | None = None):
        self.reply, self.error, self.prompts = reply, error, []

    def invoke(self, messages):
        self.prompts.append(messages[0].content)
        if self.error:
            raise self.error
        return AIMessage(self.reply)


def verdict_json(faithful=True, answers=True, no_overclaiming=True) -> str:
    return json.dumps({
        "faithful": {"reasoning": "numbers match the rows", "pass": faithful},
        "answers_question": {"reasoning": "addresses the question", "pass": answers},
        "no_overclaiming": {"reasoning": "claims a cause the data can't show", "pass": no_overclaiming},
    })


def test_every_reference_query_returns_rows(db):
    for case in load_cases():
        if "reference_sql" in case:
            assert db.run_query(case["reference_sql"]).rows, case["id"]


def test_matching_allows_extra_columns_order_and_rounding():
    expected = [("web", 8.74), ("mobile", 8.54)]
    assert not results_match(expected, [(7.9, "MOBILE", 100), (8.74, "web", 120)])  # wrong value
    assert results_match(expected, [(8.5, "MOBILE", 100), (8.7, "web", 120)])  # rounded to 1 dp
    assert results_match(expected, [(8.54, "MOBILE", 100), (8.74, "web", 120)])
    assert results_match(expected, [(8.739, "web")] + [(8.541, "mobile")])
    assert not results_match(expected, [("web", 8.74)])  # missing a row


def test_case_passes_when_agent_sql_matches_reference(settings, db):
    case = next(c for c in load_cases() if c["id"] == "cancellation-rate")
    model = scripted(sql_call(case["reference_sql"], "1"), AIMessage("summary"))
    result = evaluate_case(build_graph(settings, db=db, model=model), db, case)
    assert result.passed and result.attempts == 1


def test_case_fails_on_wrong_answer(settings, db):
    case = next(c for c in load_cases() if c["id"] == "cancellation-rate")
    model = scripted(sql_call("SELECT channel, COUNT(*) FROM orders GROUP BY channel", "1"), AIMessage("s"))
    result = evaluate_case(build_graph(settings, db=db, model=model), db, case)
    assert not result.passed and result.detail.startswith("expected")


def test_unanswerable_case_passes_when_agent_declines(settings, db):
    case = next(c for c in load_cases() if c.get("expect") == "no_answer")
    model = scripted(AIMessage("There is no marketing data in this database."))
    result = evaluate_case(build_graph(settings, db=db, model=model), db, case)
    assert result.passed
    assert "1/1 passed" in report([result])


def test_reference_queries_avoid_sqlite_only_functions():
    # The evals also run against Postgres (RDS), so references must be portable.
    for case in load_cases():
        sql = case.get("reference_sql", "").lower()
        for fn in ("strftime(", "julianday(", "datetime("):
            assert fn not in sql, f"{case['id']} uses {fn}"


def test_row_scores_give_partial_credit():
    expected = [("a", 1), ("b", 2), ("c", 3), ("d", 4), ("e", 5)]
    assert row_scores(expected, expected) == (1.0, 1.0, 1.0)
    one_wrong = expected[:4] + [("x", 9)]
    assert row_scores(expected, one_wrong) == (0.8, 0.8, 0.8)
    assert not results_match(expected, one_wrong)
    extra_row = expected + [("f", 6)]                  # e.g. a missing filter
    assert row_scores(expected, extra_row)[:2] == (0.833, 1.0)
    missing_rows = expected[:2]                        # e.g. an over-strict filter
    assert row_scores(expected, missing_rows)[:2] == (1.0, 0.4)
    assert row_scores(expected, []) == (0.0, 0.0, 0.0)


def test_refusal_precision_and_recall():
    results = [
        CaseResult("unanswerable-declined", True, 0, 1.0, "", "", answerable=False, declined=True),
        CaseResult("unanswerable-answered", False, 1, 1.0, "SELECT 1", "", answerable=False),
        CaseResult("answerable-declined", False, 0, 1.0, "", "", declined=True, precision=0, recall=0, f1=0),
        CaseResult("answerable-correct", True, 1, 1.0, "SELECT 1", "", precision=1, recall=1, f1=1),
    ]
    m = aggregate(results)
    assert m["refusal_precision"] == 0.5          # 1 of its 2 refusals was right
    assert m["refusal_recall"] == 0.5             # it declined 1 of the 2 unanswerable questions
    assert m["refusals"] == {"correct": 1, "wrong": 1, "missed": 1}
    assert m["row_f1"] == 0.5 and m["row_scored_cases"] == 2
    assert m["avg_attempts"] == 0.5               # answerable cases only: (0 + 1) / 2
    text = report(results)
    assert "2/4 passed" in text and "precision 0.50" in text and "Judge (answers)     not run" in text


def test_parse_verdict_reads_fenced_json_and_flags_bad_replies():
    v = parse_verdict(f"Here is my grading:\n```json\n{verdict_json(no_overclaiming=False)}\n```")
    assert not v.error
    assert v.scores == {"faithful": True, "answers_question": True, "no_overclaiming": False}
    assert v.failed == ["no_overclaiming"]
    assert "no JSON" in parse_verdict("Looks good to me.").error
    assert "faithful" in parse_verdict('{"faithful": {"pass": "yes"}}').error


def test_judge_grades_the_answer_against_the_rows(settings, db):
    case = next(c for c in load_cases() if c["id"] == "cancellation-rate")
    answer = "Mobile has the highest cancellation rate at 8.54%, because the app is confusing."
    agent = scripted(sql_call(case["reference_sql"], "1"), AIMessage(answer))
    judge_model = FakeJudgeModel(verdict_json(no_overclaiming=False))
    result = evaluate_case(build_graph(settings, db=db, model=agent), db, case, Judge(judge_model))

    assert result.passed and result.summary == answer
    assert result.judge == {"faithful": True, "answers_question": True, "no_overclaiming": False}
    assert result.judge_notes.startswith("no_overclaiming:")
    prompt = judge_model.prompts[0]
    assert case["question"] in prompt and answer in prompt and "8.54" in prompt  # graded against the rows
    assert " 2/3  result matches  [judge: no_overclaiming" in report([result])


def test_judge_sees_no_rows_when_the_agent_declines(settings, db):
    case = next(c for c in load_cases() if c.get("expect") == "no_answer")
    judge_model = FakeJudgeModel(verdict_json())
    agent = scripted(AIMessage("There is no marketing data in this database."))
    result = evaluate_case(build_graph(settings, db=db, model=agent), db, case, Judge(judge_model))
    assert result.passed and result.declined
    assert result.judge == {"faithful": True, "answers_question": True, "no_overclaiming": True}
    assert "No usable result" in judge_model.prompts[0]


def test_judge_failure_does_not_stop_the_run(settings, db):
    case = next(c for c in load_cases() if c["id"] == "cancellation-rate")
    agent = scripted(sql_call(case["reference_sql"], "1"), AIMessage("summary"))
    judge = Judge(FakeJudgeModel(error=TimeoutError("Bedrock timed out")))
    result = evaluate_case(build_graph(settings, db=db, model=agent), db, case, judge)
    assert result.passed and result.judge is None
    assert result.judge_notes == "judge call failed: Bedrock timed out"
