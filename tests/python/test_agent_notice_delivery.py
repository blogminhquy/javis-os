"""End-to-end assistant notices with the real session store and inbox in a disposable state directory."""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="agent-notice-state-")
sys.path.insert(0, str(ROOT / "system" / "plugins" / "javis-schedule"))

import main
import plugin
import turn_context
import agent_notices
from fastapi.testclient import TestClient


async def exercise(root):
    brain = str(root)
    ctx = SimpleNamespace(vault_root=brain)
    store = main.get_store()
    (root / "agents").mkdir()
    for slug in ("sales", "accounts"):
        (root / "agents" / f"{slug}.md").write_text(f"---\nname: {slug}\n---\nHello")
    sender = store.create_session(brain=brain, channel="agent:sales")
    bot = store.create_session(brain=brain, channel="bot:accounts")
    other = store.create_session(brain=str(root / "other"), channel="agent:accounts")
    turn = turn_context.make("dashboard", la_chu=True, session_id=sender, message_id=2)
    turn.update(brain=brain, notice_request="Notify accounts", assistant=main._session_assistant(sender, brain, store.get_session))
    token = turn_context.bind(turn)
    try:
        for _ in range(2):
            result = await plugin.javis_schedule(dict(op="notify", notify_agent="accounts", prompt="Ready"), ctx)
            assert not result.startswith("ERROR"), result
        address = await agent_notices.address(brain, "accounts")
    finally:
        turn_context.reset(token)
    rows = store.list_sessions(brain=brain, channel="agent:accounts")
    assert len(rows) == 1, rows
    sid = rows[0]["id"]
    messages = store.get_messages(sid)
    assert len(messages) == 1 and all(s in messages[0]["content"] for s in ("sales", "Ready")), messages
    assert not (root / "Javis" / "reminders.json").exists()
    client = TestClient(main.app, base_url="http://127.0.0.1")
    data = client.post("/reminders", json=dict(brain=brain, text="Check", delay_min=15, mode="notify",
                                              origin_chat=f"web:{sender}", chat_id=address)).json()
    assert data["ok"], data
    record = main.reminders_feature._load(brain)["reminders"][0]
    assert record["origin_chat"] == f"web:{sender}" and record["chat_id"] == address
    await main.reminders_feature._fire(brain, record)
    assert store.count_messages(sid) == 2, store.get_messages(sid)
    assert "Check" in store.get_messages(sid)[-1]["content"]
    for target in (address + "changed", "web:agent-dm:missing:key"):
        ok, _ = await main._notify_owner(target, "Wrong", brain=brain)
        assert not ok
    assert store.count_messages(sid) == 2
    assert all(store.count_messages(chat) == 0 for chat in (sender, bot, other))
    print("ok   assistant notice, retry, reminder, wrong identity, unrelated sessions")


with tempfile.TemporaryDirectory() as folder:
    asyncio.run(exercise(Path(folder)))
