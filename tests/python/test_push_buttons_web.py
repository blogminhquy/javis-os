"""A background report's tap buttons reach the web chat too, not only Telegram (2026-12-15).

    python tests/run.py push_buttons_web        (no network)

`push_to_chat` strips every control block before it stores a pushed message, so the buttons of a report (a failed
check's "Use the result" and "Run it again", a draft to approve) reached the owner's Telegram only, and the web chat
showed them as a numbered list. Now the report's buttons go along as `buttons` and are put back as one buttons card
after the strip, in place of that list. Text inside a button cannot close the comment early.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import re
import sys
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-push-buttons-"))

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import main  # noqa: E402

_fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{str(extra)[:600]}]"))
    if not cond:
        _fails.append(name)


class _Store:
    def __init__(self):
        self.messages = []

    def append_message(self, sid, role, content, **_kw):
        self.messages.append((sid, role, content))
        return len(self.messages)


async def _no_ws(_frame):
    return None


store = _Store()
main.get_store = lambda: store
main._CHAT_RUNTIME.publish = _no_ws

btns = [{"label": "Dùng kết quả", "reply": "Dùng kết quả của việc \"A\" (mã t_1)"},
        {"label": "Làm lại", "reply": "Làm lại việc \"A\" (mã t_1) --> now"}, {"label": ""}, "rác"]
text = "• Thiếu ảnh\n\nTrả lời \"dùng luôn\".\n\n1. Dùng kết quả\n2. Làm lại"
ok = asyncio.run(main.push_to_chat("s1", text, viec={"kind": "task", "status": "kiem", "title": "A", "id": "t_1"},
                                   buttons=btns))
saved = store.messages[-1][2] if store.messages else ""
check("the pushed message is stored", ok and store.messages and store.messages[-1][:2] == ("s1", "assistant"), store.messages)
m = re.search(r"<!--\s*JAVIS_CARD:\s*([\s\S]*?)\s*-->", saved)
card = json.loads(m.group(1)) if m else {}
check("one buttons card with the valid buttons only", card.get("type") == "buttons"
      and [b["label"] for b in card.get("buttons") or []] == ["Dùng kết quả", "Làm lại"], saved)
check("a reply keeps its words, an arrow inside cannot close the comment",
      card.get("buttons", [{}, {}])[1].get("reply") == "Làm lại việc \"A\" (mã t_1) --> now" and saved.count("-->") == 2, saved)
check("the numbered list is gone, the rest of the text stays", "1. Dùng kết quả" not in saved and "Thiếu ảnh" in saved
      and "dùng luôn" in saved, saved)
check("the job card still leads", saved.startswith("<!-- JAVIS_VIEC"), saved[:80])

asyncio.run(main.push_to_chat("s1", "Báo xong.\n\n1. A"))
check("without buttons nothing changes", store.messages[-1][2] == "Báo xong.\n\n1. A", store.messages[-1])
check("the web branch of _gui_qua_kenh hands the buttons on",
      "push_to_chat(sid, (web or text) if viec else text, viec=viec, buttons=buttons)" in
      (ROOT / "server" / "main.py").read_text(encoding="utf-8"))

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nOK")
