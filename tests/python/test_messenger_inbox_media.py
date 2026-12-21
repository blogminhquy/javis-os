"""Messenger recordings and photo batches. No live Page or external messages."""
from _paths import ROOT  # noqa: F401
import asyncio
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import AsyncMock, patch

import httpx

with tempfile.TemporaryDirectory() as state:
    os.environ["JAVIS_STATE_DIR"] = state
    import bot_gateway
    import chatbot_runtime
    import conversations
    import messenger_bot
    import zalo_attachments

    async def ordered_reply():
        import bot_images
        root = Path(state)
        for name in ("one.png", "two.png"):
            (root / name).write_bytes(b"photo")
        segments = []
        text, files = bot_images.pick("A 10 ![a](one.png)\n[TACH_TIN]\nB 20 ![b](two.png)\n[TACH_TIN]\nSize?",
                                      state, segments=segments)
        answer = AsyncMock(return_value={"text": text, "files": files, "_photo_segments": segments})
        bot = messenger_bot.MessengerBot({"page_id": "123", "access_token": "token"}, "", answer,
                                         download_dir=root, giau_trang_thai=True)
        sent = []

        async def photo(path, caption, chat):
            sent.append((Path(path).name, caption))
            return True, ""

        async def words(client, chat, value, **kw):
            sent.append(value)
            return {"ok": True}

        bot._action, bot._send_one, bot.send_file = AsyncMock(), words, photo
        await bot._handle_turn(None, "123", "products", {"chat_type": "private"})
        assert sent == ["A 10", ("one.png", "a"), "B 20", ("two.png", "b"), "Size?"], sent

    asyncio.run(ordered_reply())

    async def recordings():
        folder = Path(state) / "inbox" / "khach"
        folder.mkdir(parents=True, exist_ok=True)
        bot = messenger_bot.MessengerBot({"page_id": "123", "access_token": "token"}, "", None,
                                         download_dir=folder, giau_trang_thai=True)
        bot.account_id = "abc"
        bot._download = AsyncMock(return_value=(b"sound", "audio/mp4"))
        found = {}
        clip = folder / "clip.mp4"
        clip.write_bytes(b"video")
        ev = {"message": {"attachments": [{"type": kind, "payload": {"url": "https://video.example/" + kind}}
                                           for kind in ("audio", "video")], "text": "hello"}}
        with patch.object(zalo_attachments, "fetch_file", AsyncMock(return_value=(str(clip), ""))):
            text = await bot._event_text(None, ev, "123", found)
        merged = bot_gateway.merge_meta(found, {"platform": "messenger", "chat_id": "123"})
        with patch.object(conversations, "ghi_su_kien") as save:
            chatbot_runtime.record_customer_message({}, merged, text)
        row = save.call_args.args[0]
        media = row["metadata"]["recordings"]
        assert [Path(x["p"]).read_bytes() for x in media] == [b"sound", b"video"]
        assert "hello" in row["text"] and "https://" not in row["text"] and "Javis" not in row["text"]
        assert "source" not in json.dumps(media)
        bot.stt_fn = AsyncMock(return_value={"ok": True, "text": "Good morning"})
        found = {}
        ev["message"]["attachments"].pop()
        text = await bot._event_text(None, ev, "123", found)
        with patch.object(conversations, "ghi_su_kien") as save:
            chatbot_runtime.record_customer_message({}, found, text)
        assert "Good morning" in save.call_args.args[0]["text"] and "Javis" not in save.call_args.args[0]["text"]

    async def album():
        bot = messenger_bot.MessengerBot({"page_id": "123", "access_token": "token"}, "", None)
        paths = [Path(state) / name for name in ("a.png", "b.jpg")]
        for p in paths:
            p.write_bytes(b"img")
        calls = []
        def reply(req):
            calls.append(req)
            return httpx.Response(200, json={"attachment_id": str(len(calls))})
        client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
        with patch.object(httpx, "AsyncClient", return_value=client):
            bot._post_json = AsyncMock(return_value={"ok": True, "message_id": "m1"})
            result = await bot.send_images(paths, "555")
        assert result["ok"] and len(calls) == 2 and all(r.url.path.endswith("/123/message_attachments") for r in calls)
        bot._post_json.assert_awaited_once()
        data = bot._post_json.await_args.args[2]
        assert data["recipient"]["id"] == "555" and data["message"]["metadata"] == messenger_bot.ECHO_TAG
        assert [item["payload"]["attachment_id"] for item in data["message"]["attachments"]] == ["1", "2"]
        for err, fallback in [({"code": 100}, True), ({"net_error": True}, False)]:
            client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
            with patch.object(httpx, "AsyncClient", return_value=client):
                bot._post_json = AsyncMock(return_value=dict(err, ok=False, error="error"))
                result = await bot.send_images(paths, "555")
            assert bool(result.get("fallback")) == fallback and not result.get("ok")
        assert not (await bot.send_images(paths, "ig:555")).get("ok")

    asyncio.run(album())
    asyncio.run(recordings())
