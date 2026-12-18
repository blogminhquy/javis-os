"""Owner chat adds catalog accounts with the real store and hub, an isolated state and a mock HTTP API."""
from _paths import ROOT  # noqa: F401
import asyncio
import importlib.util
import os
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="chat-catalog-")
import api_map
import httpx
import http_api_mcp
import mcp_catalog
import mcp_client
import mcp_hub
import mcp_store

spec = importlib.util.spec_from_file_location("chat_connect", ROOT / "system/plugins/javis-connect/plugin.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)
state = Path(os.environ["JAVIS_STATE_DIR"])
mcp_store.STORE = state / "registry.json"
mcp_store._LEGACY_STORE = state / "unused"
mcp_store.CONFIG = state / "config.json"
key = "fake-test-credential-12345"
fields = dict(base_url="https://shop.example/api", api_key=key, auth_style="X-API-Key: {key}")
args = dict(op="add", connector_id="http-api", name="Store", fields=fields, test_path="/tags")
seen = []


def respond(request):
    seen.append(request)
    assert not mcp_store.resolved(), "The connection must stay disabled during the test request"
    assert request.method == "GET" and request.url.host == "shop.example"
    assert request.headers["X-API-Key"] == key
    if request.url.path == "/api/tags":
        return httpx.Response(200, json={"private": "never return this" * 9000})
    return httpx.Response(401, json={"detail": key})


async def run():
    found = await plugin._chay(dict(op="find", name="http-api"), None)
    assert "connector_id" in found and "api_key" in found and "auth_style" in found, found
    for url in ("https://shop.example/mcp?mcpKey=" + key, "https://shop.example/mcp?api_key=" + key):
        result = await plugin._chay(dict(op="add", name="MCP", url=url), None)
        assert result.startswith("ERROR") and key not in result and not mcp_store.list_connections()
    for changes in (dict(fields={}), dict(fields=dict(fields, typo="x")),
                    dict(connector_id="gmail"), dict(connector_id="google-sheets"),
                    dict(connector_id="missing"), dict(url="https://elsewhere.example"),
                    dict(test_path="//elsewhere.example"), dict(command="echo"),
                    dict(fields=dict(fields, notes=key)), dict(name=key),
                    dict(fields=dict(fields, base_url="https://shop.example/?apikey=" + key)),
                    dict(fields=dict(fields, base_url="http://shop.example")), dict(perm="unknown")):
        result = await plugin._chay({**args, **changes}, None)
        assert result.startswith("ERROR") and key not in result, result
        assert not mcp_store.list_connections() and not seen
    result = await plugin._chay(dict(args, test_path="denied"), None)
    assert "401" in result and key not in result and not mcp_store.list_connections(), result
    result = await plugin._chay(args, None)
    assert "readonly" in result and "200" in result and key not in result and "private" not in result, result
    row, = mcp_store.list_connections()
    assert row["connector_id"] == "http-api" and row["enabled"] and row["perm"] == "readonly"
    assert mcp_store.connection_secrets(row["id"])["api_key"] == key
    assert key not in str(row) and key not in mcp_store.STORE.read_text()
    await asyncio.sleep(0)
    api_map.import_for_connection.assert_awaited_once_with(row["id"], new=True)
    for other in (dict(args, name="Renamed"), dict(args, fields=dict(fields, api_key="other"))):
        result = await plugin._chay(other, None)
        assert row["id"] in result and key not in result, result
        assert mcp_store.list_connections() == [row] and len(seen) == 2
    with patch.object(mcp_hub, "validate_connection", side_effect=RuntimeError(key)):
        result = await plugin._chay(dict(args, name="B", fields=dict(fields, api_key="other")), None)
        assert result.startswith("ERROR") and key not in result and mcp_store.list_connections() == [row]
    with patch.object(mcp_hub, "validate_connection", side_effect=asyncio.CancelledError):
        try:
            await plugin._chay(dict(args, name="B", fields=dict(fields, api_key="other")), None)
        except asyncio.CancelledError:
            assert mcp_store.list_connections() == [row]
        else:
            raise AssertionError("Cancellation must propagate")
    async def rename(cid, **_):
        mcp_store.update_connection(cid, {"label": "Edited in Apps"})
        return {"ok": False}

    with patch.object(mcp_hub, "validate_connection", side_effect=rename):
        result = await plugin._chay(dict(args, name="B", fields=dict(fields, api_key="other")), None)
        assert "changed" in result and mcp_store.list_connections()[1]["label"] == "Edited in Apps"
        assert not mcp_store.list_connections()[1]["enabled"]
    with patch.object(mcp_hub, "validate_connection", new=AsyncMock(return_value={"ok": True, "tools": 3})):
        result = await plugin._chay(dict(op="add", name="Maps", connector_id="google-maps",
                                         fields={"api_key": key}), None)
        assert "readonly" in result and key not in result, result
        assert mcp_store.list_connections()[-1]["connector_id"] == "google-maps"
    assert mcp_catalog.get("http-api")["validate"]["args"]["path"] == ""
    card = {"id": "chat-mcp", "transport": "http", "url": "https://mcp.example/mcp",
            "auth": {"type": "apikey", "fields": [{"key": "mcp_key", "header": "X-MCP-Key: {mcp_key}"}]}}
    call = dict(op="add", name="Remote", connector_id="chat-mcp")
    with patch.object(mcp_catalog, "load", return_value={**mcp_catalog.load(), "chat-mcp": card}), \
            patch.object(mcp_client.pool, "list_tools", new=AsyncMock(return_value=[{"name": "list"}])) as listing:
        result = await plugin._chay(dict(call, fields={"api_key": key}), None)
        assert result.startswith("ERROR") and key not in result and not listing.called
        result = await plugin._chay(dict(call, fields={"mcp_key": key}), None)
        assert "readonly" in result and key not in result, result
        assert listing.await_args.args[0]["headers"] == {"X-MCP-Key": key}
        assert listing.await_args.args[0]["url"] == card["url"]
        assert key not in mcp_store.STORE.read_text()

    with patch.object(mcp_hub, "validate_connection", new=AsyncMock(
            return_value={"ok": False, "error": "HTTP 401 Unauthorized: " + key})):
        result = await plugin._chay(dict(op="add", name="Custom", url="https://remote.example/mcp",
                                         headers="Authorization: Bearer " + key), None)
        assert "401" in result and key not in result and not mcp_store.list_connections()[-1]["enabled"]
        assert key not in mcp_store.STORE.read_text()


with patch.object(http_api_mcp, "_transport", httpx.MockTransport(respond)), \
        patch.object(api_map, "import_for_connection", new=AsyncMock()), \
        patch.object(mcp_hub, "codex_profile"):
    asyncio.run(run())
print("OK: add, validate, deduplicate, redact and roll back catalog connections from chat")
