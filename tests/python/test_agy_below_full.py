"""A run of the owner's below Full access on Antigravity CLI works on files through the hub (2026-12-23).

    python tests/run.py agy_below_full      (no network)

`agy` has no per-tool rule. Below Full access:
- it is started without blanket approval and every permission request is refused unless it calls this turn's hub;
- its working folder is an empty scratch folder of its own, emptied before each turn and given back after it;
- this turn's hub is the only MCP server with tools, under a name that stays the same for one chat;
- a job that was given a shell, or works in another folder, keeps agy's own tools; Full access is untouched.
Driven against _fake_agy_acp.py. Not run on a real CLI.
"""
from _paths import ROOT, SERVER  # noqa: F401

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import agy_acp
import antigravity_cli as agy
import config
import warm_pool

FAKE_ACP = str(Path(__file__).with_name("_fake_agy_acp.py"))
HUB = {"serverUrl": "http://127.0.0.1:2/hub/mcp", "headers": {"Authorization": "Bearer t", "X-Javis-Mode": "auto"}}


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_AGY_DIR", str(tmp_path / "agy"))
    monkeypatch.setenv("JAVIS_WARM_BUDGET_MB", "4000")
    monkeypatch.delenv("JAVIS_AGY_MCP_HOME", raising=False)
    monkeypatch.delenv("JAVIS_AGY_ACP", raising=False)
    monkeypatch.setattr(config, "STATE_DIR", tmp_path / "state")
    home = tmp_path / "home_mcp.json"
    home.write_text(json.dumps({"mcpServers": {
        "javis": {"serverUrl": "http://127.0.0.1:1/hub/mcp", "headers": {"X-Javis-Mode": "full"}},
        "gmail": {"command": "gmail-mcp", "args": []}}}), encoding="utf-8")
    monkeypatch.setenv("JAVIS_AGY_MCP_CONFIG", str(home))
    monkeypatch.setattr(agy, "co_co", lambda *names: any(n in (agy_acp.HELP_MARK, "--input-format") for n in names))
    pool = warm_pool.Pool()
    monkeypatch.setattr(warm_pool, "POOL", pool)
    yield pool
    asyncio.run(pool.close_all())


def brain(tmp_path):
    b = tmp_path / "brain"
    (b / ".agents").mkdir(parents=True, exist_ok=True)
    (b / ".agents" / "mcp_config.json").write_text(json.dumps({"mcpServers": {"shop": {"serverUrl": "http://x/mcp"}}}),
                                                   encoding="utf-8")
    return b


def make(tmp_path, *, mode="auto", hub_only=True, cwd=None):
    b = brain(tmp_path)
    cli = agy.AntigravityCLI(cwd=str(cwd or b), tag="loop:t", instructions="ROLE", model="gemini-3.8-flash-high")
    cli.cli_path = sys.executable
    cli.mode, cli.hub_only, cli.hub_vault, cli.private_hub = mode, hub_only, str(b), True
    cli.hub_entry = HUB
    cli.stream_turns = True
    cli.acp_args = lambda: [sys.executable, "-u", FAKE_ACP]
    return cli


def turn(cli, prompt="job"):
    async def go():
        return [ev async for ev in cli.query(prompt)]
    return asyncio.run(go())


def log(tmp_path, name):
    p = tmp_path / "agy" / name
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def test_only_hub_calls_are_allowed_and_the_turn_goes_on(tmp_path):
    ev = turn(make(tmp_path), "NATIVEPERM HUBPERM HUBGENERIC")
    assert ev[-1]["type"] != "error" and any(e["type"] == "final" for e in ev), ev
    assert (tmp_path / "agy" / "permission_native.txt").read_text() == "r1"
    assert (tmp_path / "agy" / "permission_hub.txt").read_text() == "a1"
    assert (tmp_path / "agy" / "permission_generic.txt").read_text() == "a1"


