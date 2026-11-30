"""The assistant of a 1:1 chat puts an emoji on the owner's message (owner, 2026-11-30).

    python tests/run.py dm_agent_reactions

Owner: assistants should put a reaction on other people's messages on their own, and only the owner's reactions teach.
In a 1:1 chat the assistant answers every owner message, so it decides in its own turn: a line `JAVIS_REACT: <name>`
that the host strips, then puts on the owner's message once the answer is saved. No engine runs here.
- The line never reaches the owner, the saved answer or the memory; an unknown emoji is dropped.
- Stored as the assistant's reaction on the owner's message (emoji only), written as already projected: no wake reason,
  no judge label, nothing the feedback projector would learn from.
- The chat history carries the chips (`agent_reactions`) on the owner's message; every tab gets `chat_agent_reaction`.
- The owner still reacts only to answers; an assistant only to the owner's messages.
- The prompt tells the assistant about the line on the dashboard only (the one surface that shows the chip).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-dmreact-")
os.environ["BRAINS_DIR"] = tempfile.mkdtemp(prefix="javis-dmreact-brains-")

import main  # noqa: E402
import sessions  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:400]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


ag_dir = main._agents_dir("brain")
ag_dir.mkdir(parents=True, exist_ok=True)
(ag_dir / "lan.md").write_text("---\nname: Lan\nrole: chăm sóc khách\n---\nNói ngắn.\n", encoding="utf-8")

# ═════ the line ═════
clean, v = main._strip_dm_react("Dạ em cảm ơn anh!\nJAVIS_REACT: love\n")
check("the line is stripped and its emoji read", clean == "Dạ em cảm ơn anh!" and v == "love", (clean, v))
clean, v = main._strip_dm_react("JAVIS_REACT: heart\nOk\n  JAVIS_REACT: haha  \nxong")
check("every line goes; an unknown emoji is dropped, the first known one wins", clean == "Ok\nxong" and v == "haha",
      (clean, v))
check("no line: the text is untouched", main._strip_dm_react("Bài đây.") == ("Bài đây.", ""))
for raw_, want_ in (("Dạ.\n<!-- JAVIS_REACT: love -->", ("Dạ.", "love")), ("Ok\nJAVIS_REACT: love.", ("Ok", "love")),
                    ("Ok\n`JAVIS_REACT: love`", ("Ok", "love")), ("Ok\nJAVIS_REACT: <love>", ("Ok", "love")),
                    ("Ok\nJAVIS_REACT: \u2764\ufe0f", ("Ok", "love")), ("Thanks! JAVIS_REACT: haha\nNext", ("Thanks!\nNext", "haha")),
                    ("<!-- JAVIS_REACT: wow -->", ("", "wow"))):
    check(f"every form of the marker is removed: {raw_!r}", main._strip_dm_react(raw_) == want_, main._strip_dm_react(raw_))
box: list = []
out = main._ket_luot_agent("brain", "lan", "cảm ơn em", "Dạ không có gì ạ.\nJAVIS_REACT: love", react_out=box)
check("the end of an assistant turn strips it and hands the emoji back", out == "Dạ không có gì ạ." and box == ["love"],
      (out, box))
check("the CLI caller (no box) still gets the line stripped",
      main._ket_luot_agent("brain", "lan", "hi", "Chào anh\nJAVIS_REACT: like") == "Chào anh")

# ═════ the prompt ═════
p_dash = main._agent_chat_prompt("brain", "lan", conv_sid="s1")
p_tg = main._agent_chat_prompt("brain", "lan", channel="telegram", conv_sid="s1")
check("the dashboard chat tells the assistant about JAVIS_REACT, as a hidden block",
      "<!-- JAVIS_REACT: <name> -->" in p_dash and "love" in p_dash)
check("Telegram (no chips there) does not", "JAVIS_REACT" not in p_tg)

# ═════ storage, frame, history ═════
store = main.get_store()
sid = store.create_session(brain="brain", channel="agent:lan")
u1 = store.append_message(sid, "user", "Cảm ơn em nhiều nhé")
a1 = store.append_message(sid, "assistant", "Dạ không có gì ạ.")
sent = []


async def _pub(ev):
    sent.append(ev)

main._CHAT_RUNTIME.publish = _pub
got = asyncio.run(main._dm_agent_react(store, sid, "brain", "lan", u1, a1, "love"))
rows = store.dm_agent_reactions_for(sid, [u1]).get(u1) or []
check("the emoji sits on the owner's message as the assistant's", len(rows) == 1 and rows[0]["value"] == "love"
      and rows[0]["reactor"].startswith("agent:") and rows[0]["source_kind"] == "member", rows)
logs = store.dm_reaction_log(sid, u1)
check("written as already projected: the feedback projector never learns from it",
      len(logs) == 1 and logs[0]["effect_state"] == "done" and not store.pending_dm_reaction_logs(), logs)
check("the owner's own reaction slot is untouched", store.dm_reaction_of(sid, u1) is None)
check("every tab is told, with the answer id to find the bubble",
      sent and sent[-1]["type"] == "chat_agent_reaction" and sent[-1]["message_id"] == u1
      and sent[-1]["answer_id"] == a1 and sent[-1]["agent_reactions"][0]["name"] == "Lan"
      and sent[-1]["agent_reactions"][0]["value"] == "love", sent)
n = len(sent)
asyncio.run(main._dm_agent_react(store, sid, "brain", "lan", u1, a1, "love"))
check("the same turn again writes and sends nothing more", len(store.dm_reaction_log(sid, u1)) == 1 and len(sent) == n)

u2 = store.append_message(sid, "user", "Tuyệt vời!")
asyncio.run(main._dm_agent_react(store, sid, "brain", "lan", 0, 0, "wow"))
check("no message id (an emoji with no words): the owner's latest message",
      (store.dm_agent_reactions_for(sid, [u2]).get(u2) or [{}])[0].get("value") == "wow")

page = store.get_messages_page(sid, limit=20)
main._gan_reaction(store, sid, page["messages"])
by_id = {m["id"]: m for m in page["messages"]}
check("history: chips on the owner's messages, shaped like the team chat's",
      by_id[u1].get("agent_reactions") == [{"agent_key": rows[0]["reactor"][len("agent:"):], "name": "Lan",
                                            "source_kind": "member", "value": "love", "reasons": [], "comment": ""}],
      by_id[u1].get("agent_reactions"))
check("history: answers keep the owner's reaction field, no agent chips", "reaction" in by_id[a1]
      and "agent_reactions" not in by_id[a1])

# The owner still reacts only to answers; an assistant only to the owner's messages.
try:
    store.set_dm_reaction(sid, u1, value="like", nonce="o1")
    check("owner reaction on an owner message: refused", False)
except sessions.DmReactionError as ex:
    check("owner reaction on an owner message: refused (409)", ex.code == 409)
try:
    store.set_dm_reaction(sid, a1, value="like", nonce="o2", reactor="agent:x", source_kind="member")
    check("assistant reaction on an answer: refused", False)
except sessions.DmReactionError as ex:
    check("assistant reaction on an answer: refused (409)", ex.code == 409)

# Reading main: the dashboard turn puts the emoji after the answer is saved, and also when there are no words.
src = (main.Path(main.__file__)).read_text(encoding="utf-8")
check("the dashboard turn hands the box to the end-of-turn handler", "react_out=_dm_react_box" in src)
check("and reacts after saving the answer, and with no answer", src.count("await _dm_agent_react(store, conv_sid, brain,") == 2)
check("the corrected answer frame says it replaces the turn's answer", '"tts": False, "replace": True,' in src)

print(f"\n{'FAIL' if fails else 'OK'} - {len(fails)} FAIL" if fails else "\nOK")
raise SystemExit(1 if fails else 0)
