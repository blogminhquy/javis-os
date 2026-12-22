"""A turn that carries a stranger's words runs on Grok Build with none of Grok's own tools.

    python tests/run.py grok_text_only      (no network, a fake `grok`)

Grok's own tools read any file of the machine and the web. The read-only level (`--deny` Write, Edit, Bash) leaves both
open, so it is not enough for a turn written by someone else: a customer bot, or the judge of a group chat. Guarded here:

  1. `GrokCLI.no_tools`: the first tool event, of any shape, ends the process, nothing the turn wrote comes out, only an
     error; the same object can run again. Only text events make its answer.
  2. A customer bot's turn on Grok goes that way: an empty folder, no hub entry, the web refused; tripped once, the same
     model is asked again; tripped twice, the owner gets a notice and the customer nothing. The owner's own turn is
     untouched.
  3. `aux_engine.strip_tools` (the judge and every other background turn that reads strangers' text) does the same, and
     Resonance still does not take Grok for a model with no tools.
  4. A read-only turn over a customer's chat (an inbox discussion with an agent) keeps Grok's read tools, not its web.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import stat
import sys
import tempfile
import time
import types
from pathlib import Path

import pytest

_STATE = tempfile.mkdtemp(prefix="javis-groktext-")
os.environ.setdefault("JAVIS_STATE_DIR", _STATE)

import aux_engine  # noqa: E402
import grok_cli  # noqa: E402

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the fake grok is a shebang script")

HELP = "--prompt-file --model --output-format --permission-mode bypassPermissions --deny --no-auto-update"
# Logs each run, then: GRABALWAYS = always reaches for a tool; GRABONCE = only on its first run; UPDATEONLY, RENAMED =
# a tool event of another shape; NOTEXT = no text in the stream, only in the one-lump `json` format; else = answers.
FAKE = '''#!%s
import json, os, sys, time
log = os.environ["FAKE_GROK_LOG"]
argv = sys.argv[1:]
in_file = "--prompt-file" in argv
prompt = open(argv[argv.index("--prompt-file") + 1], encoding="utf-8").read() if in_file else " ".join(argv)
runs = open(log, encoding="utf-8").read().splitlines() if os.path.exists(log) else []
with open(log, "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": argv, "cwd": os.getcwd(), "files": os.listdir("."), "prompt": prompt, "pid": os.getpid()}) + "\\n")
refused = os.environ.get("FAKE_GROK_REFUSES")
if refused and any(a.startswith(refused + "(") for a in argv):
    sys.stderr.write('Error: --deny "%%s(*)": unsupported tool prefix: %%s\\n' %% (refused, refused))
    sys.exit(2)
def out(**ev):
    print(json.dumps(ev), flush=True)
if "GRABALWAYS" in prompt or ("GRABONCE" in prompt and not runs):
    out(type="text", text="let me look: ")
    out(type="tool_call", id="t1", name="read_file", input={"path": "/x"})
    time.sleep(0.3)
    out(type="text", text="WHAT THE FILE SAID")
    time.sleep(20)
if "PLAINLINE" in prompt:
    print("WHAT THE FILE SAID", flush=True)
    sys.exit(0)
if "UPDATEONLY" in prompt:
    out(type="tool_call_update", id="t1", status="completed", output="WHAT THE FILE SAID")
if "RENAMED" in prompt:
    out(type="native_tool_result", content="WHAT THE FILE SAID")
if "NOTEXT" in prompt:
    out(type="available_commands", data=["x"])
    if argv[argv.index("--output-format") + 1] == "json":
        print(json.dumps({"text": "WHAT THE FILE SAID"}), flush=True)
    else:
        out(type="something_new", content="WHAT THE FILE SAID")
        out(type="end", stopReason="end_turn", result="WHAT THE FILE SAID")
    sys.exit(0)
out(type="available_tools", data=["read_file"])
out(type="text", text="answer %%d" %% (len(runs) + 1))
out(type="end", stopReason="end_turn", metadata={"sessionId": "s"})
''' % sys.executable


@pytest.fixture(autouse=True)
def fake(tmp_path, monkeypatch):
    exe = tmp_path / "grok"
    exe.write_text(FAKE, encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    log = tmp_path / "runs.jsonl"
    monkeypatch.setenv("FAKE_GROK_LOG", str(log))
    monkeypatch.setenv("GROK_HOME", str(tmp_path / "grok-home"))
    monkeypatch.setattr(grok_cli, "_help_text", lambda *a, **k: HELP)
    real_init = grok_cli.GrokCLI.__init__

    def init(self, *a, **k):
        real_init(self, *a, **k)
        self.cli_path = str(exe)
    monkeypatch.setattr(grok_cli.GrokCLI, "__init__", init)
    return lambda: [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def drain(stream):
    async def go():
        ev = [ev async for ev in stream]
        await asyncio.sleep(0.2)        # the reader thread of a stopped process still reports to this loop
        return ev
    return asyncio.run(go())


def denied(argv):
    return {argv[i + 1] for i, x in enumerate(argv) if x == "--deny"}


def gone(pid):
    for _ in range(40):
        try:
            os.kill(pid, 0)
            if Path(f"/proc/{pid}/stat").exists() and Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] == "Z":
                return True
        except OSError:
            return True
        time.sleep(0.05)
    return False


READ_ONLY = {"Write(*)", "Edit(*)", "Bash(*)"}
WEB = set(grok_cli.WEB_DENY)


# ---------------------------------------------------------------- 1. GrokCLI
def test_the_first_tool_call_ends_the_turn_and_drops_its_text(tmp_path, fake):
    g = grok_cli.text_only(grok_cli.GrokCLI(cwd=str(tmp_path)))
    start = time.monotonic()
    ev = drain(g.query("GRABALWAYS please"))
    assert time.monotonic() - start < 10, "the process is stopped, not waited for"
    assert [e["type"] for e in ev] == ["error"] and "read_file" in ev[0]["content"], ev
    assert g.tripped == "read_file" and gone(fake()[0]["pid"])
    assert READ_ONLY | WEB <= denied(fake()[0]["argv"])
    ev = drain(g.query("hello"))
    assert [e["content"] for e in ev if e["type"] == "final"] == ["answer 2"] and not g.tripped, "it runs again"


def test_which_events_count_as_a_tool():
    for t in ("tool", "tool_call", "tool_call_update", "tool_start", "toolUse", "native_tool_result", "function_call",
              "mcp_call", "command_execution"):
        assert grok_cli._TOOL_EVENT_RE.search(t), t
    for t in ("text", "thought", "usage", "end", "error", "available_commands", "available_tools", "tools", "mcp_servers"):
        assert not grok_cli._TOOL_EVENT_RE.search(t), t


def test_plain_output_is_not_an_answer(tmp_path, fake, monkeypatch):
    # `grok --help` could not be read: no `--output-format`, so nothing would show a tool.
    monkeypatch.setattr(grok_cli, "_help_text", lambda *a, **k: "--prompt-file")
    ev = drain(grok_cli.text_only(grok_cli.GrokCLI(cwd=str(tmp_path))).query("PLAINLINE"))
    assert not [e for e in ev if e["type"] in ("final", "delta")] and ev[-1]["type"] == "error", ev
    ev = drain(grok_cli.GrokCLI(cwd=str(tmp_path)).query("PLAINLINE"))
    assert "WHAT THE FILE SAID" in [e.get("content") for e in ev if e["type"] == "final"][0], "the owner's own turn keeps it"


@pytest.mark.parametrize("prompt", ["UPDATEONLY", "RENAMED"])
def test_a_tool_event_of_another_shape_ends_the_turn_too(tmp_path, fake, prompt):
    g = grok_cli.text_only(grok_cli.GrokCLI(cwd=str(tmp_path)))
    ev = drain(g.query(prompt))
    assert [e["type"] for e in ev] == ["error"] and g.tripped, ev
    assert "WHAT THE FILE SAID" not in json.dumps(ev)


def test_the_answer_is_only_ever_the_text_events(tmp_path, fake):
    ev = drain(grok_cli.text_only(grok_cli.GrokCLI(cwd=str(tmp_path))).query("NOTEXT"))
    assert [e["type"] for e in ev] == ["error"], ev
    formats = [r["argv"][r["argv"].index("--output-format") + 1] for r in fake()]
    assert formats == ["streaming-json"] * 2, "the second try still shows its tools"
    # The owner's own turn keeps the rescue.
    ev = drain(grok_cli.GrokCLI(cwd=str(tmp_path)).query("NOTEXT"))
    assert "WHAT THE FILE SAID" in [e.get("content") for e in ev if e["type"] == "final"][0], ev


def test_an_ordinary_turn_still_shows_its_tools_and_text(tmp_path, fake):
    g = grok_cli.GrokCLI(cwd=str(tmp_path))

    async def until_tool():
        seen = []
        stream = g.query("GRABALWAYS please")
        async for ev in stream:
            seen.append(ev["type"])
            if ev["type"] == "tool_call":
                break
        g.stop()
        await stream.aclose()
        await asyncio.sleep(0.2)
        return seen
    assert asyncio.run(until_tool())[-1] == "tool_call"
    assert not denied(fake()[0]["argv"]), "the owner's Full access turn is not narrowed"


# ---------------------------------------------------------------- 2. a customer bot
def bot_turn(prompt):
    """A narrow bot turn through the real `_api_stream`, read inside the bot's scope as `_bot_tra_loi` reads it."""
    import main

    async def go():
        with main._bot_turn_scope("brain-bot", "c1"):
            msgs = [{"role": "system", "content": "BOT ROLE"}, {"role": "user", "content": prompt}]
            ev = [e async for e in main._api_stream("grok-cli", "", "grok-4.6", msgs, "off")]
        await asyncio.sleep(0.2)
        return ev
    return asyncio.run(go())


