"""An open engine thread follows the assistant's role as it stands now (issue #2780).

    python tests/run.py thread_rules      (no network, fake engines; the dashboard part goes over the real WebSocket)

Claude Code keeps the system prompt of a thread's first turn, so a customer of a Full-access bot kept getting the old
rules after the owner edited the Agent file, until Javis restarted. Now that thread is not resumed: a new one opens with
the new role and the stored chat, all of what the old thread knew: the evening before, and what the staff wrote. Nothing
else rotates it: not a new model in the file, not the assistant's own lessons, not what this turn may do.
"""
from _paths import SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
import time

import pytest

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-thread-rules-")

import chatbot_runtime  # noqa: E402
import conversations  # noqa: E402
import main  # noqa: E402
import thread_rules  # noqa: E402
from sessions import SessionStore  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

ASKED = []      # (engine, thread resumed or None, system prompt, message)


class FakeCLI:
    """The contract main uses of every CLI engine; each new thread gets an id of its own."""

    def __init__(self, name="cli", **kw):
        self.name, self.cwd, self.session_id = name, kw.get("cwd"), None
        self.system_prompt, self.instructions = kw.get("system_prompt"), kw.get("instructions")
        self.model, self.extra_config, self.refresh_instructions = None, [], ""
        self.mcp_config = self.effort = None

    def __getattr__(self, name):
        if name == "reset_session":
            raise AttributeError(name)
        return None

    def is_available(self):
        return True

    async def query(self, prompt):
        ASKED.append((self.name, self.session_id, self.system_prompt or self.instructions, str(prompt)))
        self.session_id = self.session_id or f"{self.name}-{len(ASKED)}"
        yield {"type": "text", "content": "Dạ."}
        yield {"type": "final", "content": "Dạ.", "session_id": self.session_id, "tokens_in": 5, "tokens_out": 1,
               "cost_usd": 0}


@pytest.fixture(autouse=True)
def engines(monkeypatch):
    ASKED.clear()
    monkeypatch.setattr(main, "claude_engine", lambda **kw: FakeCLI(**kw))
    monkeypatch.setattr(main.claude_warm, "cold_query", lambda cli, prompt: cli.query(prompt))
    monkeypatch.setattr(main.claude_warm, "mark_background", lambda *a, **k: None)
    monkeypatch.setattr(main.openai_oauth, "write_codex_auth", lambda *a, **k: None)
    monkeypatch.setattr(main, "_codex_safe_model", lambda model: model)
    for name in ("_apply_mcp", "_apply_grok_hub", "_apply_antigravity_hub", "_apply_codex_hub", "_plan_account_apply",
                 "_cli_fast", "_codex_fast", "_cli_chrome"):
        monkeypatch.setattr(main, name, lambda *a, **k: None)


# ---- the rule itself
def test_moved_only_when_a_known_role_changed():
    book = {}
    assert not thread_rules.moved(book, "a", "one")         # a thread from before this was kept stays
    assert not thread_rules.moved(book, "a", "one\n")
    assert thread_rules.moved(book, "a", "two")
    assert not thread_rules.moved(book, "a", "two")
    assert not thread_rules.moved(book, "b", "two")


def test_the_role_is_what_the_owner_writes_about_the_behaviour():
    meta = {"name": "Lan", "role": "Seller", "skills": ["a"], "model": "x", "tags": ["t"]}
    role = thread_rules.role_of(meta, "No links.")
    assert role == thread_rules.role_of({**meta, "model": "y", "tags": []}, "No links.\n")
    assert thread_rules.role_of({}, " \n") == ""              # gone or unreadable: no thread moves
    price = {"assets": {"files": [{"path": "Sources/price.md"}]}}       # written by hand: no id
    assert thread_rules.role_of({**meta, **price}, "") == thread_rules.role_of({**meta, **price}, "")
    for other in (thread_rules.role_of(meta, "Links."), thread_rules.role_of({**meta, **price}, "No links."), thread_rules.role_of({**meta, "role": "Boss"}, "No links."),
                  thread_rules.role_of({**meta, "skills": ["a", "b"]}, "No links.")):
        assert other != role


