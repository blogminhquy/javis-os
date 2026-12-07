"""The same inbox request remains readable and safe to retry after an ASGI client disconnect."""
import asyncio
from unittest.mock import patch
from urllib.parse import urlencode

from _paths import SERVER  # noqa: F401
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

import inbox_agent_chat


async def check_reconnect():
    app = FastAPI()
    inbox_agent_chat.register_routes(app, None)
    started = asyncio.Event()
    disconnect = asyncio.Event()
    finish = asyncio.Event()
    calls = []
    reply = {"ok": True, "message": {"role": "assistant", "text": "Saved response"}}

    async def turn(conv_id, text, progress, files):
        calls.append((conv_id, text))
        await progress("think")
        started.set()
        await finish.wait()
        return reply

    route = "/conversations/42/agent-chat"
    payload = {"text": "Check this conversation", "stream": "1", "request_id": "mobile-reconnect"}
    query = {"request_id": payload["request_id"]}
    body = urlencode(payload).encode("ascii")
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1", "method": "POST", "scheme": "http", "path": route, "query_string": b"",
        "headers": [(b"content-type", b"application/x-www-form-urlencoded")],
    }
    received = False
    frames = []

    async def receive():
        nonlocal received
        if not received:
            received = True
            return {"type": "http.request", "body": body, "more_body": False}
        await disconnect.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        frames.append(message)

    with patch.object(inbox_agent_chat, "turn", turn), patch.object(
        inbox_agent_chat.conversations, "chi_tiet", side_effect=lambda conv_id: {"id": conv_id}
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            assert (await client.get(route, params=query)).json() == {"state": "missing"}
            response_task = asyncio.create_task(app(scope, receive, send))
            try:
                await asyncio.wait_for(started.wait(), 2)
                disconnect.set()
                await asyncio.wait_for(response_task, 2)
                assert not any(b'"type": "done"' in frame.get("body", b"") for frame in frames)
                assert (await client.get(route, params=query)).json() == {"state": "running"}
                assert (await client.get("/conversations/43/agent-chat", params=query)).json() == {"state": "missing"}
                assert (await client.post(route, data=payload)).json() == {"state": "running"}
            finally:
                finish.set()
            response = await client.get(route, params=query)
            if response.json()["state"] == "running":
                await asyncio.sleep(0)
                response = await client.get(route, params=query)
            expected = {"state": "done", "status": 200, "body": reply}
            assert response.json() == expected
            assert response.headers["Cache-Control"] == "no-store"
            assert (await client.post(route, data=payload)).json() == expected
            assert calls == [(42, payload["text"])]


def test_inbox_agent_reconnect():
    asyncio.run(check_reconnect())


if __name__ == "__main__":
    test_inbox_agent_reconnect()
    print("OK - an interrupted stream recovers its original result")