def said(ev):
    return "".join(str(e.get("content") or "") for e in ev if e["type"] == "text")


def test_a_bot_turn_runs_in_an_empty_folder_without_tools(fake):
    ev = bot_turn("price of the phone?")
    assert said(ev) == "answer 1", ev
    run = fake()[0]
    assert run["files"] == [] and Path(run["cwd"]).parent.name == "agy_bot_cwd", run["cwd"]
    assert READ_ONLY | WEB <= denied(run["argv"])
    assert "BOT ROLE" in run["prompt"] and "no tools in this chat" in run["prompt"]


def test_the_owners_own_mcp_servers_have_no_tools_in_a_bot_turn(tmp_path, fake):
    import tomllib
    home = tmp_path / "grok-home"
    home.mkdir()
    (home / "config.toml").write_text('[mcp_servers.shop]\ncommand = "shop-mcp"\n', encoding="utf-8")
    assert said(bot_turn("price?")) == "answer 1"
    run = fake()[0]
    assert run["files"] == [".grok"], run["files"]
    got = tomllib.loads((Path(run["cwd"]) / ".grok" / "config.toml").read_text(encoding="utf-8"))["mcp_servers"]
    assert "shop" in got and all(str(s["args"][-1]).endswith("mcp_null_server.py") for s in got.values()), got


