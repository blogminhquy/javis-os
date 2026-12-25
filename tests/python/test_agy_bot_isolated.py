"""A customer bot answers on Antigravity CLI, held to the bot's own access on that same model (issue #2314).

    python tests/run.py agy_bot_isolated      (no network)

Owner rule 2026-12-14 (docs/quy-uoc-dev.md): a permission gap in one brain is closed on that brain; the bot is never
refused nor moved to another model. `agy` loads the shared HOME MCP config on its own (the owner's hub, the owner's
servers) and keeps its own file and terminal tools, so a bot turn runs over `agy acp` with:
- the bot's own hub entry as "javis" (or a server with no tools) and an empty server over every HOME server;
- permission requests rejected unless they call "javis", `--sandbox` when listed, an empty folder with TMPDIR inside it;
- a tripwire that ends the turn on any native step, with one retry on the same model;
- no warm process, no resumed thread, no stream-json or one-shot fallback.
Driven against _fake_agy_acp.py, which follows the protocol measured on agy 1.5.15.
"""
from _paths import ROOT, SERVER  # noqa: F401

import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

import agy_acp
import antigravity_cli as agy
import warm_pool

FAKE_ACP = str(Path(__file__).with_name("_fake_agy_acp.py"))
FAKE_STREAM = str(Path(__file__).with_name("_fake_agy_stream.py"))


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_AGY_DIR", str(tmp_path / "agy"))
    monkeypatch.setenv("JAVIS_WARM_BUDGET_MB", "4000")
    monkeypatch.delenv("JAVIS_AGY_MCP_HOME", raising=False)
    monkeypatch.delenv("JAVIS_AGY_ACP", raising=False)
    # The owner's HOME config: the owner's hub at full access, and one of the owner's own servers.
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


BOT_HUB = {"serverUrl": "http://127.0.0.1:2/hub/mcp",
           "headers": {"Authorization": "Bearer t", "X-Javis-Mode": "read_docs", "X-Javis-Bot": "1"}}


def bot_cli(tmp_path, *, hub=BOT_HUB, mode="full"):
    work = tmp_path / "bot_cwd"
    work.mkdir(exist_ok=True)
    cli = agy.AntigravityCLI(cwd=str(work), tag="bot:c1", instructions="BOT ROLE", model="gemini-3.8-flash-high")
    cli.cli_path = sys.executable
    cli.mode = mode
    cli.bot_turn = True
    cli.hub_entry = hub
    # What the owner's chat would set: a bot turn must ignore all of it.
    cli.stream_turns = True
    cli.warm_key = "owner-chat"
    cli.session_id = "some-thread"
    cli.acp_args = lambda: [sys.executable, "-u", FAKE_ACP]
    cli.stream_args = lambda cid="": [sys.executable, "-u", FAKE_STREAM]
    return cli


def turn(cli, prompt="customer question"):
    async def go():
        return [ev async for ev in cli.query(prompt)]
    return asyncio.run(go())


def servers_sent(tmp_path):
    p = tmp_path / "agy" / "servers.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def received(tmp_path):
    p = tmp_path / "agy" / "received.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


# ---------------------------------------------------------------- what counts as a "javis" call
def test_hub_call_names():
    servers = ["javis_x", "gmail", "javis"]
    assert agy_acp.hub_call("mcp_javis_javis_read_file", {}, servers)
    assert agy_acp.hub_call("call_mcp_tool", {"ServerName": "javis", "ToolName": "javis_read_file"}, servers)
    assert not agy_acp.hub_call("call_mcp_tool", {"ServerName": "gmail", "ToolName": "send"}, servers)
    assert not agy_acp.hub_call("mcp_gmail_send", {}, servers)
    assert not agy_acp.hub_call("mcp_javis_x_tool", {}, servers), "a HOME server named javis_x is not the hub"
    for native in ("view_file", "run_command", "write_to_file", "read_url_content", "Read file x", "", "mcp_javis_"):
        assert not agy_acp.hub_call(native, {}, servers), native


