"""A Claude Code thread that is too full to go on is dropped and primed again, never posted to a customer (#2272).

    python tests/run.py claude_thread_full

Field report on 0.712.5 (a Zalo group bot on the Claude engine): Claude Code answered "Autocompact is thrashing: the
context refilled to the limit ..." The bot kept resuming that same thread, so every later message failed the same way,
and the raw English line was posted to the group three times. Now it is treated like a lost thread: the session id
goes, the result is not an answer, and the caller primes a new thread from the saved history (the path a lost thread
already took). It never reaches a customer as a reply. claude_sdk_engine.py is pinned by the native qualification
evidence, so this lives in claude_thread_full.py, a wrapper on its `map_message`.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401

from claude_agent_sdk import ResultMessage

import asyncio
import hashlib
import json

import chatbot_runtime
import claude_sdk_engine as eng
import claude_thread_full
import claude_warm

claude_thread_full.install()

THRASH = ("Autocompact is thrashing: the context refilled to the limit within 3 turns of the previous compact, "
          "3 times in a row. A file being read or a tool output is likely too large to fit in context.")


def result(text, is_error=False, sid="s-full", errors=None):
    return ResultMessage(subtype="error_during_execution" if is_error else "success", duration_ms=0,
                         duration_api_ms=0, is_error=is_error, num_turns=1, session_id=sid, result=text,
                         errors=errors)


def test_the_notice_is_a_full_thread_not_an_answer():
    for msg in (result(THRASH), result(THRASH, is_error=True), result("", is_error=True, errors=[THRASH])):
        events, sid = eng.map_message(msg)
        assert sid is None, "the stuck thread's id must not be kept"
        err = [e for e in events if e["type"] == "error"]
        assert err and err[0]["resume_failed"] and err[0]["thread_full"]
        final = [e for e in events if e["type"] == "final"][0]
        assert final["content"] == "" and final["session_id"] is None and final["thread_full"]


def test_an_answer_that_quotes_the_notice_is_an_answer():
    msg = result("Claude Code says 'Autocompact is thrashing' when a file is too big, here is how to avoid it.")
    events, sid = eng.map_message(msg)
    assert sid == "s-full"
    assert not any(e.get("thread_full") for e in events)
    assert [e for e in events if e["type"] == "final"][0]["content"].startswith("Claude Code says")


def test_a_lost_thread_keeps_its_own_flag():
    events, _ = eng.map_message(result("", is_error=True, errors=["No conversation found with session ID: s-full"]))
    err = [e for e in events if e["type"] == "error"][0]
    assert err["resume_failed"] and not err.get("thread_full")


def test_no_rerun_from_scratch_after_a_tool_ran():
    ev = {"type": "error", "resume_failed": True, "thread_full": True, "content": "x"}
    assert claude_thread_full.after_tools(ev, ran_tool=False)["resume_failed"] is True
    assert claude_thread_full.after_tools(ev, ran_tool=True)["resume_failed"] is False, \
        "a tool may have sent something: the caller must not run the whole request again"
    lost = {"type": "error", "resume_failed": True}
    assert claude_thread_full.after_tools(lost, ran_tool=True)["resume_failed"] is True
    said = claude_thread_full.after_tools(ev, ran_tool=True)["content"]
    assert said != "x" and ("next message" in said or "Tin nhắn kế tiếp" in said), \
        "with no rerun, the notice must not promise one"


def test_the_dashboard_drops_the_stored_thread_on_a_full_one():
    # A turn that is not rerun (a tool ran) would leave SQLite holding the full thread for the next message to resume.
    main_src = (SERVER / "main.py").read_text(encoding="utf-8")
    assert ('if event.get("thread_full"):' in main_src
            and "await asyncio.to_thread(store.clear_cli_session_id, conv_sid)" in main_src)


def test_the_notice_never_reaches_a_customer():
    assert chatbot_runtime.engine_notice(THRASH) == THRASH
    assert chatbot_runtime.engine_notice("Dạ shop còn hàng ạ") == ""


class _Cold:
    """A cold engine whose run calls a tool, then hits a full thread (the events map_message gives for it)."""
    session_id = "s-full"
    _stderr_tail = ()

    def __init__(self, tool):
        self.tool = tool

    async def query(self, prompt):
        if self.tool:
            yield {"type": "tool_call", "name": "mcp__javis__zalo_send_message", "input": {}}
        events, sid = eng.map_message(result(THRASH, is_error=True))
        self.session_id = None
        for ev in events:
            yield ev


def _cold_events(tool):
    async def run():
        return [ev async for ev in claude_warm.cold_query(_Cold(tool), "hi")]
    return asyncio.run(run())


def test_cold_turns_rerun_only_when_no_tool_ran():
    assert any(e.get("resume_failed") and e.get("thread_full") for e in _cold_events(tool=False))
    after = _cold_events(tool=True)
    assert any(e.get("thread_full") for e in after) and not any(e.get("resume_failed") for e in after)


def test_installed_with_the_other_wrappers_and_the_engine_stays_pinned():
    assert "claude_thread_full.install()" in (SERVER / "claude_cli.py").read_text(encoding="utf-8")
    warm = (SERVER / "claude_warm.py").read_text(encoding="utf-8")
    assert "yield bg.merge(claude_thread_full.after_tools(ev, ran_tool))" in warm
    claude_thread_full.install()
    chain, f = 0, eng.map_message
    while f is not None:
        chain += bool(getattr(f, "_thread_full", False))
        f = getattr(f, "__wrapped__", None)
    assert chain == 1, "installing twice must not stack the wrapper"
    pin = json.loads((ROOT / "docs/superpowers/evidence/2026-10-26-m8-native-qualification-cli310.json").read_text())
    assert hashlib.sha256((SERVER / "claude_sdk_engine.py").read_bytes()).hexdigest() == \
        pin["source_hashes"]["claude_sdk_engine.py"]


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
