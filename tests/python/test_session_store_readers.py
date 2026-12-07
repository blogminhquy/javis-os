"""2026-11-05: chat reads no longer queue behind writes in the session store.

Before, every read shared the single write connection and its lock, so opening a chat waited for any write in
flight (a turn saving its answer, a bot logging a message). In WAL mode each thread now reads through its own
connection; only writes take the lock. DELETE journal mode keeps the shared path.
"""
from _paths import ROOT, SERVER  # noqa
import tempfile
import threading
import time
import unittest
from pathlib import Path

import sessions


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = sessions.SessionStore(Path(self._tmp.name) / "s.db")

    def tearDown(self):
        self.store.close()
        self._tmp.cleanup()

    def test_read_does_not_wait_for_the_write_lock(self):
        sid = self.store.get_or_create(None, brain="brain", engine="t", model="t")
        self.store.append_message(sid, "user", "hello")
        self.assertTrue(self.store._wal, "a fresh store on a local disk runs in WAL mode")
        got = {}
        # Hold the write lock in another thread, the way a slow write would.
        held = threading.Event()
        release = threading.Event()

        def hold():
            with self.store._lock:
                held.set()
                release.wait(5)

        t = threading.Thread(target=hold)
        t.start()
        held.wait(5)
        try:
            t0 = time.monotonic()
            got["page"] = self.store.get_messages_page(sid, limit=30)
            got["sess"] = self.store.get_session(sid)
            got["ms"] = (time.monotonic() - t0) * 1000
        finally:
            release.set()
            t.join()
        self.assertEqual([m["content"] for m in got["page"]["messages"]], ["hello"])
        self.assertEqual(got["sess"]["id"], sid)
        self.assertLess(got["ms"], 1000, "the read went through its own connection, not the locked one")

    def test_a_read_sees_the_write_just_made(self):
        sid = self.store.get_or_create(None, brain="brain", engine="t", model="t")
        self.store.get_messages_page(sid, limit=30)          # opens this thread's reader
        self.store.append_message(sid, "assistant", "answer")
        self.assertEqual(self.store.count_messages(sid), 1)
        self.assertEqual(self.store.get_messages_page(sid, limit=30)["messages"][-1]["content"], "answer")

    def test_readers_are_capped_however_many_threads_read(self):
        """2026-12-07: one reader per thread held two open files per pool thread for its whole life; the owner's
        server reached launchd's 256-file ceiling and a read of chatbots.json failed with EMFILE. Readers now come
        from a pool of at most READERS_MAX, however many threads read."""
        sid = self.store.get_or_create(None, brain="brain", engine="t", model="t")
        start = threading.Barrier(20)

        def read():
            start.wait(5)
            for _ in range(20):
                self.store.get_session(sid)

        ts = [threading.Thread(target=read) for _ in range(20)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertLessEqual(self.store._rcount, sessions.READERS_MAX)
        self.assertGreaterEqual(self.store._rcount, 1, "reads still go through their own readers")
        self.assertEqual(len(self.store._rpool), self.store._rcount, "every reader is back in the pool")
        self.assertNotIn(self.store._conn, self.store._rpool)

    def test_close_closes_the_readers(self):
        sid = self.store.get_or_create(None, brain="brain", engine="t", model="t")
        self.store.get_session(sid)
        self.store.close()
        self.assertEqual(self.store._rcount, 0)
        self.assertEqual(self.store._rpool, [])
        self.assertIsNone(self.store._reader_take(), "a closed store hands out no reader")
        # tearDown closes again: must stay harmless.

    def test_all_readers_busy_falls_back_to_the_shared_connection(self):
        sid = self.store.get_or_create(None, brain="brain", engine="t", model="t")
        lent = [self.store._reader_take() for _ in range(sessions.READERS_MAX)]
        self.assertTrue(all(c is not None for c in lent))
        try:
            t0 = time.monotonic()
            self.assertEqual(self.store.get_session(sid)["id"], sid)
            self.assertLess(time.monotonic() - t0, sessions.READER_WAIT_S + 1.0)
            self.assertEqual(self.store._rcount, sessions.READERS_MAX, "no reader opened past the cap")
        finally:
            for c in lent:
                self.store._reader_give(c)

    def test_readers_are_read_only(self):
        sid = self.store.get_or_create(None, brain="brain", engine="t", model="t")
        self.store.get_session(sid)
        import sqlite3
        c = self.store._reader_take()
        try:
            with self.assertRaises(sqlite3.OperationalError):
                c.execute("DELETE FROM sessions")
        finally:
            self.store._reader_give(c)

    def test_delete_journal_keeps_the_shared_path(self):
        self.store._wal = False
        sid = self.store.get_or_create(None, brain="brain", engine="t", model="t")
        self.assertIsNone(self.store._reader_take())
        self.assertEqual(self.store.get_session(sid)["id"], sid)

    def test_page_without_tool_calls(self):
        """Performance (2026-11-05): the chat view asks with tools=0. The stored tool calls, often most of the bytes,
        are not read then; everything else, the order and has_more stay the same."""
        sid = self.store.get_or_create(None, brain="brain", engine="t", model="t")
        for i in range(4):
            self.store.append_message(sid, "user", f"q{i}")
            self.store.append_message(sid, "assistant", f"a{i}", tool_calls=[{"name": "read", "output": "x" * 5000}])
        full = self.store.get_messages_page(sid, limit=3)
        light = self.store.get_messages_page(sid, limit=3, with_tools=False)
        self.assertTrue(any(m.get("tool_calls") for m in full["messages"]), "the default still carries tool calls")
        self.assertFalse(any("tool_calls" in m for m in light["messages"]))
        strip = lambda ms: [{k: v for k, v in m.items() if k != "tool_calls"} for m in ms]
        self.assertEqual(strip(full["messages"]), light["messages"])
        self.assertEqual(full["has_more"], light["has_more"])
        older = self.store.get_messages_page(sid, limit=3, with_tools=False,
                                             before=(light["messages"][0]["ts"], light["messages"][0]["id"]))
        self.assertEqual(len(older["messages"]), 3)
        self.assertFalse(any("tool_calls" in m for m in older["messages"]))

    def test_endpoints_pass_tools_through(self):
        src = (Path(SERVER) / "main.py").read_text(encoding="utf-8")
        self.assertIn("def sessions_get(session_id: str, limit: int = Query(0), tools: int = Query(1)):", src)
        self.assertIn("store.get_messages_page(session_id, limit=limit, with_tools=bool(tools))", src)
        self.assertIn("with_tools=bool(tools))   # tools=0: see sessions_get", src)


if __name__ == "__main__":
    unittest.main()
