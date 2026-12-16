"""Sub Brains, inheritance (F1b, 2026-12-16): a sub brain lists, opens and runs the agents, skills and workflows of its
main brain; its own one of the same name wins; editing an inherited one makes the sub brain's own copy; the main brain
is never written from the sub brain.

    python tests/run.py sub_brain_inherit
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path (tests/python/_paths.py)
import asyncio
import json
import os
import tempfile
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="jv-subinh-state-"))
BR = Path(tempfile.mkdtemp(prefix="jv-subinh-brains-")).resolve()
os.environ["BRAINS_DIR"] = str(BR)

import main  # noqa: E402
import skill_router  # noqa: E402
import sub_brain  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


def body(r):
    return json.loads(r.body) if hasattr(r, "body") else r


main.BRAINS_DIR = str(BR)
(BR / "Brain Default").mkdir()
company, shop = BR / "Company", BR / "Shop"
for d in (company, shop):
    (d / "agents").mkdir(parents=True)
    (d / "workflows").mkdir()
    (d / "skills").mkdir()
sub_brain.write_parent(shop, "Company")


def agent(root, slug, name, prompt, **extra):
    meta = {"name": name, "role": "role of " + name, "tags": ["sales"], **extra}
    main._write_md(root / "agents" / f"{slug}.md", meta, prompt)


agent(company, "writer", "Writer", "Write posts for the company.", pinned=True)
agent(company, "closer", "Closer", "Close deals.")
agent(shop, "closer", "Shop closer", "Close shop deals.")
main._write_md(company / "workflows" / "weekly.md",
               {"type": "workflow", "name": "Weekly", "slug": "weekly", "status": "active", "group": "Ops",
                "steps": [{"agent": "writer", "task": "Write the weekly post"}]}, "Weekly post")
(company / "skills" / "pricing").mkdir()
(company / "skills" / "pricing" / "SKILL.md").write_text(
    "---\nname: pricing\ndescription: Price fish sauce crates for wholesale.\ngroup: Sales\n---\nUse the list.\n",
    encoding="utf-8")
before = {p: p.read_bytes() for p in company.rglob("*") if p.is_file()}

# ---- agents ----
lst = {a["slug"]: a for a in main.agents_index(str(shop))}
check("the sub brain lists the main brain's agent", lst.get("writer", {}).get("inherited") is True
      and lst["writer"].get("main_brain") == "Company")
check("its own agent of the same name wins", lst.get("closer", {}).get("name") == "Shop closer"
      and not lst["closer"].get("inherited"))
check("a main brain lists nothing inherited", all(not a.get("inherited") for a in main.agents_index(str(company))))
got = body(main.agent_get(slug="writer", brain=str(shop)))
check("opening an inherited agent works and says so", got.get("prompt") == "Write posts for the company."
      and got.get("inherited") is True and got.get("main_brain") == "Company")
check("a chat with it gets its prompt", "Write posts for the company." in main._agent_chat_prompt(str(shop), "writer"))
check("the read path finds the main brain's file", main._agent_read_path(str(shop), "writer").parent
      == company / "agents")
check("a bad slug never reaches the main brain", main._inherited_agent_file(str(shop), "../Company/agents/writer")
      is None)

r = asyncio.run(main.delete_agent(slug="writer", brain=str(shop)))
check("deleting an inherited agent from the sub brain is refused", getattr(r, "status_code", 0) == 400
      and body(r).get("code") == "inherited" and (company / "agents" / "writer.md").is_file())

r = body(asyncio.run(main.agent_set_reasoning(slug="writer", level="high", brain=str(shop))))
check("changing an inherited agent's reasoning makes the sub brain's copy", r.get("ok") is not False
      and (shop / "agents" / "writer.md").is_file())
meta, prompt = main._read_md(shop / "agents" / "writer.md")
check("the copy keeps everything and changes only that", meta.get("reasoning") == "high"
      and meta.get("pinned") is True and prompt.strip() == "Write posts for the company.")
lst = {a["slug"]: a for a in main.agents_index(str(shop))}
check("after the copy the agent is the sub brain's own", not lst["writer"].get("inherited"))

agent(company, "planner", "Planner", "Plan the week.")
_FORM = dict(skills="", model="", model_provider="", group=None, avatar_shape=None, avatar_palette=None,
             avatar_color=None, avatar_eye=None, avatar_eye_color=None, avatar_eye_size=None, avatar_image=None,
             tags=None, reasoning=None, chatgpt_voice=None)
r = body(asyncio.run(main.save_agent(name="Planner", role="new role", slug="planner", prompt="Plan the shop week.",
                                    brain=str(shop), **_FORM)))
meta, prompt = main._read_md(shop / "agents" / "planner.md")
check("saving an inherited agent from the form writes the sub brain's copy", r.get("ok") is not False
      and prompt.strip() == "Plan the shop week." and meta.get("tags") == ["sales"])
check("and leaves the main brain's agent as it was",
      main._read_md(company / "agents" / "planner.md")[1].strip() == "Plan the week.")
before[company / "agents" / "planner.md"] = (company / "agents" / "planner.md").read_bytes()

agent(company, "pinme", "Pin me", "p")
before[company / "agents" / "pinme.md"] = (company / "agents" / "pinme.md").read_bytes()
r = body(asyncio.run(main.capability_meta(kind="agent", slug="pinme", brain=str(shop), pinned="0", group=None,
                                          tags=None, add_tags=None, remove_tags=None)))
check("pinning an inherited agent pins the sub brain's copy", (shop / "agents" / "pinme.md").is_file()
      and not main._read_md(shop / "agents" / "pinme.md")[0].get("pinned"))

# ---- a chat with an inherited agent or workflow can be opened; its documents come from the main brain ----
agent(company, "sales", "Sales", "Sell crates.",
      assets={"files": [{"path": "sources/price.md", "name": "price", "pinned": True}], "links": []})
before[company / "agents" / "sales.md"] = (company / "agents" / "sales.md").read_bytes()
(company / "sources").mkdir()
(company / "sources" / "price.md").write_text("MAIN PRICE LIST", encoding="utf-8")
(shop / "sources").mkdir()
(shop / "sources" / "price.md").write_text("SHOP NOTES", encoding="utf-8")
before[company / "sources" / "price.md"] = (company / "sources" / "price.md").read_bytes()
for ch in ("agent:sales", "workflow:weekly"):
    r = body(main._sessions_new(str(shop), ch))
    check(f"a new chat with the inherited {ch.split(':')[0]} opens", isinstance(r, dict) and bool(r.get("id"))
          and r.get("channel") == ch)
sysprompt_of = main._workflow_agent_helpers(str(shop), None)[1]
p = sysprompt_of("sales")
p = max((x for x in p if isinstance(x, str)), key=len) if isinstance(p, tuple) else p
check("an inherited agent's pinned document is read from the main brain",
      "MAIN PRICE LIST" in p and "SHOP NOTES" not in p and str(company) in p)
docs = main._agent_recall_documents(main._agent_asset_brain(str(shop), "sales"),
                                    main._read_md(company / "agents" / "sales.md")[0])
check("its recall indexes the main brain's document, not the sub brain's file of that name",
      [str(p) for _r, p in docs] == [str((company / "sources" / "price.md").resolve())])
import mcp_hub  # noqa: E402
import turn_context  # noqa: E402
_tok = turn_context.bind(turn_context.make("telegram", chat_id="9", la_chu=False))
try:
    pb = main._workflow_agent_helpers(str(shop), None)[1]("sales")
    pb = max((x for x in pb if isinstance(x, str)), key=len) if isinstance(pb, tuple) else pb
    check("a turn answering someone else gets the document but not the main brain's path",
          "MAIN PRICE LIST" in pb and "inside the main brain" not in pb)
finally:
    turn_context.reset(_tok)
sig_before = main._ops_index_signature(str(shop))
agent(company, "newcomer", "Newcomer", "Fresh.")
before[company / "agents" / "newcomer.md"] = (company / "agents" / "newcomer.md").read_bytes()
check("a new agent in the main brain changes the sub brain's index signature",
      main._ops_index_signature(str(shop)) != sig_before)
got = body(asyncio.run(main.agent_assets_list(slug="sales", brain=str(shop))))
check("its document list opens in the sub brain", got.get("ok") and got["files"][0]["path"] == "sources/price.md")

bare = BR / "Bare"
bare.mkdir()
twig = BR / "Twig"
twig.mkdir()
sub_brain.write_parent(twig, "Bare")
main.agents_index(str(twig))
main.workflows_index(str(twig))
check("reading a sub brain never creates folders in its main brain", sorted(p.name for p in bare.iterdir()) == [])

# ---- workflows ----
wl = {w["slug"]: w for w in main.workflows_index(str(shop))}
check("the sub brain lists the main brain's workflow", wl.get("weekly", {}).get("inherited") is True)
check("and can load it to run", main.load_workflow_graph(str(shop), "weekly") is not None)
check("its steps resolve to the inherited agent",
      main._workflow_read_path(str(shop), "weekly").parent == company / "workflows")
r = asyncio.run(main.delete_workflow(slug="weekly", brain=str(shop)))
check("deleting an inherited workflow from the sub brain is refused", getattr(r, "status_code", 0) == 400
      and (company / "workflows" / "weekly.md").is_file())
r = asyncio.run(main.toggle_workflow(slug="weekly", brain=str(shop)))
check("switching an inherited workflow off makes the sub brain's copy", body(r).get("status") == "off"
      and (shop / "workflows" / "weekly.md").is_file())
check("the main brain's workflow stays on",
      main._read_md(company / "workflows" / "weekly.md")[0].get("status") == "active")

# ---- skills ----
sk = {s["slug"]: s for s in skill_router.list_skills(str(shop))}
check("the sub brain lists the main brain's skill", sk.get("pricing", {}).get("inherited") is True)
asset = skill_router.read_skill_asset(str(shop), "pricing")
check("and reads it", asset is not None and "Use the list." in asset.text)
check("writes still resolve only inside the sub brain", skill_router.resolve_skill_file(str(shop), "pricing") is None)
check("a main brain lists nothing inherited",
      all(not s.get("inherited") for s in skill_router.list_skills(str(company))))

(company / "skills" / "pricing" / "references").mkdir()
(company / "skills" / "pricing" / "references" / "list.md").write_text("crate list", encoding="utf-8")
txt = (company / "skills" / "pricing" / "SKILL.md").read_text(encoding="utf-8")
(company / "skills" / "pricing" / "SKILL.md").write_text(txt.replace("group: Sales\n", "group: Sales\ndescription_en: Price "
                                                                    "crates.\n"), encoding="utf-8")
(company / "secret.md").write_text("main secret", encoding="utf-8")
before[company / "secret.md"] = (company / "secret.md").read_bytes()
(company / "skills" / "pricing" / "references" / "out.md").symlink_to(company / "secret.md")
(company / "skills" / "pricing" / "references" / "in.md").symlink_to(
    company / "skills" / "pricing" / "references" / "list.md")
for f in (company / "skills" / "pricing").rglob("*"):
    if f.is_file():
        before[f] = f.read_bytes()
r = body(asyncio.run(main.save_skill(name="pricing", description="Price fish sauce crates for the shop.",
                                    group="Sales", body="Use the shop list.", slug="pricing", brain=str(shop))))
own_skill = shop / "skills" / "pricing"
check("saving an inherited skill copies its whole folder first", r.get("ok")
      and (own_skill / "references" / "list.md").is_file())
check("a link leaving the skill folder is not copied, one inside it is copied as a plain file",
      not (own_skill / "references" / "out.md").exists() and not (own_skill / "references" / "out.md").is_symlink()
      and (own_skill / "references" / "in.md").is_file() and not (own_skill / "references" / "in.md").is_symlink())
meta, sbody = main._read_md(own_skill / "SKILL.md")
check("and keeps its translations", meta.get("description_en") == "Price crates." and "shop list" in sbody)

# ---- the main brain was never written ----
after = {p: p.read_bytes() for p in company.rglob("*") if p.is_file() and not p.name.endswith(".tmp")}
changed = [str(p) for p in before if after.get(p) != before[p]]
added = [str(p) for p in after if p not in before and "Javis" not in p.parts and ".claude" not in p.parts
         and ".agents" not in p.parts]
check("no file of the main brain changed", not changed)
check("no file was added to the main brain's agents, workflows or skills", not added)

if _fails:
    print(f"\n{len(_fails)} FAIL")
    raise SystemExit(1)
print("\nOK - test_sub_brain_inherit")
raise SystemExit(0)
