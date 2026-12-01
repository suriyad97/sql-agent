from langchain_core.messages import AIMessage

from evals.run_evals import evaluate_case, load_cases, report, results_match
from sql_agent.orchestration import build_graph

from .conftest import scripted, sql_call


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
