"""A file the owner sent into a chat stays readable on a run below Full access (2026-12-23).

    python tests/run.py owner_upload_below_full      (no network)

Such a run reads files through the hub (Grok Build, Antigravity) or through Claude Code's own tools held to the brains.
An upload lies outside every brain and is named by its full path. Contract: the owner's chat and jobs open it on both
ways, a customer bot, another account, the Javis Gate and a turn that has ended do not, and the owner's part never
includes the part of another account. The read-only check of a Full-access job reads where that job may write.
"""
from _paths import ROOT, SERVER  # noqa: F401

import asyncio
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

_TMP = Path(tempfile.mkdtemp(prefix="javis-upload-")).resolve()
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_TMP / "brains")
os.environ["JAVIS_SESSIONS_DB"] = str(_TMP / "conversations.db")
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)

import pytest
from starlette.requests import Request

import aux_engine
import claude_write_scope_hook as scope
import grok_cli
import main
import mcp_hub
import scout
import turn_context

# Run as a script this file is loaded twice, the server only once: the folders are the ones the server really has.
_TMP = Path(mcp_hub.STATE_DIR).resolve().parent
BRAIN = _TMP / "brains" / "Brain Default"
STAGED = _TMP / "state" / ".staging" / "bao-gia.txt"
THEIRS = _TMP / "state" / ".staging" / "accounts" / "lan" / "rieng.txt"
BRAIN.mkdir(parents=True, exist_ok=True)
THEIRS.parent.mkdir(parents=True, exist_ok=True)
STAGED.write_text("GIA 42", encoding="utf-8")
THEIRS.write_text("CUA LAN", encoding="utf-8")


def read(path, *, headers=None, turn=None, gate=None):
    """javis_read_file over the hub's HTTP door, as an engine's child process calls it."""
    async def go():
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "javis_read_file", "arguments": {"path": str(path)}}}).encode()
        sent = {"authorization": f"Bearer {mcp_hub.hub_token()}", "x-javis-mode": "suggest",
                "x-javis-vault": mcp_hub.vault_header_value(str(BRAIN)), **(headers or {})}

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}
        req = Request({"type": "http", "method": "POST", "path": "/hub/mcp", "query_string": b"",
                       "client": ("127.0.0.1", 1), "headers": [(k.encode(), v.encode()) for k, v in sent.items()]}, receive)
        if gate:
            return await mcp_hub.tra_loi_jsonrpc(req, "suggest", raw_vault=sent["x-javis-vault"], gate=gate)
        return await mcp_hub.handle_http(req)
    tok = None
    if turn is not None:
        tok = turn_context.bind(turn)
        headers = {**(headers or {}), turn_context.HEADER.lower(): turn_context.issue_key()}
    try:
        return json.loads(asyncio.run(go()).body)["result"]["content"][0]["text"]
    finally:
        if tok is not None:
            turn_context.reset(tok)


BOT = {"x-javis-bot": "1"}


@pytest.mark.parametrize("name,kw", [
    ("an engine that carries no turn", {}),
    ("the owner's chat", {"turn": turn_context.make("dashboard", la_chu=True)}),
    ("a job of the owner's", {"turn": turn_context.make("kanban", job="kanban:1")}),
    ("the owner's discussion in the inbox", {"headers": {**BOT, mcp_hub.DISCUSSION_HEADER.lower(): "1"}}),
])
def test_the_owners_side_opens_an_upload(name, kw):
    assert "GIA 42" in read(STAGED, **kw), name
    assert "CUA LAN" not in read(THEIRS, **kw), name
    assert "GIA 42" not in read("bao-gia.txt", **kw), "only by its full path"
    assert "GIA 42" not in read("/srv/exports/bao-gia.txt", **kw), "a file of the same name elsewhere is another file"


@pytest.mark.parametrize("name,kw", [
    ("a customer bot", {"headers": BOT}),
    ("a customer bot's turn", {"headers": BOT, "turn": turn_context.make("zalo", sender_id="k1")}),
    ("a turn that answers someone else", {"turn": turn_context.make("telegram", sender_id="k1")}),
    ("a turn that has ended", {"headers": {turn_context.HEADER.lower(): "khong-con"}}),
    ("an AI outside, through the Gate", {"gate": {"source": "x"}}),
])
def test_nobody_else_does(name, kw):
    assert "GIA 42" not in read(STAGED, **kw), name


def engine(**kw):
    return SimpleNamespace(**{"allowed_tools": ["Read", "Glob"], "javis_mode": "suggest", "javis_vault": str(BRAIN),
                              "cwd": str(BRAIN), "tag": "loop:t", "team_gate": "", **kw})


def hook(eng, tool, **args):
    out = asyncio.run(scope.make_hook(eng)({"tool_name": tool, "tool_input": args}, "1", None))
    return "refused" if out else "ok"


@pytest.fixture
def temp_elsewhere(monkeypatch):
    """The temp folder is open to such a run, and everything here lies in it: put it somewhere else."""
    monkeypatch.setattr(scope.tempfile, "gettempdir", lambda: str(_TMP / "tmp"))


def test_claude_codes_own_read(temp_elsewhere):
    assert hook(engine(), "Read", file_path=str(STAGED)) == "ok"
    assert hook(engine(), "Read", file_path=str(THEIRS)) == "refused"
    assert hook(engine(), "Glob", path=str(STAGED.parent), pattern="*") == "refused"
    assert hook(engine(), "Read", file_path=str(ROOT / "VERSION")) == "refused"


def test_the_check_of_a_full_access_job_reads_where_the_job_wrote(temp_elsewhere):
    free = engine(javis_reads_free=True)
    assert hook(free, "Read", file_path=str(ROOT / "VERSION")) == "ok"
    assert hook(free, "Write", file_path=str(ROOT / "x.md")) == "refused"
    assert aux_engine._reads_free(free) and aux_engine._reads_free(engine(allowed_tools=["Bash"]))
    assert not aux_engine._reads_free(engine())


def test_who_gets_that_mark():
    import inspect
    import self_improve
    import tasks
    assert 'for_verify and mode == "full"' in inspect.getsource(self_improve)
    assert 'tag_suffix == "acceptance" and str(task.get("execution_mode") or "") == "full"' in inspect.getsource(tasks)

    seen = []

    async def runner(root, prompt, tag, wall):
        seen.append(scout.FROM_FULL.get())
        return {"text": "x"}
    old = scout._runner
    scout._runner = runner
    try:
        for mode in ("full", "auto", "suggest"):
            _spec, entry = scout.build(str(BRAIN), mode)
            asyncio.run(entry["call"]({"task": "read the revenue of the last twelve months, by channel"}))
    finally:
        scout._runner = old
    assert seen == [True, False, False] and scout.FROM_FULL.get() is False


def test_a_chat_that_works_in_a_repo_keeps_groks_own_file_tools(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "_hub_enabled", lambda: True)
    monkeypatch.setattr(grok_cli, "ghi_mcp_settings", lambda *a, **k: None)
    here, repo = grok_cli.GrokCLI(cwd=str(BRAIN), tag="t"), grok_cli.GrokCLI(cwd=str(tmp_path), tag="t")
    main._apply_grok_hub(here, str(BRAIN), mode="suggest")
    main._apply_grok_hub(repo, str(BRAIN), mode="suggest")
    assert here.hub_only and not repo.hub_only


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
