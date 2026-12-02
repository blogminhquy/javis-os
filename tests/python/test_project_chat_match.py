"""Chats go into the project they belong to: suggest, assign on request, and by themselves when sure (issue #2045).

    python tests/run.py project_chat_match      (no model, no network)

Issue #2045: a chat had `sessions.project_id`, but only the dashboard could set it and a project carried nothing that
tells which chats are its, so the owner sorted every chat by hand. Covered here:
  1. scoring (project_match): a chat whose words are one project's own is "sure", one with a little evidence "maybe",
     a word several projects share counts for little, and an unrelated chat is "none";
  2. the tool `javis_project`: op=suggest_chats lists unassigned chats of THIS brain only (read only), op=assign_chat
     puts a chat in a project, refuses to move one already in another project without force, takes it out with
     project=none, and every assignment is logged with what it replaced;
  3. the automatic pass at the end of a turn: nothing while the switch is off (the default); with it on a sure chat is
     assigned once with an Undo line, a likely one gets one "may belong to" line, and a chat already in a project or
     already told is left alone;
  4. the dashboard: the switch in the project menu, the line with Undo / "Add to it", their words.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import importlib.util
import json
import os
import tempfile
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="javis-projmatch-")
os.environ["JAVIS_STATE_DIR"] = STATE
BR = Path(tempfile.mkdtemp(prefix="javis-projmatch-brain-")).resolve()
OTHER = Path(tempfile.mkdtemp(prefix="javis-projmatch-other-")).resolve()

import main  # noqa: E402
import project_context as PC  # noqa: E402
import project_match as PM  # noqa: E402
import turn_context  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


spec = importlib.util.spec_from_file_location("javis_project_plugin",
                                              ROOT / "system" / "plugins" / "javis-project" / "plugin.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)
regs = []


class Ctx:
    def __init__(self, vault_root):
        self.vault_root = vault_root
        self.slug = "javis-project"

    def register_tool(self, *a, **kw):
        regs.append((a, kw))

    def register_hook(self, *a, **k):
        pass


plugin.register(Ctx(str(BR)))
(name, desc, handler), kw = regs[0]


def call(args, root=BR):
    return asyncio.new_event_loop().run_until_complete(handler(args, Ctx(str(root))))


st = main.get_store()
lcx = st.create_project("Làng Chài Xưa", brain=str(BR))
st.update_project(lcx, instructions="Bán nước mắm truyền thống, chăm khách mua sỉ và lẻ, giao hàng toàn quốc.")
st.add_project_note(lcx, "nước mắm cá cơm", kind="term", source="owner")
jos = st.create_project("Javis OS", brain=str(BR))
st.update_project(jos, instructions="Phần mềm trợ lý AI, cài đặt VPS, lỗi cập nhật, plugin và chatbot.")
far = st.create_project("Làng Chài Xưa", brain=str(OTHER))   # same name, another brain: never a candidate


def chat(title, *msgs, brain=BR):
    sid = st.get_or_create(None, brain=str(brain), engine="cli", model="x")
    st.rename(sid, title)
    for i, m in enumerate(msgs):
        st.append_message(sid, "user" if i % 2 == 0 else "assistant", m)
    return sid


sure_sid = chat("Đơn nước mắm Làng Chài Xưa", "Khách hỏi giá nước mắm cá cơm Làng Chài Xưa loại 40 độ đạm",
                "Dạ giá sỉ là...")
maybe_sid = chat("Hỏi giá sỉ", "Khách muốn mua sỉ giao toàn quốc")
none_sid = chat("Công thức bánh flan", "Chỉ mình cách làm bánh flan mềm")
other_sid = chat("Đơn nước mắm Làng Chài Xưa", "nước mắm cá cơm Làng Chài Xưa", brain=OTHER)
in_jos = chat("Lỗi cập nhật VPS", "Javis OS báo lỗi cập nhật trên VPS")
st.set_project(in_jos, jos)

root = main._project_brain_root(str(BR))
same = main._same_project_brain
projects = PM.brain_projects(st, root, same)
check("only this brain's projects are candidates", {p["id"] for p in projects} == {lcx, jos}, projects)

# 1. Scoring.
j = PM.judge(st, st.get_session(sure_sid), projects)
check("a chat in one project's own words is sure", j["tier"] == "sure" and j["project"]["id"] == lcx, j)
j = PM.judge(st, st.get_session(maybe_sid), projects)
check("a chat with a little evidence is only maybe", j["tier"] == "maybe" and j["project"]["id"] == lcx, j)
check("an unrelated chat is none", PM.judge(st, st.get_session(none_sid), projects)["tier"] == "none")
prof = {"a": {"phan": 1.0, "mem": 1.0}, "b": {"phan": 1.0}}
r = PM.score_chat([({"phan"}, 3.0)], prof, PM._spread(prof))
check("a word two projects share counts half", r and r[0]["score"] == 1.5, r)

# 2. The tool.
check("the tool offers the new ops", "op=suggest_chats" in desc and "op=assign_chat" in desc
      and {"suggest_chats", "assign_chat"} <= set(kw["schema"]["properties"]["op"]["enum"]))
out = call({"op": "suggest_chats"})
check("suggest lists the sure chat first, with its project and why", out.index(sure_sid) < out.index(maybe_sid)
      and "[sure]" in out and "Làng Chài Xưa" in out, out)
check("suggest never lists a chat of another brain, one already in a project or one with no match",
      other_sid not in out and in_jos not in out and none_sid not in out, out)
check("suggest changes nothing", not st.get_session(sure_sid).get("project_id"))
out = call({"op": "assign_chat", "session_id": sure_sid, "project": "Làng Chài Xưa"})
check("assign puts the chat in the project of this brain", st.get_session(sure_sid).get("project_id") == lcx
      and "Hoàn tác" in out, out)
out = call({"op": "assign_chat", "session_id": in_jos, "project": lcx})
check("a chat already in another project is not moved without force",
      out.startswith("ERROR") and st.get_session(in_jos)["project_id"] == jos, out)
out = call({"op": "assign_chat", "session_id": in_jos, "project": lcx, "force": True})
check("with force (the owner said so) it moves", st.get_session(in_jos)["project_id"] == lcx, out)
call({"op": "assign_chat", "session_id": in_jos, "project": jos, "force": True})
out = call({"op": "assign_chat", "session_id": sure_sid, "project": "none"})
check("project=none takes it out", not st.get_session(sure_sid).get("project_id"), out)
out = call({"op": "assign_chat", "session_id": other_sid, "project": lcx})
check("a chat of another brain is refused", out.startswith("ERROR") and not st.get_session(other_sid).get("project_id"),
      out)
check("assigning needs a project", call({"op": "assign_chat", "session_id": maybe_sid}).startswith("ERROR"))
log = [json.loads(x) for x in (Path(STATE) / PM.ASSIGN_LOG).read_text(encoding="utf-8").splitlines()]
check("every assignment is logged with what it replaced", any(e["session_id"] == in_jos and e["from"] == jos
                                                              and e["to"] == lcx for e in log), log[-3:])

# 3. The automatic pass.
off = {"chat": {}}
on = {"chat": {"auto_project": True}}
check("switch off (the default): nothing happens", PM.after_turn(st, root, same, sure_sid, off) == []
      and not st.get_session(sure_sid).get("project_id"))
items = PM.after_turn(st, root, same, sure_sid, on)
check("switch on, sure: assigned, with an Undo line", items and items[0]["act"] == "moved"
      and st.get_session(sure_sid).get("project_id") == lcx, items)
blk = PM.receipt_block(items, "brain")
check("the line is a JAVIS_DOI block the chat draws", blk.startswith("<!-- JAVIS_DOI: ") and '"chat_project"' in blk
      and sure_sid in blk, blk)
items = PM.after_turn(st, root, same, maybe_sid, on)
check("switch on, maybe: one suggestion, the chat stays put", items and items[0]["act"] == "suggest"
      and items[0]["pid"] == lcx and not st.get_session(maybe_sid).get("project_id"), items)
check("each chat is told once", PM.after_turn(st, root, same, maybe_sid, on) == [])
check("a chat already in a project is left alone", PM.after_turn(st, root, same, in_jos, on) == [])
src = (SERVER / "main.py").read_text(encoding="utf-8")
check("the web chat runs the pass after the change receipt", "project_match.after_turn, store, _project_brain_root(brain)"
      in src and src.index("project_match.after_turn") > src.index("change_receipt.receipt_block(_doi"))
check("the switch is saved from the menu and read by the sidebar",
      'if "auto_project" in patch:' in src and '"auto_project": project_match.auto_on()' in src)

# 4. Dashboard.
ui = (ROOT / "dashboard/sessions-ui.js").read_text(encoding="utf-8")
check("the project menu has the switch", 'window.t("sess.auto_project")' in ui and "toggleAutoProject()" in ui
      and 'JSON.stringify({ auto_project: want })' in ui)
doi = (ROOT / "dashboard/chat-doi.js").read_text(encoding="utf-8")
check("the line draws Undo for a chat put in a project and Add for a suggestion",
      '"chat_project"' in doi and "doi-proj" in doi and '"/sessions/" + encodeURIComponent(id) + "/project"' in doi)
for lang in ("vi", "en"):
    d = json.loads((ROOT / f"dashboard/i18n/{lang}.json").read_text(encoding="utf-8"))
    keys = ("sess.auto_project", "sess.auto_project_on", "sess.auto_project_off", "sess.auto_project_fail",
            "doi.moved", "doi.suggest", "doi.k_project", "doi.apply", "doi.applied")
    check(f"its words exist in {lang}", all(d.get(k) for k in keys), [k for k in keys if not d.get(k)])

if fails:
    print(f"\nFAIL - test_project_chat_match: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_project_chat_match: all pass")
