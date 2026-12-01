import pytest

from app.conversations import TITLE_LENGTH, ConversationStore, record_turn, turn_status

SUMMARY = {"type": "summary", "summary": "Web leads.", "sql": "SELECT 1", "attempts": 1}


@pytest.fixture()
def store(tmp_path):
    return ConversationStore(f"sqlite:///{(tmp_path / 'sub' / 'app.db').as_posix()}")


def test_turn_status():
    assert turn_status([{"type": "schema"}, SUMMARY]) == "done"
    assert turn_status([{"type": "failed", "message": "boom"}]) == "failed"
    assert turn_status([{"type": "schema"}, {"type": "attempt"}]) == "stopped"
    assert turn_status([]) == "stopped"


def test_save_list_get_delete(store):
    store.save_turn("c1", "Orders by channel?", [{"type": "schema", "tables": 4, "dialect": "sqlite"}, SUMMARY])
    store.save_turn("c2", "Top customers?", [SUMMARY])
    store.save_turn("c1", "And in 2024?", [{"type": "attempt", "attempt": 1, "sql": "SELECT 2"}])

    listed = store.list()
    assert [c["id"] for c in listed] == ["c1", "c2"]           # most recently used first
    assert listed[0]["title"] == "Orders by channel?"          # title = first question
    assert listed[0]["turns"] == 2 and listed[1]["turns"] == 1
    assert listed[0]["updated_at"].endswith("+00:00")          # timezone-aware for the browser

    conv = store.get("c1")
    assert [t["question"] for t in conv["turns"]] == ["Orders by channel?", "And in 2024?"]
    assert [t["status"] for t in conv["turns"]] == ["done", "stopped"]
    assert conv["turns"][0]["events"][0] == {"type": "schema", "tables": 4, "dialect": "sqlite"}

    assert store.get("missing") is None
    assert store.delete("c1") is True
    assert store.get("c1") is None and [c["id"] for c in store.list()] == ["c2"]
    assert store.delete("c1") is False


def test_long_questions_get_a_short_title(store):
    store.save_turn("c1", "word " * 50, [SUMMARY])
    title = store.list()[0]["title"]
    assert len(title) <= TITLE_LENGTH and title.endswith("…")


def test_record_turn_saves_after_the_stream(store):
    events = list(record_turn(store, "c1", "Q?", iter([{"type": "schema"}, SUMMARY])))
    assert [e["type"] for e in events] == ["schema", "summary"]   # passed through unchanged
    assert store.get("c1")["turns"][0]["status"] == "done"


def test_record_turn_keeps_a_turn_the_user_stopped(store):
    stream = record_turn(store, "c1", "Q?", iter([{"type": "schema"}, {"type": "attempt"}, SUMMARY]))
    next(stream)
    stream.close()  # the browser disconnected (Stop) after the first event
    turn = store.get("c1")["turns"][0]
    assert turn["status"] == "stopped" and turn["events"] == [{"type": "schema"}]


def test_record_turn_never_fails_the_answer_when_saving_fails(store, monkeypatch):
    def broken(*_):
        raise RuntimeError("database unreachable")
    monkeypatch.setattr(store, "save_turn", broken)
    assert [e["type"] for e in record_turn(store, "c1", "Q?", iter([SUMMARY]))] == ["summary"]