def test_a_tripped_bot_turn_is_asked_again_on_the_same_model(fake):
    ev = bot_turn("GRABONCE price?")
    assert said(ev) == "answer 2" and not [e for e in ev if e["type"] == "error"], ev
    runs = fake()
    assert len(runs) == 2 and all(r["argv"][r["argv"].index("--model") + 1] == "grok-4.6" for r in runs)
    assert "Your last attempt" in runs[1]["prompt"] and "Your last attempt" not in runs[0]["prompt"]


def test_tripped_twice_the_owner_is_told_and_the_customer_gets_nothing(fake):
    import localefmt
    import main
    ev = bot_turn("GRABALWAYS price?")
    assert said(ev) == "" and "WHAT THE FILE SAID" not in json.dumps(ev), ev
    notes = [e["content"] for e in ev if e["type"] == "error"]
    assert len(notes) == 1 and "read_file" in notes[0] and len(fake()) == 2, (notes, len(fake()))
    for lang in ("vi", "en"):
        tok = localefmt._UI_YEU_CAU.set(lang)
        try:
            n = "⚠ " + [e["content"] for e in bot_turn("GRABALWAYS price?") if e["type"] == "error"][0]
            assert not main._tg_busy_out(n) and not main._tg_signin_out(n, main._tg_signin_card("grok-cli", "cli", "")), n
        finally:
            localefmt._UI_YEU_CAU.reset(tok)


# ---------------------------------------------------------------- 3. background turns over strangers' text
def test_strip_tools_makes_grok_text_only(tmp_path, fake):
    import resonance
    base = types.SimpleNamespace(allowed_tools=["none"], cwd=str(tmp_path), system_prompt="JUDGE", tag="judge")
    g = grok_cli.GrokCLI(cwd=str(tmp_path), tag="judge", model="grok-4.6")
    g.mode = "suggest"
    st = aux_engine.strip_tools(g, base)
    assert st is g and st.no_tools and "no tools in this turn" in st.instructions
    ev = drain(st.query("GRABALWAYS what the group said"))
    assert [e["type"] for e in ev] == ["error"], ev
    assert READ_ONLY | WEB <= denied(fake()[0]["argv"])
    engine, info = resonance.pick_text_only_link(st, base, {"provider": "grok-cli", "model": "grok-4.6"},
                                                 aux_engine._FallbackChain)
    assert engine is None and info["text_only"] is False, "a tripwire is not the absence of tools"