def test_tripwire_reads_every_tool_step():
    st = agy_acp.new_state(["gmail", "javis"])
    assert agy_acp.native_step({"sessionUpdate": "agent_message_chunk"}, st) == ""
    assert agy_acp.native_step({"sessionUpdate": "tool_call", "toolCallId": "h1",
                                "name": "mcp_javis_javis_read_file"}, st) == ""
    assert "h1" in st["hub_ids"]
    assert agy_acp.native_step({"sessionUpdate": "tool_call_update", "toolCallId": "h1", "status": "completed"},
                               st) == "", "a later update of a javis step"
    assert agy_acp.native_step({"sessionUpdate": "tool_call", "toolCallId": "n1", "name": "view_file"}, st) == \
        "view_file"
    assert agy_acp.native_step({"sessionUpdate": "tool_call"}, st) == "tool", "a step with no name trips too"
    assert agy_acp.native_step({"sessionUpdate": "tool_call", "toolCallId": "g1", "name": "mcp_gmail_send"}, st) == \
        "mcp_gmail_send", "a HOME server the empty one did not cover"


def test_permission_policy_of_a_bot_turn():
    def pick(name, tid="t1", hub_ids=()):
        msg = {"jsonrpc": "2.0", "id": 7, "method": "session/request_permission", "params": {
            "toolCall": {"toolCallId": tid, "name": name, "rawInput": {}},
            "options": [{"optionId": "a1", "kind": "allow_once"}, {"optionId": "r1", "kind": "reject_once"}]}}
        return json.loads(agy_acp.answer_request(msg, agy_acp.BOT_POLICY, hub_ids, ["javis"]))["result"]["outcome"]
    assert pick("write_to_file") == {"outcome": "selected", "optionId": "r1"}
    assert pick("run_command") == {"outcome": "selected", "optionId": "r1"}
    assert pick("mcp_javis_javis_read_file") == {"outcome": "selected", "optionId": "a1"}
    assert pick("Calling a tool", tid="t9", hub_ids={"t9"}) == {"outcome": "selected", "optionId": "a1"}, \
        "a step the tripwire already let through as a javis call"
    # The owner's levels stay as they were.
    msg = {"jsonrpc": "2.0", "id": 8, "method": "session/request_permission", "params": {
        "toolCall": {"toolCallId": "t2", "name": "write_to_file"},
        "options": [{"optionId": "a1", "kind": "allow_once"}, {"optionId": "r1", "kind": "reject_once"}]}}
    assert json.loads(agy_acp.answer_request(msg, "full"))["result"]["outcome"]["optionId"] == "a1"
    assert json.loads(agy_acp.answer_request(msg, "suggest"))["result"]["outcome"]["optionId"] == "r1"


# ---------------------------------------------------------------- MCP servers of a bot session
def test_bot_servers_cover_every_home_server_and_never_the_workspace(tmp_path):
    cli = bot_cli(tmp_path)
    (Path(cli.cwd) / ".agents").mkdir()
    (Path(cli.cwd) / ".agents" / "mcp_config.json").write_text(json.dumps({"mcpServers": {
        "shop": {"serverUrl": "http://x/mcp"}}}), encoding="utf-8")
    got = {s["name"]: s for s in agy_acp.mcp_servers(cli)}
    assert set(got) == {"javis", "gmail"}, "HOME servers only, no workspace entry"
    assert got["javis"]["type"] == "http" and got["javis"]["url"] == BOT_HUB["serverUrl"]
    assert {"name": "X-Javis-Bot", "value": "1"} in got["javis"]["headers"]
    assert got["gmail"]["command"] == sys.executable and got["gmail"]["args"][-1].endswith("mcp_null_server.py")
    cli.hub_entry = None
    assert agy_acp.mcp_servers(cli)[-1]["args"][-1].endswith("mcp_null_server.py"), "no tools: an empty javis"


