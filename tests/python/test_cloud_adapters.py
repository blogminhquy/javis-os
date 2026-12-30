"""Contract fixtures, no provider credentials."""
import json
import unittest
from _paths import ROOT  # noqa: F401 - initialize test paths
from cloud_codex import Codex, command
from cloud_claude import create, created, receipt, follow_up
from cloud_store import Conflict

ID = "01234567-89ab-cdef-0123-456789abcdef"


class AdapterTests(unittest.TestCase):
    def test_split_and_recovered(self):
        c = Codex("")
        raw = ('{"type":"thread.started","thread_id":"' + ID + '"}\nnot-json\n'
               '{"type":"future"}\n{"type":"item.completed","item":{"type":"reasoning","text":"secret"}}\n'
               '{"type":"item.completed","item":{"type":"agent_message","phase":"commentary","text":"checking"}}\n'
               '{"type":"item.completed","item":{"type":"agent_message","text":"đã xong"}}\n'
               '{"type":"turn.completed","usage":{"input_tokens":7}}\n').encode()
        events = []
        for byte in raw:
            events.extend(c.feed(bytes([byte])))
        self.assertEqual(c.result(0), ("completed", "đã xong"))
        self.assertEqual(c.remote, ID)
        self.assertNotIn("secret", str(events))
        self.assertIn("checking", str(events))
        self.assertIn("input_tokens", str(events))
        self.assertEqual(command("codex", "--env", "e", "m", ID),
                         ["codex", "exec", "resume", "--cloud", "--json", ID, "-"])

    def test_thread_link_beats_generic_url(self):
        url = "https://chatgpt.com/codex/tasks/task_abc"
        parser = Codex("")
        event = dict(type="thread.started", thread_id=ID, thread_url=url, url="https://chatgpt.com/codex")
        events = parser.feed((json.dumps(event) + "\n").encode())
        self.assertIn(("link", {"url": url}), events)
        self.assertEqual(parser.remote, ID)

    def test_approval_and_mismatch(self):
        c = Codex(ID)
        c.feed(b'{"type":"error","message":"user approval required"}\n')
        self.assertEqual(c.result(1)[0], "needs_input")
        with self.assertRaises(Conflict):
            c.feed(b'{"type":"thread.started","thread_id":"different"}\n')

    def test_claude_environment_selection(self):
        with self.assertRaises(Conflict):
            create("claude", "env_hosted", "opus", "main")
        args = create("claude", "ccpool_example", "opus", "develop")
        self.assertNotIn("--cloud", args)
        self.assertIn("-p", args)
        self.assertEqual(args[args.index("--ref")+1], "develop")
        out = '{"ok":true,"session_id":"session_x","pool_id":"ccpool_example","url":"https://claude.ai/code/session_x"}'
        self.assertEqual(created(out, "ccpool_example")[0], "session_x")
        with self.assertRaises(Conflict):
            created(out, "ccpool_other")

    def test_claude(self):
        url = "https://claude.ai/code/session_xyz"
        self.assertEqual(receipt("View: "+url+"?from=cli"), ("session_xyz", url))
        self.assertEqual(receipt('{"ok":true,"session_id":"session_xyz","url":"'+url+'"}', "session_xyz"),
                         ("session_xyz", url))
        self.assertIn("session_xyz", follow_up("claude", "session_xyz"))
        for raw in ("https://claude.ai.example/code/session_xyz", "missing", '{"ok":false}'):
            with self.assertRaises(Conflict):
                receipt(raw, "session_xyz")


    def test_only_official_links_and_public_events(self):
        c = Codex(ID)
        events = c.feed(b'{"type":"approval.requested","url":"https://chatgpt.com.attacker.invalid/codex/tasks/x"}\n')
        self.assertEqual(events, [])
        events = c.feed(b'{"type":"approval.requested","url":"https://chatgpt.com/codex/tasks/task_x"}\n')
        self.assertEqual(events[0][0], "link")
        events = c.feed(b'{"type":"item.updated","item":{"type":"file_change","changes":[{"path":"a.py"}]}}\n')
        self.assertEqual([kind for kind, _ in events][:2], ["turn", "tool_call"])
        self.assertEqual(events[1][1]["files"], ["a.py"])
        c.feed(b'{"type":"turn.failed","error":"TOKEN=example"}\n')
        self.assertNotIn("example", str(events))

    def test_claude_negative_receipts(self):
        for text in ('{"ok":true}', '{"ok":false}', '{"ok":true,"session_id":"session_other"}', 'expired'):
            with self.assertRaises(Conflict):
                receipt(text, "session_expected")
        with self.assertRaises(Conflict):
            receipt("Session ID: session_x\nhttps://claude.ai/code/session_y")

if __name__ == "__main__":
    unittest.main()