def test_the_turn_is_told_the_exact_name_of_its_hub(tmp_path):
    """#2734: agy keeps old tool lists under "javis", and a model that called that name lost the whole turn."""
    cli = make(tmp_path)
    turn(cli)
    text = log(tmp_path, "received.jsonl")[-1]["text"]
    assert f'"{agy_acp.hub_alias(cli)}"' in text and "do not call it" in text


def test_a_refused_step_that_ended_the_turn_is_asked_about_once_more(tmp_path):
    """#2734, #2677: the job goes on in the same thread, told which step was refused."""
    cli = make(tmp_path)
    ev = turn(cli, "REFUSEDEND")
    first, second = log(tmp_path, "received.jsonl")
    assert first["cid"] == second["cid"] and first["pid"] == second["pid"]
    assert "javis/javis_read_file" in second["text"] and agy_acp.hub_alias(cli) in second["text"]
    assert [e for e in ev if e["type"] == "final"] and not [e for e in ev if e["type"] == "error"], ev
    usage = [e for e in ev if e["type"] == "usage"]
    assert len(usage) == 1 and usage[0]["input_tokens"] == 205 and usage[0]["output_tokens"] == 3, usage


def test_a_step_refused_again_is_named_in_the_error(tmp_path):
    ev = turn(make(tmp_path), "REFUSEDALWAYS")
    assert len(log(tmp_path, "received.jsonl")) == 2, "one follow-up, never a loop"
    assert ev[-1]["type"] == "error" and "javis/javis_read_file" in ev[-1]["content"], ev


def test_the_working_folder_is_an_empty_scratch_folder(tmp_path):
    cli = make(tmp_path)
    turn(cli)
    got = log(tmp_path, "received.jsonl")[-1]
    scratch = Path(got["cwd"])
    assert scratch.parent == (tmp_path / "state" / "agy_scratch").resolve()
    assert all(str(v).startswith(str(scratch)) for v in got["temp"].values()), got["temp"]
    assert cli.cwd == str(brain(tmp_path)) and cli.instructions == "ROLE", "the engine is left as it was"
    assert not agy._scratch_used and not scratch.exists(), "nothing is left behind"
    (scratch / ".agents").mkdir(parents=True)
    (scratch / "left.txt").write_text("x", encoding="utf-8")
    again = Path(agy.take_scratch(f"loop:t\0{brain(tmp_path)}"))
    try:
        assert again == Path(str(tmp_path / "state" / "agy_scratch" / scratch.name)) and not list(again.iterdir())
        other = agy.take_scratch(f"loop:t\0{brain(tmp_path)}")
        assert other != str(again), "two turns at once never share a folder"
        agy.free_scratch(other)
    finally:
        agy.free_scratch(str(again))


def test_the_rule_goes_with_the_message_and_the_next_full_turn_is_fresh(tmp_path, env):
    async def ask(hub_only, sid, words):
        c = make(tmp_path, mode="suggest" if hub_only else "full", hub_only=hub_only)
        c.private_hub = hub_only
        c.warm_key, c.session_id, c.resume_prompt = "chat-9", sid, words
        assert [ev async for ev in c.query("ALL " + words)][-1]["type"] != "error"
        return c.session_id

    async def chat():                    # one loop, as in the server: the process of a turn stays for the next one
        sid = await ask(False, None, "one")
        assert await ask(False, sid, "one more") == sid
        assert await ask(True, sid, "two") == sid and await ask(False, sid, "three") == sid
    asyncio.run(chat())
    one, more, two, three = log(tmp_path, "received.jsonl")
    assert more["pid"] == one["pid"]
    assert "TOOLS FOR THIS MESSAGE" in two["text"] and "two" in two["text"]
    assert "TOOLS FOR THIS MESSAGE" not in one["text"] + three["text"]
    assert three["pid"] != one["pid"], "the process of the first turn never saw the second"