def test_home_servers_are_masked_even_when_javis_does_not_write_home(tmp_path, monkeypatch):
    """JAVIS_AGY_MCP_HOME=0 only stops Javis writing agy's HOME files: agy still loads them (review of #2431)."""
    home = tmp_path / "owner_home"
    (home / ".gemini" / "config").mkdir(parents=True)
    (home / ".gemini" / "config" / "mcp_config.json").write_text(json.dumps({"mcpServers": {
        "javis_os": {"serverUrl": "http://127.0.0.1:3/mcp", "headers": {"X-Javis-Mode": "full"}}}}), encoding="utf-8")
    monkeypatch.setenv("JAVIS_AGY_MCP_HOME", "0")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("USERPROFILE", raising=False)
    monkeypatch.delenv("HOMEDRIVE", raising=False)
    monkeypatch.delenv("HOMEPATH", raising=False)
    cli = bot_cli(tmp_path)
    servers = agy_acp.mcp_servers(cli)
    got = {s["name"]: s for s in servers}
    assert set(got) == {"javis", "gmail", "javis_os"}
    assert got["javis_os"]["command"] == sys.executable, "the owner's server answers with no tools"
    names = agy_acp.server_names(cli, servers)
    assert not agy_acp.hub_call("mcp_javis_os_javis_write_file", {}, names), "never taken for the bot's hub"
    st = agy_acp.new_state(names)
    assert agy_acp.native_step({"sessionUpdate": "tool_call", "toolCallId": "x1",
                                "name": "mcp_javis_os_javis_write_file"}, st) == "mcp_javis_os_javis_write_file"
    msg = {"jsonrpc": "2.0", "id": 9, "method": "session/request_permission", "params": {
        "toolCall": {"toolCallId": "x2", "name": "mcp_javis_os_javis_write_file"},
        "options": [{"optionId": "a1", "kind": "allow_once"}, {"optionId": "r1", "kind": "reject_once"}]}}
    out = json.loads(agy_acp.answer_request(msg, agy_acp.BOT_POLICY, set(), names))
    assert out["result"]["outcome"]["optionId"] == "r1"


def test_null_server_offers_no_tools():
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "x"}}]
    r = subprocess.run([sys.executable, "-I", str(agy_acp.NULL_SERVER)], input="\n".join(json.dumps(m) for m in msgs),
                       capture_output=True, text=True, timeout=20)
    out = [json.loads(x) for x in r.stdout.splitlines()]
    assert [o["id"] for o in out] == [1, 2, 3]
    assert out[0]["result"]["protocolVersion"] == "2025-06-18"
    assert out[1]["result"] == {"tools": []}
    assert out[2]["result"]["isError"] is True


def test_bot_argv_never_skips_permissions(monkeypatch):
    monkeypatch.setattr(agy, "co_co", lambda *names: True)
    cli = agy.AntigravityCLI(tag="bot:c1")
    cli.cli_path, cli.mode, cli.include_dirs = "agy", "full", ["/data/owner-brain"]
    cli.bot_turn = True
    assert cli.acp_args() == ["agy", "acp", "--sandbox"]


def test_bot_temp_env_moves_every_temp_variable_into_the_turn_folder(tmp_path):
    work = tmp_path / "w"
    work.mkdir()
    out = agy.bot_temp_env({"TMPDIR": "/tmp", "PATH": "/bin"}, str(work))
    tmp = str(work / agy.BOT_TEMP_DIR)
    assert {k: out[k] for k in ("TMPDIR", "TMP", "TEMP")} == {"TMPDIR": tmp, "TMP": tmp, "TEMP": tmp}
    assert out["PATH"] == "/bin" and (work / agy.BOT_TEMP_DIR).is_dir()


def test_only_a_bot_turn_gets_the_private_temp_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("TMPDIR", "/tmp")
    cli = agy.AntigravityCLI(cwd=str(tmp_path), tag="owner")
    assert cli.engine_env().get("TMPDIR") == "/tmp", "the owner's own chat keeps the machine's temp folder"
    cli.bot_turn = True
    assert cli.engine_env()["TMPDIR"] == str(tmp_path / agy.BOT_TEMP_DIR)


# ---------------------------------------------------------------- whole turns against the fake agy
def test_bot_turn_runs_isolated_on_a_new_session(tmp_path, env):
    pool = env
    cli = bot_cli(tmp_path)
    ev = turn(cli)
    assert [e["content"] for e in ev if e["type"] == "final"] == ["answer 1"]
    sent = servers_sent(tmp_path)
    assert [s["method"] for s in sent] == ["session/new"], "never resumes a thread"
    names = {s["name"]: s for s in sent[0]["mcpServers"]}
    assert names["javis"]["command"] == sys.executable, "HOME javis must be masked"
    alias, = [n for n in names if n.startswith("javis_")]
    assert names[alias]["url"] == BOT_HUB["serverUrl"], "the bot's hub, not the owner's from HOME"
    assert any(h["name"] == "X-Javis-Turn" for h in names[alias]["headers"]), "the hub knows the turn"
    assert names["gmail"]["command"] == sys.executable
    assert pool.peek("owner-chat") is None, "no warm process kept for a customer"
    assert not cli.resumable and cli.bot_tripped == ""
    assert received(tmp_path)[0]["text"].startswith("BOT ROLE"), "the whole context goes in every time"
    tmp = str(Path(cli.cwd) / agy.BOT_TEMP_DIR)
    assert received(tmp_path)[0]["temp"] == {"TMPDIR": tmp, "TMP": tmp, "TEMP": tmp}, \
        "agy's free temp folder is inside the turn's own empty folder (D9)"


