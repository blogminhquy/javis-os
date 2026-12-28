"""Take back or "send now" a message sent while Javis works (2026-12-28).

- A message nothing has read yet can be taken out (inbox and chat history); once read it is too late, and nothing is
  deleted. Taken back or read, never both.
- "Send now" cuts the running turn: from then on that turn reads nothing, and the next one gets the message together
  with what the cut turn had said and which tools it had started.
- Our own note about the cut turn does not count as the user's words when Javis guesses that a tool is required.

The whole flow through run_turn is in test_stop_queued_continuations.py; the inbox agent's is in
test_inbox_agent_chat.py.

Run:
    python tests/run.py steer_recall
"""
from _paths import SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-recall-state-")
os.environ["BRAINS_DIR"] = tempfile.mkdtemp(prefix="javis-recall-brains-")

import chat_runtime  # noqa: E402
import engine  # noqa: E402
import main  # noqa: E402
import steer_inbox  # noqa: E402

_FAILS = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        _FAILS.append(name)


# ---- the inbox ----
box = steer_inbox.SteerInbox()
tok = box.open("s", "tag")
a, b = box.put("s", "first", message_id=7), box.put("s", "second")
check("both messages are held, and the turn can be cut",
      [(i["id"], i["mode"], i["can_now"]) for i in box.held("s")] == [(a["id"], "live", True), (b["id"], "live", True)])
gone = box.withdraw("s", a["id"])
check("take back: the message comes out with its row in the history", gone and gone["message_id"] == 7, gone)
check("take back twice, or in another chat: too late",
      box.withdraw("s", a["id"]) is None and box.withdraw("other", b["id"]) is None)
check("the turn reads only what was not taken back", [i["text"] for i in box.take("s")] == ["second"])
check("once read: too late to take back or to send now",
      box.withdraw("s", b["id"]) is None and box.cut("s", b["id"]) == "late" and box.held("s") == [])

c = box.put("s", "third")
check("send now on a held message: the turn must be cut", box.cut("s", c["id"]) == "cut")
check("a turn being cut reads nothing more", box.take("s") == [])
left = box.close("s", "tag", tok)
check("the message is left for the next turn", [i["id"] for i in left] == [c["id"]], left)
box.hold("s", left)
check("between two turns it can still be taken back, there is nothing to cut",
      [(i["mode"], i["can_now"]) for i in box.held("s")] == [("after", False)] and box.cut("s", c["id"]) == "soon")
d = box.put_waiting("s", "fourth")
box.withdraw("s", c["id"])
check("the turn that starts claims only what is still there", box.claim("s", [c["id"], d["id"]])[0]["text"] == "fourth"
      and box.held("s") == [])
tok = box.open("s")
box.put("s", "fifth")
check("the next turn of the chat reads again", [i["text"] for i in box.take("s")] == ["fifth"])
box.close("s", "", tok)

# ---- the prompt after a cut ----
p = steer_inbox.interrupted_prompt(["add an English version"], "Drafting the page", ["mcp: pos__list_orders"])
check("the next turn gets the message, the tools started and what was said",
      all(x in p for x in ("<<<\nadd an English version\n>>>", "- mcp: pos__list_orders", "Drafting the page")), p)
tools = [{"fn": "pos__list_orders"}]
need = lambda text: engine._tool_requirement([{"role": "user", "content": text}], tools)  # noqa: E731
check("our note about the cut turn does not force a tool call", need(p) is None, need(p))
check("the user's own words still do",
      need(steer_inbox.interrupted_prompt(["xem doanh thu hôm nay"], "x", ["y"])) == "required")
check("a message without the note is returned as it is", steer_inbox.without_interrupted_note("hello") == "hello"
      and steer_inbox.without_interrupted_note([1]) == [1])


# ---- chat runtime and routes ----
async def _routes():
    rt = chat_runtime.ChatRuntime()
    events, killed = [], []

    async def page(ev):
        events.append(ev)
    rt.add_client("page", page)
    old = main._CHAT_RUNTIME, main.cancel_all
    main._CHAT_RUNTIME, main.cancel_all = rt, lambda tag=None: killed.append(tag)
    try:
        store = main.get_store()
        sid = store.create_session("brain")
        store.append_message(sid, "user", "make the page")
        mid = store.append_message(sid, "user", "wrong message")
        task = asyncio.create_task(asyncio.Event().wait())
        rt.register_job(sid, task, "tag-1")
        turn = steer_inbox.INBOX.open(sid, "tag-1")
        item = steer_inbox.INBOX.put(sid, "wrong message", message_id=mid)
        await rt.publish({"type": "tool_call", "session_id": sid, "tool": "read_file", "detail": "a.md"})
        check("the page can ask what still waits", (await main.sessions_steer(sid))["items"] ==
              [{"id": item["id"], "text": "wrong message", "mode": "live", "goal": False, "can_now": True}])
        res = await main.sessions_steer_recall(sid, item["id"])
        said = [m["content"] for m in store.get_messages(sid)]
        check("take back: gone from the chat history, every open page is told", res == {"ok": True}
              and said == ["make the page"]
              and any(e.get("type") == "steer_recalled" and e.get("ids") == [item["id"]] for e in events), (res, said))
        check("take back does not touch the running turn", not killed and not task.done())

        mid = store.append_message(sid, "user", "one more thing")
        item = steer_inbox.INBOX.put(sid, "one more thing", message_id=mid)
        steer_inbox.INBOX.take(sid)
        res = await main.sessions_steer_recall(sid, item["id"])
        check("take back after it was read: too late, the history keeps it", res == {"ok": False, "code": "late"}
              and store.get_messages(sid)[-1]["content"] == "one more thing", res)

        item = steer_inbox.INBOX.put(sid, "read this now")
        job = rt.get_job(sid)
        first = await main.sessions_steer_now(sid, item["id"])
        second = await main.sessions_steer_now(sid, item["id"])
        await asyncio.gather(task, return_exceptions=True)
        check("send now: the turn is cut once, by its own tag, and it is not a Stop",
              first == second == {"ok": True} and killed == ["tag-1"] and task.cancelled() and job.interrupted
              and not job.stopped, (first, second, killed))
        check("the cut turn remembers the tools it had started", list(job.steps) == ["read_file a.md"], list(job.steps))
        steer_inbox.INBOX.close(sid, "tag-1", turn)
        check("delete_user_message leaves Javis's answers and other chats alone",
              not store.delete_user_message(sid, store.append_message(sid, "assistant", "hi"))
              and not store.delete_user_message("other", mid))
    finally:
        main._CHAT_RUNTIME, main.cancel_all = old


asyncio.run(_routes())

if _FAILS:
    raise SystemExit(f"{len(_FAILS)} FAILED: {_FAILS}")
print("\nPASS")