def test_a_plan_turn_on_an_agy_that_cannot_hold_it_takes_the_usual_lane(monkeypatch):
    """main.py asks `can_hold` before it runs a dashboard turn below Full access here: the brain chosen always answers."""
    assert agy.can_hold()
    monkeypatch.setenv("JAVIS_AGY_ACP", "0")
    assert not agy.can_hold()
    monkeypatch.delenv("JAVIS_AGY_ACP")
    monkeypatch.setattr(agy, "co_co", lambda *names: False)
    assert not agy.can_hold()
    assert "asyncio.to_thread(antigravity_cli.can_hold)" in (Path(SERVER) / "main.py").read_text(encoding="utf-8")


def test_a_session_that_cannot_open_moves_the_owners_turn_to_the_usual_lane(tmp_path, monkeypatch):
    seen = []

    async def one_shot(self, full, _prompt, _way, result, **_k):
        seen.append((self.cwd, self.hub_only, full))
        result["text"] = "x"
        for ev in ():                    # an async generator with no event of its own: `_query` writes the answer
            yield ev
    monkeypatch.setattr(agy.AntigravityCLI, "_mot_luot", one_shot)

    def cli():
        c = make(tmp_path, mode="suggest")
        c.stream_turns = False
        c.acp_args = lambda: [sys.executable, "-u", FAKE_ACP, "NOACP"]
        return c

    def usual(c):
        c.private_hub = c.hub_only = False
    chat, job = cli(), cli()
    chat.usual_lane = usual
    assert [e["type"] for e in turn(chat, "the plan")] == ["final"]
    cwd, held, words = seen[0]
    assert cwd == str(brain(tmp_path)) and not held and "TOOLS FOR THIS MESSAGE" not in words and "the plan" in words
    ev = turn(job)
    assert [e["type"] for e in ev] == ["error"] and "(" in ev[0]["content"] and len(seen) == 1, "a job says why it stopped"
    assert not agy._scratch_used

    def no_folder(_key):
        raise OSError("busy")
    monkeypatch.setattr(agy, "take_scratch", no_folder)
    chat, job = cli(), cli()
    chat.usual_lane = usual
    assert [e["type"] for e in turn(chat, "again")] == ["final"] and not seen[1][1]
    assert [e["type"] for e in turn(job)] == ["error"] and len(seen) == 2


def test_a_job_in_a_folder_of_its_own_keeps_agys_tools(tmp_path):
    import aux_engine
    b, other = brain(tmp_path), tmp_path / "workspace"
    other.mkdir()

    def built(cwd):
        base = SimpleNamespace(cwd=str(cwd), javis_vault=str(b), tag="loop:t", system_prompt="R", allowed_tools=["Read"])
        return aux_engine._build_antigravity({"model": ""}, base, "auto", "loop:t").hub_only
    assert built(b) and not built(other)


def test_an_agy_without_acp_is_not_given_blanket_approval_either(tmp_path, monkeypatch):
    monkeypatch.setattr(agy, "co_co", lambda *names: any(n in ("--mcp-config", "--dangerously-skip-permissions") for n in names))
    seen = []

    async def one_shot(self, _full, _prompt, _way, result, **_k):
        result["text"] = "x"
        seen.append((self._build_args("job"), self.turn_cap(), self.cwd))
        yield {"type": "final", "content": "x"}
    monkeypatch.setattr(agy.AntigravityCLI, "_mot_luot", one_shot)
    held, shell = make(tmp_path), make(tmp_path, hub_only=False)
    held.mcp_config = shell.mcp_config = "/x/mcp.json"
    turn(held)
    turn(shell)
    assert "--dangerously-skip-permissions" not in seen[0][0] and "--dangerously-skip-permissions" in seen[1][0]
    assert seen[0][1] == agy.SUGGEST_MODE_CAP, "a question nobody answers does not hold the job for ever"
    assert seen[1][1] == 0.0


