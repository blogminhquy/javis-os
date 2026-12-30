"""Execution invariants. No credentials or network required."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "server"))
import sessions
import cloud_store as cs


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = sessions.SessionStore(Path(self.tmp.name) / "chat.db")
        self.sid = self.store.create_session(brain="brain")
        self.db = cs.Execution(self.store, self.sid, "brain")
        self.pick = dict(full_name="org/repo", base_ref="main", provider="openai-oauth",
                         model_id="test", target_preference="auto", account_ref="a",
                         env_ref="env", repo_id=42, base_sha="1"*40, effective_target="cloud")

    def test_cloud_progress_limits(self):
        self.db.select(self.pick, 0)
        rid = self.db.accept(self.pick, 1, "work", prompt="start")["run_id"]
        for i in range(53):
            self.db.record(rid, "progress", {"content": str(i)})
        self.db.record(rid, "progress", {"content": "x"*4500})
        self.db.record(rid, "status", {}, status="completed")
        rows = self.store.get_messages_page(self.sid, with_tools=False)["messages"]
        cs.attach_progress(self.store, self.sid, rows)
        paragraphs = rows[0]["cloud_progress"]
        self.assertEqual(paragraphs[:-1], [str(n) for n in range(4, 53)])
        self.assertEqual(paragraphs[-1], "x"*3999 + "…")
        self.assertEqual(sum(ev["type"] == "progress" for ev in self.db.events(rid)), 50)

    def test_cloud_history_and_search(self):
        for channel in ("web", "agent:dev"):
            sid = self.store.create_session(channel=channel)
            db = cs.Execution(self.store, sid, "brain")
            db.select(self.pick, 0)
            self.store.set_pinned(sid)

            def marked():
                rows = self.store.list_sessions(channel=channel, unread_first=True)
                return {r["id"] for r in rows if r["on_cloud"]}

            self.assertNotIn(sid, marked())
            db.accept(self.pick, 1, "review", prompt="review")
            local = self.store.create_session(channel=channel)
            other = cs.Execution(self.store, local, "brain")
            pick = dict(self.pick, effective_target="local", target_preference="local")
            other.select(pick, 0)
            other.accept(pick, 1, "local")
            self.store.append_message(local, "user", "review")
            self.assertEqual(marked(), {sid})
            self.store.archive(sid)
            self.assertTrue(self.store.list_sessions(channel=channel, archived_only=True)[0]["on_cloud"])
            for fts in (self.store._fts_enabled, False):
                with patch.object(self.store, "_fts_enabled", fts):
                    hits = self.store.search("review", channel=channel)
                    self.assertEqual({h["session_id"]: h["on_cloud"] for h in hits}, {sid: 1, local: 0})

    def test_draft_and_reopen_never_touch_local(self):
        with patch("github_repos.ensure_clone", side_effect=AssertionError), \
             patch("github_repos.ensure_worktree", side_effect=AssertionError):
            self.db.select(self.pick, 0)
            self.assertTrue(cs.blocks_local(self.store, self.sid))
            self.db.accept(self.pick, 1, "request")
            reopened = sessions.SessionStore(self.store.db_path)
            self.assertTrue(cs.blocks_local(reopened, self.sid))
            self.assertTrue(cs.locked(reopened, self.sid))

    def test_cloud_bypasses_local_completion(self):
        from cloud_runner import dispatch
        self.db.select(self.pick, 0)
        with patch("github_work.after_turn", side_effect=AssertionError), \
             patch("github_repos.seed_session", side_effect=AssertionError), \
             patch("github_repos.revive_worktrees", side_effect=AssertionError):
            with patch("cloud_runner.start_remote") as start:
                self.assertTrue(dispatch(self.db, self.pick, 1, "request", "prompt", None))
                start.assert_called_once()

    def test_message_failure_rolls_back_admission(self):
        import sqlite3
        from cloud_runner import dispatch
        self.db.select(self.pick, 0)
        self.store._write(lambda conn: conn.execute(
            "CREATE TRIGGER refuse_message BEFORE INSERT ON messages BEGIN SELECT RAISE(ABORT,'full'); END"))
        with patch("cloud_runner.start_remote") as start:
            with self.assertRaises(sqlite3.IntegrityError):
                dispatch(self.db, self.pick, 1, "request", "prompt", None)
            start.assert_not_called()
            self.assertFalse(cs.locked(self.store, self.sid))
            self.assertFalse(self.db.recent())
            self.store._write(lambda conn: conn.execute("DROP TRIGGER refuse_message"))
            for _ in range(2):
                dispatch(self.db, self.pick, 1, "request", "prompt", None)
            start.assert_called_once()
            self.assertEqual(len(self.store.get_messages(self.sid)), 1)

    def test_delete_refuses_active_but_allows_unresolved_history(self):
        self.db.select(self.pick, 0)
        self.db.accept(self.pick, 1, "r")
        self.assertFalse(self.store.delete(self.sid))
        self.assertTrue(self.store.get_session(self.sid))
        cs.recover(self.store)
        with self.assertRaisesRegex(cs.Conflict, "unknown"):
            self.db.accept(self.pick, 1, "s")
        self.assertTrue(self.store.delete(self.sid))
        self.assertFalse(cs.binding(self.store, self.sid))
        self.assertFalse(self.store._read("SELECT sid FROM cloud_runs WHERE sid=?", (self.sid,)))

    def test_pool_claim_survives_upgrade_and_deletion(self):
        self.pick.update(provider="anthropic-cli", env_ref="ccpool_test")
        self.db.select(self.pick, 0)
        run = self.db.accept(self.pick, 1, "r")
        self.db.record(run["run_id"], "thread", {}, remote_id="session_pool")
        self.assertTrue(cs.claimed(self.store, "session_pool"))
        self.db.record(run["run_id"], "status", {}, status="queued")
        self.store._write(lambda c: c.execute("DELETE FROM cloud_claims"))
        reopened = sessions.SessionStore(self.store.db_path)
        self.assertTrue(reopened.delete(self.sid))
        self.assertTrue(cs.claimed(reopened, "session_pool"))

    def test_duplicate_and_conflict(self):
        self.db.select(self.pick, 0)
        with self.assertRaises(cs.Conflict):
            self.db.select(self.pick, 0)
        first = self.db.accept(self.pick, 1, "r")
        self.assertEqual(first["run_id"], self.db.accept(self.pick, 1, "r")["run_id"])
        with self.assertRaises(cs.Conflict):
            self.db.accept(self.pick, 1, "s")
        with self.assertRaises(cs.Conflict):
            self.db.select(None, 1)
        with self.assertRaises(cs.Conflict):
            cs.Execution(self.store, self.sid, "other").get()


    def test_partner_scope_and_model_lock(self):
        for channel in ("workflow:dev", "agent:", "agent:../outside", "member-agent:dev", "coding:dev"):
            with self.subTest(channel=channel), self.assertRaisesRegex(cs.Conflict, "scope"):
                cs.Execution(self.store, self.store.create_session(channel=channel), "brain").select(self.pick, 0)
        member = self.store.create_session(channel="agent:dev", user_id="other")
        with self.assertRaisesRegex(cs.Conflict, "scope"):
            cs.Execution(self.store, member, "brain").get()
        sid = self.store.create_session(channel="agent:dev")
        self.store.set_pinned_model(sid, "initial", "old")
        db = cs.Execution(self.store, sid, "brain")
        db.select(self.pick, 0)
        db.accept(self.pick, 1, "first")
        self.assertTrue(self.store.get_session(sid)["execution_locked_at"])
        self.assertEqual(self.store.get_session(sid)["pinned_model"], "test")
        self.assertFalse(self.store.set_pinned_model(sid, "another", "new"))

    def test_legacy_migration_scopes_and_recovery(self):
        other = self.store.create_session(user_id="other")
        nonweb = self.store.create_session(channel="telegram")
        for sid in (other, nonweb):
            with self.assertRaisesRegex(cs.Conflict, "scope"):
                cs.Execution(self.store, sid, "brain").select(self.pick, 0)
        self.store.append_message(self.sid, "user", "legacy")
        with self.store._conn:
            self.store._conn.executescript("DROP TABLE cloud_events; DROP TABLE cloud_runs; "
                                           "DROP TABLE cloud_bindings; DROP TABLE cloud_recipes;")
        store = sessions.SessionStore(self.store.db_path)
        db = cs.Execution(store, self.sid, "brain")
        self.assertEqual(store.get_messages(self.sid)[0]["content"], "legacy")
        self.assertEqual(db.get(), {})
        db.select(self.pick, 0)
        run = db.accept(self.pick, 1, "first")
        db.record(run["run_id"], "thread", {}, remote_id="remote", status="running")
        store = sessions.SessionStore(store.db_path)
        cs.recover(store)
        db = cs.Execution(store, self.sid, "brain")
        self.assertEqual(db.recent()["status"], "unknown")
        self.assertEqual(db.recent()["remote_id"], "remote")
        with self.assertRaisesRegex(cs.Conflict, "unknown"):
            db.accept(self.pick, 1, "second")
        with self.assertRaisesRegex(cs.Conflict, "scope"):
            cs.Execution(store, self.sid, "wrong").record(run["run_id"], "response", {})

    def test_concurrent_submit_and_detach_revision(self):
        from concurrent.futures import ThreadPoolExecutor
        self.db.select(self.pick, 0)
        self.db.select(None, 1)
        self.assertFalse(cs.blocks_local(self.store, self.sid))
        with self.assertRaises(cs.Conflict):
            self.db.select(self.pick, 1)
        self.db.select(self.pick, 2)
        with ThreadPoolExecutor(max_workers=4) as pool:
            runs = list(pool.map(lambda _: self.db.accept(self.pick, 3, "one"), range(8)))
        self.assertEqual(len({r["run_id"] for r in runs}), 1)
        self.assertEqual(sum(not r.get("duplicate") for r in runs), 1)

    def test_inheritance_requires_a_choice(self):
        import asyncio
        from unittest.mock import AsyncMock
        import cloud_runner
        project = self.store.create_project("fixture")
        self.store.set_project_repos(project, ["org/app"])
        self.store.set_project(self.sid, project)
        with patch.dict("os.environ", JAVIS_CLOUD_PICKER="1"), \
             patch("coding_store.thu_muc_cua_phien", return_value=[]):
            self.assertEqual(cloud_runner.inherited_pick(self.store, self.store.get_session(self.sid)), "org/app")
            reply = AsyncMock()
            payload = dict(session_id=self.sid, client_msg_id="test")
            args = (self.store, payload, "brain", (), {}, ["org/app"], "", AsyncMock(), reply, False)
            self.assertTrue(asyncio.run(cloud_runner.intercept(*args)))
            self.assertEqual(reply.call_args.args[0]["execution_error"], "stale")
            payload["execution_skip"] = "org/app"
            self.assertFalse(asyncio.run(cloud_runner.intercept(*args)))
            self.assertFalse(self.db.get()["full_name"])

if __name__ == "__main__":
    unittest.main()
