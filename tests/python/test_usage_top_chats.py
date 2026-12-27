"""The chats that used the most tokens, on the Usage page (issue #2659).

    python tests/run.py usage_top_chats      (no network)

usage-events.jsonl names the conversation of each turn. The index adds them up per chat and day once per line, also for the
lines an older version had read before this table existed, and the page shows the owner's own chats by the title they have now.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sqlite3
import tempfile
from datetime import date
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="javis-top-chats-"))
for name in ("state", "claude", "codex"):
    (_TMP / name).mkdir()
os.environ.update(JAVIS_STATE_DIR=str(_TMP / "state"), JAVIS_CLAUDE_PROJECTS_DIR=str(_TMP / "claude"),
                  JAVIS_CODEX_SESSIONS_DIR=str(_TMP / "codex"), JAVIS_WARM_BUDGET_MB="0")

import main  # noqa: E402
import usage_index as ui  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

DAY = date(2026, 12, 20)


@pytest.fixture(autouse=True)
def fresh():
    for f in (ui._EVENTS_PATH, ui.DB_PATH, Path(str(ui.DB_PATH) + "-wal"), Path(str(ui.DB_PATH) + "-shm")):
        f.unlink(missing_ok=True)


def line(chat, tin, tout, day="2026-12-20", provider="cli", **more):
    who = {"who": {"user": "owner", "conversation": chat}} if chat else {}
    return {"ts": 1797750000, "day": day, "provider": provider, "model": "m", "in": tin, "out": tout, **{**who, **more}}


def write(*events):
    with open(ui._EVENTS_PATH, "a", encoding="utf-8") as fh:
        fh.writelines(json.dumps(e) + "\n" for e in events)


def top(period="this_month", **kw):
    return {r["key"]: (r["input"], r["output"], r["turns"]) for r in ui.top_conversations(period, today=DAY, **kw)}


def test_turns_add_up_once_per_line_and_the_biggest_comes_first():
    write(line("a", 100, 10), line("b", 900, 50), line("a", 200, 20, day="2026-12-19"), line("", 5000, 0))
    ui.refresh()
    ui.refresh()
    assert [r["key"] for r in ui.top_conversations(today=DAY)] == ["b", "a"]
    assert top() == {"b": (900, 50, 1), "a": (300, 30, 2)}
    write(line("a", 1000, 0))
    ui.refresh()
    assert top() == {"a": (1300, 30, 3), "b": (900, 50, 1)}
    assert top("today") == {"a": (1100, 10, 2), "b": (900, 50, 1)}


def test_the_provider_filter_is_the_one_of_the_page():
    write(line("a", 10, 1), line("a", 20, 2, provider="codex"), line("a", 40, 4, provider="openrouter"),
          line("a", 80, 8, provider="something-new"))
    ui.refresh()
    assert [top(provider=p)["a"][0] for p in ("claude", "codex", "api")] == [10, 20, 40]
    assert top()["a"][0] == 70                       # a provider without a column is in no total of the page either


def test_raw_logs_of_the_same_day_do_not_empty_the_table():
    log = _TMP / "claude" / "p" / "s.jsonl"
    log.parent.mkdir(exist_ok=True)
    log.write_text(json.dumps({"type": "assistant", "entrypoint": "sdk-cli", "sessionId": "S", "cwd": "/x",
                               "timestamp": "2026-12-20T03:00:00.000Z",
                               "message": {"model": "m", "usage": {"input_tokens": 7, "output_tokens": 3}}}), encoding="utf-8")
    try:
        write(line("a", 100, 10))
        ui.refresh()
        assert top() == {"a": (100, 10, 1)}
    finally:
        log.unlink()


def test_lines_an_older_version_had_read_are_counted_once():
    write(line("a", 100, 10), line("b", 5, 5), line("a", 1, 1, event_id="e1", execution={"id": "x"}))
    ui.refresh()
    conn = ui._connect()                             # the index as a version without this table left it
    conn.execute("DROP TABLE conversation_daily")
    conn.execute("DELETE FROM files_seen WHERE path=?", (ui._CONVERSATIONS_MARK,))
    conn.commit()
    conn.close()
    write(line("a", 1000, 0))
    ui.refresh()
    ui.refresh()
    assert top() == {"a": (1100, 10, 2), "b": (5, 5, 1)}


def test_a_corrected_number_replaces_the_first_one():
    request = {"execution": {"id": "x"}, "event_id": "e1", "request_id": "r1", "source_id": "s", "event_kind": "request"}
    write(line("a", 100, 10, provider="openrouter", **request))
    ui.refresh()
    write(line("a", 150, 12, provider="openrouter", **request))
    ui.refresh()
    assert top() == {"a": (150, 12, 1)}


def test_a_replaced_event_file_starts_over():
    write(line("a", 100, 10), line("a", 100, 10))
    ui.refresh()
    ui._EVENTS_PATH.unlink()
    write(line("a", 7, 0))
    ui.refresh()
    assert top() == {"a": (7, 0, 1)}


def test_busy_bots_and_other_accounts_never_push_the_owners_chats_out():
    write(*(line(f"customer-{i}", 9000, 9, who={"conversation": f"customer-{i}"}) for i in range(210)),
          line("chat-of-lan", 9000, 9, who={"user": "usr_lan12345", "conversation": "chat-of-lan"}), line("mine", 5, 1))
    ui.refresh()
    assert top() == {"mine": (5, 1, 1)}


def test_a_channel_turn_of_the_owner_is_filed_under_its_stored_chat():
    import turn_context
    import usage_store
    turn = turn_context.make("telegram", chat_id="123456789", la_chu=True)
    for more, want in (({"stored_sid": "s1"}, "s1"), ({}, "123456789")):
        token = turn_context.bind({**turn, **more})
        try:
            assert usage_store.who()["conversation"] == want
        finally:
            turn_context.reset(token)


def test_the_page_lists_the_owners_chats_by_their_title(monkeypatch, tmp_path):
    store = main.get_store()
    (tmp_path / "Shop").mkdir()
    other = str(tmp_path / "Shop")
    there = store.create_session(title="Shop chat", brain=other, channel="agent:lan")
    mine = store.create_session(title="Kế hoạch tháng 1", brain="brain")
    lan = store.create_session(title="Chat of Lan", brain="brain", user_id="usr_lan12345")
    customer = store.create_session(title="Customer", brain="brain", channel="bot:shop")
    today = main.usage_index._today_local().isoformat()
    write(*(line(c, n, 1, day=today) for c, n in ((mine, 10), (lan, 900), (customer, 800), ("deleted-chat", 700), (there, 5))))
    with TestClient(main.app, base_url="http://127.0.0.1", client=("127.0.0.1", 5000)) as client:
        rows = client.get("/usage/summary?period=today").json()["by_conversation"]
        assert client.get("/usage/summary?period=today&project=x").json()["by_conversation"] == []
    assert [(r["key"], r["title"], r["tokens"], r["turns"]) for r in rows] == [
        (mine, "Kế hoạch tháng 1", 11, 1), (there, "Shop chat", 6, 1)]
    assert [r["brain_ui"] for r in rows] == ["brain", f"path:{other}"]      # a tap goes to that brain first
    monkeypatch.setattr(ui, "top_conversations", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("locked")))
    assert main._top_chats("today") == []            # the rest of the page still opens


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
