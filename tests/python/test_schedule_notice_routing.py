"""Receipts follow the creator. A requested notification may go to another private assistant chat."""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from _paths import ROOT, SERVER  # noqa: F401

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="notice-state-"))
sys.path.insert(0, str(ROOT / "system" / "plugins" / "javis-schedule"))

import agent_notices
import change_receipt
import localefmt
import luot_dang_chay
import plugin
import reminders
import turn_context
import webhook_worker


class Routing(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = str(self.root)
        (self.root / "Javis").mkdir()
        (self.root / "agents").mkdir()
        for slug, name in (("sales", "Sales"), ("accounts", "Mai"), ("two", "Lan"), ("three", "Lan")):
            (self.root / "agents" / (slug + ".md")).write_text(f"---\nname: {name}\n---\n")
        self.ctx = SimpleNamespace(vault_root=self.vault)
        self.turn = dict(turn_context.make("dashboard", session_id="a", la_chu=True, message_id=5),
                         assistant="sales", brain=self.vault, notice_request="báo cho trợ lý Mai")
        self.before = change_receipt.snapshot(self.root)
        self.deliver = AsyncMock(return_value=(True, ""))
        agent_notices.configure(lambda root, slug: "key1", self.deliver, lambda left, right: left == right)

    def receipts(self, sid):
        return change_receipt.diff(self.before, self.root, "web:" + sid)

    def test_receipts(self):
        rows = [dict(id=key, status="pending", label="Check", chat_id=chat, origin_chat=origin, due_at=due)
                for key, chat, origin, due in (("one", "web:b", "web:a", 1800000000),
                                                ("two", "web:b", "web:a", 1800002700),
                                                ("auto", "web:a", "background", 1800000000))]
        rows.append(dict(id="orphan", status="pending", label="Other", chat_id=""))
        (self.root / "Javis/reminders.json").write_text(json.dumps({"reminders": rows}))
        own = self.receipts("a")
        self.assertEqual([r["id"] for r in own], ["one", "two"])
        for item, row in zip(own, rows):
            self.assertIn(localefmt.format_ts(row["due_at"], "%H:%M"), item["title"])
        self.assertFalse(self.receipts("b"))

    async def test_webhook_background(self):
        running = luot_dang_chay.bat_dau("web:other", self.vault)
        self.addCleanup(luot_dang_chay.ket_thuc, running)
        seen = []

        async def task(*args):
            seen.append((plugin._turn_origin(self.vault), luot_dang_chay.doan_chat_id(self.vault)))
            return "[SILENT]", ""

        async def workflow(*args):
            return (await task(*args)) + (False,)

        worker = webhook_worker.WebhookWorker()
        worker.deps = SimpleNamespace(run_task=task, run_workflow=workflow, brain_root=lambda b: self.vault)
        for target in ("task", "workflow"):
            status, _, _ = await worker._run_ai({"target": target, "chat_id": "web:source", "text": "Check"},
                                                self.vault, "full", b"{}", "application/json",
                                                {"received_at": 1, "event_id": "e"}, {}, {})
            self.assertEqual(status, "silent")
        self.assertEqual(seen, [(("web:source", ""), "")] * 2)
        with worker._background({}, self.vault, "full"):
            with patch.object(plugin, "_post_reminder", new=AsyncMock(return_value="ok")) as post:
                await plugin.javis_schedule(dict(name="Check", prompt="Check", schedule="0 7 * * *"), self.ctx)
                data = post.await_args.args[0]
                self.assertEqual((data["origin_chat"], data["chat_id"]), ("background", ""))
        self.assertEqual(luot_dang_chay.doan_chat_id(self.vault), "web:other")

    async def test_script_default(self):
        token = turn_context.bind(self.turn)
        self.addCleanup(turn_context.reset, token)
        with patch.object(plugin, "_post_reminder", new=AsyncMock(return_value="ok")) as post:
            await plugin.javis_schedule({"name": "Watch", "script": "watch.py", "schedule": "5m"}, self.ctx)
            data = post.await_args.args[0]
            self.assertEqual(data["chat_id"], "web:a")
            self.assertEqual(data["agent"], "sales")

    async def test_explicit_notice(self):
        token = turn_context.bind(self.turn)
        self.addCleanup(turn_context.reset, token)
        deliver = self.deliver
        with patch.object(plugin, "_post_reminder", new=AsyncMock(return_value="ok")) as post:
            out = await plugin.javis_schedule(dict(op="notify", notify_agent="Mai", prompt="Ready"), self.ctx)
            self.assertIn("accounts", out)
            post.assert_not_awaited()
            deliver.assert_awaited_once()
            address, text = deliver.await_args.args
            self.assertIn("sales", text)
            self.assertIn("Ready", text)
            self.assertEqual(address, "web:agent-dm:accounts:key1")
            await plugin.javis_schedule(dict(name="Check", schedule="0 7 * * *", prompt="Check",
                                             notify_agent="Mai"), self.ctx)
            data = post.await_args.args[0]
            self.assertEqual((data["chat_id"], data["agent"], data["origin_chat"]),
                             (address, "sales", "web:a"))
            deps = reminders.RemindersDeps(lambda b: self.root, lambda p, s: Path(p).write_text(s),
                                           AsyncMock(), str, str, [], [], list)
            rem = reminders.RemindersFeature(deps)
            stored = await rem.create(**data)
            self.assertEqual(stored["origin_chat"], "web:a")
            self.assertEqual(stored["chat_id"], address)
            await plugin.javis_schedule(dict(name="Loop", prompt="Check", schedule="10m",
                                             notify_agent="Mai"), self.ctx)
            self.assertEqual({i["kind"] for i in self.receipts("a")}, {"loop", "reminder"})
            self.assertFalse(self.receipts("b"))
            deliver.assert_awaited_once()

    async def test_update(self):
        token = turn_context.bind(dict(self.turn, notice_request="Chuyển kết quả lịch này cho Mai"))
        self.addCleanup(turn_context.reset, token)
        await plugin.javis_schedule(dict(name="Loop", prompt="Check", schedule="10m"), self.ctx)
        with patch.object(plugin, "_update_reminder", new=AsyncMock(return_value="ok")) as update:
            for rid in ("loop", "r1"):
                out = await plugin.javis_schedule(dict(op="update", id=rid, notify_agent="Mai"), self.ctx)
                self.assertIn("accounts", out)
            update.assert_awaited_once_with(self.vault, "r1", {"chat_id": "web:agent-dm:accounts:key1"})
        loop = plugin._list_loops(self.vault)[0]
        self.assertEqual((loop["agent"], loop["owner_chat"]), ("sales", "web:agent-dm:accounts:key1"))
        self.deliver.assert_not_awaited()

    async def test_nested_job(self):
        token = turn_context.bind(dict(turn_context.make("reminder"), assistant="sales",
                                       job_chat="web:agent-dm:accounts:key1", origin_chat="web:a"))
        self.addCleanup(turn_context.reset, token)
        with patch.object(plugin, "_post_reminder", new=AsyncMock(return_value="ok")) as post:
            await plugin.javis_schedule(dict(name="Another job", prompt="Check", schedule="0 7 * * *"), self.ctx)
            data = post.await_args.args[0]
            self.assertEqual((data["agent"], data["chat_id"], data["origin_chat"]),
                             ("sales", "web:a", "background"))

    async def test_untrusted_turn(self):
        for turn in (turn_context.make("background"), dict(self.turn, la_chu=False),
                     dict(self.turn, brain="/another"), dict(self.turn, bot_id="bot"),
                     dict(self.turn, notice_request=""), dict(self.turn, notice_request="Báo cho sales")):
            token = turn_context.bind(turn)
            try:
                with patch.object(plugin, "_post_reminder", new=AsyncMock(return_value="ok")) as post:
                    out = await plugin.javis_schedule(dict(name="Test", prompt="Check", schedule="0 7 * * *",
                                                           notify_agent="Mai"), self.ctx)
                    self.assertTrue(out.startswith("ERROR"), out)
                    post.assert_not_awaited()
            finally:
                turn_context.reset(token)

    def test_model_guard(self):
        import engine

        def allowed(message, op="notify"):
            return engine._schedule_tool_allowed([dict(role="user", content=message)], "javis_schedule",
                                                 dict(op=op, notify_agent="Mai"))
        self.assertTrue(allowed("Em báo cho trợ lý Mai là đơn đã xong"))
        self.assertTrue(allowed("Chuyển kết quả lịch này cho agent Mai", "update"))
        self.assertTrue(engine._schedule_tool_allowed(
            [dict(role="user", content="Chuyển kết quả lịch này cho agent Mai")],
            "javis_schedule", {"op": "list"}))
        self.assertFalse(engine._schedule_tool_allowed(
            [dict(role="user", content="Báo cho Mai là lịch đã xong")],
            "javis_schedule", {"op": "list"}))
        self.assertTrue(allowed("Báo cho agent Mai là đơn này chưa thanh toán."))
        self.assertFalse(allowed("Tại sao em báo cho Mai"))
        self.assertFalse(allowed("Tin của Mai ở đâu?"))
        self.assertFalse(allowed("Đừng báo cho Mai"))
        self.assertFalse(allowed("Báo cho trợ lý Mai là đơn đã xong", "update"))

    async def test_wrong_target_cannot_create(self):
        token = turn_context.bind(self.turn)
        self.addCleanup(turn_context.reset, token)
        with patch.object(plugin, "_post_reminder", new=AsyncMock(return_value="ok")) as post:
            for name in ("Lan", "unknown", "javis"):
                out = await plugin.javis_schedule(dict(name="test", prompt="check", schedule="0 7 * * *",
                                                       notify_agent=name), self.ctx)
                self.assertTrue(out.startswith("ERROR"), out)
            post.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