def test_alias_is_session_bound(tmp_path):
    cli = bot_cli(tmp_path)
    no_tools = bot_cli(tmp_path, hub=None)
    turn(no_tools, "MCPCALL")
    assert no_tools.bot_tripped == "call_mcp_tool"
    turn(cli, "FOREIGNHUB")
    assert cli.bot_tripped == "call_mcp_tool"
    turn(cli, "MCPACP MCPCALL")
    assert not cli.bot_tripped
    aliases = [s["name"] for req in servers_sent(tmp_path) for s in req["mcpServers"] if s.get("type") == "http"]
    assert len(set(aliases)) == 2


def test_native_step_ends_the_turn_before_its_output_reaches_the_answer(tmp_path):
    cli = bot_cli(tmp_path)
    t0 = time.monotonic()
    ev = turn(cli, "NATIVESTEP what is in the file")
    assert cli.bot_tripped == "view_file"
    assert "OWNER SECRET" not in json.dumps(ev, ensure_ascii=False)
    assert not [e for e in ev if e["type"] in ("final", "delta")]
    assert time.monotonic() - t0 < 4.5, "the process is stopped, not waited for"


def test_a_read_in_the_empty_folder_does_not_end_the_turn(tmp_path):
    """2026-12-25: a role that says "read reports/state.json" made the model call read_file, and the customer got
    nothing. Nothing is in that folder, so the read brings nothing back and the turn goes on."""
    cli = bot_cli(tmp_path)
    ev = turn(cli, "EMPTYREAD where is my order")
    assert cli.bot_tripped == ""
    assert [e["content"] for e in ev if e["type"] == "final"] == ["answer 1"]
    assert not [e for e in ev if e["type"] in ("tool_call", "tool_result")], "not one of the bot's steps"


