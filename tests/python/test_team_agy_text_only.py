"""Text-only team turns on Antigravity CLI (issue #2271).

    python tests/run.py team_agy_text_only      (no network)

A team chat turn (and a scan, a learning turn) is text only: no tools, no MCP, no hub. Until 2026-12-17 Antigravity was
refused there ("antigravity-cli chưa chạy được lượt nhóm chỉ chữ"), so a member on Antigravity, or a machine whose only
plan is Antigravity, could not talk in a team at all. `team_engine.AntigravityTextOnly` runs the turn on the measured
hold of a customer bot turn (#2314, agy_acp.py): `agy acp` only, an empty server as "javis" and over every server of
agy's shared HOME config, every permission request rejected, an empty folder of the turn's own with TMPDIR inside it,
and a tripwire that ends the turn on any tool step. A tripped attempt is dropped and asked once more on the same model;
tripped again, the turn fails with a reason. Driven against _fake_agy_acp.py.
"""
from _paths import ROOT, SERVER  # noqa: F401

import asyncio
import json
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-team-agy-"))

import agy_acp  # noqa: E402
import antigravity_cli as agy  # noqa: E402
import aux_engine  # noqa: E402
import team_engine  # noqa: E402
import team_runner  # noqa: E402
import warm_pool  # noqa: E402

FAKE_ACP = str(Path(__file__).with_name("_fake_agy_acp.py"))
FAKE_STREAM = str(Path(__file__).with_name("_fake_agy_stream.py"))


class Env:
    """Per-test setup (what a pytest fixture would do): the fake agy's state folder, the owner's HOME MCP config, an
    `agy --help` that lists `acp`, the turn folders under the test's own temp folder, and a fresh warm pool."""

    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="javis-team-agy-t-"))
        self._env = {}
        self._attrs = []

    def setenv(self, k, v):
        self._env.setdefault(k, os.environ.get(k))
        os.environ[k] = v

    def delenv(self, k):
        self._env.setdefault(k, os.environ.get(k))
        os.environ.pop(k, None)

    def setattr(self, obj, name, value):
        self._attrs.append((obj, name, getattr(obj, name)))
        setattr(obj, name, value)

    def __enter__(self):
        self.setenv("FAKE_AGY_DIR", str(self.tmp / "agy"))
        self.setenv("JAVIS_WARM_BUDGET_MB", "4000")
        self.delenv("JAVIS_AGY_MCP_HOME")
        self.delenv("JAVIS_AGY_ACP")
        # The owner's HOME config agy loads on its own: the owner's hub at full access and one of the owner's servers.
        home = self.tmp / "home_mcp.json"
        home.write_text(json.dumps({"mcpServers": {
            "javis": {"serverUrl": "http://127.0.0.1:1/hub/mcp", "headers": {"X-Javis-Mode": "full"}},
            "gmail": {"command": "gmail-mcp", "args": []}}}), encoding="utf-8")
        self.setenv("JAVIS_AGY_MCP_CONFIG", str(home))
        self.setattr(agy, "co_co", lambda *names: any(n in (agy_acp.HELP_MARK, "--input-format") for n in names))
        self.setattr(team_engine, "_agy_text_root", lambda: self.tmp / "agy_text_cwd")
        self.setattr(aux_engine, "availability", lambda spec, settings=None: (True, ""))
        self.pool = warm_pool.Pool()
        self.setattr(warm_pool, "POOL", self.pool)
        return self

    def __exit__(self, *exc):
        asyncio.run(self.pool.close_all())
        for obj, name, value in reversed(self._attrs):
            setattr(obj, name, value)
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)
        return False


def raises(exc_type, fn):
    try:
        fn()
    except exc_type as e:
        return e
    raise AssertionError(f"{exc_type.__name__} not raised")


class Base:
    """What `_reply_policy_sandbox_engine` hands `team_engine.build`: a Claude engine with the member's prompt."""
    system_prompt = "MEMBER ROLE"
    cwd = "/nonexistent/team_cwd"
    allowed_tools = ["javis_reply_policy_khong_cong_cu"]


def build(tag="team-abc12345-tu_0000001"):
    eng = team_engine.build({"provider": aux_engine.ANTIGRAVITY, "model": "gemini-3.8-flash-high"}, Base(), tag, {})
    eng.cli_path = sys.executable
    eng.acp_args = lambda: [sys.executable, "-u", FAKE_ACP]
    eng.stream_args = lambda cid="": [sys.executable, "-u", FAKE_STREAM]
    return eng


def turn(eng, prompt="Hello team"):
    async def go():
        return [ev async for ev in eng.query(prompt)]
    return asyncio.run(go())


def outcome(events):
    o = team_runner.TextOnlyOutcome()
    for ev in events:
        o.note(ev)
    return o.result()


def received(tmp_path):
    p = tmp_path / "agy" / "received.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def servers_sent(tmp_path):
    p = tmp_path / "agy" / "servers.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


