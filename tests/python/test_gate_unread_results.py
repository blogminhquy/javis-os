"""Javis Gate: finished work the outside AI has not read rides on its next Gate call, whatever the tool (#1924).

    python tests/run.py gate_unread_results -v      (no network)

Issue #1924: ChatGPT polls javis_chat_result for about 10 minutes, then stops. Javis finishes later and rings the
owner's phone, but the owner still had to type "check Javis results" in ChatGPT before it read the answer. Now any Gate
tool call carries an `unread_results` field with the finished, unread results of that AI, so the next time it touches
Javis the result reaches it. Runs the real web chat loop (`main._chat_socket`) with a fake OpenRouter and locks:
1. A finished, unread result rides on another Gate tool's result, once, with id, after_id and a preview.
2. Another AI never sees it; javis_chat_updates keeps its own full list and gets no extra field.
3. Running work, and a job still waiting for its own reply, are left out and stay unread.
4. At most UNREAD_MAX_ITEMS per call, the rest on the next call; never marked read unseen.
5. A text result (any hub tool) gets one tagged line; an ERROR result keeps its prefix.
6. GATE_INSTRUCTIONS tells the AI to report it first.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
os.environ["JAVIS_API_STREAM_TOOLS"] = "0"
import tempfile
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-gate-unread-")
os.environ["JAVIS_STATE_DIR"] = _STATE

import main  # noqa: E402
import engine  # noqa: E402
import chat_bridge as CB  # noqa: E402
import mcp_hub  # noqa: E402
from chat_runtime import ChatRuntime  # noqa: E402

_fails = []


def check(name, cond, info=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or info is None else f"  ({info})"))
    if not cond:
        _fails.append(name)


class _Resp:
    def __init__(self, data):
        self.status_code, self._data, self.text, self.headers = 200, data, json.dumps(data), {}

    def json(self):
        return self._data


DELAY = {"s": 0.02}


class _FakeClient:
    """Like OpenRouter: answers "DONE: <last line of the owner's message>"."""

    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, headers=None, json=None):
        msgs = (json or {}).get("messages") or []
        last = next((m.get("content") for m in reversed(msgs) if m.get("role") == "user"), "")
        line = str(last or "").strip().splitlines()[-1] if str(last or "").strip() else ""
        await asyncio.sleep(DELAY["s"])
        return _Resp({"choices": [{"message": {"content": "DONE: " + line[:120]}}],
                      "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


RUNTIME = ChatRuntime()
main._CHAT_RUNTIME = RUNTIME
main.cfgmod.gate_active = lambda: False
main._chat_provider = lambda _cfg: ("openrouter", "api", "test-key", "test-model")
main._reasoning_level = lambda _cfg: "off"
main.log_conversation = lambda brain, u, j: None
main.usage_store.record = lambda *a, **k: None
engine.httpx.AsyncClient = _FakeClient


async def _none(*a, **k):
    return None


async def _false(*a, **k):
    return False
main._schedule_cancel_action = _none
main.compaction.maybe_compact = _false
main.learn_feature.enqueue = _none

BELL = []


async def _bell(owner_chat, text, **kw):
    BELL.append({"chat": owner_chat, "text": text})
    return {"id": f"n{len(BELL)}"}
main._bo_vao_hom_thu = _bell
CB.CHO_DOC_S = 3600.0   # the bell is not what this file tests

BRAIN = main._brain_key(str(Path(tempfile.mkdtemp(prefix="brain-gate-unread-")).resolve()))
ss = main.get_store()
CHATS = [ss.create_session(brain=BRAIN, engine="test", model="test", title=f"Chat {i}") for i in range(5)]

asyncio.set_event_loop(asyncio.new_event_loop())


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def call(name, args, gate=None, mode="full"):
    res = run(mcp_hub._handle_one({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                   "params": {"name": name, "arguments": args}}, mode,
                                  gate=gate or {"source": "ChatGPT"}))
    return res["result"]["content"][0]["text"], res["result"]["isError"]


def wait_done(sid, limit=10.0):
    async def _wait():
        for _ in range(int(limit / 0.05)):
            if not RUNTIME.get_job(sid):
                return True
            await asyncio.sleep(0.05)
        return False
    return run(_wait())


def send_and_finish(sid, text):
    txt, err = call("javis_chat_send", {"id": sid, "message": text, "wait_seconds": 0})
    sent = json.loads(txt) if not err else {}
    wait_done(sid)
    run(asyncio.sleep(1.2))   # past the one-second look that tells a queued message from a finished turn
    return sent


def send_direct(sid, text):
    r = run(CB.gui(sid, text, "ChatGPT"))
    wait_done(sid)
    run(asyncio.sleep(1.2))
    return r


# ============================================================
# 1. A finished, unread result rides on the next Gate call, once
# ============================================================
sent = send_and_finish(CHATS[0], "Write the Tet ad plan.")
check("send without waiting: started", sent.get("mode") == "started", sent)
check("the chat holds unread Gate work", CB.co_viec(CHATS[0]))

txt, err = call("javis_chat_find", {"query": "Chat"}, gate={"source": "Claude"})
check("another AI never gets ChatGPT's result", not err and "unread_results" not in json.loads(txt), txt[:200])

txt, err = call("javis_chat_find", {"query": "Chat"})
data = json.loads(txt) if not err else {}
extra = data.get("unread_results") or {}
items = extra.get("items") or []
check("an unrelated Gate tool carries unread_results", not err and len(items) == 1, txt[:400])
it = items[0] if items else {}
check("the item names the chat, after_id and status done",
      it.get("id") == CHATS[0] and it.get("after_id") == sent.get("after_id") and it.get("status") == "done", it)
check("the preview holds Javis's answer", "Tet ad plan" in it.get("preview", ""), it)
check("the hint says tell the owner first and how to read it in full",
      "Tell the owner" in extra.get("hint", "") and "javis_chat_result" in extra.get("hint", ""), extra)
check("the tool's own result is still there", isinstance(data.get("results"), list), list(data))
check("handed over: the chat holds no unread Gate work", not CB.co_viec(CHATS[0]))

txt, err = call("javis_chat_find", {"query": "Chat"})
check("delivered once: the next call has no unread_results", not err and "unread_results" not in json.loads(txt))
txt, err = call("javis_chat_result", {"id": CHATS[0], "after_id": sent["after_id"], "wait_seconds": 0})
d = json.loads(txt) if not err else {}
check("the full answer is still one javis_chat_result away", d.get("status") == "done"
      and "Tet ad plan" in d.get("answer", ""), txt[:300])

# ============================================================
# 2. javis_chat_updates keeps its own list, without the extra field
# ============================================================
sent1 = send_and_finish(CHATS[1], "Plan the Zalo channel.")
txt, err = call("javis_chat_updates", {})
d = json.loads(txt) if not err else {}
check("javis_chat_updates: full list, no unread_results field", "unread_results" not in d
      and [x.get("id") for x in d.get("items") or []] == [CHATS[1]], txt[:300])

# ============================================================
# 3. Running work and a job still waiting for its reply stay unread
# ============================================================
DELAY["s"] = 1.5


async def _running():
    r = await CB.gui(CHATS[2], "A long job.", "ChatGPT")
    await asyncio.sleep(0.3)
    out = CB.attach_unread("javis_chat_find", json.dumps({"ok": True}), "ChatGPT")
    return r, out
r, out = run(_running())
check("running work does not ride along", "unread_results" not in json.loads(out), out[:200])
check("and stays unread", CB.co_viec(CHATS[2]))
wait_done(CHATS[2])
DELAY["s"] = 0.02
run(CB.ket_qua(CHATS[2], r["after_id"], 5))

CB._them_viec(ss.get_session(CHATS[3]), 10 ** 9, "ChatGPT")   # a queued message whose own turn has not answered yet
out = CB.attach_unread("javis_chat_find", json.dumps({"ok": True}), "ChatGPT")
check("a job with no reply after its own message does not ride along", "unread_results" not in json.loads(out))
check("and stays unread for javis_chat_updates", CB.co_viec(CHATS[3]))
CB._da_doc(CHATS[3], 0)

# ============================================================
# 4. At most UNREAD_MAX_ITEMS per call, the rest next time
# ============================================================
CB.UNREAD_MAX_ITEMS = 2
for i in (0, 1, 4):
    send_direct(CHATS[i], f"Write draft {i}.")   # not through the hub: each hub call would pick up the one before
first = json.loads(CB.attach_unread("javis_chat_find", "{}", "ChatGPT")).get("unread_results") or {}
second = json.loads(CB.attach_unread("javis_chat_find", "{}", "ChatGPT")).get("unread_results") or {}
third = json.loads(CB.attach_unread("javis_chat_find", "{}", "ChatGPT"))
ids = [x["id"] for x in first.get("items") or []] + [x["id"] for x in second.get("items") or []]
check("two on the first call, the third on the next", len(first.get("items") or []) == 2
      and len(second.get("items") or []) == 1 and sorted(ids) == sorted([CHATS[0], CHATS[1], CHATS[4]]), ids)
check("then nothing", "unread_results" not in third)
check("every preview is bounded", all(len(x.get("preview", "")) <= CB.UNREAD_PREVIEW_CHARS + 2
                                      for x in (first.get("items") or []) + (second.get("items") or [])))

# ============================================================
# 5. Text and ERROR results
# ============================================================
send_direct(CHATS[4], "One more.")
out = CB.attach_unread("pos_report", "ERROR: the POS is offline", "ChatGPT")
check("an ERROR result keeps its prefix and gets one tagged line",
      out.startswith("ERROR: the POS is offline") and "\n\n[unread_results] {" in out, out[:300])
tail = json.loads(out.split("[unread_results] ", 1)[1]) if "[unread_results] " in out else {}
check("the tagged line is JSON with the item", [x["id"] for x in tail.get("items") or []] == [CHATS[4]], tail)
check("nothing unread: a result is returned unchanged",
      CB.attach_unread("pos_report", "plain text", "ChatGPT") == "plain text")
check("no source: unchanged", CB.attach_unread("pos_report", "plain text", "") == "plain text")

# The review of the PR found the hub attached unread work only to the Gate's chat tools: the line for every other tool
# sat after the Gate's own return. Call a non-chat tool through the hub itself, the way ChatGPT would.
send_direct(CHATS[4], "And another.")
txt, _ = call("javis_list_dir", {"path": "."})
check("a non-chat Javis tool called through the Gate carries unread_results",
      "[unread_results] {" in txt or '"unread_results"' in txt, txt[:300])
check("and only once", "unread_results" not in call("javis_list_dir", {"path": "."})[0])

# ============================================================
# 6. The instructions, and no dashes
# ============================================================
check("GATE_INSTRUCTIONS tells the AI to report unread_results first",
      "unread_results" in CB.GATE_INSTRUCTIONS and "before anything else" in CB.GATE_INSTRUCTIONS)
for f in ("chat_bridge.py", "mcp_hub.py"):
    text = (SERVER / f).read_text(encoding="utf-8")
    check(f"{f}: no em dash or en dash", chr(0x2014) not in text and chr(0x2013) not in text)
check("no bell rang during this file", BELL == [], BELL)

print()
print("ALL PASS" if not _fails else f"{len(_fails)} FAIL: {_fails}")
raise SystemExit(1 if _fails else 0)
