"""Contract fixtures, no provider credentials."""
import unittest
from _paths import ROOT
from cloud_codex import Codex, command
from cloud_claude import receipt, follow_up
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
        self.assertIn(ID, command("codex", "--env", "e", "m", ID))

    def test_approval_and_mismatch(self):
        c = Codex(ID)
        c.feed(b'{"type":"error","message":"user approval required"}\n')
        self.assertEqual(c.result(1)[0], "needs_input")
        with self.assertRaises(Conflict):
            c.feed(b'{"type":"thread.started","thread_id":"different"}\n')

    def test_claude(self):
        url = "https://claude.ai/code/session_xyz"
        self.assertEqual(receipt("View: "+url+"?from=cli"), ("session_xyz", url))
        self.assertEqual(receipt('{"ok":true,"session_id":"session_xyz","url":"'+url+'"}', "session_xyz"),
                         ("session_xyz", url))
        self.assertIn("session_xyz", follow_up("claude", "session_xyz"))
        for raw in ("https://claude.ai.example/code/session_xyz", "missing", '{"ok":false}'):
            with self.assertRaises(Conflict):
                receipt(raw, "session_xyz")


if __name__ == "__main__":
    unittest.main()