def test_the_book_of_the_dashboard_survives_a_restart_and_damage(monkeypatch):
    monkeypatch.setattr(thread_rules, "_MAX", 2)
    for chat in ("a", "b", "c"):
        thread_rules.moved(thread_rules.CHATS, chat, "one")
    again = thread_rules.FileBook()
    assert not again.get("a") and thread_rules.moved(again, "c", "two")
    again._path().write_text("[broken", encoding="utf-8")
    assert not thread_rules.moved(again, "c", "three") and again.get("c")


# ---- a Full-access bot, on every engine that keeps a thread
ROLE = {"body": ""}
STORED = main._tg_lich_su_kho


def bot_turn(sess, body, prov, kind, chat_type="group", text="Còn hàng không?", store=None, conv_sid="", **more):
    ROLE["body"] = body
    bot = {"id": "bot_c", "name": "Shop", "brain": "b", "agent": {"brain": "b", "slug": "lan"}, "muc_quyen": "full",
           "_kenh_luot": "telegram", **more}
    out = asyncio.run(main._tg_answer_engine(
        text, {"user_id": "9000000002", "chat_id": "c1", "chat_type": chat_type, "user_name": "An"}, None,
        chat_id="c1", sess=sess, brain="b", mcfg={}, prov=prov, kind=kind, api_key="", api_model="m", bot=bot,
        store=store, conv_sid=conv_sid))
    assert isinstance(out, dict), out
    return ASKED[-1]


@pytest.fixture()
def shop(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "build_system_prompt", lambda *a, **k: "JAVIS BASE PROMPT")
    monkeypatch.setattr(main, "_tg_lich_su_kho", lambda *a: ([{"role": "user", "content": "EARLIER WORDS"}], ""))
    chatbot_runtime.wire(answer=None, brain_root=lambda b: str(tmp_path),
                         read_agent=lambda brain, slug: ({"name": "Lan", "role": "Seller"}, ROLE["body"]))


@pytest.mark.parametrize("prov,kind,slot", [("anthropic-cli", "cli", "cli"), ("antigravity-cli", "cli", "antigravity")])
def test_a_bots_thread_ends_when_its_agent_file_changes(shop, prov, kind, slot):
    sess = {"last": None, "sent": set(), "or": None, "cli": None, slot: FakeCLI(slot, cwd=main._brain_root("b"))}
    bot_turn(sess, "OLD RULE", prov, kind, _ngu_canh_nhom="An: line 1\nAn: line 2")
    _, thread, system, _ = bot_turn(sess, "OLD RULE", prov, kind, _ngu_canh_nhom="An: line 2\nAn: line 3")
    assert thread and "OLD RULE" in system                          # nothing changed: the same thread goes on
    _, thread, system, message = bot_turn(sess, "NEW RULE", prov, kind, _ngu_canh_nhom="An: line 3\nAn: line 4")
    assert thread is None and "NEW RULE" in system and "OLD RULE" not in system
    assert "EARLIER WORDS" in message and "line 3" in message       # the stored chat, and the whole group context
    assert bot_turn(sess, "NEW RULE", prov, kind)[1]                # and the new thread goes on


def inbox(sender, text):
    conversations.ghi_su_kien({
        "channel": "telegram", "account_id": "bot_c", "account_name": "Shop", "bot_id": "bot_c", "external_chat_id": "c1",
        "chat_type": "private", "sender_type": sender, "sender_id": sender, "sender_name": "An", "text": text,
        "external_message_id": f"m-{text}", "created_at": time.time()})


