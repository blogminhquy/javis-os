"""Sub Brains, core part (F1a, 2026-12-16): server/sub_brain.py, the /brains routes, the main brain block of the prompt,
the hub's read-only access to the main brain and the wiki search of both.

    python tests/run.py sub_brain
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path (tests/python/_paths.py)
import asyncio
import json
import os
import tempfile
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="jv-subbrain-state-"))
BR = Path(tempfile.mkdtemp(prefix="jv-subbrain-brains-")).resolve()
os.environ["BRAINS_DIR"] = str(BR)

import main  # noqa: E402
import brain_label  # noqa: E402
import mcp_hub  # noqa: E402
import sub_brain  # noqa: E402
import turn_context  # noqa: E402
import wiki_recall  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


def body(r):
    return json.loads(r.body) if hasattr(r, "body") else r


main.BRAINS_DIR = str(BR)
(BR / "Brain Default").mkdir()
company = BR / "Company"
(company / "memory").mkdir(parents=True)
(company / "memory" / "MEMORY.md").write_text("- [Wholesale](facts/wholesale.md) - ships to Da Nang on Saturday\n",
                                               encoding="utf-8")
(company / "wiki").mkdir()
(company / "wiki" / "pricing.md").write_text("# Pricing\nWholesale price list for fish sauce, crate of twelve.\n",
                                              encoding="utf-8")
(company / "secret-plan.md").write_text("main brain note", encoding="utf-8")

# ---- the module on its own ----
check("a brain with no file is a main brain", sub_brain.parent_root(company) is None and not sub_brain.is_sub(company))
for bad in ("", ".", "..", "../Company", "a/b", ".hidden", "a\\b", "C:x"):
    check(f"check_parent refuses {bad!r}", sub_brain.check_parent(BR, bad) == "invalid")
check("check_parent: missing brain", sub_brain.check_parent(BR, "Nope") == "missing")
check("check_parent: a main brain is fine", sub_brain.check_parent(BR, "Company") == "")

lone = BR / "Lone"
lone.mkdir()
brain_label.write(lone, "Lone shop")
sub_brain.write_parent(lone, "Company")
check("write_parent keeps the display name", brain_label.read(lone) == "Lone shop")
check("the parent resolves to the sibling folder", sub_brain.parent_root(lone) == BR / "Company")
check("children lists it", sub_brain.children(BR, "Company") == ["Lone"])
sub_brain.write_parent(lone, "")
check("an empty parent removes the key and keeps the name",
      sub_brain.parent_root(lone) is None and brain_label.read(lone) == "Lone shop")

(lone / brain_label.FILE).write_text(json.dumps({"parent": "Missing"}), encoding="utf-8")
check("a missing parent means a main brain", sub_brain.parent_root(lone) is None)
(lone / brain_label.FILE).write_text(json.dumps({"parent": "Lone"}), encoding="utf-8")
check("a brain that names itself is a main brain", sub_brain.parent_root(lone) is None)
(lone / brain_label.FILE).write_text(json.dumps({"parent": "../Company"}), encoding="utf-8")
check("a path in the key is ignored", sub_brain.parent_root(lone) is None)
(lone / brain_label.FILE).write_text("{broken", encoding="utf-8")
check("an unreadable file means a main brain", sub_brain.parent_root(lone) is None)
(lone / brain_label.FILE).unlink()

# ---- the routes ----
r = body(asyncio.run(main.new_brain(name="Shop online", parent="Company")))
shop = BR / "Shop online"
check("POST /brains/new with a parent makes a sub brain", r.get("ok") and r.get("parent") == "Company"
      and sub_brain.parent_root(shop) == BR / "Company")
check("the sub brain got the full scaffold", (shop / "memory" / "MEMORY.md").is_file())

r = asyncio.run(main.new_brain(name="Deeper", parent="Shop online"))
check("a sub brain cannot hold a sub brain", getattr(r, "status_code", 0) == 400 and body(r).get("code") == "nested"
      and not (BR / "Deeper").exists())
r = asyncio.run(main.new_brain(name="Orphan", parent="Nope"))
check("a missing main brain is refused, nothing created", getattr(r, "status_code", 0) == 404
      and not (BR / "Orphan").exists())

listed = {b["name"]: b for b in main._list_brains_sync()["brains"]}
check("GET /brains names the main brain of a sub brain", listed["Shop online"]["parent"] == "Company")
check("GET /brains gives a main brain an empty parent", listed["Company"]["parent"] == ""
      and listed["Brain Default"]["parent"] == "")

r = asyncio.run(main.brain_set_default(brain="Shop online"))
check("a sub brain cannot become the default", getattr(r, "status_code", 0) == 400 and body(r).get("code") == "sub_brain")

r = asyncio.run(main.delete_brain(name="Company", confirm="Company"))
check("a main brain with sub brains is not deleted", getattr(r, "status_code", 0) == 400
      and body(r).get("sub_brains") == ["Shop online"] and company.is_dir())

# ---- the prompt ----
p_sub = main.build_system_prompt(str(shop))
check("the sub brain's prompt names its main brain and its folder",
      "BỘ NÃO CHÍNH" in p_sub and str(company) in p_sub and '"Company"' in p_sub)
check("the main brain's memory rides along, read only", "ships to Da Nang on Saturday" in p_sub)
p_main = main.build_system_prompt(str(company))
check("a main brain's prompt has no such block", "BỘ NÃO CHÍNH" not in p_main)
p_lazy = main.build_system_prompt(str(shop), include_memory=False)
check("without memory the folder is still named, the memory is not",
      str(company) in p_lazy and "ships to Da Nang on Saturday" not in p_lazy)
p_small = main.build_adaptive_source_prompt(str(shop))
check("the small adaptive base names the main brain too", str(company) in p_small)
p_acc = main.build_system_prompt(str(shop), personal=False)
check("another account's prompt carries neither the main brain's folder nor its memory",
      "BỘ NÃO CHÍNH" not in p_acc and "ships to Da Nang on Saturday" not in p_acc)
p_bot = main._bot_full_prompt(str(shop), "You sell fish sauce.", None)
check("a full-access customer bot's prompt leaves the main brain out",
      "BỘ NÃO CHÍNH" not in p_bot and "ships to Da Nang on Saturday" not in p_bot)

# ---- the hub reads the main brain, never writes it ----
_tools, route = mcp_hub._builtin_tools("full", str(shop))


def call(name, args):
    return asyncio.run(route[name]["call"](args))


got = call("javis_read_file", {"path": str(company / "secret-plan.md")})
check("javis_read_file reads the main brain by absolute path", got == "main brain note")
got = call("javis_read_file", {"path": "../Company/secret-plan.md"})
check("and by a path relative to the sub brain that leads there", got == "main brain note")
got = call("javis_read_file", {"path": str(BR / "Brain Default" / "x.md")})
check("another brain stays out of reach", got.startswith("ERROR"))
got = call("javis_list_dir", {"path": str(company / "wiki")})
check("javis_list_dir lists a main brain folder", "pricing.md" in got)
got = call("javis_search_files", {"path": str(company), "pattern": "crate of twelve"})
check("javis_search_files searches the main brain", "pricing.md" in got)
got = call("javis_write_file", {"path": str(company / "new.md"), "content": "x"})
check("javis_write_file refuses the main brain", "ERROR" in str(got) and not (company / "new.md").exists())
got = call("javis_write_file", {"path": "../Company/new2.md", "content": "x"})
check("also by the relative path", "ERROR" in str(got) and not (company / "new2.md").exists())

_tools_main, route_main = mcp_hub._builtin_tools("full", str(company))
got = asyncio.run(route_main["javis_read_file"]["call"]({"path": str(shop / "memory" / "MEMORY.md")}))
check("a main brain does not read its sub brains this way", got.startswith("ERROR"))

_tok = turn_context.bind({"user_id": "acc1", "brain": str(shop)})
try:
    check("an account's turn never reads the main brain through this door",
          mcp_hub._main_brain_path(str(shop), str(company / "secret-plan.md")) is None)
finally:
    turn_context.reset(_tok)

_bot_tools, bot_route = mcp_hub._builtin_tools("full", str(shop), for_bot=True)
for name, args in (("javis_read_file", {"path": "../Company/secret-plan.md"}),
                   ("javis_list_dir", {"path": str(company / "wiki")}),
                   ("javis_search_files", {"path": str(company), "pattern": "crate of twelve"})):
    if name in bot_route:
        try:
            got = str(asyncio.run(bot_route[name]["call"](args)))
        except ValueError as exc:   # the hub turns this into the tool's error text
            got = str(exc)
        check(f"a customer bot in the sub brain gets no main brain file through {name}",
              "main brain note" not in got and "pricing.md" not in got)
for turn in (turn_context.make("telegram", chat_id="42", la_chu=False),
             turn_context.make("messenger", chat_id="7", la_chu=False)):
    _tok = turn_context.bind(turn)
    try:
        check(f"a {turn['kenh']} turn answering someone else stays inside the sub brain",
              mcp_hub._main_brain_path(str(shop), "../Company/secret-plan.md") is None)
    finally:
        turn_context.reset(_tok)
for turn in (turn_context.make("dashboard", la_chu=True), turn_context.make("kanban"),
             turn_context.make("reminder")):
    _tok = turn_context.bind(turn)
    try:
        check(f"the owner's {turn['kenh']} turn reads the main brain",
              mcp_hub._main_brain_path(str(shop), "../Company/secret-plan.md") is not None)
    finally:
        turn_context.reset(_tok)

# ---- a brain listed through a link still finds its main brain when a caller resolved it ----
drive = Path(tempfile.mkdtemp(prefix="jv-subbrain-far-")).resolve()
far = drive / "Linked shop"
far.mkdir()
(drive / "Company").mkdir()   # a folder of the main brain's name beside the link target: never the main brain
sub_brain.write_parent(far, "Company")
(BR / "Linked shop").symlink_to(far, target_is_directory=True)
check("the link as written finds the main brain", sub_brain.parent_root(BR / "Linked shop") == BR / "Company")
check("so does the resolved target, not the folder beside it", sub_brain.parent_root(far) == BR / "Company")
(BR / "Linked shop").unlink()
check("an unlisted folder naming a parent is a main brain, even with that folder beside it",
      sub_brain.parent_root(far) is None)
home = Path(tempfile.mkdtemp(prefix="jv-subbrain-home-")).resolve()
(home / "Documents").mkdir()
(home / "javis-brain").mkdir()
sub_brain.write_parent(home / "javis-brain", "Documents")
check("a brain outside BRAINS_DIR never takes a sibling folder as its main brain",
      sub_brain.parent_root(home / "javis-brain") is None
      and mcp_hub._main_brain_path(str(home / "javis-brain"), "../Documents/x.md") is None)

# ---- javis_wiki covers both, reads the main brain only when asked ----
state = Path(os.environ["JAVIS_STATE_DIR"])
got = wiki_recall.run_tool(str(company), {"op": "map", "brain": "main"}, state)
check("brain=main in a main brain says there is none", got.startswith("ERROR") and "not a sub brain" in got)
got = wiki_recall.run_tool(str(shop), {"op": "search", "query": "wholesale price list"}, state)
check("a search in the sub brain also shows the main brain's wiki", "From the main brain" in got and "Pricing" in got)
for i in range(12):
    (shop / "wiki").mkdir(exist_ok=True)
    (shop / "wiki" / f"w{i}.md").write_text(f"# Wholesale {i}\n" + "wholesale price list for crates. " * 30,
                                            encoding="utf-8")
got = wiki_recall.run_tool(str(shop), {"op": "search", "query": "wholesale price list", "max_chars": 2000}, state)
check("both parts together stay near max_chars", len(got) <= 2000 + 1200)
got = wiki_recall.run_tool(str(shop), {"op": "read", "page": "pricing", "brain": "main"}, state)
check("op=read with brain=main opens the main brain's page", "crate of twelve" in got)

# ---- the selective memory path (token saving) adds the main brain's matching memories ----
import adaptive_context_runtime as acr  # noqa: E402
from memory_index import MemoryIndex  # noqa: E402

(company / "memory" / "facts").mkdir(exist_ok=True)
(company / "memory" / "facts" / "wholesale.md").write_text(
    "---\ntype: business\n---\nWholesale customers in Da Nang get their crates on Saturday.\n", encoding="utf-8")
canary = acr.AdaptiveContextCanary.__new__(acr.AdaptiveContextCanary)
canary.memory = MemoryIndex(state / "mi-test")
_POL = type("P", (), {"max_items": 6, "min_confidence": 0.1})()
items = canary._main_brain_memory(shop.resolve(), "when do wholesale customers in Da Nang get crates", [],
                                  _POL)
check("the main brain's matching memory comes back marked read only",
      bool(items) and all(i.id.startswith("main:") and i.content.startswith("Main brain memory, read only.")
                          for i in items) and any("Saturday" in i.content for i in items))
check("a main brain adds nothing", canary._main_brain_memory(company.resolve(), "wholesale Da Nang", [],
                                                             _POL) == [])

# ---- deleting in the right order ----
r = body(asyncio.run(main.delete_brain(name="Shop online", confirm="Shop online")))
check("the sub brain is deleted", r.get("ok") and not shop.exists())
r = body(asyncio.run(main.delete_brain(name="Company", confirm="Company")))
check("then its main brain can go", r.get("ok") and not company.exists())

if _fails:
    print(f"\n{len(_fails)} FAIL")
    raise SystemExit(1)
print("\nOK - test_sub_brain")
raise SystemExit(0)
