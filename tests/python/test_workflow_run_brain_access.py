"""javis_workflow reads only runs of a brain the turn's actor may open (2026-12-21).

    python tests/run.py workflow_run_brain_access      (no network)

Contract (system/plugins/javis-workflow/plugin.py):
1. An account that is not the owner shows a run only when it may open the run's brain
   (account_background.brain_open, the question its chat and its Kanban jobs ask). Any other run reads exactly like a
   missing id, so ids cannot be probed. op=runs lists nothing for a brain it may not open.
2. Its own Sub Brain and a brain the provider grants: it reads those runs. A grant taken back closes them at once.
3. No provider installed (D12): an account reads nothing, its own Sub Brain included. A turn stamped with nobody reads
   nothing.
4. The owner (and a turn that names no account) is unchanged: every run by id, every brain's list.
5. The outer wall stays: plugins_host refuses the tool to an account at the call unless its turn may use the
   workflows of the turn's brain (account_agents.workflow_tool_open, 2026-12-22).
6. Since 2026-12-22 a run is shown to an account only when it may also "use" workflows of the run's brain (the agent
   question, account_agents.py): a provider that did not declare "agent" shows it nothing.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import importlib.util
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-wfrun-access-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
SHOP, OTHER = _BRAINS / "Shop", _BRAINS / "Other"
for d in (_STATE, SHOP / "notes", OTHER / "notes", _BRAINS / "Brain Default"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import access               # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import own_sub_brain        # noqa: E402
import plugins_host         # noqa: E402
import turn_context         # noqa: E402
import workflow_runs        # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
accounts.create("lan", "Lan", "matkhau-lan-1")
accounts.create("minh", "Minh", "matkhau-minh-1")
access.clear_provider()
access.set_loader(None)
LANB = Path(own_sub_brain.create("lan", "Shop")["path"])

GRANT = {("minh", "Shop")}


WF_USE = {("minh", "Shop")}


def provider(q):
    if q.get("kind") == "agent":
        return q.get("what") == "workflow" and q.get("action") == "use" and (q.get("user_id"), q.get("brain")) in WF_USE
    if q.get("kind") in ("brain", "brain_write"):
        return (q.get("user_id"), q.get("brain")) in GRANT
    return q.get("kind") in ("route", "socket", "channel")


spec = importlib.util.spec_from_file_location(
    "javis_workflow_plugin_access", ROOT / "system" / "plugins" / "javis-workflow" / "plugin.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


def handler_for(root):
    ctx = plugins_host.PluginContext("javis-workflow", "bundled", ROOT / "system/plugins/javis-workflow", str(root))
    plugin.register(ctx)
    return ctx, ctx._tools[0]["handler"]


def key(p):
    return str(Path(p).resolve())


st = workflow_runs.get_store()


def make_run(brain, slug, marker):
    rid = st.bat_dau(brain=key(brain), slug=slug, name=slug, input="in " + marker, source="web")
    st.ghi_buoc(rid, 0, agent="Writer", task="write", output="step " + marker)
    st.ket_thuc(rid, "done", output="RESULT " + marker)
    return rid


R_SHOP = make_run(SHOP, "shop-flow", "MARK-SHOP")
R_OTHER = make_run(OTHER, "other-flow", "MARK-OTHER")
R_LAN = make_run(LANB, "lan-flow", "MARK-LAN")
MARKS = ("MARK-SHOP", "MARK-OTHER", "MARK-LAN")


def stamped(user_id, brain):
    t = turn_context.make("dashboard", session_id="s-1", chat_id="s-1", la_chu=(user_id == identity.OWNER_ID))
    return identity.stamp_turn(t, identity.user(user_id, "session"), str(brain))


def run_as(turn, root, args):
    ctx, h = handler_for(root)

    async def go():
        tok = turn_context.bind(turn) if turn is not None else None
        try:
            return str(await h(args, ctx))
        finally:
            if tok is not None:
                turn_context.reset(tok)
    return asyncio.run(go())


def show(user_id, root, rid):
    return run_as(stamped(user_id, root), root, {"op": "show", "id": rid})


def runs(user_id, root):
    return run_as(stamped(user_id, root), root, {"op": "runs"})


def not_found_like(out, rid):
    """Reads exactly like a missing id: same text as an id that never existed."""
    missing = "zz-missing-run"
    ref = run_as(None, SHOP, {"op": "show", "id": missing})
    return out.startswith("ERROR") and out.replace(rid, missing) == ref and not any(m in out for m in MARKS)


access.set_provider(provider, "test-wfrun", kinds=["agent"])

# ---- 1. an account and a brain it may not open ----
out = show("minh", SHOP, R_OTHER)
check("1. a member cannot show a run of a brain it may not open", not_found_like(out, R_OTHER), out)
out = show("minh", OTHER, R_OTHER)
check("1. ... not even when its turn names that brain", not_found_like(out, R_OTHER), out)
out = show("minh", SHOP, R_LAN)
check("1. ... nor a run of another account's own Sub Brain", not_found_like(out, R_LAN), out)
out = runs("minh", OTHER)
check("1. op=runs lists nothing for a brain it may not open",
      "MARK-OTHER" not in out and R_OTHER not in out and not out.startswith("ERROR"), out)
check("1. ... worded like a brain with no runs", out == run_as(None, _BRAINS / "Brain Default", {"op": "runs"}), out)
out = runs("minh", LANB)
check("1. op=runs lists nothing of another account's Sub Brain", R_LAN not in out and "MARK-LAN" not in out, out)
out = show("lan", LANB, R_SHOP)
check("1. its own Sub Brain gives an account no read of the main brain's runs", not_found_like(out, R_SHOP), out)

# ---- 2. allowed brains ----
out = show("minh", SHOP, R_SHOP)
check("2. a member shows a run of its granted brain", "RESULT MARK-SHOP" in out and "step MARK-SHOP" in out, out)
out = runs("minh", SHOP)
check("2. ... and lists that brain's runs only", R_SHOP in out and R_OTHER not in out and R_LAN not in out, out)
out = show("lan", LANB, R_LAN)
check("2. an account shows a run of its own Sub Brain", "RESULT MARK-LAN" in out, out)
out = runs("lan", LANB)
check("2. ... and lists it", R_LAN in out and R_SHOP not in out, out)
GRANT.discard(("minh", "Shop"))
out = show("minh", SHOP, R_SHOP)
check("2. the grant taken back: the next show reads as not found", not_found_like(out, R_SHOP), out)
out = runs("minh", SHOP)
check("2. ... and the list is empty", R_SHOP not in out, out)
GRANT.add(("minh", "Shop"))
WF_USE.discard(("minh", "Shop"))
out = show("minh", SHOP, R_SHOP)
check("2. the brain open but workflow use taken back: not found", not_found_like(out, R_SHOP), out)
WF_USE.add(("minh", "Shop"))
access.clear_provider("test-wfrun")
access.set_provider(provider, "test-wfrun")
out = show("minh", SHOP, R_SHOP)
check("2. a provider that did not declare the agent question: not found", not_found_like(out, R_SHOP), out)
out = show("lan", LANB, R_LAN)
check("2. ... its own Sub Brain included", not_found_like(out, R_LAN), out)
access.clear_provider("test-wfrun")
access.set_provider(provider, "test-wfrun", kinds=["agent"])

# ---- 3. no provider, a turn stamped with nobody ----
access.clear_provider("test-wfrun")
out = show("minh", SHOP, R_SHOP)
check("3. no provider (D12): a member reads nothing", not_found_like(out, R_SHOP), out)
out = show("lan", LANB, R_LAN)
check("3. ... its own Sub Brain included", not_found_like(out, R_LAN), out)
out = show(identity.OWNER_ID, SHOP, R_OTHER)
check("3. ... the owner still reads every run", "RESULT MARK-OTHER" in out, out)
access.set_provider(provider, "test-wfrun", kinds=["agent"])
nobody = identity.stamp_turn(turn_context.make("dashboard", session_id="s-x"), identity.NOBODY, str(SHOP))
out = run_as(nobody, SHOP, {"op": "show", "id": R_SHOP})
check("3. a turn stamped with nobody reads nothing", not_found_like(out, R_SHOP), out)
out = run_as(nobody, SHOP, {"op": "runs"})
check("3. ... and lists nothing", R_SHOP not in out, out)

# ---- 4. the owner is unchanged ----
for rid, mark in ((R_SHOP, "MARK-SHOP"), (R_OTHER, "MARK-OTHER"), (R_LAN, "MARK-LAN")):
    out = show(identity.OWNER_ID, SHOP, rid)
    check(f"4. the owner shows any run by id ({mark})", f"RESULT {mark}" in out, out)
    out = run_as(None, SHOP, {"op": "show", "id": rid})
    check(f"4. ... and so does a turn that names no account ({mark})", f"RESULT {mark}" in out, out)
for root, rid in ((SHOP, R_SHOP), (OTHER, R_OTHER), (LANB, R_LAN)):
    out = runs(identity.OWNER_ID, root)
    check(f"4. the owner lists the runs of {Path(root).name}", rid in out, out)
job = turn_context.make("kanban", session_id="job-1", chat_id="job-1")
out = run_as(job, SHOP, {"op": "show", "id": R_OTHER})
check("4. the owner's background work is unchanged", "RESULT MARK-OTHER" in out, out)

# ---- 5. the outer wall ----
_tools, route = plugins_host.plugin_tools("full", str(SHOP))


async def outer(turn):
    tok = turn_context.bind(turn)
    try:
        return str(await route["javis_workflow"]["call"]({"op": "show", "id": R_SHOP}))
    finally:
        turn_context.reset(tok)
out = asyncio.run(outer(stamped("minh", SHOP)))
check("5. plugins_host still refuses the tool to an account at the call",
      out.startswith("ERROR") and "javis_workflow" in out and "MARK-SHOP" not in out, out)
out = asyncio.run(outer(stamped(identity.OWNER_ID, SHOP)))
check("5. control: the owner's call goes through", "RESULT MARK-SHOP" in out, out)

# 6. A customer bot never gets the tool: it would list and read the owner's runs of the bot's brain.
import mcp_hub  # noqa: E402
check("6. javis_workflow is owner-only: hidden from a customer bot", "javis_workflow" in mcp_hub.OWNER_ONLY_TOOLS
      and "javis_workflow" in mcp_hub.hidden_tools(""))
import account_agents  # noqa: E402
check("6. an account's turn gets it only under workflow use of the turn's brain (2026-12-22)",
      "javis_workflow" in account_agents.TOOLS and not account_agents.workflow_tool_open("lan"))

print("\nFAIL:" if _fails else "\nOK - workflow_run_brain_access", _fails or "")
raise SystemExit(1 if _fails else 0)
