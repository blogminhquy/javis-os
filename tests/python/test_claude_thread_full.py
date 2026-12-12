"""A Claude Code thread that is too full to go on is dropped and primed again, never posted to a customer (#2272).

    python tests/run.py claude_thread_full

Field report on 0.712.5 (a Zalo group bot on the Claude engine): Claude Code answered "Autocompact is thrashing: the
context refilled to the limit ..." The bot kept resuming that same thread, so every later message failed the same way,
and the raw English line was posted to the group three times. Now the engine treats it like a lost thread: the session
id goes, the result is not an answer, and the caller primes a new thread from the saved history (the path a lost
thread already took). It never reaches a customer as a reply.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401

from claude_agent_sdk import ResultMessage

import chatbot_runtime
import claude_sdk_engine as eng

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
    assert eng.thread_full_after_tools(ev, ran_tool=False)["resume_failed"] is True
    assert eng.thread_full_after_tools(ev, ran_tool=True)["resume_failed"] is False, \
        "a tool may have sent something: the caller must not run the whole request again"
    lost = {"type": "error", "resume_failed": True}
    assert eng.thread_full_after_tools(lost, ran_tool=True)["resume_failed"] is True


def test_the_notice_never_reaches_a_customer():
    assert chatbot_runtime.engine_notice(THRASH) == THRASH
    assert chatbot_runtime.engine_notice("Dạ shop còn hàng ạ") == ""


def test_both_engine_loops_drop_the_session_and_guard_tools():
    sdk = (SERVER / "claude_sdk_engine.py").read_text(encoding="utf-8")
    warm = (SERVER / "claude_warm.py").read_text(encoding="utf-8")
    assert 'elif ev.get("resume_failed") or ev.get("thread_full"):\n                        self.session_id = None' in sdk
    assert "yield thread_full_after_tools(ev, ran_tool)" in sdk
    assert 'elif ev.get("resume_failed") or ev.get("thread_full"):\n                    cli.session_id = None' in warm
    assert "yield bg.merge(eng.thread_full_after_tools(ev, ran_tool))" in warm