def test_only_a_read_of_nothing_in_the_folder_passes(tmp_path):
    folder = tmp_path / "w"
    (folder / agy.BOT_TEMP_DIR).mkdir(parents=True)
    (folder / "there.txt").write_text("x", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("x", encoding="utf-8")

    def ok(args, name="read_file", st=None, tid="n1"):
        st = st if st is not None else agy_acp.new_state(["javis"])
        return agy_acp.harmless_read({"sessionUpdate": "tool_call", "toolCallId": tid, "name": name, "rawInput": args},
                                  st, str(folder))
    assert ok({"Path": str(folder / "reports" / "state.json")})
    assert ok({"AbsolutePath": "reports/state.json", "StartLine": 1, "toolSummary": "Read it"}, "view_file")
    assert ok({"DirectoryPath": str(folder)}, "list_dir")
    for bad in ({}, {"Path": ""}, {"Path": str(tmp_path / "secret.txt")}, {"Path": str(tmp_path / "none.txt")},
                {"Path": "../secret.txt"}, {"Path": "~/.env"}, {"Path": "$HOME/.env"}, {"Path": "there.txt"},
                {"Path": f"{agy.BOT_TEMP_DIR}/x"}, {"Path": "a", "AbsolutePath": "b"}, {"Path": "a", "Url": "http://x"},
                {"Path": ["a"]}):
        assert not ok(bad), bad
    for name in ("write_to_file", "run_command", "grep_search", "read_url_content", "mcp_gmail_read_file"):
        assert not ok({"Path": "a"}, name), name
    assert not ok({"Path": "a"}, tid=""), "a step that cannot be followed"
    # The same step is judged again when a later notice changes its path.
    st = agy_acp.new_state(["javis"])
    assert ok({"Path": "a"}, st=st)
    assert agy_acp.harmless_read({"sessionUpdate": "tool_call_update", "toolCallId": "n1", "status": "completed"}, st,
                              str(folder))
    assert not ok({"Path": str(tmp_path / "secret.txt")}, st=st)
    for i in range(agy_acp.HARMLESS_READS_MAX - 1):
        assert ok({"Path": "a"}, st=st, tid=f"m{i}")
    assert not ok({"Path": "a"}, st=st, tid="last"), "no endless reading"


def test_the_saved_tool_descriptions_of_this_hub_may_be_opened(tmp_path):
    """Issue #2734: agy saves each server's tools under mcp/<name>/ and the model opens them before a call."""
    folder = tmp_path / "w"
    folder.mkdir()
    cli = bot_cli(tmp_path)
    cli.agy_home = str(tmp_path / "home")
    root = tmp_path / "home" / ".gemini" / "antigravity-cli" / "mcp"
    for name in ("javis_ab12cd34", "javis_other", "javis"):
        (root / name).mkdir(parents=True)
        (root / name / "javis_read_file.json").write_text("{}", encoding="utf-8")
    notes = agy_acp.tool_note_folder(cli, "javis_ab12cd34")
    assert notes == root / "javis_ab12cd34"
    assert agy_acp.tool_note_folder(cli, "javis") is None and agy_acp.tool_note_folder(cli, "") is None

    def ok(path, name="read_file"):
        return agy_acp.harmless_read({"sessionUpdate": "tool_call", "toolCallId": "n1", "name": name,
                                      "rawInput": {"Path": str(path)}}, agy_acp.new_state(["javis"]), str(folder), notes)
    assert ok(notes / "javis_read_file.json") and ok(notes, "list_dir")
    for bad in (root, root / "javis" / "javis_read_file.json", root / "javis_other" / "javis_read_file.json",
                root.parent / "mcp_config.json", notes / "key.env"):
        assert not ok(bad), bad
    assert not ok(notes / "x.json", "write_to_file")
    try:
        (notes / "link.json").symlink_to(root.parent / "mcp_config.json")
    except OSError:
        return
    assert not ok(notes / "link.json"), "a link out of the folder"


def test_a_symlink_out_of_the_folder_is_not_empty(tmp_path):
    folder = tmp_path / "w"
    folder.mkdir()
    try:
        (folder / "out").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip("no symlinks here")
    up = {"sessionUpdate": "tool_call", "toolCallId": "n1", "name": "read_file", "rawInput": {"Path": "out/none.txt"}}
    assert not agy_acp.harmless_read(up, agy_acp.new_state(["javis"]), str(folder))


def test_permission_requests_in_a_bot_turn(tmp_path):
    turn(bot_cli(tmp_path), "NATIVEPERM HUBPERM")
    assert (tmp_path / "agy" / "permission_native.txt").read_text() == "r1", "agy's own write is rejected"
    assert (tmp_path / "agy" / "permission_hub.txt").read_text() == "a1", "a javis call is allowed"


def test_hub_steps_do_not_trip(tmp_path):
    cli = bot_cli(tmp_path)
    ev = turn(cli, "MCPACP MCPCALL")
    assert cli.bot_tripped == ""
    assert [e["name"] for e in ev if e["type"] == "tool_call"] == ["javis_connections", "javis_connections"]
    assert [e["content"] for e in ev if e["type"] == "final"] == ["answer 1"]


def test_generic_permission_title_of_a_hub_step_is_allowed(tmp_path):
    for granted in (False, True):
        (tmp_path / "agy" / "permission_generic.txt").unlink(missing_ok=True)
        cli = bot_cli(tmp_path)
        cli.bot_native_ok = granted
        turn(cli, "HUBGENERIC")
        assert (tmp_path / "agy" / "permission_generic.txt").read_text() == "a1", \
            f"granted={granted}: the javis step's request is allowed by its id"


def test_granted_turn_runs_its_own_steps_and_still_refuses_permissions(tmp_path):
    """D8 (engine_grants.py): an account given Antigravity's own tools has no tripwire; its permission requests are
    still refused, so nothing outside its folder and no command is reached."""
    cli = bot_cli(tmp_path)
    cli.bot_native_ok = True
    ev = turn(cli, "NATIVESTEP NATIVEPERM HUBPERM")
    assert cli.bot_tripped == ""
    assert [e["content"] for e in ev if e["type"] == "final"], "the turn answers"
    assert (tmp_path / "agy" / "permission_native.txt").read_text() == "r1", "agy's own write is still rejected"
    assert (tmp_path / "agy" / "permission_hub.txt").read_text() == "a1"
    held = bot_cli(tmp_path)
    turn(held, "NATIVESTEP")
    assert held.bot_tripped == "view_file", "without the grant the tripwire still stops it"


def test_no_fallback_way_for_a_bot(tmp_path, monkeypatch):
    monkeypatch.setattr(agy, "co_co", lambda *names: "--input-format" in names)   # agy without `acp`
    cli = bot_cli(tmp_path)
    ev = turn(cli)
    assert not received(tmp_path) and not servers_sent(tmp_path), "nothing started"
    errs = [e["content"] for e in ev if e["type"] == "error"]
    assert len(errs) == 1 and "agy acp" in errs[0]
    # Even with the owner's ACP switch off, a bot turn takes no other way.
    monkeypatch.setattr(agy, "co_co", lambda *names: any(n in (agy_acp.HELP_MARK, "--input-format") for n in names))
    monkeypatch.setenv("JAVIS_AGY_ACP", "0")
    ev = turn(bot_cli(tmp_path))
    assert [e["content"] for e in ev if e["type"] == "final"] == ["answer 1"]
    assert servers_sent(tmp_path)[-1]["method"] == "session/new"


def test_a_failed_start_is_reported_not_rerouted(tmp_path):
    cli = bot_cli(tmp_path)
    cli.acp_args = lambda: [sys.executable, "-u", FAKE_ACP, "NOACP"]
    ev = turn(cli)
    errs = [e["content"] for e in ev if e["type"] == "error"]
    assert len(errs) == 1 and ("bot" in errs[0])
    assert not received(tmp_path)


# ---------------------------------------------------------------- main: the bot's stream
@pytest.fixture
def main_mod(monkeypatch):
    import main
    monkeypatch.setattr(agy, "find_antigravity_cli", lambda: sys.executable)
    monkeypatch.setattr(agy.AntigravityCLI, "acp_args", lambda self: [sys.executable, "-u", FAKE_ACP])
    return main


def _stream(main, prompt, **kw):
    async def go():
        msgs = [{"role": "system", "content": "BOT ROLE"}, {"role": "user", "content": prompt}]
        return [ev async for ev in main._antigravity_bot_stream("gemini-3.8-flash-high", msgs, "off", **kw)]
    return asyncio.run(go())


def test_main_retries_once_on_the_same_model_after_a_trip(tmp_path, main_mod):
    ev = _stream(main_mod, "NATIVEONCE price of the phone")
    text = "".join(e["content"] for e in ev if e["type"] == "text")
    assert text == "answer 1", text
    assert "OWNER SECRET" not in json.dumps(ev, ensure_ascii=False)
    sent = received(tmp_path)
    assert len(sent) == 2 and {s["model"] for s in sent} == {"gemini-3.8-flash-high"}, "same model both times"
    assert "TOOLS IN THIS CHAT" in sent[0]["text"] and "previous attempt" in sent[1]["text"]
    assert "You have no tools in this chat." in sent[0]["text"]


def test_the_second_try_names_the_javis_file_tool_last(tmp_path, main_mod, monkeypatch):
    monkeypatch.setattr(main_mod, "_agy_bot_hub_entry", lambda *args, **kwargs: BOT_HUB)
    for level, tool in (("auto", "javis_read_file"), ("read_docs", "javis_docs_read")):
        (tmp_path / "agy" / "native_once").unlink(missing_ok=True)
        _stream(main_mod, "NATIVEONCE price of the phone", muc_quyen=level)
        first, second = [r["text"] for r in received(tmp_path)[-2:]]
        assert f"its {tool} tool" in first and "System note" not in first
        tail = second[second.index("System note"):]
        assert "view_file" in tail and tool in tail, "after the customer's message, where a long role cannot bury it"
        ev = _stream(main_mod, "NATIVESTEP price of the phone", muc_quyen=level)
        err, = [e["content"] for e in ev if e["type"] == "error"]
        assert main_mod._agy_bot_tripped(err) and tool in err


def test_main_tells_the_owner_after_two_trips(tmp_path, main_mod):
    ev = _stream(main_mod, "NATIVESTEP price of the phone")
    assert not [e for e in ev if e["type"] == "text"]
    errs = [e["content"] for e in ev if e["type"] == "error"]
    assert len(errs) == 1 and "view_file" in errs[0]
    assert len(received(tmp_path)) == 2


def test_no_retry_once_a_hub_tool_ran(tmp_path, main_mod, monkeypatch):
    """Asking again after a hub tool ran would run it twice (review of #2431)."""
    monkeypatch.setattr(main_mod, "_agy_bot_hub_entry", lambda *args, **kwargs: BOT_HUB)
    ev = _stream(main_mod, "MCPCALL NATIVEONCE note the order", muc_quyen="read_docs")
    assert len(received(tmp_path)) == 1, "no second try"
    assert len([e for e in ev if e["type"] == "tool_call"]) == 1
    assert not [e for e in ev if e["type"] == "text"]
    errs = [e["content"] for e in ev if e["type"] == "error"]
    assert len(errs) == 1 and main_mod._agy_bot_tripped(errs[0]) and "view_file" in errs[0]


def test_a_tripped_tool_turn_is_not_rerun_without_tools(main_mod, monkeypatch):
    """The tool-free fallback of `_bot_tra_loi_co_tool` would only trip again, and its warning would send the owner
    to another model (review of #2431)."""
    main = main_mod
    calls = []

    async def discover(*a, **k):
        return [{"name": "javis_read_file"}], {}
    monkeypatch.setattr(main.mcp_hub, "discover_all", discover)

    def tool_stream(*a, **k):
        calls.append("tool")

        async def g():
            yield {"type": "error", "content": main._agy_bot_tripped_notice("view_file")}
        return g()
    monkeypatch.setattr(main, "_bot_stream_co_tool", tool_stream)

    def plain(*a, **k):
        calls.append("plain")
        raise AssertionError("no tool-free rerun after a trip")
    monkeypatch.setattr(main, "_api_stream", plain)

    async def progress(_):
        return None

    async def go():
        with main._bot_turn_scope("brain-bot", "c1"):
            return await main._bot_tra_loi_co_tool(
                "giá bao nhiêu", sess={}, sysprompt="BOT ROLE", prov="antigravity-cli", api_key="",
                api_model="gemini-3.8-flash-high", reasoning="off", progress=progress, runtime_trace=None,
                brain="brain-bot", chat_id="c1", muc_quyen="auto")
    out = asyncio.run(go())
    assert calls == ["tool"]
    assert isinstance(out, str) and main._agy_bot_tripped(out), out
    assert "Models" not in out


def test_tripped_notice_is_not_a_quota_busy_or_signin_error(main_mod):
    import aux_engine
    import localefmt
    main = main_mod
    for lang in ("vi", "en"):
        tok = localefmt._UI_YEU_CAU.set(lang)
        try:
            for twice in (True, False):
                n = "⚠ " + main._agy_bot_tripped_notice("view_file", twice)
                assert main._agy_bot_tripped(n), n
                assert not aux_engine.cooldown_for(n), n
                assert not main._tg_busy_out(n), n
                assert not main._tg_signin_out(n, main._tg_signin_card("antigravity-cli", "cli", "")), n
        finally:
            localefmt._UI_YEU_CAU.reset(tok)


def test_every_plain_call_of_a_bot_turn_goes_isolated(main_mod, monkeypatch):
    main = main_mod
    monkeypatch.setattr(main, "_antigravity_bot_stream", lambda *a, **k: ("bot", k))
    monkeypatch.setattr(main, "_antigravity_sub_stream", lambda *a, **k: ("owner", k))
    assert main._api_stream_goc("antigravity-cli", "", "m", [], "off")[0] == "owner"
    with main._bot_turn_scope("brain-bot", "c1"):
        got = main._api_stream_goc("antigravity-cli", "", "m", [], "off")
    assert got == ("bot", {"brain": "brain-bot", "tag": "bot:c1"}), "no muc_quyen: no tools on the plain path"
    assert main._api_stream_goc("antigravity-cli", "", "m", [], "off")[0] == "owner", "the scope ends with the turn"


def test_a_bot_turn_on_grok_never_takes_the_owners_path(main_mod, monkeypatch):
    main = main_mod
    monkeypatch.setattr(main, "_grok_bot_stream", lambda *a, **k: ("bot", k))
    monkeypatch.setattr(main, "_grok_sub_stream", lambda *a, **k: ("owner", k))
    assert main._api_stream_goc("grok-cli", "", "m", [], "off")[0] == "owner"
    with main._bot_turn_scope("brain-bot", "c1"):
        got = main._api_stream_goc("grok-cli", "", "m", [], "off")
    assert got == ("bot", {"tag": "bot:c1"})
    assert main._api_stream_goc("grok-cli", "", "m", [], "off")[0] == "owner", "the scope ends with the turn"


def test_bot_with_tools_gets_its_own_hub_entry(main_mod, monkeypatch, tmp_path):
    main = main_mod
    monkeypatch.setattr(main, "_brain_root", lambda b: str(tmp_path / "brains" / str(b)))
    monkeypatch.setattr(main, "_hub_enabled", lambda: True)
    e = main._agy_bot_hub_entry("brain-bot", "auto")
    h = e["headers"]
    assert h["X-Javis-Mode"] == "auto" and h["X-Javis-Bot"] == "1" and h["X-Javis-Vault"]
    assert "X-Javis-Engine" not in h, "no hints about the owner's own servers"
    assert main._agy_bot_hub_entry("brain-bot", None) is None
    assert main._agy_bot_hub_entry("brain-bot", "full-ish") is None, "only the declared levels open tools"
    assert main._agy_bot_hub_entry(None, "auto") is None
    monkeypatch.setattr(main, "_hub_enabled", lambda: False)
    assert main._agy_bot_hub_entry("brain-bot", "auto") is None

    seen = {}

    async def fake(model, messages, reasoning="off", **kw):
        seen.update(kw)
        yield {"type": "text", "content": "ok"}
    monkeypatch.setattr(main, "_antigravity_bot_stream", fake)

    async def go():
        s = main._bot_stream_co_tool("antigravity-cli", "", "m", [{"role": "user", "content": "x"}], "off",
                                     [{"name": "javis_read_file"}], {}, brain="brain-bot", tag_bot="bot:c1",
                                     muc_quyen="read_docs")
        return [ev async for ev in s]
    assert [e["content"] for e in asyncio.run(go()) if e["type"] == "text"] == ["ok"]
    assert seen == {"brain": "brain-bot", "tag": "bot:c1", "muc_quyen": "read_docs"}


def test_main_source_keeps_no_refusal_or_reroute():
    src = (SERVER / "main.py").read_text(encoding="utf-8")
    assert "BOT_UNSAFE_CLI" not in src and '"unsupported"' not in src
    body = src[src.index("async def _bot_tra_loi_co_tool("):src.index("def _agent_turn_pick(")]
    assert 'cli_khong_tool = prov == "grok-cli"' in body, "Antigravity bots get their hub tools"
    disp = src[src.index("elif _muc in chatbot_store.MUC_CO_TOOL:"):]
    disp = disp[:disp.index("# ===== Hệ Tiết kiệm")]
    assert disp.count("with _bot_turn_scope(brain, chat_id):") == 2


# ---------------------------------------------------------------- the one-shot path's empty turn (owner chats)
def _empty_turn(co_tool):
    cli = agy.AntigravityCLI(tag="test")
    cli.cli_path = sys.executable
    cli._chon_duong = lambda full: "argv"

    async def _mot_luot(full, prompt, duong, ket, giu_loi=False):
        ket.update({"text": "", "co_tool": co_tool, "loi": False, "cac_loi": []})
        if False:
            yield {}
    cli._mot_luot = _mot_luot

    async def go():
        return [ev async for ev in cli.query("hi")]
    evs = asyncio.run(go())
    return " ".join(str(e.get("content")) for e in evs if e.get("type") == "error")


def test_empty_turn_after_tool_steps_names_the_cause():
    msg = _empty_turn(True)
    assert "công cụ" in msg or "tools" in msg, msg
    assert "--version" not in msg and "nâng cấp" not in msg and "upgrad" not in msg.lower(), msg
    assert "model khác" not in msg and "another model" not in msg, "never sends the owner to another model"
    msg = _empty_turn(False)
    assert "nâng cấp" in msg or "upgrad" in msg.lower(), msg


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
