"""An assistant answering in its private chat shows as running on its card (2026-12-02).

    python tests/run.py agent_jobs_chatting

Owner report of 2026-12-02: while chatting, nothing on the Partners page said which assistant was at work. The card's
status counted queued jobs only, so an assistant answering a chat turn looked idle. /agents/jobs/counts now adds
`chatting` (the turns running now in that assistant's private chat, read from the chat runtime), and the card shows
it as a spinning blue ring. Since 2026-12-03 only a chat lights it; a background job no longer does.

Through the real route of main with the real session store; no model is called.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-agent-jobs-chat-")
BR = Path(tempfile.mkdtemp(prefix="javis-agent-jobs-chat-brain-")).resolve()
(BR / "agents").mkdir()
for slug, name in (("khoi", "Khôi"), ("lan", "Lan")):
    (BR / "agents" / f"{slug}.md").write_text(f"---\nname: {name}\nrole: Thành viên\n---\nBạn là {name}.\n",
                                              encoding="utf-8", newline="\n")

import main  # noqa: E402
import agent_jobs  # noqa: E402
from chat_runtime import ChatJob  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:600]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


class _Task:
    """Stands in for the asyncio task of a running chat turn."""
    def __init__(self):
        self.over = False

    def done(self):
        return self.over


client = TestClient(main.app, base_url="http://127.0.0.1:8080")
B = str(BR)
store = main.get_store()
brain_key = main._brain_key(B)


def counts():
    r = client.get("/agents/jobs/counts", params={"brain": B})
    assert r.status_code == 200, r.text
    return r.json()["counts"]


check("nobody chatting, no job: no assistant listed", counts() == {}, counts())

# 1. A turn running in Khôi's private chat.
sid = store.create_session(brain=brain_key, channel="agent:khoi", title="Hỏi Khôi")
task = _Task()
main._CHAT_RUNTIME._jobs[sid] = ChatJob(task=task, tag="t-khoi")
cn = counts()
check("a running chat turn makes the assistant show, as chatting",
      cn.get("khoi", {}).get("chatting") == 1 and cn["khoi"]["running"] == 0, cn)
check("another assistant stays out", "lan" not in cn, cn)

# 2. A turn in an ordinary chat (not an assistant's) counts for nobody.
web = store.create_session(brain=brain_key, channel="web", title="Chat thường")
task2 = _Task()
main._CHAT_RUNTIME._jobs[web] = ChatJob(task=task2, tag="t-web")
check("an ordinary chat turn is nobody's", set(counts()) == {"khoi"}, counts())

# 3. Another brain's chat with the same slug does not light this brain's card.
other = Path(tempfile.mkdtemp(prefix="javis-agent-jobs-chat-other-")).resolve()
osid = store.create_session(brain=str(other), channel="agent:lan", title="Lan ở brain khác")
task3 = _Task()
main._CHAT_RUNTIME._jobs[osid] = ChatJob(task=task3, tag="t-other")
check("a chat in another brain does not count here", "lan" not in counts(), counts())

# 4. The turn ends: the assistant drops out again.
task.over = True
check("turn over: no longer chatting", "khoi" not in counts(), counts())

# 5. Unit: a session pinned to another assistant's key (an older assistant with the same slug) is not this one's.
class _Goals:
    def session_pins(self, ids):
        return {i: "old-key" for i in ids}


class _Sessions:
    def get_session(self, sid):
        return {"id": sid, "channel": "agent:khoi", "brain": "b"}


got = agent_jobs._live_chats({"khoi": "new-key"}, ["s1"], ["b"], _Sessions(), _Goals())
check("a session pinned to another key is skipped", got == {}, got)
got = agent_jobs._live_chats({"khoi": "old-key"}, ["s1", "s2"], ["b"], _Sessions(), _Goals())
check("two turns of the same assistant count two", got == {"khoi": 2}, got)
got = agent_jobs._live_chats({"khoi": ""}, ["s1"], "b", _Sessions(), None)
check("brain given as one string, no pins: counted", got == {"khoi": 1}, got)

for t in (task2, task3):
    t.over = True

if fails:
    print(f"\nFAIL - test_agent_jobs_chatting: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_agent_jobs_chatting: all pass")