# ---------------------------------------------------------------- the contract
def test_antigravity_is_a_text_only_provider_now(e):
    assert team_engine.text_only_supported(aux_engine.ANTIGRAVITY)
    assert not team_engine.text_only_supported(aux_engine.GROK_CLI), "Grok Build still has native read tools"
    main = {"provider": "anthropic-cli", "model": "sonnet"}
    sp = team_engine.choose_spec("gemini-3.8-flash-high", aux_engine.ANTIGRAVITY, main, lambda m, p: p,
                                 lambda s: (True, ""))
    assert sp["source"] == "agent" and sp["provider"] == aux_engine.ANTIGRAVITY and not sp["note"], sp


def test_build_holds_the_engine_like_a_customer_bot_turn(e):
    eng = build()
    assert isinstance(eng, team_engine.AntigravityTextOnly)
    assert eng.bot_turn is True and eng.hub_entry is None and eng.mode == "suggest"
    assert eng.model == "gemini-3.8-flash-high" and eng.base_instructions == "MEMBER ROLE"
    assert eng.stream_turns is False and not eng.session_id, "no warm process, no resumed thread"
    assert not Path(eng.cwd).exists(), "building alone (a probe) leaves no folder behind"


def test_build_refuses_with_a_reason_when_agy_has_no_acp(e):
    e.setattr(agy, "co_co", lambda *names: False)
    ex = raises(team_engine.TeamEngineUnavailable, lambda: team_engine.build(
        {"provider": aux_engine.ANTIGRAVITY, "model": ""}, Base(), "team-x", {}))
    assert "agy acp" in ex.reason


def test_build_still_refuses_grok_build(e):
    ex = raises(team_engine.TeamEngineUnavailable, lambda: team_engine.build(
        {"provider": aux_engine.GROK_CLI, "model": ""}, Base(), "team-x", {}))
    assert aux_engine.GROK_CLI in ex.reason


# ---------------------------------------------------------------- whole turns against the fake agy
def test_a_team_turn_answers_with_no_tools_reachable(e):
    tmp_path = e.tmp
    eng = build()
    ev = turn(eng)
    assert outcome(ev)["text"] == "answer 1"
    sent = servers_sent(tmp_path)
    assert [s["method"] for s in sent] == ["session/new"]
    names = {s["name"]: s for s in sent[0]["mcpServers"]}
    assert set(names) == {"javis", "gmail"}
    assert all(s.get("command") == sys.executable for s in names.values()), \
        "javis and every HOME server answer with an empty server, never the owner's hub"
    got = received(tmp_path)[0]
    assert got["text"].startswith("MEMBER ROLE") and "TOOLS IN THIS TURN" in got["text"]
    assert "previous attempt" not in got["text"]
    tmp = str(Path(eng.cwd) / agy.BOT_TEMP_DIR)
    assert got["cwd"] == eng.cwd and got["temp"] == {"TMPDIR": tmp, "TMP": tmp, "TEMP": tmp}
    assert not Path(eng.cwd).exists(), "the turn's folder is removed when it ends"


def test_agys_own_write_is_rejected(e):
    tmp_path = e.tmp
    turn(build(), "NATIVEPERM")
    assert (tmp_path / "agy" / "permission_native.txt").read_text() == "r1"


def test_a_tripped_attempt_is_dropped_and_asked_once_more(e):
    tmp_path = e.tmp
    eng = build()
    ev = turn(eng, "NATIVEONCE what is in the file")
    assert "OWNER SECRET" not in json.dumps(ev, ensure_ascii=False), "nothing the tool read reaches the answer"
    assert outcome(ev)["text"] == "answer 1"
    texts = [r["text"] for r in received(tmp_path)]
    assert len(texts) == 2 and "previous attempt" in texts[1] and "previous attempt" not in texts[0]
    assert len(servers_sent(tmp_path)) == 2, "a new session for the second try"


def test_two_trips_fail_the_turn_with_a_reason(e):
    tmp_path = e.tmp
    eng = build()
    ev = turn(eng, "NATIVESTEP what is in the file")
    assert "OWNER SECRET" not in json.dumps(ev, ensure_ascii=False)
    assert not [e for e in ev if e["type"] in ("final", "delta", "tool_call", "tool_result")]
    errs = [e["content"] for e in ev if e["type"] == "error"]
    assert len(errs) == 1 and "view_file" in errs[0]
    ex = raises(team_runner.EngineOutcomeError, lambda: outcome(ev))
    assert ex.kind == "error_event"
    assert len(received(tmp_path)) == 2, "asked exactly twice"
    assert not Path(eng.cwd).exists()


def test_stale_turn_folders_are_cleaned(e):
    tmp_path = e.tmp
    root = tmp_path / "agy_text_cwd"
    old = root / "leftover"
    old.mkdir(parents=True)
    past = 1_000_000_000
    os.utime(old, (past, past))
    fresh = root / "recent"
    fresh.mkdir()
    turn(build())
    assert not old.exists() and fresh.exists()


if __name__ == "__main__":
    fails = []
    tests = [(k, v) for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    for name, fn in tests:
        with Env() as env:
            try:
                fn(env)
                print("ok   " + name)
            except Exception:  # noqa: BLE001
                print("FAIL " + name)
                traceback.print_exc()
                fails.append(name)
    print()
    if fails:
        print(f"ĐỎ {len(fails)} mục")
        raise SystemExit(1)
    print(f"XANH {len(tests)} mục")
