"""A new Kanban job replaces a blocked one (`supersedes`, issue #2676).

    python tests/run.py kanban_supersedes

Before this a job queued again under a new title left the old blocked card asking for the owner for ever. Pinned here:
the old card is archived in the same step that creates the new one, through the API and through the chat tool
`javis_task`; only blocked jobs of the same brain and the same account can be named, and otherwise nothing changes;
jobs waiting for the old one wait for the new one instead of starting early.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-supersedes-"))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import tasks as tasks_mod  # noqa: E402
from tasks import TasksDeps, TasksFeature  # noqa: E402

_fails = []


def check(name, cond, info=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  ({str(info)[:300]})" if not cond else ""))
    if not cond:
        _fails.append(name)


async def _no_workflow(*_a, **_k):
    if False:
        yield {}


async def _report(*_a, **_k):
    return True


tmp = Path(tempfile.mkdtemp(prefix="javis-supersedes-brains-"))
brain, other = tmp / "brain", tmp / "other"
brain.mkdir()
other.mkdir()
feature = TasksFeature(TasksDeps(
    brain_root=lambda b: b if b and Path(b).is_dir() else str(brain),
    atomic_write_text=lambda p, t: None, execute_workflow=_no_workflow,
    workflows_dir=lambda b: Path(b) / "workflows", build_system_prompt=lambda b: "", aux_model=lambda: None,
    safe_tools=["Read", "Write"], state_dir=tmp / "state", report=_report))
store = feature.store
B, O = feature._ensure(str(brain)), feature._ensure(str(other))


def blocked(title, root=B, user="", status="blocked", kind="acceptance_failed"):
    tid = store.enqueue(root, title, title, status="ready", dedupe_title=False, user_id=user)
    store._db.execute("UPDATE tasks SET status=?, block_kind=?, block_reason='why' WHERE id=?", (status, kind, tid))
    store._db.commit()
    return tid


def status(tid):
    return (store.get_task(tid) or {}).get("status")


def total():
    return store._db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]


app = FastAPI()
app.include_router(feature._make_router())
api = TestClient(app)

# ---- the API -----------------------------------------------------------------------------------------------------
old, bystander = blocked("Report v1"), blocked("Something else")
r = api.post("/kanban/task", data={"title": "Report v2", "supersedes": old}).json()
check("API: the new job is created and the old blocked one archived", r["ok"] and status(old) == "archived"
      and status(r["id"]) == "triage", r)
check("API: no other blocked job is touched", status(bystander) == "blocked")
check("the old job's log names its replacement", any(e["event_type"] == "superseded" and r["id"] in e["message"]
                                                    for e in store.list_events(old, 20)))
check("it no longer waits for the owner", old not in {t["id"] for t in feature.board_view(B)["operations"]["attention"]})

old = blocked("Same title")
r = api.post("/kanban/task", data={"title": "Same title", "supersedes": old}).json()
check("the same title again gives a NEW job, not the blocked one back", r["ok"] and r["id"] != old
      and status(old) == "archived", r)

# ---- what may not be replaced --------------------------------------------------------------------------------------
good = blocked("Mine")
refused = {
    "another brain's job": blocked("Theirs", root=O),
    "another account's job": blocked("Lan's", user="lan"),
    "a running job": blocked("Running", status="running", kind=""),
    "a queued job": blocked("Queued", status="ready", kind=""),
    "a result waiting for approval": blocked("Review", status="review", kind=""),
    "an unknown id": "t_nope",
}
for why, tid in refused.items():
    n, was = total(), status(tid)
    r = api.post("/kanban/task", data={"title": f"New {why}", "supersedes": f"{good},{tid}"}).json()
    check(f"refused: {why}; nothing is created or archived", r["ok"] is False and tid in r["error"]
          and good not in r["error"] and total() == n and status(tid) == was and status(good) == "blocked", r)
owner_job, lan_job = blocked("Owner's"), blocked("Lan's own", user="lan")
try:
    store.enqueue(B, "Lan tries", "x", user_id="lan", supersedes=[owner_job])
    raised = False
except ValueError:
    raised = True
check("an account cannot archive the owner's job", raised and status(owner_job) == "blocked")
store.enqueue(B, "Lan again", "x", user_id="lan", supersedes=[lan_job])
check("an account replaces its own job", status(lan_job) == "archived")

# ---- retries and waiting jobs ----------------------------------------------------------------------------------------
old = blocked("Keyed")
data = {"title": "Keyed v2", "supersedes": old, "idempotency_key": "k1"}
first, again = api.post("/kanban/task", data=data).json(), api.post("/kanban/task", data=data).json()
check("the same request sent twice gives the same job, not an error", first["ok"] and again == first, (first, again))

old = blocked("Parent")
child = store.enqueue(B, "Child", "x", deps=[old], status="todo")
new = feature.enqueue(B, "Parent v2", "x", supersedes=[old])
check("a job waiting for the old one waits for the new one, it does not start early",
      status(child) == "todo" and new in store.get_task(child)["deps"], store.get_task(child))
old = blocked("Loop")
child = store.enqueue(B, "Needs loop", "x", deps=[old], status="todo")
new = feature.enqueue(B, "Loop v2", "x", deps=[child], supersedes=[old])
check("no circular wait when the new job itself waits for one of them", new not in store.get_task(child)["deps"]
      and status(child) == "ready", store.get_task(child))

# ---- the chat tool -------------------------------------------------------------------------------------------------
spec = importlib.util.spec_from_file_location("javis_task_supersedes", ROOT / "system" / "plugins" / "javis-task" / "plugin.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)
tasks_mod.current = lambda: feature


class Ctx:
    vault_root = str(brain)


old = blocked("Chat job")
out = plugin._them({"title": "Chat job again", "supersedes": old, "chat_id": "web:s1"}, Ctx())
check("javis_task: archives the replaced job and says so", status(old) == "archived" and old in out
      and not out.startswith("ERROR"), out)
n = total()
out = plugin._them({"title": "Chat job third", "supersedes": refused["another brain's job"], "chat_id": "web:s1"}, Ctx())
check("javis_task: a job it may not replace is refused, nothing is queued", out.startswith("ERROR") and total() == n, out)


class Reg:
    def register_tool(self, name, *a, **kw):
        self.schema = kw["schema"]
        self.texts = [a[0], kw["description_en"]]


reg = Reg()
plugin.register(reg)
check("javis_task: the parameter is in the schema and in both descriptions", "supersedes" in reg.schema["properties"]
      and all("supersedes=" in t for t in reg.texts))

print("\n" + (f"{len(_fails)} FAIL" if _fails else "all ok"))
sys.exit(1 if _fails else 0)
