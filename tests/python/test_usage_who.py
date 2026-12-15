"""Every model call in the usage ledger says who it was for (E4a, 2026-12-15).

    python tests/run.py usage_who      (no network, fake Grok and Antigravity over the real WebSocket)

Contract:
1. A line of usage-events.jsonl written during a turn carries "who": the person (identity.turn_user: "owner" or the
   account id), the brain by its name in the brain list, the conversation (chat session id, else chat id) and the
   channel. Keys with nothing to say are left out; outside any turn there is no "who" at all.
2. The brain is named the way grants name it: a linked brain by its link, the "brain" shorthand by the default
   brain's folder, an account turn's own `brain_name` first.
3. Background work stamps its brain: a reminder, a loop and a webhook workflow name the brain they run in, with no
   person (the server works on its own). Channel, chatbot, team and pulse turns name theirs too.
4. The owner's Grok Build and Antigravity chats write usage lines: before 2026-12-15 those two lanes never did. Grok
   reports a turn's numbers twice (`usage`, then `end`): every lane records them once.
5. The usage index still reads such lines.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-usage-who-"))
_BRAINS = _TMP / "brains"
for d in (_TMP / "state", _BRAINS / "Work", _TMP / "elsewhere" / "Shared"):
    d.mkdir(parents=True)
os.symlink(_TMP / "elsewhere" / "Shared", _BRAINS / "Team")
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_WARM_BUDGET_MB"] = "0"

import fast_path_runtime    # noqa: E402
import identity             # noqa: E402
import main                 # noqa: E402
import turn_context         # noqa: E402
import usage_index          # noqa: E402
import usage_store          # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


EVENTS = usage_store._EVENTS_PATH


def lines():
    try:
        return [json.loads(x) for x in EVENTS.read_text(encoding="utf-8").splitlines() if x.strip()]
    except FileNotFoundError:
        return []


def record_in(turn, provider="openrouter"):
    tok = turn_context.bind(turn) if turn is not None else None
    try:
        usage_store.record(provider, "m/x", 100, 20)
    finally:
        if tok is not None:
            turn_context.reset(tok)
    return lines()[-1]


def stamped(kenh, principal, brain, **kw):
    return identity.stamp_turn(turn_context.make(kenh, **kw), principal, brain)


# ---- 1. who, in the owner's chat and an account's ----
line = record_in(stamped("dashboard", identity.owner("session"), str(_BRAINS / "Work"), session_id="s-1",
                         chat_id="s-1", la_chu=True))
check("1. the owner's chat line names the owner, brain, conversation and channel",
      line.get("who") == {"user": "owner", "brain": "Work", "conversation": "s-1", "channel": "dashboard"}, line)
check("1. the line keeps its usual fields", line.get("provider") == "openrouter" and line.get("in") == 100
      and line.get("out") == 20, line)
turn = stamped("dashboard", identity.user("lan", "session"), str(_BRAINS / "Work"), session_id="s-2", chat_id="s-2")
turn["brain_name"] = "Work"
line = record_in(turn)
check("1. an account's line names the account", (line.get("who") or {}).get("user") == "lan", line)
line = record_in(turn_context.make("telegram", chat_id="12345", la_chu=True))
check("1. a chat id stands in for the conversation; no brain, no key",
      line.get("who") == {"user": "owner", "conversation": "12345", "channel": "telegram"}, line)
line = record_in(None)
check("1. outside a turn there is no who", "who" not in line, line)

# ---- 2. the brain's name ----
line = record_in(stamped("dashboard", identity.owner("session"), "brain", session_id="s-3", la_chu=True))
check("2. the shorthand names the default brain's folder",
      (line.get("who") or {}).get("brain") == Path(str(main._default_brain_dir())).name, line)
line = record_in(stamped("dashboard", identity.owner("session"), str(_TMP / "elsewhere" / "Shared"),
                         session_id="s-4", la_chu=True))
check("2. a linked brain is named by its link, as grants name it", (line.get("who") or {}).get("brain") == "Team", line)
turn = stamped("dashboard", identity.user("lan", "session"), str(_BRAINS / "Work"), session_id="s-5")
turn["brain_name"] = "Chosen"
line = record_in(turn)
check("2. an account turn's own brain name comes first", (line.get("who") or {}).get("brain") == "Chosen", line)
usage_store.BRAIN_LABEL = lambda raw: (_ for _ in ()).throw(RuntimeError("broken"))
usage_store._BRAIN_LABELS.clear()
line = record_in(stamped("dashboard", identity.owner("session"), str(_BRAINS / "Work"), session_id="s-6",
                         la_chu=True))
check("2. a broken resolver still writes the line, with the folder's name",
      (line.get("who") or {}).get("brain") == "Work" and line.get("in") == 100, line)
usage_store.BRAIN_LABEL = main._usage_brain_label
usage_store._BRAIN_LABELS.clear()

# ---- 3. background work ----
CAUGHT = []


def catch_turn(*a, **k):
    CAUGHT.append(dict(turn_context.current() or {}))
    raise SystemExit("stop here")


async def first_turn(coro):
    try:
        await coro
    except SystemExit:
        pass
    return CAUGHT[-1] if CAUGHT else {}


real_execute = main.execute_workflow
main.execute_workflow = catch_turn
got = asyncio.run(first_turn(main._webhook_run_workflow(str(_BRAINS / "Work"), "wf", "go", "full")))
main.execute_workflow = real_execute
check("3. a webhook workflow runs in a turn that names its brain", got.get("brain") == str(_BRAINS / "Work")
      and got.get("kenh") == "background", got)
tok = turn_context.bind(got)
try:
    w = usage_store.who()
finally:
    turn_context.reset(tok)
check("3. and its usage names the brain with no person", w.get("brain") == "Work" and "user" not in w, w)

import reminders  # noqa: E402
import self_improve  # noqa: E402
from types import SimpleNamespace  # noqa: E402


async def capture(*a, **k):
    CAUGHT.append(dict(turn_context.current() or {}))
    return ("", "")


CAUGHT.clear()
fake = SimpleNamespace(_run_task=capture)
asyncio.run(reminders.RemindersFeature._run_task(fake, str(_BRAINS / "Work"), "làm việc"))
got = CAUGHT[-1] if CAUGHT else {}
check("3. a reminder task run with no turn of its own runs in one that names its brain",
      got.get("brain") == str(_BRAINS / "Work") and got.get("kenh") == "background", got)


class FakeLoops:
    lock = asyncio.Lock()
    deps = SimpleNamespace(brain_root=lambda b: str(b))
    _running = None

    def get_loop(self, brain, slug):
        return {"name": slug, "mode": "full"}

    async def _run_cycle_inner(self, brain, slug, loop, reason):
        CAUGHT.append(dict(turn_context.current() or {}))
        return {"ok": True}


CAUGHT.clear()
asyncio.run(self_improve.LoopFeature.run_cycle(FakeLoops(), str(_BRAINS / "Work"), "vong"))
got = CAUGHT[-1] if CAUGHT else {}
check("3. a loop cycle runs in a turn that names its brain", got.get("brain") == str(_BRAINS / "Work")
      and got.get("kenh") == "loop", got)

# A channel turn (the owner's Telegram/Zalo, or a customer chatbot) runs through _tg_answer.
async def channel_engine(text, meta, progress, *, prov, bot=None, **_kw):
    CAUGHT.append(dict(turn_context.current() or {}))
    return "Dạ."


async def _quiet(*a, **k):
    return ""


_saved = {n: getattr(main, n) for n in ("_tg_answer_engine", "_record_quality_shadow", "_canh_bao_hua_suong")}
main._tg_answer_engine = channel_engine
main._record_quality_shadow = lambda *a, **k: None
main._canh_bao_hua_suong = _quiet
CAUGHT.clear()


async def _progress(s):
    pass


asyncio.run(main._tg_answer("chào", {"chat_id": "777"}, _progress, channel="zalo",
                            bot={"id": "b1", "slug": "shop", "brain": str(_BRAINS / "Work"), "muc_quyen": "read_docs"},
                            ghi_kho=False))
for _n, _v in _saved.items():
    setattr(main, _n, _v)
got = CAUGHT[-1] if CAUGHT else {}
check("3. a chatbot turn on a channel names its brain", main._brain_root(got.get("brain") or "")
      == main._brain_root(str(_BRAINS / "Work")) and got.get("kenh") == "zalo", got)

# ---- 4. the owner's Grok Build and Antigravity chats ----


class _NoFastPath:
    def prepare(self, *a, **k):
        return fast_path_runtime.FastPathPlan("legacy", "test", "legacy")


main.cfgmod.gate_active = lambda: False
main._FAST_PATH = _NoFastPath()
main._plan_account_apply = lambda *a, **k: "main"
main._apply_grok_hub = lambda *a, **k: None
main._apply_antigravity_hub = lambda *a, **k: None


class FakeCli:
    USAGE = {}

    def __init__(self, *a, **k):
        self.mode, self.session_id, self.resumable = "full", None, False

    def is_available(self):
        return True

    async def query(self, prompt):
        yield {"type": "delta", "content": "Dạ."}
        yield {"type": "usage", **self.USAGE}
        yield {"type": "final", "content": "Dạ."}

    def __getattr__(self, name):
        return None


class FakeGrok(FakeCli):
    USAGE = {"input_tokens": 300, "output_tokens": 40, "total_tokens": 340, "cached": 0}

    async def query(self, prompt):
        # The real stream (test_grok_cli.py canary): a `usage` line, then `end` carrying the same numbers, each turned
        # into a usage event by GrokCLI.
        yield {"type": "delta", "content": "Dạ."}
        yield {"type": "usage", **self.USAGE}
        yield {"type": "usage", **self.USAGE}
        yield {"type": "final", "content": "Dạ."}


class FakeAgy(FakeCli):
    USAGE = {"context_tokens": 900, "input_tokens": 500, "output_tokens": 60, "total_tokens": 1460, "cached": 400}


main.grok_cli.GrokCLI = FakeGrok
main.antigravity_cli.AntigravityCLI = FakeAgy
ROUTE = {"now": ("grok-cli", "cli", "", "")}
main._chat_provider_for_session = lambda mcfg, row: ROUTE["now"]
client = TestClient(main.app, base_url="http://127.0.0.1")
store = main.get_store()


def chat_turn(route):
    ROUTE["now"] = route
    sid = store.create_session(brain="brain", channel="web")
    with client.websocket_connect("/ws", headers={"host": "127.0.0.1:7777", "origin": "http://127.0.0.1:7777"}) as ws:
        ws.send_text(json.dumps({"message": "chào", "brain": "brain", "session_id": sid}))
        t0 = time.time()
        while time.time() - t0 < 30:
            if json.loads(ws.receive_text()).get("type") == "turn_done":
                break
    return sid


before = len(lines())
sid = chat_turn(("grok-cli", "cli", "", ""))
new = [x for x in lines()[before:] if x.get("provider") == "grok-cli"]
check("4. a Grok Build chat turn writes a usage line", len(new) == 1 and new[0].get("in") == 300
      and new[0].get("out") == 40, lines()[before:])
check("4. naming the owner and that chat", (new[-1].get("who") or {}).get("user") == "owner"
      and (new[-1].get("who") or {}).get("conversation") == sid if new else False, new)
before = len(lines())
sid = chat_turn(("antigravity-cli", "cli", "", ""))
new = [x for x in lines()[before:] if x.get("provider") == "antigravity-cli"]
check("4. an Antigravity chat turn writes a usage line", len(new) == 1 and new[0].get("in") == 500
      and new[0].get("out") == 60, lines()[before:])
check("4. naming the owner and that chat", (new[-1].get("who") or {}).get("conversation") == sid if new else False,
      new)




async def adapter_usage():
    out = []
    async for ev in main._cli_sub_doc(FakeGrok(), "chào", "grok-x"):
        if ev.get("type") == "usage":
            out.append(ev)
    return out


got = asyncio.run(adapter_usage())
check("4. the channel and member lanes get one usage event per Grok turn, not two",
      got == [{"type": "usage", "input": 300, "output": 40}], got)

# ---- 3 (cont.). the scheduled reminder firing, team steps and pulse turns ----
# A scheduled firing binds its own turn in `_fire`, so `_run_task` (driven above) never stamps it. `_fire` needs a full
# reminder store to drive, so its stamp is pinned on the source: the line right after the turn is made.
import inspect  # noqa: E402

_src = inspect.getsource(reminders.RemindersFeature._fire).splitlines()
_at = [i for i, x in enumerate(_src) if 'turn_context.make("reminder"' in x]
check("3. a scheduled reminder firing stamps the brain on the turn it binds",
      len(_at) == 1 and '_turn["brain"] = str(brain' in _src[_at[0] + 1], _at)

BOUND = []
_real_bind = turn_context.bind


def _spy_bind(turn):
    BOUND.append(dict(turn or {}))
    return _real_bind(turn)


async def _team_step(run):
    try:
        await run({"team_id": "t-1", "turn_id": "u-1"})
    except Exception:  # noqa: BLE001 - only the turn it bound matters here; no real engine is built
        pass

turn_context.bind = _spy_bind
try:
    BOUND.clear()
    _p, _m, team_run = main._team_engine_for({"brain_id": "brain", "team_id": "t-1"}, "javis-core", "work")
    asyncio.run(_team_step(team_run))
    check("3. a team step names the team's brain", any(t.get("kenh") == "team" and t.get("brain") == "brain"
                                                      for t in BOUND), BOUND)

    BOUND.clear()
    _orig = (main._team_engine_for, main._pulse_brain_of, main._pulse_dm_session)

    async def _pulse_exec(req):
        return {"text": ""}

    main._team_engine_for = lambda *a, **k: ("p", "m", _pulse_exec)
    main._pulse_brain_of = lambda key: str(_BRAINS / "Work")
    main._pulse_dm_session = lambda key: ("s-pulse", "javis-core")
    try:
        _p, _m, pulse_run = main._pulse_engine_for("javis-core", "team:t-1", "pulse")
        asyncio.run(pulse_run({"tool_turn": True, "turn_id": "u-2"}))
    finally:
        main._team_engine_for, main._pulse_brain_of, main._pulse_dm_session = _orig
    check("3. a pulse turn with tools names its brain", any(t.get("kenh") == "pulse"
                                                           and t.get("brain") == str(_BRAINS / "Work")
                                                           for t in BOUND), BOUND)
finally:
    turn_context.bind = _real_bind

# ---- 5. the index still reads these lines ----
usage_index.refresh()
conn = usage_index._connect() if hasattr(usage_index, "_connect") else None
if conn is not None:
    rows = conn.execute("SELECT provider, SUM(input), SUM(output) FROM file_daily WHERE path=? GROUP BY provider",
                        (str(EVENTS),)).fetchall()
    got = {r[0]: (r[1], r[2]) for r in rows}
    check("5. the index counts the lines that carry who", got.get("api", (0, 0))[0] >= 100
          and got.get("grok-cli") == (300, 40) and got.get("antigravity-cli") == (500, 60), got)
else:
    check("5. the index can be opened", False, dir(usage_index))

print()
if _fails:
    print(f"FAIL: {len(_fails)}")
    raise SystemExit(1)
print("All checks passed")
