"""Failed custom MCP OAuth attempts report the auth mode left in storage."""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import os
import tempfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-mcp-oauth-")

import main  # noqa: E402
import mcp_store  # noqa: E402


class Request:
    url = SimpleNamespace(scheme="http", netloc="localhost:7777")
    headers = {}

    def __init__(self, conn_id):
        self.conn_id = conn_id

    async def json(self):
        return {"id": self.conn_id}


async def check():
    for has_token, expected_auth in ((False, "header"), (True, "oauth")):
        conn_id, error = mcp_store.add_connection("custom", {
            "label": "OAuth test", "url": "https://mcp.example/mcp", "auth": "oauth"})
        assert not error
        with patch.object(main.oauth_mcp, "start_auth", AsyncMock(return_value={
                "ok": False, "error": "authorization unavailable"})), \
             patch.object(main.oauth_mcp, "status", return_value={"connected": has_token}):
            result = await main.connect_oauth_start(Request(conn_id))
        assert result["ok"] is False
        assert result["auth"] == expected_auth, result
        assert mcp_store.get_connection(conn_id)["auth"] == expected_auth


async def check_enable_after_sign_in():
    """A sign-in link sent from chat leaves the connection off; the callback switches it on and tells that chat."""
    conn_id, error = mcp_store.add_connection("custom", {
        "label": "Chat sign-in", "url": "https://mcp.example/a", "auth": "oauth"})
    assert not error
    mcp_store.update_connection(conn_id, {"enabled": False})
    after = {"enable": True, "chat": "web:abc", "brain": "/tmp/brain"}
    notify = AsyncMock()
    with patch.object(main.oauth_mcp, "handle_callback", AsyncMock(return_value={
            "ok": True, "conn_id": conn_id, "after": after, "first_auth": False})), \
         patch.object(main.connect_health, "check_by_id", AsyncMock(return_value={})), \
         patch.object(main.mcp_hub, "validate_connection", AsyncMock(return_value={"ok": True, "tools": 3})), \
         patch.object(main, "_write_codex_profile", lambda: None), \
         patch.object(main, "_notify_owner", notify):
        await main.connect_oauth_callback(state="s", code="c", error="", error_description="")
    assert mcp_store.get_connection(conn_id)["enabled"] is True
    assert notify.await_count == 1 and notify.await_args.args[0] == "web:abc", notify.await_args

    # Without `after`, a connection the owner switched off stays off after a re-sign-in.
    mcp_store.update_connection(conn_id, {"enabled": False})
    notify.reset_mock()
    with patch.object(main.oauth_mcp, "handle_callback", AsyncMock(return_value={
            "ok": True, "conn_id": conn_id, "first_auth": False})), \
         patch.object(main.connect_health, "check_by_id", AsyncMock(return_value={})), \
         patch.object(main, "_write_codex_profile", lambda: None), \
         patch.object(main, "_notify_owner", notify):
        await main.connect_oauth_callback(state="s", code="c", error="", error_description="")
    assert mcp_store.get_connection(conn_id)["enabled"] is False
    assert notify.await_count == 0


asyncio.run(check())
asyncio.run(check_enable_after_sign_in())
print("OK - OAuth failure reports the persisted auth mode")
