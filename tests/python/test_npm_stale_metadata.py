"""A connector whose npm cache holds an old package list recovers on its own (issue #2273).

    python tests/run.py npm_stale_metadata      (no network; a fake MCP server stands in for npx)

Field report on 0.712.6: every zalo_* tool failed with "ETARGET No matching version found for zca-js@^2.4.0". The
Zalo connector runs `npx -y --prefer-offline <javis-zalo tarball> mcp start` with HOME set to its own connector home,
whose npm cache still held the zca-js package list from before 2.4.0. `--prefer-offline` trusts that list however
old, so npm failed on every start and Check only respawned the same command. The fix: a start that fails that way
makes the next one run with `--prefer-online` (which refreshes the cached list), and the Zalo CLI path retries once.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import sys
import tempfile
from pathlib import Path

import connect_health
import mcp_client
import npx_cache
import zalo_cli

ETARGET = ("npm error code ETARGET\n"
           "npm error notarget No matching version found for zca-js@^2.4.0.\n"
           "npm error notarget In most cases you or one of your dependencies are requesting\n")

# Fails like npm does under --prefer-offline with a stale cache; answers the MCP handshake under --prefer-online.
FAKE = r'''
import json, sys
if "--prefer-online" not in sys.argv:
    sys.stderr.write(%r)
    sys.exit(1)
for raw in sys.stdin:
    msg = json.loads(raw)
    if msg.get("method") == "initialize":
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": {"capabilities": {}}}), flush=True)
    elif msg.get("method") == "tools/list":
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": {"tools": [{"name": "zalo_ping"}]}}),
              flush=True)
''' % ETARGET


def test_detects_npm_stale_metadata_only():
    assert npx_cache.stale_metadata(ETARGET)
    assert npx_cache.stale_metadata("npm ERR! code ETARGET")
    assert not npx_cache.stale_metadata("Error: Cannot find module 'ajv'")
    assert not npx_cache.stale_metadata("")
    assert not npx_cache.stale_metadata("TypeError: x is undefined\n    at deleteTarget (msg.js:12)"), \
        "a word that only contains 'etarget' must not rerun a CLI send"


def test_online_args_swaps_only_prefer_offline():
    args = ["-y", "--prefer-offline", "https://x/v1.16.0.tar.gz", "mcp", "start"]
    assert npx_cache.online_args(args) == ["-y", "--prefer-online", "https://x/v1.16.0.tar.gz", "mcp", "start"]
    assert npx_cache.online_args(["-y", "pkg"]) == ["-y", "pkg"]


def test_a_failed_start_on_stale_metadata_makes_the_next_one_online():
    script = Path(tempfile.mkdtemp(prefix="javis-npm-stale-")) / "fake_npx.py"
    script.write_text(FAKE, encoding="utf-8")
    args = [str(script), "-y", "--prefer-offline", "pkg", "mcp", "start"]
    key = "zalo-test-2273"
    npx_cache.online_done(key)

    async def go():
        first = mcp_client.McpStdioSession(sys.executable, args, key=key)
        try:
            await first.ensure_init()
            raise AssertionError("the stale start must fail")
        except AssertionError:
            raise
        except Exception:
            pass
        finally:
            await first.close()
        assert npx_cache.online_pending(key), "the failure is remembered for the next start, not on the session"
        # The pool replaces a session whose handshake failed: the new object still starts online.
        second = mcp_client.McpStdioSession(sys.executable, args, key=key)
        try:
            assert "--prefer-online" in second._argv()
            tools = await second.list_tools()
            assert [t["name"] for t in tools] == ["zalo_ping"]
        finally:
            await second.close()
        assert not npx_cache.online_pending(key), "once through, later starts go back to --prefer-offline"
        third = mcp_client.McpStdioSession(sys.executable, args, key=key)
        assert "--prefer-offline" in third._argv() and "--prefer-online" not in third._argv()

    asyncio.run(go())


def test_check_names_the_stale_cache_for_an_npx_connector():
    conn = {"command": "npx", "args": ["-y", "--prefer-offline", "https://x/v1.16.0.tar.gz", "mcp", "start"]}
    kind, msg = connect_health.classify_error("RuntimeError: process đóng stdout (" + ETARGET + ")", conn)
    assert kind == "install" and "npm" in msg
    kind, _ = connect_health.classify_error(ETARGET, {"command": "uvx", "args": ["x"]})
    assert kind != "install", "only an npx connection can be repaired this way"
    _kind, msg = connect_health.classify_error(ETARGET, {"command": "npx", "args": ["-y", "some-mcp@9.9.9"]})
    assert "danh sách phiên bản cũ" not in msg, \
        "without --prefer-offline a fresh start changes nothing: the version is really missing"


def test_zalo_cli_retries_once_online(monkeypatch):
    calls = []

    async def fake_run(argv, home, timeout=0):
        calls.append(list(argv))
        if "--prefer-online" in argv:
            return 0, '{"ok": true}', ""
        return 1, "", ETARGET

    monkeypatch.setattr(zalo_cli, "direct_command", lambda: None)
    monkeypatch.setattr(zalo_cli, "start_install", lambda: None)
    monkeypatch.setattr(zalo_cli, "npx_command", lambda: ["npx"])
    monkeypatch.setattr(zalo_cli, "run", fake_run)
    ok, data, err = asyncio.run(zalo_cli.run_cli({"home": "/h"}, ["msg", "send"], ["T1", "hi"]))
    assert ok and data == {"ok": True}, err
    assert len(calls) == 2 and "--prefer-offline" in calls[0] and "--prefer-online" in calls[1]


def test_zalo_cli_does_not_retry_other_failures(monkeypatch):
    calls = []

    async def fake_run(argv, home, timeout=0):
        calls.append(list(argv))
        return 1, "", "Error: Cannot find module 'zca-js'"

    monkeypatch.setattr(zalo_cli, "direct_command", lambda: None)
    monkeypatch.setattr(zalo_cli, "start_install", lambda: None)
    monkeypatch.setattr(zalo_cli, "npx_command", lambda: ["npx"])
    monkeypatch.setattr(zalo_cli, "run", fake_run)
    ok, _, _ = asyncio.run(zalo_cli.run_cli({"home": "/h"}, ["msg", "send"], ["T1", "hi"]))
    assert not ok and len(calls) == 1


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
