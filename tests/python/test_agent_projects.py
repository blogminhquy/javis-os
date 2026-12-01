"""One assistant working on several projects (2026-11-30).

    python tests/run.py agent_projects      (no network, no model)

Owner: "anh muốn đưa toàn bộ phần quản lý project ở bên khung trò chuyện vào khung lịch sử chat của 1 agent để có trải
nghiệm làm việc với 1 agent làm nhiều dự án được". The history column of an assistant (Partners page) gets the project
bar of the Chat page. What is guarded here:
  1. The counts behind that bar belong to the column: an assistant's chats in a project, not Javis's own, and the
     Chat page's counts no longer include an assistant's chats. Deleting a project still names every chat it unlinks.
  2. POST /sessions/new files the new chat into the picked project, and ignores a project that is gone or belongs to
     another brain (the chat still opens).
  3. A turn of a private chat in a project carries the project's instructions, documents and learnt notes, on the
     dashboard and on the CLI / Telegram composition alike; a chat in no project carries nothing new.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-agent-projects-")
os.environ["JAVIS_ALLOWED_HOSTS"] = "testserver"
BR = Path(tempfile.mkdtemp(prefix="javis-agent-projects-brain-"))
OTHER = Path(tempfile.mkdtemp(prefix="javis-agent-projects-other-"))
for root in (BR, OTHER):
    (root / "agents").mkdir()
    (root / "agents" / "lan.md").write_text("---\nname: Lan\nrole: Writer\n---\nYou are Lan, the writer.\n",
                                            encoding="utf-8", newline="\n")

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:400]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


c = TestClient(main.app, base_url="http://127.0.0.1:8080")
store = main.get_store()
B = str(BR)
KEY = main._brain_key(B)

# ============================================================
# 1. Counts per history column
# ============================================================
village = store.create_project("Village", brain=B)
site = store.create_project("Site", brain=B)


def chat(channel, project=None, unread=False):
    sid = store.create_session(brain=KEY, channel=channel)
    if project:
        store.set_project(sid, project)
    store.append_message(sid, "user", "Question")
    store.append_message(sid, "assistant", "Answer")
    if not unread:
        store.mark_read(sid)
    return sid


main_chat = chat("web", village)
lan_a = chat("agent:lan", village, unread=True)
lan_b = chat("agent:lan", village)
lan_c = chat("agent:lan", site)
chat("agent:minh", village, unread=True)
lan_loose = chat("agent:lan", unread=True)


def counts(**kw):
    return {p["id"]: (p["session_count"], p["unread_count"], p["total_count"]) for p in store.list_projects(brain=B, **kw)}


mine = counts()
check("Chat page: a project counts Javis's own chats only", mine[village][0] == 1 and mine[site][0] == 0, mine)
check("Chat page: an assistant's unread chat does not light the folder", mine[village][1] == 0, mine)
lan = counts(channel="agent:lan")
check("Lan's history: Village holds Lan's two chats, Site one", lan[village][0] == 2 and lan[site][0] == 1, lan)
check("Lan's history: the unread dot is Lan's own", lan[village][1] == 1 and lan[site][1] == 0, lan)
check("total_count names every chat a delete would unlink, any channel", lan[village][2] == 4 and mine[village][2] == 4,
      lan)
check("Lan's chats in no project light 'Chưa xếp nhóm' in her history only",
      store.count_unread(brain=[KEY], project="none", channel="agent:lan") == 1
      and store.count_unread(brain=[KEY], project="none") == 0)

store.archive(lan_b)
lan = counts(channel="agent:lan")
check("an archived chat leaves the count as it leaves the list; total_count keeps it for the delete question",
      lan[village][0] == 1 and lan[village][2] == 4
      and len(store.list_sessions(brain=[KEY], project=village, channel="agent:lan")) == 1, lan)
store.archive(lan_b, False)

r = c.get("/projects", params={"brain": B, "channel": "agent:lan", "bots": 1}).json()
got = {p["id"]: p["session_count"] for p in r["projects"]}
check("GET /projects?channel=agent:lan counts that history", got == {village: 2, site: 1}, r)
check("GET /projects?channel=agent:lan: ungrouped dot of that history", r["ungrouped_unread"] == 1, r)
r = c.get("/projects", params={"brain": B}).json()
check("GET /projects without channel keeps the Chat page counts",
      {p["id"]: p["session_count"] for p in r["projects"]} == {village: 1, site: 0} and r["ungrouped_unread"] == 0, r)
r = c.get("/sessions", params={"brain": B, "channel": "agent:lan", "bots": 1, "project": village}).json()
check("the history list filtered on Village holds exactly Lan's Village chats",
      {s["id"] for s in r["sessions"]} == {lan_a, lan_b}, r)
r = c.get("/sessions", params={"brain": B, "channel": "agent:lan", "bots": 1, "project": "none"}).json()
check("'Chưa xếp nhóm' in Lan's history holds her chat in no project", {s["id"] for s in r["sessions"]} == {lan_loose}, r)

# ============================================================
# 2. POST /sessions/new files the chat into the picked project
# ============================================================
r = c.post("/sessions/new", data={"brain": B, "channel": "agent:lan", "project_id": site}).json()
check("a new chat with Lan is born in the picked project", (store.get_session(r["id"]) or {}).get("project_id") == site, r)
r = c.post("/sessions/new", data={"brain": B, "channel": "agent:lan"}).json()
check("without a project it opens in none, as before", not (store.get_session(r["id"]) or {}).get("project_id"), r)
r = c.post("/sessions/new", data={"brain": B, "channel": "agent:lan", "project_id": "gone"}).json()
check("a project that is gone is ignored, the chat still opens",
      r.get("id") and not (store.get_session(r["id"]) or {}).get("project_id"), r)
foreign = store.create_project("Other brain", brain=str(OTHER))
r = c.post("/sessions/new", data={"brain": B, "channel": "agent:lan", "project_id": foreign}).json()
check("a project of another brain is ignored", r.get("id") and not (store.get_session(r["id"]) or {}).get("project_id"), r)
r = c.post("/sessions/new", data={"brain": B, "channel": "agent:nobody", "project_id": site})
check("an unknown assistant is still a 404, project or not", r.status_code == 404, r.text)

# ============================================================
# 3. The turn of a private chat in a project
# ============================================================
store.update_project(site, instructions="SITE_RULE: answer with the site's tone.")
store.add_project_note(site, "SITE_FACT: the launch is in March.", kind="fact", source="owner")
in_site = c.post("/sessions/new", data={"brain": B, "channel": "agent:lan", "project_id": site}).json()["id"]
loose = c.post("/sessions/new", data={"brain": B, "channel": "agent:lan"}).json()["id"]

p_site = main._agent_turn_system_prompt(B, "lan", in_site)
p_loose = main._agent_turn_system_prompt(B, "lan", loose)
check("the assistant keeps its own prompt", "You are Lan, the writer." in p_site, p_site[:300])
check("a chat in a project carries the project's instructions", "SITE_RULE" in p_site, p_site[-1500:])
check("and what was learnt about the project", "SITE_FACT" in p_site, p_site[-1500:])
check("and says whose rules they are and where project facts go",
      "# Project of this chat: Site" in p_site and f'project="{site}"' in p_site and 'agent="lan"' in p_site)
check("a chat in no project carries no project block",
      "SITE_RULE" not in p_loose and "# Project of this chat" not in p_loose)
check("the assistant's own document guide yields to the project in a project chat",
      "a document about that project goes to the project instead" in p_site)
check("no session, no block (a turn before the chat is stored)", main._agent_project_block("lan", "") == "")
store.set_project(loose, site)
check("moving a chat into the project brings the block on its next turn",
      "SITE_RULE" in main._agent_turn_system_prompt(B, "lan", loose))
store.delete_project(site)
check("deleting the project drops the block, the chat stays",
      "SITE_RULE" not in main._agent_turn_system_prompt(B, "lan", loose) and store.get_session(loose))

# The dashboard turn composes the same blocks (test_dm_reactions.py guards the exact order).
import inspect  # noqa: E402
src = inspect.getsource(main)
check("the dashboard agent turn appends the project block too", "+ _agent_project_block(_persona[1], conv_sid)\n" in src)

# ============================================================
# 4. Dashboard wiring (static: the column, the new chat, the chip)
# ============================================================
su = (ROOT / "dashboard" / "sessions-ui.js").read_text(encoding="utf-8")
ws = (ROOT / "dashboard" / "workspace.js").read_text(encoding="utf-8")
check("the compact column (an assistant's history) draws the project bar",
      "(projectsOn() ? '<div class=\"cside-proj\"></div>' : '')" in su
      and su.count("(projectsOn() ? '<div class=\"cside-proj\"></div>' : '')") == 2)
check("a workflow's history stays without projects", "/^(agent|coding):/" in su)
check("each column keeps its own pick; the Chat page keeps its old key",
      'PROJ_KEY + "." + brain() + (channel ? "|" + channel : "")' in su)
check("a chat the dashboard mints is claimed into the Chat page's pick, whatever column is mounted",
      "var p = mainProject();" in su)
check("the row menu offers 'Chuyển vào project' wherever projects are on",
      'if (projectsOn()) h2 += smItem("proj", "folder", "sess.move_to", { more: true });' in su)
check("a new project from an assistant's history opens a chat with that assistant",
      "if (hamTaoMoi) hamTaoMoi();" in su)
check("switching columns hides the other column's counts until this one's arrive",
      "p.unread_count = 0; p.session_count = null;" in su and 'p.session_count == null ? "" : String(p.session_count)' in su)
check("the chip's fallback load asks for the mounted column's counts",
      'fetch("/projects?brain=" + encodeURIComponent(brain()) + chanQuery())' in su)
check("an unsaved chat on the Partners page shows the assistant column's pick",
      "var loc = partnersPageOnScreen() ? curProject() : mainProject();" in su)
check("the Partners page sends the picked project with POST /sessions/new",
      "window.JavisProjects.forChannel(ch)" in ws and "project_id: pid" in ws)
check("the Partners page bar shows the chat's project chip alone (it has its own paperclip)",
      'class="proj-chip-host ws-proj-host" data-proj-only' in ws
      and 'h.hasAttribute("data-proj-only") ? chipHtml : html' in su)

if fails:
    print(f"\nFAIL - test_agent_projects: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_agent_projects")