def test_the_new_thread_of_a_private_chat_knows_all_the_old_one_did(shop, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "_tg_lich_su_kho", STORED)
    store = SessionStore(str(tmp_path / "s.db"))
    sid = store.create_session(brain="b", engine="claude", model="m")
    sess = {"last": None, "sent": set(), "or": None, "cli": FakeCLI("cli", cwd=main._brain_root("b"))}

    def ask(text, body, in_inbox=""):
        inbox("customer", in_inbox or text)
        store.append_message(sid, "user", text)
        got = bot_turn(sess, body, "anthropic-cli", "cli", chat_type="private", text=text, store=store, conv_sid=sid)
        inbox("ai", f"Answer to {text}")
        store.append_message(sid, "assistant", f"Answer to {text}")
        return got

    ask("one", "OLD RULE")
    inbox("human", "20% off for you")                                   # a staff member
    assert "20% off" in ask("two red shirts", "OLD RULE", "[voice message]")[3]
    for i in range(40):                                                 # more than a bot's inbox history
        ask(f"question {i}.", "OLD RULE")
    inbox("human", "free shipping")
    _, thread, _, message = ask("three", "NEW RULE")
    assert thread is None
    in_order = ["Answer to one", "Staff: 20% off", "two red shirts", "question 0.", "question 39.", "free shipping"]
    at = [message.index(part) for part in in_order]
    assert at == sorted(at) and [message.count(p) for p in ("20% off", "free shipping", "\nquestion 7.")] == [1, 1, 1]


def test_the_new_thread_is_told_nothing_the_old_one_was_not(shop, tmp_path, monkeypatch):
    """Old orders the bot has answered do not come back without its answers, and an engine that keeps no thread gets a
    history that opens with the customer."""
    monkeypatch.setattr(main, "_tg_lich_su_kho", STORED)
    store = SessionStore(str(tmp_path / "s.db"))
    for text in ("one pair, SIZE 42", "cancel that order"):             # before the restart, in an older record
        inbox("customer", text)
        inbox("ai", f"Answer to {text}")
    inbox("human", "Hello from Linh")
    sid = store.create_session(brain="b", engine="claude", model="m")
    sess = {"last": None, "sent": set(), "or": None, "cli": FakeCLI("cli", cwd=main._brain_root("b"))}
    for text, body in (("hi", "OLD RULE"), ("no", "OLD RULE"), ("still there?", "NEW RULE")):
        inbox("customer", text)
        store.append_message(sid, "user", text)
        _, thread, _, message = bot_turn(sess, body, "anthropic-cli", "cli", chat_type="private", text=text, store=store,
                                         conv_sid=sid)
        inbox("ai", f"Answer to {text}")
        store.append_message(sid, "assistant", f"Answer to {text}")
    assert thread is None and "Answer to hi" in message and "Hello from Linh" in message
    assert "SIZE 42" not in message and "cancel that order" not in message
    said = [(store.get_messages(sid)[0]["ts"], "user", "hi")]
    bot = {"id": "bot_c", "_kenh_luot": "telegram"}
    first = chatbot_runtime.with_notes(said, sess, bot, {"chat_id": "c1", "chat_type": "private"}, "")[0]
    assert first[1] == "user" and first[2].endswith("hi") and "Staff: Hello from Linh" in first[2]
    main._tg_quen_sid(sess)                                             # /reset
    assert chatbot_runtime.with_notes(said, sess, bot, {"chat_id": "c1", "chat_type": "private"}, "") == said


def test_what_this_turn_may_do_ends_no_thread(shop):
    sess = {"last": None, "sent": set(), "or": None, "cli": FakeCLI("cli", cwd=main._brain_root("b"))}
    bot_turn(sess, "RULE", "anthropic-cli", "cli")
    for more in ({"_bao_chu": True, "_split": True}, {"_split": False}, {}):        # "Reply for me", then a live turn
        assert bot_turn(sess, "RULE", "anthropic-cli", "cli", **more)[1]


def quiet_night(store):
    store._conn.execute("UPDATE sessions SET updated_at = updated_at - 90000")


