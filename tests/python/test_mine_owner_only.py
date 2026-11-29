"""The Mine tab holds only what the owner assigns (owner, 29/11/2026).

    python tests/run.py mine_owner_only

Field report: "đang bị nhầm thông báo với giao việc, giao việc là tạo nhiệm vụ còn thông báo thì không đưa vào giao
việc". A webhook (a new POS order) and a customer bot (a new Messenger customer) told the owner about events by adding
"Xử lý đơn mới..." items to the Mine tab with `javis_mytask`. Guarded:

  1. The owner's own live turn (dashboard, the owner's channel) adds, edits and ticks as before; so does a turn with no
     identity at all (the owner's chat on an engine that cannot carry the turn yet).
  2. A customer bot, a Kanban job, a reminder, a webhook run, a team step: every op that changes the list is refused
     with a line telling the model to put the news in its final answer; nothing is written. Listing still works.
  3. A webhook run (reminders._run_task with no turn) binds a background turn, so it is never taken for the owner.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import importlib.util
import tempfile
from pathlib import Path

import my_tasks  # noqa: E402
import plugins_host  # noqa: E402
import turn_context  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


VAULT = Path(tempfile.mkdtemp(prefix="javis-mine-owner-"))


def atomic_write(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


feat = my_tasks.MyTasks(my_tasks.MyTasksDeps(brain_root=lambda b: str(b), atomic_write_text=atomic_write))
my_tasks._FEATURE = feat
spec = importlib.util.spec_from_file_location("javis_mine_plugin", ROOT / "system/plugins/javis-mine/plugin.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
ctx = plugins_host.PluginContext("javis-mine", "bundled", ROOT / "system/plugins/javis-mine", str(VAULT))
m.register(ctx)
call = plugins_host._make_call(ctx._tools[0], ctx, "full")


def titles():
    return [t.get("title") for t in feat.load(str(VAULT)).get("tasks") or []]


def under(turn, args):
    tok = turn_context.bind(turn)
    try:
        return str(asyncio.run(call(args)))
    finally:
        turn_context.reset(tok)


# 1. The owner
out = under(turn_context.make("dashboard", chat_id="s1", la_chu=True, session_id="s1"), {"op": "add", "title": "Gọi nhà cung cấp"})
check("the owner's dashboard chat adds a task", "OK" in out and "Gọi nhà cung cấp" in titles(), out)
out = under(turn_context.make("telegram", "42", "private", "42", True), {"op": "check", "name": "Gọi nhà cung cấp"})
check("the owner's own channel ticks it", "REFUSED" not in out, out)
out = under(None, {"op": "add", "title": "Việc từ Grok"})
check("a turn with no identity (an engine that cannot carry it) is the owner's chat", "Việc từ Grok" in titles(), out)

# 2. Everyone else
others = {
    "a customer bot (even at full access)": turn_context.make("messenger", "701", "private", "701", False),
    "a Kanban job": turn_context.make("kanban", chat_id="web:s1", job="kanban:t1"),
    "a reminder": turn_context.make("reminder", chat_id="42", job="rem:r1:1"),
    "a webhook run": turn_context.make("background"),
    "a team step": turn_context.make("team", chat_id="team1", team_gate="g1"),
    "Auto's own turn": turn_context.make("pulse", chat_id="web:s1", job="pulse:1"),
}
for who, turn in others.items():
    before = titles()
    out = under(turn, {"op": "add", "title": "Xử lý đơn mới từ webhook POS: khách Nguyễn Dư"})
    check(f"{who}: adding is refused, nothing written, told to report in the answer",
          out.startswith("REFUSED") and "final answer" in out and titles() == before, out)
    out = under(turn, {"op": "delete", "name": "Gọi nhà cung cấp"})
    check(f"{who}: deleting the owner's task is refused too", out.startswith("REFUSED") and "Gọi nhà cung cấp" in titles(), out)
out = under(others["a webhook run"], {"op": "list", "scope": "all"})
check("listing still works in a background run", "Việc từ Grok" in out and "REFUSED" not in out, out)

# 3. A webhook run binds a background turn
import reminders  # noqa: E402

seen = []


class _Stop(BaseException):
    """Stops the run right after the system prompt is asked for, before any engine is built."""


class _Deps:
    build_agent_prompt = None

    def build_system_prompt(self, brain):
        seen.append(turn_context.current())
        raise _Stop()


feature = object.__new__(reminders.RemindersFeature)
feature.deps = _Deps()
try:
    asyncio.run(feature._run_task("brain", "Có đơn mới: báo anh"))
except _Stop:
    pass
check("a webhook run with no turn of its own runs under a background turn, never as the owner",
      len(seen) == 1 and seen[0] and seen[0].get("kenh") == "background" and not seen[0].get("la_chu"), seen)
check("and the turn is gone once the run ends", turn_context.current() is None)

seen.clear()
tok = turn_context.bind(turn_context.make("reminder", chat_id="42", job="rem:r1:1"))
try:
    asyncio.run(feature._run_task("brain", "7h nhắc anh"))
except _Stop:
    pass
finally:
    turn_context.reset(tok)
check("a reminder keeps its own turn", len(seen) == 1 and seen[0].get("kenh") == "reminder", seen)

# A loop, and a webhook whose action is a workflow (review of 2026-11-29: both still ran with no turn).
import self_improve  # noqa: E402

seen.clear()
loops = object.__new__(self_improve.LoopFeature)
loops.lock = asyncio.Lock()
loops.get_loop = lambda brain, slug: {"goal": "x", "mode": "full", "name": slug}
loops.deps = type("D", (), {"brain_root": staticmethod(lambda b: str(VAULT))})()
loops._running = None


async def fake_inner(brain, slug, loop, reason):
    seen.append(turn_context.current())
    return {"ok": True}
loops._run_cycle_inner = fake_inner
asyncio.run(loops.run_cycle("brain", "kiem-don", "manual"))
check("a loop cycle (even started with Run now) runs under a loop turn, never as the owner",
      len(seen) == 1 and seen[0] and seen[0].get("kenh") == "loop" and not seen[0].get("la_chu"), seen)

import main  # noqa: E402

seen.clear()


async def fake_workflow(*a, **k):
    seen.append(turn_context.current())
    yield {"type": "done", "result": "ok"}
orig_wf = main.execute_workflow
main.execute_workflow = fake_workflow
try:
    asyncio.run(main._webhook_run_workflow("brain", "don-moi", "Có đơn mới", "full"))
finally:
    main.execute_workflow = orig_wf
check("a webhook workflow action runs under a background turn",
      len(seen) == 1 and seen[0] and seen[0].get("kenh") == "background" and not seen[0].get("la_chu"), seen)

if fails:
    print(f"\nFAIL - test_mine_owner_only: {len(fails)} failed")
    raise SystemExit(1)
print("\nOK - test_mine_owner_only: all pass")