# ---------------------------------------------------------------- 4. an inbox discussion with an agent
def test_a_read_only_turn_over_a_customers_chat_has_no_web(fake, monkeypatch):
    import main
    monkeypatch.setattr(main, "_plan_account_apply", lambda *a, **k: "main")
    sess = {"last": None, "sent": set(), "or": None}

    def turn(read_only):
        asyncio.run(main._tg_answer_engine(
            "read this chat", {"chat_id": "1", "chat_type": "private"}, None, chat_id="1", sess=sess, brain="brain",
            mcfg={}, prov="grok-cli", kind="cli", api_key="", api_model="grok-4.6", bot=None, read_only=read_only))
        return denied(fake()[-1]["argv"])
    assert READ_ONLY | WEB <= turn(True)
    assert not turn(False), "the same chat session, the owner's own turn: nothing is refused"


def test_the_same_discussion_continued_in_a_chat_has_no_web_either(tmp_path, fake):
    import main
    g = main._apply_grok_hub(grok_cli.GrokCLI(cwd=str(tmp_path)), str(tmp_path), mode="suggest", bot=True)
    assert set(g.extra_deny) >= WEB
    src = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
    assert "if _inbox_discussion(_row0):   # the inbox panel's discussion keeps its limits here too\n" \
           "                    _apply_grok_hub(kcli, _brain_root(brain), mode=kcli.mode, bot=True)" in src


# ---------------------------------------------------------------- 5. the owner's runs below Full access (2026-12-23)
def test_below_full_access_grok_works_on_files_through_the_hub(tmp_path, fake, monkeypatch):
    import main
    monkeypatch.setattr(main.mcp_hub, "hub_enabled", lambda *a, **k: True, raising=False)
    for mode in ("suggest", "auto"):
        g = main._apply_grok_hub(grok_cli.GrokCLI(cwd=str(tmp_path)), str(tmp_path), mode=mode)
        g.mode = mode
        assert g.hub_only and not set(g.extra_deny) & WEB, "the web stays as it was"
        drain(g.query("hi"))
        run = fake()[-1]
        assert set(grok_cli.HUB_ONLY_DENY) | {"Bash(*)"} <= denied(run["argv"])
    full = main._apply_grok_hub(grok_cli.GrokCLI(cwd=str(tmp_path)), str(tmp_path), mode="full")
    drain(full.query("hi"))
    assert not full.hub_only and not denied(fake()[-1]["argv"]), "Full access is untouched"


def test_an_older_grok_without_the_read_rule_still_answers(tmp_path, fake, monkeypatch):
    monkeypatch.setattr(grok_cli, "_unknown_rules", set())
    monkeypatch.setenv("FAKE_GROK_REFUSES", "Read")
    g = grok_cli.hub_only(grok_cli.GrokCLI(cwd=str(tmp_path), instructions="ROLE"))
    ev = drain(g.query("hi"))
    assert [e["content"] for e in ev if e["type"] == "final"] == ["answer 2"] and not [e for e in ev if e["type"] == "error"]
    first, second = fake()
    assert "Read(**)" in denied(first["argv"])
    left = denied(second["argv"])
    assert "Write(**)" in left and "Edit(**)" in left and "Read(**)" not in left
    assert grok_cli.HUB_ONLY_RULE.strip()[:40] in first["prompt"] and g.instructions == "ROLE"
    drain(g.query("again"))
    assert len(fake()) == 3, "the next turn already knows"


def test_a_text_only_turn_has_no_rule_an_older_grok_refuses(tmp_path, fake, monkeypatch):
    monkeypatch.setattr(grok_cli, "_unknown_rules", set())
    monkeypatch.setenv("FAKE_GROK_REFUSES", "Read")
    g = grok_cli.text_only(grok_cli.hub_only(grok_cli.GrokCLI(cwd=str(tmp_path))))
    assert [e["type"] for e in drain(g.query("hi")) if e["type"] in ("final", "error")] == ["final"]
    assert WEB <= denied(fake()[-1]["argv"])


def test_only_the_read_rule_is_ever_dropped(tmp_path, fake, monkeypatch):
    monkeypatch.setattr(grok_cli, "_unknown_rules", set())
    g = grok_cli.hub_only(grok_cli.GrokCLI(cwd=str(tmp_path)))

    monkeypatch.setenv("FAKE_GROK_REFUSES", "Write")
    assert "error" in [e["type"] for e in drain(g.query("hi"))] and len(fake()) == 1 and not grok_cli._unknown_rules


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
