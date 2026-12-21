"""Offline regressions for #2567 and #2627."""
from _paths import SERVER  # noqa: F401
import asyncio
import json
import os
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

_tmp = tempfile.mkdtemp()
os.environ.update(JAVIS_STATE_DIR=_tmp, HOME=_tmp, USERPROFILE=_tmp, BRAINS_DIR=_tmp)
import main
import agy_acp
import antigravity_cli as agy

PROVIDER = "antigravity-cli"
ERROR = "Individual quota reached. Resets in 113h"


@pytest.fixture
def home(tmp_path, monkeypatch):
    p = tmp_path / "home.json"
    monkeypatch.setenv("JAVIS_AGY_MCP_CONFIG", str(p))
    monkeypatch.setattr(main, "_hub_enabled", lambda: True)
    monkeypatch.setattr(main.cfgmod, "read_settings", lambda: {})
    return p


@pytest.mark.parametrize("mode,bot", [("suggest", False), ("auto", False), ("full", True)])
def test_private_mcp_does_not_replace_owner(home, mode, bot):
    vault = str(home.parent)
    main._apply_antigravity_hub(agy.AntigravityCLI(cwd=vault))
    before = home.read_bytes()
    cli = main._apply_antigravity_hub(agy.AntigravityCLI(cwd=vault), mode=mode, bot=bot)
    assert home.read_bytes() == before
    assert cli.hub_entry["headers"]["X-Javis-Mode"] == mode
    assert bool(cli.hub_entry["headers"].get("X-Javis-Bot")) == bot


def test_aux_private_mcp(home):
    cli = main.aux_engine._build_antigravity({}, SimpleNamespace(cwd=str(home.parent)), "suggest", "test")
    assert not home.exists()
    assert cli.hub_entry["headers"]["X-Javis-Mode"] == "suggest"
    assert json.loads(Path(cli.mcp_config).read_text())["mcpServers"]["javis"]["headers"]["X-Javis-Mode"] == "suggest"


def test_quota_parser():
    hit, reset = main._step_limit_hit(PROVIDER, ERROR)
    assert hit and abs(reset - time.time() - 113 * 3600) < 5


@pytest.fixture
def rotation(monkeypatch):
    monkeypatch.setattr(main.plan_accounts, "current", lambda m, p: "main")
    monkeypatch.setattr(main.plan_accounts, "in_use", lambda p: True)
    monkeypatch.setattr(main.plan_accounts, "has_extra", lambda m, p: True)
    monkeypatch.setattr(main.plan_accounts, "pick", lambda m, p: {"id": "acc_b"})
    monkeypatch.setattr(main, "_route_account_no", lambda m, p, a: (1, a))
    monkeypatch.setattr(main, "_apply_antigravity_hub", lambda *a, **kw: None)
    main.model_routing.clear_rest(PROVIDER, "main")
    yield
    main.model_routing.clear_rest(PROVIDER, "main")


@pytest.mark.parametrize("first", ["session", "tool_call", "delta"])
def test_channel_rotation(first, rotation):
    ran = []

    class Engine:
        session_id = "old"
        def is_available(self):
            return True

        async def query(self, prompt):
            ran.append((getattr(self, "account_id", ""), self.session_id))
            if len(ran) == 1:
                yield {"type": first, "content": "partial"}
                yield {"type": "error", "content": ERROR}
            else:
                yield {"type": "final", "content": "answered"}

    sess = {"last": None, "sent": set(), "or": None, "antigravity": Engine()}
    out = asyncio.run(main._tg_answer_engine(
        "hello", {"chat_id": "1", "chat_type": "private"}, None, chat_id="1", sess=sess, brain="brain",
        mcfg={}, prov=PROVIDER, kind="cli", api_key="", api_model="m"))
    assert main.model_routing.resting_until(PROVIDER, "main") > time.time()
    if first == "session":
        assert ran == [("main", "old"), ("acc_b", None)]
        assert main._tg_turn_account(sess, PROVIDER) == "acc_b"
        assert out["text"] == "answered"
    else:
        assert ran == [("main", "old")]
        assert isinstance(out, str) and "partial" not in out


def test_isolated_bot_rotation(rotation, monkeypatch):
    ran = []

    async def query(self, prompt):
        ran.append((getattr(self, "account_id", ""), self.bot_turn))
        yield {"type": "error", "content": ERROR} if len(ran) == 1 else {"type": "final", "content": "answered"}

    monkeypatch.setattr(agy.AntigravityCLI, "query", query)

    async def go():
        return [e async for e in main._antigravity_bot_stream("m", [{"role": "user", "content": "hi"}])]

    out = asyncio.run(go())
    assert ran == [("main", True), ("acc_b", True)]
    assert [e["content"] for e in out if e["type"] == "text"] == ["answered"]


def test_restricted_cli_never_inherits_owners_hub(home, monkeypatch):
    cli = main._apply_antigravity_hub(agy.AntigravityCLI(cwd=str(home.parent)), mode="suggest")
    cli.cli_path = "agy"
    monkeypatch.setattr(agy, "co_co", lambda *flags: False)
    monkeypatch.setattr(agy_acp, "available", lambda: False)

    async def run():
        return [e async for e in cli.query("hello")]

    result = asyncio.run(run())
    assert result[0]["type"] == "error" and "agy acp" in result[0]["content"]


def test_codex_partial_quota_is_not_a_customer_reply(monkeypatch):
    class Engine:
        session_id = None
        extra_config = []

        def is_available(self):
            return True

        async def query(self, prompt):
            yield {"type": "text", "content": "internal planning"}
            yield {"type": "error", "content": "Codex: You've hit your usage limit"}

    monkeypatch.setattr(main, "_apply_codex_hub", lambda *a: None)
    monkeypatch.setattr(main, "_codex_safe_model", lambda m: m)
    monkeypatch.setattr(main.openai_oauth, "write_codex_auth", lambda: None)
    bot = {"name": "bot", "id": "bot_x", "brain": "brain", "agent": {"slug": "shop"}, "muc_quyen": "full"}
    sess = {"last": None, "sent": set(), "or": None, "codex": Engine()}
    out = asyncio.run(main._tg_answer_engine(
        "hello", {"chat_id": "1", "chat_type": "private"}, None, chat_id="1", sess=sess, brain="brain",
        mcfg={}, prov="openai-oauth", kind="cli", api_key="", api_model="m", bot=bot))
    assert isinstance(out, str) and "usage limit" in out and "internal planning" not in out


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
