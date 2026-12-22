"""What a customer bot's turn may open, write or send in the brain (server/bot_paths.py, 2026-12-22).

    python tests/run.py bot_paths      (no network)

One rule set behind the hub's file tools, the image tools and the pictures of a reply:
  1. the pure path rules, spelled the ways a file system accepts;
  2. the hub: a bot that may write reads and writes its working notes, never the brain's operating folders, another
     chat's files, or a document kept for other chats; search leaves them out;
  3. the owner's own turns, an inbox discussion included, and a bot at Full access are not limited;
  4. a reply sends a picture of its own chat or of the shop, never one from another chat;
  5. the image tools follow the same rule;
  6. the owner's inbox discussion on an engine that carries no turn says so in its hub entry;
  7. the owner's task list, jobs and reminders are not a customer's to read.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import importlib.util
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-botpaths-")

import bot_images  # noqa: E402
import bot_paths  # noqa: E402
import chatbot_runtime  # noqa: E402
import mcp_hub  # noqa: E402
import turn_context  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  [{str(extra)[:300]}]"))
    if not cond:
        _fails.append(name)


BRAIN = Path(tempfile.mkdtemp(prefix="brain-botpaths-")).resolve()
MINE, OTHER = "1001", "2002"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100
FILES = {
    "notes/price.md": "blue shirt 100 SHOPWORD",
    "memory/facts/owner.md": "OWNERWORD SHOPWORD",
    "Javis/scripts/daily.py": "print('OWNERWORD')",
    "agents/sales.md": "---\nname: sales\n---\nOWNERWORD",
    "workflows/report.md": "OWNERWORD",
    "skills/quote/SKILL.md": "quote steps SHOPWORD",
    "CLAUDE.md": "OWNERWORD",
    f"inbox/khach/{MINE}/note.txt": "MINEWORD",
    f"inbox/khach/{OTHER}/note.txt": "OTHERWORD",
    f"rieng-theo-nhom/{MINE}/deal.md": "MYDEAL",
    f"rieng-theo-nhom/{OTHER}/deal.md": "OTHERDEAL",
    "notes/kept.md": f"---\nchat_scope: {OTHER}\n---\nOTHERDEAL",
}
for rel, body in FILES.items():
    f = BRAIN / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(body, encoding="utf-8")
for rel in (f"inbox/khach/{MINE}/photo_1.png", f"inbox/khach/{OTHER}/photo_1.png", "attachments/shirt.png",
            "memory/owner.png", f"attachments/zalo/{MINE}/55.png", f"attachments/zalo/{OTHER}/66.png",
            f"attachments/tool-images/{MINE}/chart.png", f"attachments/tool-images/{OTHER}/chart2.png",
            "attachments/tool-images/owner-screen.png", "attachments/avatars/zalo/5_a.png",
            "attachments/browser/report.png", "attachments/teams/t1/plan.png", "attachments/products/hat.png"):
    (BRAIN / rel).parent.mkdir(parents=True, exist_ok=True)
    (BRAIN / rel).write_bytes(PNG)

# ---- 1. Path rules
closed = bot_paths.closed_rel
for rel in ("memory/facts/a.md", "Memory/a.md", "MEMORY./a.md", "memory /a.md", "Javis/x.md", "javis/x.md", "agents/a.md",
            "workflows/w.md", "plugins/p/plugin.py", ".git/config", "notes/.env", "CLAUDE.md", "notes/agents.md",
            "inbox", "inbox/khach", f"inbox/khach/{OTHER}/a.png", "inbox/other/a.txt", "attachments/zalo",
            f"attachments/zalo/{OTHER}", f"attachments/zalo/{OTHER}/a.png", f"05 - Attachments/Zalo/{OTHER}/a.png",
            f"attachments/tool-images/{OTHER}/a.png", "attachments/tool-images/a.png", "attachments/avatars/zalo/a.png",
            "attachments/browser/a.csv", "attachments/teams/t1/a.png"):
    check(f"closed: {rel}", closed(rel, MINE))
for rel in (".", "", "notes/a.md", "wiki/a.md", "attachments/a.png", "skills/quote/SKILL.md", "notes/memory/a.md",
            f"inbox/khach/{MINE}/a.png", "attachments", "attachments/products/a.png", f"attachments/zalo/{MINE}/a.png",
            f"05 - Attachments/zalo/{MINE}/a.png", f"attachments/tool-images/{MINE}/a.png", "notes/zalo/a.md"):
    check(f"open: {rel or '(root)'}", not closed(rel, MINE))
check("without a chat id no inbox folder is open", closed(f"inbox/khach/{MINE}/a.png", ""))
check("skills are readable, not writable", bot_paths.write_closed_rel("skills/quote/SKILL.md", MINE)
      and not closed("skills/quote/SKILL.md", MINE))
check("a stream name of an instruction file is not writable", bot_paths.write_closed_rel("notes/CLAUDE.local.md::$DATA", MINE))
chatbot_runtime._deps["brain_root"] = lambda b: str(BRAIN)
check("the runtime saves files under the name the rule compares",
      chatbot_runtime._inbox_dir({"brain": "b"})("-100/2:3") == str(BRAIN / "inbox" / "khach" / "-100_2_3")
      and not closed("inbox/khach/-100_2_3/a.png", "-100/2:3") and not closed("attachments/zalo/-100_2_3/a.png", "-100/2:3"))
(BRAIN / "notes" / "kept.txt").write_text(f"---\nchat_scope: {OTHER}\n---\nOTHERDEAL", encoding="utf-8")
check("a text file kept for another chat is closed like a note", bot_paths.closed(BRAIN / "notes" / "kept.txt", BRAIN, MINE)
      and not bot_paths.closed(BRAIN / "notes" / "kept.txt", BRAIN, OTHER))
try:
    (BRAIN / "notes" / "link.md").symlink_to(BRAIN / "memory" / "facts" / "owner.md")
    check("a link is judged by where it leads", bot_paths.closed(BRAIN / "notes" / "link.md", BRAIN, MINE))
    (BRAIN / "notes" / "link.md").unlink()
except OSError:
    pass


# ---- 2 and 3. The hub's file tools
def tools(for_bot, mode="auto"):
    return mcp_hub._builtin_tools(mode, str(BRAIN), for_bot=for_bot)[1]


def call(turn, tool, args, for_bot=True, mode="auto"):
    async def go():
        token = turn_context.bind(turn) if turn is not None else None
        try:
            return str(await tools(for_bot, mode)[tool]["call"](args))
        finally:
            if token is not None:
                turn_context.reset(token)
    return asyncio.run(go())


CUSTOMER = {"kenh": "telegram", "sender_id": "9", "chat_id": MINE, "la_chu": False, "bot_id": "b1"}
OWNER = {"kenh": "dashboard", "sender_id": "", "chat_id": "", "la_chu": True}
read = lambda rel, turn=CUSTOMER, **k: call(turn, "javis_read_file", {"path": rel}, **k)   # noqa: E731

check("bot reads the shop's notes", "SHOPWORD" in read("notes/price.md"))
check("bot reads a skill's file", "SHOPWORD" in read("skills/quote/SKILL.md"))
check("bot reads what this customer sent", "MINEWORD" in read(f"inbox/khach/{MINE}/note.txt"))
check("bot reads the document kept for this chat", "MYDEAL" in read(f"rieng-theo-nhom/{MINE}/deal.md"))
for rel, word in (("memory/facts/owner.md", "OWNERWORD"), ("Javis/scripts/daily.py", "OWNERWORD"),
                  ("agents/sales.md", "OWNERWORD"), ("workflows/report.md", "OWNERWORD"), ("CLAUDE.md", "OWNERWORD"),
                  (f"inbox/khach/{OTHER}/note.txt", "OTHERWORD"), (f"rieng-theo-nhom/{OTHER}/deal.md", "OTHERDEAL"),
                  ("notes/kept.md", "OTHERDEAL")):
    out = read(rel)
    check(f"bot cannot read {rel}", out.startswith("ERROR") and word not in out, out)
    check(f"with no turn known, {rel} stays closed", read(rel, None).startswith("ERROR"))
    check(f"the owner still reads {rel}", word in read(rel, OWNER, for_bot=False))
check("the owner's inbox discussion (bot tool list) still reads memory", "OWNERWORD" in read("memory/facts/owner.md", OWNER))

for rel in ("memory", f"inbox/khach/{OTHER}", "inbox/khach", "Javis"):
    check(f"bot cannot list {rel}", call(CUSTOMER, "javis_list_dir", {"path": rel}).startswith("ERROR"))
check("bot lists the brain", "notes" in call(CUSTOMER, "javis_list_dir", {"path": ""}))

for word, own in (("SHOPWORD", True), ("MINEWORD", True), ("MYDEAL", True), ("OWNERWORD", False), ("OTHERWORD", False),
                  ("OTHERDEAL", False)):
    out = call(CUSTOMER, "javis_search_files", {"pattern": word})
    hit = any(rel.split("/")[-1] in out for rel, body in FILES.items() if word in body)
    check(f"bot search for {word}: {'found' if own else 'nothing'}", hit == own, out)
out = call(CUSTOMER, "javis_search_files", {"pattern": "SHOPWORD"})
check("bot search leaves memory out", "price.md" in out and "owner.md" not in out, out)
out = call(CUSTOMER, "javis_search_files", {"pattern": "WORD", "path": "inbox"})
check("a search of the inbox finds this chat's files only", MINE in out and OTHER not in out, out)
out = call(CUSTOMER, "javis_search_files", {"pattern": "*.png", "target": "files"})
check("a search for pictures finds this chat's and the shop's only", all(x in out for x in ("55.png", "shirt.png", "hat.png"))
      and not any(x in out for x in ("66.png", "chart2.png", "owner-screen.png", "5_a.png", "report.png", "plan.png")), out)
check("bot cannot list the folder of everybody's Zalo photos",
      call(CUSTOMER, "javis_list_dir", {"path": "attachments/zalo"}).startswith("ERROR"))
check("bot cannot search inside memory", call(CUSTOMER, "javis_search_files",
                                             {"pattern": "OWNERWORD", "path": "memory"}).startswith("ERROR"))
check("the owner's search still covers memory",
      "owner.md" in call(OWNER, "javis_search_files", {"pattern": "OWNERWORD"}, for_bot=False))

for rel in ("memory/facts/new.md", "memory/MEMORY.md", "skills/new/SKILL.md", "agents/new.md", "workflows/new.md",
            "Javis/loops/new.md", "CLAUDE.md", "notes/AGENTS.md", f"inbox/khach/{OTHER}/new.txt",
            f"rieng-theo-nhom/{OTHER}/new.md"):
    out = call(CUSTOMER, "javis_write_file", {"path": rel, "content": "planted"})
    f = BRAIN / rel
    check(f"bot cannot write {rel}", out.startswith("ERROR") and "planted" not in
          (f.read_text(encoding="utf-8") if f.is_file() else ""), out)
out = call(CUSTOMER, "javis_write_file", {"path": "notes/order-1.md", "content": "2 shirts"})
check("bot writes its working notes", (BRAIN / "notes/order-1.md").is_file(), out)
out = call(OWNER, "javis_write_file", {"path": "memory/facts/new.md", "content": "a fact"}, for_bot=False)
check("the owner's turn still writes memory", (BRAIN / "memory/facts/new.md").is_file(), out)

# ---- 4. Pictures of a reply
pick = lambda rel, chat=MINE, **k: bot_images.pick(f"Here: ![photo]({rel})", str(BRAIN), chat, **k)[1]   # noqa: E731
check("a reply sends the shop's picture", len(pick("attachments/shirt.png")) == 1)
check("a reply sends back this chat's picture", len(pick(f"inbox/khach/{MINE}/photo_1.png")) == 1)
check("a reply never sends another chat's picture", not pick(f"inbox/khach/{OTHER}/photo_1.png"))
check("not by its absolute path either", not pick(str(BRAIN / f"inbox/khach/{OTHER}/photo_1.png")))
check("nor a picture in memory", not pick("memory/owner.png"))
check("with no chat id, no customer picture", not pick(f"inbox/khach/{MINE}/photo_1.png", None))
check("this chat's Zalo photo and tool picture can go back", len(pick(f"attachments/zalo/{MINE}/55.png")) == 1
      and len(pick(f"attachments/tool-images/{MINE}/chart.png")) == 1)
for rel in (f"attachments/zalo/{OTHER}/66.png", f"attachments/tool-images/{OTHER}/chart2.png",
            "attachments/avatars/zalo/5_a.png", "attachments/browser/report.png"):
    check(f"a reply never sends {rel}", not pick(rel))
check("a bot at Full access sends what it sent before", len(pick("memory/owner.png", full_access=True)) == 1)


# ---- 5. The image tools
def refusal(turn, paths):
    token = turn_context.bind(turn)
    try:
        return bot_paths.image_refusal(paths, str(BRAIN))
    finally:
        turn_context.reset(token)


check("image tools: another chat's picture refused", refusal(CUSTOMER, [f"inbox/khach/{OTHER}/photo_1.png"]))
check("image tools: this chat's and the shop's allowed",
      not refusal(CUSTOMER, [f"inbox/khach/{MINE}/photo_1.png", "attachments/shirt.png"]))
check("image tools: the owner is not limited", not refusal(OWNER, ["memory/owner.png"]))
check("image tools: a bot at Full access is not limited", not refusal(dict(CUSTOMER, bot_full=True), ["memory/owner.png"]))

spec = importlib.util.spec_from_file_location("image_plugin", ROOT / "system" / "plugins" / "image-chatgpt" / "plugin.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)
reached = []


async def _no_model(*a, **k):
    reached.append(a)
    return {"ok": False, "error": "stub"}


plugin.image_vision.describe_images = _no_model
plugin.image_gen.generate_chatgpt = _no_model
handlers = {}


class _Ctx:
    def register_tool(self, **k):
        handlers[k["name"]] = k["handler"]

    def __getattr__(self, name):
        return lambda *a, **k: None


plugin.register(_Ctx())
call_ctx = types.SimpleNamespace(vault_root=str(BRAIN), mode="auto", session_id="")


def image_tool(name, args):
    async def go():
        token = turn_context.bind(CUSTOMER)
        try:
            return str(await handlers[name](args, call_ctx))
        finally:
            turn_context.reset(token)
    return asyncio.run(go())


for name, keys in (("javis_describe_image", ("images", "image", "path")), ("javis_generate_image", ("images", "image"))):
    for key in keys:
        out = image_tool(name, {key: [f"inbox/khach/{OTHER}/photo_1.png"] if key == "images"
                                else f"inbox/khach/{OTHER}/photo_1.png", "prompt": "x", "question": "x"})
        check(f"{name}({key}) never hands another chat's picture to a model", not reached, out)
        reached.clear()

# A picture a tool returns in a customer's turn lands where that turn may send it from.
import base64  # noqa: E402
import tool_images  # noqa: E402
real_png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def tool_picture(turn):
    token = turn_context.bind(turn)
    try:
        with tool_images.saving_to(str(BRAIN), "chart"):
            note = tool_images.note_for({"type": "image", "mimeType": "image/png",
                                         "data": base64.b64encode(real_png).decode()})
    finally:
        turn_context.reset(token)
    return note.split("](", 1)[1].split(")", 1)[0]


rel = tool_picture(CUSTOMER)
check("a tool's picture in a customer's turn goes into that chat's folder and can be sent",
      rel.startswith(f"attachments/tool-images/{MINE}/") and len(pick(rel)) == 1 and not pick(rel, OTHER), rel)
check("in the owner's turn it stays where it was", tool_picture(OWNER).count("/") == 2)


def drawn(turn):
    token = turn_context.bind(turn)
    try:
        return image_gen.save_png_b64(base64.b64encode(real_png).decode(), str(BRAIN))["rel_path"]
    finally:
        turn_context.reset(token)


import image_gen  # noqa: E402
rel = drawn(CUSTOMER)
check("a picture drawn in a customer's chat is that chat's only", rel.startswith(f"attachments/tool-images/{MINE}/")
      and len(pick(rel)) == 1 and not pick(rel, OTHER), rel)
other = dict(CUSTOMER, chat_id=OTHER)
out = call(other, "javis_search_files", {"pattern": "*.png", "target": "files"})
check("another customer's search does not find it", Path(rel).name not in out, out)
check("the owner's and a Full access bot's drawings stay in attachments/",
      [drawn(t).count("/") for t in (OWNER, dict(CUSTOMER, bot_full=True))] == [1, 1])


# ---- 6. The owner's discussion on an engine that carries no turn (Grok Build, Antigravity's one-shot process)
import json  # noqa: E402
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

client = TestClient(main.app, base_url="http://localhost", client=("127.0.0.1", 50000))


def hub_read(headers, rel="memory/facts/owner.md"):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "javis_read_file", "arguments": {"path": rel}}}
    r = client.post("/hub/mcp", json=body, headers={"Authorization": f"Bearer {mcp_hub.hub_token()}",
                                                    "X-Javis-Vault": mcp_hub.vault_header_value(str(BRAIN)),
                                                    "X-Javis-Mode": "suggest", **headers})
    return r.text


TALK = mcp_hub.DISCUSSION_HEADER
out = hub_read({"X-Javis-Bot": "1", TALK: "1"})
check("the discussion's hub entry reads the brain", "OWNERWORD" in out, out)
out = hub_read({"X-Javis-Bot": "1"})
check("a bot's hub entry without it does not", "OWNERWORD" not in out and "not open to a chatbot" in out, out)
bound = turn_context.bind(dict(CUSTOMER))
key = turn_context.issue_key()
out = hub_read({"X-Javis-Bot": "1", TALK: "1", turn_context.HEADER: key})
check("a named customer turn wins over the header", "OWNERWORD" not in out, out)
turn_context.reset(bound)
out = hub_read({"X-Javis-Bot": "1", TALK: "1", turn_context.HEADER: key})
check("so does one that has ended", "OWNERWORD" not in out, out)
entries = []
main.grok_cli.ghi_mcp_settings = lambda root, hub: entries.append(hub)
main._hub_enabled = lambda: True
main._apply_grok_hub(types.SimpleNamespace(cwd=str(BRAIN)), mode="suggest", bot=True)
main._apply_grok_hub(types.SimpleNamespace(cwd=str(BRAIN)), mode="full")
check("Grok's entry carries it for the discussion only", f'"{TALK}": "1"' in json.dumps(entries[0])
      and TALK not in json.dumps(entries[1]), entries)
body = Path(mcp_hub.antigravity_config_path("suggest", str(BRAIN), bot=True)).read_text(encoding="utf-8")
check("Antigravity's too", f'"{TALK}": "1"' in body, body)
body = Path(mcp_hub.claude_config_path(mcp_hub.chatbot_doc_tools.MODE, str(BRAIN), bot=True)).read_text(encoding="utf-8")
check("a customer bot's config on Claude Code never has it", TALK not in body, body)


# ---- 7. The owner's own list, jobs and reminders
def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "system" / "plugins" / name / "plugin.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def in_turn(turn, make):
    async def go():
        token = turn_context.bind(turn)
        try:
            return str(await make())
        finally:
            turn_context.reset(token)
    return asyncio.run(go())


mine, sched = load("javis-mine"), load("javis-schedule")
mine._liet_ke = lambda args, ctx: "OWNERLIST"
ctx = types.SimpleNamespace(vault_root=str(BRAIN), mode="auto", session_id="")
FULL = dict(CUSTOMER, bot_full=True)
check("a customer's turn never reads the owner's appointments",
      in_turn(CUSTOMER, lambda: mine._chay({"op": "list"}, ctx)).startswith("REFUSED"))
check("the owner and a bot at Full access still do",
      [in_turn(t, lambda: mine._chay({"op": "list"}, ctx)) for t in (OWNER, FULL)] == ["OWNERLIST"] * 2)


async def _reminders(root):
    row = lambda i, bot, chat, text, at="": {"id": i, "bot_id": bot, "chat_id": chat, "bot_chat": at,   # noqa: E731
                                             "label": text, "due_human": "9:00"}
    return {"pending": [row("r4", "b1", "", "BLANKJOB", MINE), row("r5", "b1", MINE, "STRAYJOB", OTHER),
                        row("r1", "", "", "OWNERJOB"), row("r2", "b1", OTHER, "OTHERJOB"), row("r3", "b1", MINE, "MYJOB")]}


sched._get_reminders = _reminders
(BRAIN / "Javis" / "loops").mkdir(parents=True, exist_ok=True)
(BRAIN / "Javis" / "loops" / "secret.md").write_text("---\nname: OWNERLOOP\ninterval_min: 5\nenabled: true\n---\nx",
                                                     encoding="utf-8")
out = in_turn(CUSTOMER, lambda: sched.javis_schedule({"op": "list"}, ctx))
check("a customer's turn lists the reminders of this chat only",
      "MYJOB" in out and "BLANKJOB" in out
      and not any(w in out for w in ("OWNERJOB", "OTHERJOB", "OWNERLOOP", "STRAYJOB")), out)
out = in_turn(OWNER, lambda: sched.javis_schedule({"op": "list"}, ctx))
check("the owner's list is whole", all(w in out for w in ("MYJOB", "OWNERJOB", "OTHERJOB", "OWNERLOOP")), out)

print()
print(f"{len(_fails)} failed" if _fails else "all passed")
sys.exit(1 if _fails else 0)
