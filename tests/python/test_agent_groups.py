"""Groups of assistants on the Partners page (2026-12-12). Run by hand or in CI:

    python tests/run.py agent_groups

The owner names groups, renames them and drags assistants into them (server/agent_groups.py). This checks the store on
its own, then the behaviour through the app's real HTTP routes (TestClient) on throwaway brains: create, rename,
delete, move, order, what GET /agents carries, that tags and agent files are never touched, and that only the owner, or a
member given the Partners page, changes groups.

No network, no model call. No em dash.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="javis-groups-state-")
os.environ.setdefault("JAVIS_STATE_DIR", STATE)

import agent_groups  # noqa: E402
import main  # noqa: E402
import team_members  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:300] + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


def refused(call, code):
    try:
        call()
    except agent_groups.GroupError as e:
        return e.code == code
    return False


# ---------- the store on its own ----------
box = Path(tempfile.mkdtemp(prefix="javis-groups-store-"))
ids = iter(["g_1", "g_1", "g_2", "g_3", "g_4", "g_5"])
store = agent_groups.AgentGroups(lambda: box, new_id=lambda: next(ids))

check("a brain with no file has no groups", store.snapshot("A") == {"groups": [], "members": {}})
made = store.create("A", "  Marketing   team ")
check("create trims and folds spaces", made["group"] == {"id": "g_1", "name": "Marketing team"}, made)
second = store.create("A", "Sales")
check("an id already taken is drawn again", second["group"]["id"] == "g_2", second)
check("groups keep the order they were made in", [g["name"] for g in second["groups"]] == ["Marketing team", "Sales"])
check("same name in another case is taken", refused(lambda: store.create("A", "marketing TEAM"), "name_taken"))
check("an empty name is refused", refused(lambda: store.create("A", "   "), "bad_name"))
check("a name over 40 characters is refused", refused(lambda: store.create("A", "x" * 41), "bad_name"))
check("a name of 40 characters is fine", store.create("A", "y" * 40)["group"]["name"] == "y" * 40)
check("control characters are dropped from a name", agent_groups.clean_name("Kho\x00 \tA") == "Kho A")

moved = store.move("A", "writer", "g_1")
check("move puts the assistant in the group", moved["members"] == {"writer": "g_1"}, moved)
store.move("A", "seller", "g_2")
check("move to another group replaces the old one", store.move("A", "writer", "g_2")["members"]["writer"] == "g_2")
check("move to an unknown group is refused", refused(lambda: store.move("A", "writer", "g_nope"), "no_group"))
check("a refused move changes nothing", store.snapshot("A")["members"] == {"writer": "g_2", "seller": "g_2"})
check("an empty group id takes the assistant out", "writer" not in store.move("A", "writer", "")["members"])
check("taking out twice is not an error", "writer" not in store.move("A", "writer", "")["members"])

renamed = store.rename("A", "g_2", "Bán hàng")
check("rename changes only the name", renamed["group"] == {"id": "g_2", "name": "Bán hàng"} and
      renamed["members"] == {"seller": "g_2"}, renamed)
check("rename to its own name in another case is allowed", store.rename("A", "g_2", "BÁN HÀNG")["group"]["name"] == "BÁN HÀNG")
check("rename onto another group's name is refused", refused(lambda: store.rename("A", "g_2", "marketing team"), "name_taken"))
check("rename of an unknown group is refused", refused(lambda: store.rename("A", "g_nope", "X"), "no_group"))

ordered = store.reorder("A", ["g_3", "g_2", "g_2", "g_gone"])
check("reorder follows the list, the rest keep their place after it",
      [g["id"] for g in ordered["groups"]] == ["g_3", "g_2", "g_1"], ordered)
check("an empty order is refused", refused(lambda: store.reorder("A", []), "bad_order"))

check("another brain sees none of it", store.snapshot("B") == {"groups": [], "members": {}})
store.create("B", "Marketing team")
check("the same name is free in another brain", [g["name"] for g in store.snapshot("B")["groups"]] == ["Marketing team"])

gone = store.delete("A", "g_2")
check("delete releases the members and says how many", gone["released"] == 1 and gone["members"] == {} and
      [g["id"] for g in gone["groups"]] == ["g_3", "g_1"], gone)
check("delete of an unknown group is refused", refused(lambda: store.delete("A", "g_2"), "no_group"))

store.move("A", "writer", "g_1")
store.forget("A", "writer")
check("forget drops a deleted assistant", store.snapshot("A")["members"] == {})
store.forget("A", "nobody")
check("forget of a stranger is quiet", store.snapshot("A")["members"] == {})

(box / agent_groups.FILE).write_text(json.dumps({"A": {"groups": [{"id": "g_9", "name": "Kept"}, "junk", {"id": "", "name": "x"},
                                                                  {"id": "g_9", "name": "Twice"}],
                                                       "members": {"a": "g_9", "b": "g_lost", "c": 5}}, "B": "junk"}),
                                    encoding="utf-8")
check("a damaged file is read as what is still sound", store.snapshot("A") == {"groups": [{"id": "g_9", "name": "Kept"}],
                                                                                "members": {"a": "g_9"}}, store.snapshot("A"))
check("a brain whose record is junk has no groups", store.snapshot("B") == {"groups": [], "members": {}})
(box / agent_groups.FILE).write_text("{not json", encoding="utf-8")
check("an unreadable file is an empty store, not a crash", store.snapshot("A") == {"groups": [], "members": {}})

limit_box = Path(tempfile.mkdtemp(prefix="javis-groups-limit-"))
limit = agent_groups.AgentGroups(lambda: limit_box)
for i in range(agent_groups.MAX_GROUPS):
    limit.create("A", f"Group {i}")
check("the group past the limit is refused", refused(lambda: limit.create("A", "One more"), "too_many"))

# ---------- through the app ----------
main.cfgmod.gate_active = lambda: False
client = TestClient(main.app, base_url="http://127.0.0.1")


def new_brain(prefix):
    b = Path(tempfile.mkdtemp(prefix=prefix))
    (b / "agents").mkdir(parents=True)
    (b / "workflows").mkdir(parents=True)
    return b


def write_agent(brain, slug, front):
    (brain / "agents" / f"{slug}.md").write_text(f"---\n{front}---\nYou are an assistant.\n", encoding="utf-8")


def listing(brain):
    return client.get("/agents", params={"brain": str(brain), "prompt": 0, "system": 1}).json()


def post(path, **form):
    return client.post("/agents/groups/" + path, data=form)


B1 = new_brain("javis-groups-a-")
B2 = new_brain("javis-groups-b-")
write_agent(B1, "writer", "type: agent\nname: Writer\ntags: [content, seo]\n")
write_agent(B1, "seller", "type: agent\nname: Seller\n")
write_agent(B2, "writer", "type: agent\nname: Writer two\n")
before = (B1 / "agents" / "writer.md").read_text(encoding="utf-8")

first = listing(B1)
check("GET /agents carries an empty group list at first", first.get("groups") == [], first.get("groups"))
rows = {a["slug"]: a for a in first["agents"]}
check("every brain assistant has an empty group_id at first", rows["writer"]["group_id"] == "" and rows["seller"]["group_id"] == "")
check("the old `group` field is still the first tag", rows["writer"]["group"] == "content", rows["writer"].get("group"))

r = post("create", brain=str(B1), name="Content")
made = r.json()
check("create answers ok with the group", r.status_code == 200 and made["ok"] and made["group"]["name"] == "Content", made)
gid = made["group"]["id"]
r = post("create", brain=str(B1), name="content")
check("a taken name answers 409 with a sentence", r.status_code == 409 and r.json()["code"] == "name_taken" and r.json()["error"], r.text)
r = post("create", brain=str(B1), name=" ")
check("an empty name answers 400", r.status_code == 400 and r.json()["code"] == "bad_name", r.text)

r = post("move", brain=str(B1), slug="writer", group_id=gid)
check("move answers ok with the members", r.status_code == 200 and r.json()["members"] == {"writer": gid}, r.text)
after = listing(B1)
rows = {a["slug"]: a for a in after["agents"]}
check("GET /agents shows the assistant in its group", rows["writer"]["group_id"] == gid and rows["seller"]["group_id"] == "")
check("GET /agents lists the group", after["groups"] == [{"id": gid, "name": "Content"}], after["groups"])
check("the agent file is untouched by a move", (B1 / "agents" / "writer.md").read_text(encoding="utf-8") == before)
check("the tags are untouched by a move", rows["writer"]["tags"] == ["content", "seo"], rows["writer"].get("tags"))
check("the other brain has no groups", listing(B2)["groups"] == [] and
      {a["slug"]: a for a in listing(B2)["agents"]}["writer"]["group_id"] == "")

r = post("move", brain=str(B1), slug="nobody", group_id=gid)
check("moving an unknown assistant answers 404", r.status_code == 404 and r.json()["code"] == "no_agent", r.text)
r = post("move", brain=str(B1), slug="../writer", group_id=gid)
check("a slug that is a path is refused", r.status_code == 404 and r.json()["code"] == "no_agent", r.text)
r = post("move", brain=str(B1), slug=main.javis_core.SLUG, group_id=gid)
check("Javis Core cannot be put in a group", r.status_code == 404, r.text)
r = post("move", brain=str(B1), slug="seller", group_id="g_nope")
check("moving into an unknown group answers 404", r.status_code == 404 and r.json()["code"] == "no_group", r.text)

r = post("rename", brain=str(B1), group_id=gid, name="Nội dung")
check("rename keeps the members", r.status_code == 200 and r.json()["group"]["name"] == "Nội dung" and
      r.json()["members"] == {"writer": gid}, r.text)
second = post("create", brain=str(B1), name="Sales").json()["group"]["id"]
r = post("order", brain=str(B1), ids=json.dumps([second, gid]))
check("order answers with the new order", r.status_code == 200 and [g["id"] for g in r.json()["groups"]] == [second, gid], r.text)
check("GET /agents lists groups in the owner's order", [g["id"] for g in listing(B1)["groups"]] == [second, gid])
r = post("order", brain=str(B1), ids="not json")
check("an order that is not a list answers 400", r.status_code == 400 and r.json()["code"] == "bad_order", r.text)

r = post("move", brain=str(B1), slug="writer", group_id="")
check("an empty group_id takes the assistant out", r.status_code == 200 and r.json()["members"] == {}, r.text)
post("move", brain=str(B1), slug="writer", group_id=gid)
post("move", brain=str(B1), slug="seller", group_id=gid)
r = client.post("/agents/delete", data={"slug": "seller", "brain": str(B1)})
check("deleting an assistant drops it from its group", r.status_code == 200 and
      main._AGENT_GROUPS.snapshot(main._brain_key(str(B1)))["members"] == {"writer": gid}, r.text)

r = post("delete", brain=str(B1), group_id=gid)
check("delete releases the members", r.status_code == 200 and r.json()["released"] == 1 and r.json()["members"] == {}, r.text)
check("the assistant is still there after its group is deleted", (B1 / "agents" / "writer.md").is_file() and
      {a["slug"]: a for a in listing(B1)["agents"]}["writer"]["group_id"] == "")
r = post("delete", brain=str(B1), group_id=gid)
check("deleting it again answers 404", r.status_code == 404 and r.json()["code"] == "no_group", r.text)

# Changing groups is the owner's, or a member's the owner handed the Partners page (workspace) to.
_GROUP_POSTS = ("create", "rename", "delete", "move", "order")
for role in team_members.ROLES:
    if role != "admin":
        check(f"a {role} with the role's own pages cannot change groups",
              not any(team_members.allowed(role, "POST", "/agents/groups/" + p) for p in _GROUP_POSTS))
    check(f"a {role} without the Partners page cannot change groups",
          not any(team_members.allowed(role, "POST", "/agents/groups/" + p, ["conversations", "tasks", "files"])
                  for p in _GROUP_POSTS))
    check(f"a {role} the owner gave the Partners page can",
          all(team_members.allowed(role, "POST", "/agents/groups/" + p, ["workspace"]) for p in _GROUP_POSTS))

if _fails:
    print(f"\n{len(_fails)} FAILED: " + "; ".join(_fails))
    raise SystemExit(1)
print("\nall ok")
