"""Offline fixtures for Codex session retention, rebuild and the Resources page."""
import asyncio
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from _paths import SERVER  # noqa: F401

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp()
from claude_cli import CodexCLI, codex_text_only


class Storage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / ".codex"
        self.home.mkdir()
        env = patch.dict(os.environ, CODEX_HOME=str(self.home), JAVIS_CODEX_EPHEMERAL="1",
                         HOME=str(self.root), USERPROFILE=str(self.root))
        env.start()
        self.addCleanup(env.stop)

    def test_exec(self):
        for tag in ("next-prompt", "customer-profile", "improvement-loop-solve-abc", "auto-learning-bg-123",
                    "agent-judge", "reply-policy"):
            cli = CodexCLI(tag=tag)
            self.assertNotIn("--ephemeral", cli._build_args())
            codex_text_only(cli)
            self.assertIn("--ephemeral", cli._build_args())
            cli.session_id = "keep"
            self.assertNotIn("--ephemeral", cli._build_args())
        for tag in ("workflow", "chat", "team", "loop"):
            self.assertNotIn("--ephemeral", codex_text_only(CodexCLI(tag=tag))._build_args())
        os.environ["JAVIS_CODEX_EPHEMERAL"] = "0"
        self.assertNotIn("--ephemeral", codex_text_only(CodexCLI(tag="next-prompt"))._build_args())

    def test_no_dead_session(self):
        cli = codex_text_only(CodexCLI(tag="next-prompt", cwd=str(self.root)))
        cli.cli_path = sys.executable
        events = [{"type": "thread.started", "thread_id": "temporary"},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": "yes"}},
                  {"type": "turn.completed", "usage": {"input_tokens": 12}}]
        script = "\n".join("print(" + repr(json.dumps(e)) + ")" for e in events)
        cli._build_args = lambda: [sys.executable, "-c", script, "--ephemeral"]

        async def run():
            return [e async for e in cli.query("test")]
        import usage_index
        with patch.object(usage_index, "DB_PATH", self.root / "usage.db"):
            out = asyncio.run(run())
            conn = usage_index._connect()
            try:
                usage_index._dedup_events_vs_raw(conn)
                self.assertEqual(conn.execute("SELECT provider,activity,input FROM file_daily").fetchall(),
                                 [("codex", "background", 12)])
                self.assertEqual(conn.execute("SELECT tokens FROM file_hourly").fetchall(), [(12,)])
            finally:
                conn.close()
        self.assertFalse(cli.session_id or any(r.get("session_id") for r in out))
        self.assertEqual((out[-1]["content"], out[-1]["tokens_in"]), ("yes", 12))

    def test_budgets(self):
        import ai_storage as a
        import disk_usage
        for rel in ["state_5.sqlite", "thread_history_1.sqlite-wal", "generated_images/test.png",
                    "cache/file", "sessions/rollout-test.jsonl"]:
            f = self.home / rel
            f.parent.mkdir(exist_ok=True)
            f.write_bytes(b"x" * 8000)
        (self.home / "auth.json").write_bytes(b"x" * 50000)
        state = self.root / "state"
        other = state / "accounts" / "extra" / "codex"
        other.mkdir(parents=True)
        (other / "state_5.sqlite").write_bytes(b"x" * 80000)
        with patch.object(disk_usage.config, "STATE_DIR", state), patch.object(disk_usage, "docker", lambda *a: None), \
                patch.dict(os.environ, JAVIS_CODEX_DB_MB="0.01"):
            g = {r["id"]: r for r in disk_usage.measure()["groups"]}
            self.assertLess(g.get("javis", {}).get("size", 0), 60000)
            self.assertEqual(g["codex"]["tag"], "keep")
            self.assertEqual(g["codex"]["over"], ["database"])
            self.assertEqual(len(g["codex"]["parts"]), 4)
            self.assertGreater(g["codex"]["size"], 110000)
            self.assertLess(g["codex"]["size"], 145000)
            self.assertEqual(a.log_cap(3_000_000_000), 1_000_000_000)
            self.assertEqual(a.log_cap(0), 0)

    @unittest.skipIf(os.name == "nt", "Linux container mounts")
    def test_container_home(self):
        import ai_storage
        persist = self.root / "persistent"
        (persist / ".grok").mkdir(parents=True)
        (self.root / ".grok").symlink_to(persist / ".grok")
        (self.root / ".claude").symlink_to(self.root)
        with patch.dict(os.environ, JAVIS_HOME_PERSIST=str(persist), GROK_HOME="", CLAUDE_CONFIG_DIR=""):
            self.assertIn(("grok", persist / ".grok"), list(ai_storage.homes()))
            self.assertNotIn(("claude", self.root), list(ai_storage.homes()))

    def test_new_write_after_plan(self):
        import codex_log_janitor as janitor
        log = self.home / "sessions" / "rollout-test.jsonl"
        log.parent.mkdir()
        log.write_text("old")
        os.utime(log, (100, 100))
        original = janitor.plan

        def new_turn(*args, **kwargs):
            result = original(*args, **kwargs)
            log.write_text("active again")
            return result

        with patch.object(janitor, "plan", new_turn):
            result = janitor.sweep(homes=[self.home])
        self.assertEqual(result["removed"], 0)
        self.assertTrue(log.is_file())

    def fixture(self):
        import codex_rebuild as rb
        self.ids = [str(uuid.uuid4()) for _ in range(5)]
        (self.home / "sessions").mkdir()
        for name in rb.FILES:
            db = sqlite3.connect(self.home / name)
            if name.startswith("state"):
                db.execute("CREATE TABLE threads(id TEXT PRIMARY KEY,rollout_path TEXT,updated_at INTEGER,"
                           "is_pinned INTEGER,project_id TEXT,thread_section_id TEXT,attached_thread_parent_id TEXT,source TEXT,archived INTEGER)")
                for i, key in enumerate(self.ids):
                    file = self.home / "sessions" / ("rollout-test-" + key + ".jsonl")
                    if i == 1:
                        file.write_text("kept")
                    db.execute("INSERT INTO threads VALUES(?,?,?,?,?,?,?,'exec',0)",
                               (key, str(file), time.time() if i == 2 else 100, int(i == 3), None, None, None))
                db.execute("CREATE TABLE thread_read_receipts(thread_id TEXT)")
                db.executemany("INSERT INTO thread_read_receipts VALUES(?)", [(key,) for key in self.ids])
                db.execute("CREATE TABLE thread_attachments(thread_id TEXT)")
                db.execute("INSERT INTO thread_attachments VALUES(?)", (self.ids[4],))
            else:
                db.execute("CREATE TABLE thread_turns(thread_id TEXT, status TEXT)")
                db.execute("CREATE TABLE thread_items(thread_id TEXT, item_json TEXT)")
                for key in self.ids:
                    db.execute("INSERT INTO thread_turns VALUES(?, 'completed')", (key,))
                    db.execute("INSERT INTO thread_items VALUES(?,?)", (key, 'x' * 40000))
            db.commit()
            db.close()
        return rb

    def test_rebuild(self):
        rb = self.fixture()
        before = [(self.home / f).read_bytes() for f in rb.FILES]
        self.assertEqual(rb.inspect_home(self.home)["eligible"], 1)
        self.assertEqual(before, [(self.home / f).read_bytes() for f in rb.FILES])
        with patch.object(rb, "busy", return_value=False):
            result = rb.rebuild(self.home)
            self.assertEqual(result["removed"], 1)
            for f, query in zip(rb.FILES, ["SELECT id FROM threads", "SELECT thread_id FROM thread_items"]):
                db = sqlite3.connect(self.home / f)
                self.assertEqual({r[0] for r in db.execute(query)}, set(self.ids[1:]))
                db.close()
            rb.restore(self.home)
            self.assertEqual(before, [(self.home / f).read_bytes() for f in rb.FILES])

    def test_interrupted_switch(self):
        rb = self.fixture()
        before = [(self.home / f).read_bytes() for f in rb.FILES]
        replace = os.replace

        def interrupt(src, dest):
            if dest == self.home / rb.FILES[1]:
                raise OSError("interrupted")
            return replace(src, dest)

        with patch.object(rb, "busy", return_value=False), patch.object(os, "replace", interrupt), self.assertRaises(OSError):
            rb.rebuild(self.home)
        self.assertEqual(before, [(self.home / f).read_bytes() for f in rb.FILES])

    def test_protect_new_writes(self):
        rb = self.fixture()
        with patch.object(rb, "busy", return_value=False):
            rb.rebuild(self.home)
            new = self.home / rb.FILES[1]
            with new.open("ab") as f:
                f.write(b"new")
            with self.assertRaises(RuntimeError):
                rb.restore(self.home)
            self.assertTrue(new.read_bytes().endswith(b"new"))

    def test_check_rollback_before_cleanup(self):
        rb = self.fixture()
        with patch.object(rb, "busy", return_value=False):
            rb.rebuild(self.home)
            before = [(self.home / f).read_bytes() for f in rb.FILES]
            backup = self.home / rb.BACKUP / (rb.FILES[1] + ".gz")
            backup.write_bytes(b"invalid")
            with self.assertRaises(OSError):
                rb.restore(self.home)
            self.assertEqual(before, [(self.home / f).read_bytes() for f in rb.FILES])

    def test_renamed_and_unfinished(self):
        rb = self.fixture()
        log = self.home / "archived_sessions" / ("rollout-moved-" + self.ids[0] + ".jsonl")
        log.parent.mkdir()
        log.touch()
        self.assertEqual(rb.inspect_home(self.home)["eligible"], 0)
        log.unlink()
        db = sqlite3.connect(self.home / rb.FILES[1])
        db.execute("UPDATE thread_turns SET status='inProgress'")
        db.commit()
        db.close()
        self.assertEqual(rb.inspect_home(self.home)["eligible"], 0)

    def test_periodic(self):
        rb = self.fixture()
        with patch.dict(os.environ, JAVIS_CODEX_DB_MB="0.01", JAVIS_CODEX_REBUILD="0"), \
                patch.object(rb, "busy", return_value=False):
            self.assertEqual(rb.maintenance([self.home])[0]["eligible"], 1)
            self.assertFalse((self.home / rb.BACKUP).exists())
            os.environ["JAVIS_CODEX_REBUILD"] = "1"
            self.assertEqual(rb.maintenance([self.home])[0]["eligible"], 1)
            self.assertFalse((self.home / rb.BACKUP).exists())
            self.assertEqual(rb.maintenance([self.home], startup=True)[0]["removed"], 1)
            self.assertTrue(rb.maintenance([self.home], startup=True)[0]["backup"])

    def idle_fixture(self):
        rb = self.fixture()
        env = patch.dict(os.environ, JAVIS_CODEX_DB_MB="0.01", JAVIS_CODEX_REBUILD="auto")
        env.start()
        self.addCleanup(env.stop)
        quiet = patch.object(rb, "busy", return_value=False)
        quiet.start()
        self.addCleanup(quiet.stop)
        self.age_pair(rb)
        return rb

    def age_pair(self, rb):
        for name in rb.FILES:
            os.utime(self.home / name, (100, 100))

    @unittest.skipIf(os.name == "nt", "Linux container mounts")
    def test_managed_volume_scope(self):
        import codex_rebuild as rb
        home = Path("/home/javis/.codex")
        volume = "1 0 8:1 /var/lib/docker/volumes/site_codex-auth/_data /home/javis/.codex rw"
        other = "2 0 8:1 /shared /home/javis/.codex/sessions rw"
        with patch.object(Path, "resolve", return_value=home), patch.object(Path, "read_text") as mounts:
            mounts.return_value = volume
            self.assertTrue(rb._managed(home))
            mounts.return_value = volume + "\n" + other
            self.assertFalse(rb._managed(home))
            mounts.return_value = "1 0 8:1 /home/person/.codex /home/javis/.codex rw"
            self.assertFalse(rb._managed(home))

    def test_auto_clean_wal_mode(self):
        rb = self.idle_fixture()
        for name in rb.FILES:
            db = sqlite3.connect(self.home / name)
            db.execute("PRAGMA journal_mode=WAL")
            db.close()
            wal = self.home / (name + "-wal")
            wal.touch()
            os.utime(wal, (100, 100))
        self.age_pair(rb)
        self.assertEqual(rb.maintenance([self.home])[0]["removed"], 1)
        for name in rb.FILES:
            db = sqlite3.connect(self.home / name)
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            db.close()

    def test_auto_idle_and_restore(self):
        rb = self.idle_fixture()
        before = [(self.home / f).read_bytes() for f in rb.FILES]
        with patch.object(rb, "busy", return_value=True):
            self.assertTrue(rb.maintenance([self.home])[0]["deferred"])
        os.utime(self.home / rb.FILES[0], None)
        self.assertTrue(rb.maintenance([self.home])[0]["deferred"])
        self.age_pair(rb)
        with patch.object(rb.shutil, "disk_usage", return_value=type("Disk", (), {"free": 0})):
            self.assertIn("Insufficient space", rb.maintenance([self.home])[0]["skipped"])
        self.assertFalse((self.home / rb.BACKUP).exists())
        result = rb.maintenance([self.home])[0]
        self.assertEqual(result["removed"], 1)
        self.assertLess(result["after"] + result["backup_bytes"], result["before"])
        self.assertTrue(rb.maintenance([self.home])[0]["backup"])
        rb.restore(self.home)
        self.assertEqual(before, [(self.home / f).read_bytes() for f in rb.FILES])
        self.age_pair(rb)
        os.utime(self.home / rb.BACKUP / "automatic.sha256", (100, 100))
        self.assertTrue(rb.maintenance([self.home])[0]["backup"])

    def test_write_during_publication(self):
        rb = self.idle_fixture()
        rename = Path.rename

        def edit(path, target):
            result = rename(path, target)
            if target == self.home / rb.BACKUP:
                db = sqlite3.connect(self.home / rb.FILES[0])
                db.execute("UPDATE threads SET is_pinned=1 WHERE id=?", (self.ids[0],))
                db.commit()
                db.close()
            return result

        with patch.object(Path, "rename", edit):
            self.assertTrue(rb.maintenance([self.home])[0]["deferred"])
        db = sqlite3.connect(self.home / rb.FILES[0])
        self.assertEqual(db.execute("SELECT is_pinned FROM threads WHERE id=?", (self.ids[0],)).fetchone(), (1,))
        db.close()
        self.assertIsNone(rb._rotation(self.home / rb.BACKUP))

    def test_auto_respects_manual_backups_and_custom_homes(self):
        rb = self.idle_fixture()
        with patch.dict(os.environ, JAVIS_CODEX_REBUILD="managed"):
            self.assertEqual(rb.maintenance([self.home])[0]["eligible"], 1)
        rb.rebuild(self.home)
        backup = self.home / rb.BACKUP
        for path in backup.iterdir():
            os.utime(path, (100, 100))
        self.age_pair(rb)
        self.assertTrue(rb.maintenance([self.home])[0]["backup"])
        self.assertIsNone(rb._rotation(backup))

    def test_auto_rotation_only_after_verified_success(self):
        rb = self.idle_fixture()
        self.assertEqual(rb.maintenance([self.home])[0]["removed"], 1)
        backup = self.home / rb.BACKUP
        marker = backup / "automatic.sha256"
        os.utime(marker, (100, 100))
        extra = backup / "owner.txt"
        extra.write_bytes(b"keep")
        self.assertTrue(rb.maintenance([self.home])[0]["backup"])
        extra.unlink()
        self.age_pair(rb)
        self.assertEqual(rb.maintenance([self.home])[0]["removed"], 0)
        self.assertTrue(marker.exists())
        with sqlite3.connect(self.home / rb.FILES[0]) as db:
            db.execute("UPDATE threads SET updated_at=100 WHERE id=?", (self.ids[2],))
        db.close()
        self.age_pair(rb)
        before = [(self.home / f).read_bytes() for f in rb.FILES]
        with patch.object(rb, "_compact", side_effect=RuntimeError("failed")):
            self.assertEqual(rb.maintenance([self.home])[0]["skipped"], "failed")
        self.assertIsNotNone(rb._rotation(backup))
        self.assertEqual(rb.maintenance([self.home])[0]["removed"], 1)
        self.assertFalse((self.home / rb.PREVIOUS).exists())
        self.assertIsNone(rb._rotation(backup))
        rb.restore(self.home)
        self.assertEqual(before, [(self.home / f).read_bytes() for f in rb.FILES])

    def test_launch_before_switch_invalidates_plan(self):
        rb = self.idle_fixture()
        before = [(self.home / f).read_bytes() for f in rb.FILES]
        switch = rb._switch

        def resume(*args, **kwargs):
            self.assertEqual(rb.launch(lambda v: v, "started"), "started")
            return switch(*args, **kwargs)

        with patch.object(rb, "_switch", resume):
            self.assertTrue(rb.maintenance([self.home])[0]["deferred"])
        self.assertFalse((self.home / rb.BACKUP).exists())
        self.assertEqual(before, [(self.home / f).read_bytes() for f in rb.FILES])

    def test_auto_refuses_bad_sidecar(self):
        rb = self.idle_fixture()
        wal = self.home / (rb.FILES[0] + "-wal")
        wal.write_bytes(b"invalid")
        os.utime(wal, (100, 100))
        self.assertIn("WAL", rb.maintenance([self.home])[0]["reason"])
        self.assertEqual(wal.read_bytes(), b"invalid")
        damaged = bytes.fromhex("377f0682") + b"x" * 100
        wal.write_bytes(damaged)
        os.utime(wal, (100, 100))
        self.assertTrue(rb.maintenance([self.home])[0]["deferred"])
        self.assertEqual(wal.read_bytes(), damaged)

    def test_idle_retry_only_deferred_accounts(self):
        rb = self.idle_fixture()
        other = self.root / "other"
        with patch.object(rb, "maintenance", side_effect=[
            [{"account": 1, "removed": 1}, {"account": 2, "deferred": True}], []
        ]) as job:
            asyncio.run(rb.idle_windows([self.home, other], lambda: True, interval=0))
            self.assertEqual([c.args[0] for c in job.call_args_list], [[self.home, other], [other]])
            self.assertEqual(job.call_args.kwargs["account_numbers"], [2])
        with patch.object(rb, "maintenance") as job:
            asyncio.run(rb.idle_windows([self.home], lambda: False))
            job.assert_not_called()

    def test_preserve_journal_mode(self):
        rb = self.fixture()
        for name in rb.FILES:
            db = sqlite3.connect(self.home / name)
            db.execute("PRAGMA journal_mode=WAL")
            db.close()
        with patch.object(rb, "busy", return_value=False):
            rb.rebuild(self.home)
        for name in rb.FILES:
            db = sqlite3.connect(self.home / name)
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            db.close()

    def test_blockers(self):
        rb = self.fixture()
        before = [(self.home / f).read_bytes() for f in rb.FILES]
        with patch.object(rb, "busy", return_value=True), self.assertRaises(RuntimeError):
            rb.rebuild(self.home)
        (self.home / (rb.FILES[0] + "-wal")).write_bytes(b"busy")
        with patch.object(rb, "busy", return_value=False), self.assertRaises(RuntimeError):
            rb.rebuild(self.home)
        self.assertEqual(before, [(self.home / f).read_bytes() for f in rb.FILES])


if __name__ == "__main__":
    unittest.main()