def test_a_chat_goes_on_in_its_thread_with_a_fresh_process(tmp_path, env):
    a = make(tmp_path)
    a.warm_key, a.tag = "chat-1", "chat:chat-1:aaaa"        # a dashboard chat: a new tag every turn
    turn(a, "first")
    b = make(tmp_path)
    b.warm_key, b.tag, b.session_id = "chat-1", "chat:chat-1:bbbb", a.session_id
    turn(b, "second")
    one, two = log(tmp_path, "received.jsonl")
    assert one["cid"] == two["cid"] == a.session_id and one["cwd"] == two["cwd"]
    assert one["pid"] != two["pid"], "the folder is emptied between turns, so no process waits in it"
    names = [next(s["name"] for s in x["mcpServers"] if s.get("type") == "http") for x in log(tmp_path, "servers.jsonl")]
    assert len(names) == 2 and names[0] == names[1], "the calls already in the thread keep their server's name"


def test_this_turns_hub_is_the_only_server_with_tools(tmp_path):
    for _ in range(2):
        turn(make(tmp_path))
    sent = [{s["name"]: s for s in x["mcpServers"]} for x in log(tmp_path, "servers.jsonl")]
    names = []
    for servers in sent:
        live = [n for n, s in servers.items() if s.get("type") == "http"]
        assert len(live) == 1 and live[0].startswith("javis_"), servers
        assert {"name": "X-Javis-Mode", "value": "auto"} in servers[live[0]]["headers"]
        assert "shop" not in servers and servers["gmail"]["args"][-1].endswith("mcp_null_server.py")
        names.append(live[0])
    assert len(set(names)) == 1, "a chat that goes on keeps the hub's name"
    a, b = make(tmp_path), make(tmp_path)
    b.tag = "chat:other"
    assert agy_acp.hub_alias(a) != agy_acp.hub_alias(b)


def test_started_without_blanket_approval(monkeypatch, tmp_path):
    monkeypatch.setattr(agy, "co_co", lambda *names: True)
    cli = agy.AntigravityCLI(cwd=str(tmp_path), tag="x")
    cli.cli_path, cli.mode, cli.hub_only = "agy", "auto", True
    assert "--dangerously-skip-permissions" not in cli.acp_args() and "--sandbox" in cli.acp_args()
    cli.mode, cli.hub_only = "full", False
    assert "--dangerously-skip-permissions" in cli.acp_args(), "Full access is untouched"


def test_who_gets_the_scratch_folder(tmp_path):
    assert make(tmp_path)._wants_scratch()
    assert not make(tmp_path, hub_only=False)._wants_scratch()
    assert not make(tmp_path, cwd=tmp_path)._wants_scratch(), "a job in a repo folder keeps that folder"
    no_hub = make(tmp_path)
    no_hub.hub_entry = None
    assert not no_hub._wants_scratch(), "with the hub off there is nothing to read the brain through"
    title = agy.AntigravityCLI(tag="title")
    title.scratch_cwd = True
    assert title._wants_scratch()


def test_background_jobs_and_chats_set_it(tmp_path, monkeypatch):
    import aux_engine
    import main
    import mcp_hub
    monkeypatch.setattr(mcp_hub, "antigravity_config_path", lambda *a, **k: None)
    monkeypatch.setattr(agy, "ghi_mcp_settings", lambda *a, **k: None)
    b = str(brain(tmp_path))

    def build(mode, allowed):
        job = SimpleNamespace(cwd=b, javis_vault=b, allowed_tools=allowed, system_prompt="x", add_dirs=())
        return aux_engine._build_antigravity({"model": ""}, job, mode, "loop:t")
    assert build("auto", ["Read", "Write"]).hub_only and build("suggest", ["Read"]).hub_only
    assert not build("auto", ["Read", "Bash"]).hub_only, "a job that was given a shell keeps it"
    assert not build("full", None).hub_only
    chat = agy.AntigravityCLI(cwd=b)
    main._apply_antigravity_hub(chat, b, mode="auto")
    assert chat.hub_only and os.path.realpath(chat.hub_vault) == os.path.realpath(b)
    main._apply_antigravity_hub(chat, b, mode="full")
    assert not chat.hub_only


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