def test_a_chat_that_went_quiet_overnight_is_remembered(tmp_path):
    store = SessionStore(str(tmp_path / "s.db"))
    sess = {"key": "k-night"}

    def say(text, brain="brain"):
        sid = main._tg_conv_sid(store, sess, brain, "claude", "m")
        store.append_message(sid, "user", text)
        return sid, [m["content"] for m in main._tg_lich_su_kho(store, sid, "", sess.get("sids_before") or ())[0]]

    first, _ = say("two red shirts please")
    for _ in range(3):
        quiet_night(store)
        sid, known = say("where is my order")
    assert sid != first and known == ["two red shirts please"] + ["where is my order"] * 3
    (tmp_path / "work").mkdir()
    assert say("hello", str(tmp_path / "work"))[1] == ["hello"]         # another brain: nothing crosses over
    quiet_night(store)
    assert "hello" in say("again", str(tmp_path / "work"))[1]
    main._tg_quen_sid(sess)                                             # /reset
    assert "sids_before" not in sess


def test_after_a_restart_an_old_chat_starts_anew(tmp_path):
    store = SessionStore(str(tmp_path / "s.db"))
    main._tg_conv_sid(store, {"key": "k-restart"}, "brain", "claude", "m")
    quiet_night(store)
    sess = {"key": "k-restart"}
    main._tg_conv_sid(store, sess, "brain", "claude", "m")
    assert "sids_before" not in sess


def test_a_bot_on_codex_or_grok_keeps_its_thread_and_gets_the_rules_there(shop):
    for prov, kind, slot in (("openai-oauth", "oauth", "codex"), ("grok-cli", "cli", "grok")):
        cli = FakeCLI(slot, cwd=main._brain_root("b"))
        sess = {"last": None, "sent": set(), "or": None, "cli": None, slot: cli}
        bot_turn(sess, "OLD RULE", prov, kind)
        _, thread, system, _ = bot_turn(sess, "NEW RULE", prov, kind)
        assert thread and "NEW RULE" in system and (slot == "grok" or "NEW RULE" in cli.refresh_instructions)


# ---- the owner's chat with an assistant, on the dashboard
def test_the_owners_chat_with_an_assistant_follows_the_edited_file(monkeypatch):
    monkeypatch.setattr(main.cfgmod, "gate_active", lambda: False)
    monkeypatch.setattr(main, "log_conversation", lambda *a, **k: None)     # the default brain is a real folder here
    monkeypatch.setattr(main, "_chat_provider_for_session", lambda *a, **k: ("anthropic-cli", "cli", "", "opus"))
    store = main.get_store()
    path = main._agents_dir("brain") / "lan-thread.md"
    path.parent.mkdir(parents=True, exist_ok=True)

    def write(rule, model=""):
        path.write_text(f"---\nname: Lan\nrole: Seller\nmodel: {model}\n---\n{rule}\n", encoding="utf-8")

    sid = store.create_session(brain="brain", channel="agent:lan-thread")
    client = TestClient(main.app, base_url="http://127.0.0.1")

    def turn(text):
        got = []
        with client.websocket_connect("/ws", headers={"host": "127.0.0.1:7777", "origin": "http://127.0.0.1:7777"}) as ws:
            ws.send_text(json.dumps({"message": text, "brain": "brain", "session_id": sid}))
            t0 = time.time()
            while time.time() - t0 < 20:
                got.append(json.loads(ws.receive_text()))
                if got[-1].get("type") == "turn_done":
                    break
        return ASKED[-1], [m for m in got if m.get("tool") == "javis_nen_mach"]

    try:
        write("OLD RULE")
        assert turn("first question")[0][1] is None
        write("OLD RULE", model="sonnet")
        (_, thread, _, _), notes = turn("second question")
        assert thread and not notes
        write("NEW RULE", model="sonnet")
        (_, thread, system, message), notes = turn("third question")
        assert thread is None and "NEW RULE" in system and "OLD RULE" not in system
        assert "first question" in message and len(notes) == 1
        (_, thread, _, _), notes = turn("fourth question")
        assert thread and not notes
    finally:
        path.unlink()


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
