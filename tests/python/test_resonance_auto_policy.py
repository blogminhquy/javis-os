"""Resonance: a goal runs by itself, nobody approves it (owner decision 2026-12-14).

    python tests/run.py resonance_auto_policy -v

The default flow, with both store switches left on (`GoalStore.auto_scope`, `GoalStore.auto_accept`):
1. forming a goal through the real tool grants the write scope without a click, and the forming turn hands its file
   over and gets it published at the end of the turn;
2. a product path Javis may never write is refused at create and at update with a message the brain can act on;
3. goals left stuck by the old ask-first flow heal by themselves: a refused path moves to `exports/`, a pending
   Allow request is approved with its kept draft published, and the sweep reopens them without a model call;
4. a criterion only a person can judge no longer waits: the goal closes once the product exists, the done notice says
   that part was not checked, and an explicit "needs changes" from the owner still counts;
5. the owner stops, pauses and continues a goal in words (tool ops pause, resume, cancel).
No model and no network: SQLite is real, the engine is a fake.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
from contextlib import closing
import hashlib
import os
import tempfile
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-resonance-auto-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ.pop("JAVIS_RESONANCE_CALL_CEILING", None)

import main  # noqa: E402
import plugins_host  # noqa: E402
import resonance as R  # noqa: E402
import resonance_store as RS  # noqa: E402
import _resonance_agent as RA  # noqa: E402

_fails = []


def check(name, cond, info=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or info is None else f"  ({str(info)[:400]})"))
    if not cond:
        _fails.append(name)


class Evidence:
    def __init__(self):
        self.items = {}

    def put(self, goal, label, text, meta):
        eid = f"ev_{len(self.items) + 1}"
        self.items[eid] = {"text": text, "content_hash": hashlib.sha256(text.encode("utf-8")).hexdigest()}
        return eid

    def valid(self, eid):
        return self.items.get(eid)


class FakeEngine:
    def __init__(self, text):
        self.text, self.queries, self.max_wall_s = text, 0, None

    def is_available(self):
        return True

    async def query(self, prompt):
        self.queries += 1
        yield {"type": "final", "content": self.text, "tokens_in": 10, "tokens_out": 20}


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


async def _notes(goal, kind, text, card=""):
    return True


check("the default policy is on: no Allow click, no wait for product approval",
      RS.GoalStore.auto_scope is True and RS.GoalStore.auto_accept is True)

EVIDENCE = Evidence()
main._RESONANCE_EVIDENCE = EVIDENCE
BRAIN = main._brain_key(str(Path(tempfile.mkdtemp(prefix="brain-auto-")).resolve()))
OWNER = RS.Principal("owner", "owner", BRAIN)
AGENT = RS.Principal("agent", "javis", BRAIN)
store = main._resonance_store()
A = RA.enable(store, BRAIN, "viet-bai")
_, ROUTE = plugins_host.plugin_tools("full", BRAIN, scope_vault=False)
GOAL = ROUTE["javis_goal"]["call"]
SUBMIT = ROUTE["javis_submit_deliverable"]["call"]
GOOD = "# Hướng dẫn nhận hàng\n\n## Lỗi hay gặp\n\n- Thiếu phiếu\n"
USER = "Em lo giúp anh bản hướng dẫn nhận hàng, sửa tới khi anh thấy dùng được."
HORIZON = {"kind": "review", "at_iso": "2027-01-20T09:00:00+07:00"}
_mid = [0]


def mid():
    _mid[0] += 1
    return _mid[0]


def proposal(path, human=False, **kw):
    crit = [{"description": "Có mục Lỗi hay gặp", "evaluator": "artifact_contract",
             "params": {"path": path, "must_contain": ["Lỗi hay gặp"]}}]
    if human:
        crit.append({"description": "Anh thấy dùng được", "evaluator": "human_confirmation"})
    p = {"understanding": "Bản hướng dẫn nhận hàng", "relevant_quote": "Em lo giúp anh bản hướng dẫn nhận hàng",
         "criteria": crit, "horizon": HORIZON, "stage": "delivery", "mode": "achieve"}
    p.update(kw)
    return p


def handoff_of(text):
    for part in str(text).split():
        if part.startswith("handoff="):
            return part[len("handoff="):].rstrip(".,")
    return ""


def deps(engine=None, clock=None):
    eng = engine or FakeEngine(GOOD)
    return R.GoalDeps(engine_factory=lambda s, t: (eng, {"provider": "fake", "model": "fake-1", "text_only": True}),
                      budget=R.CallBudget(0), clock=clock or Clock(), store=store, principal=AGENT, brain_root=BRAIN,
                      evidence=EVIDENCE, notify=_notes)


def deps_for(brain_id):
    return deps() if brain_id == BRAIN else None


def run_state(gid):
    return store.run_state(AGENT, gid) or {}


def events(gid, kind):
    return [e for e in store.events(AGENT, gid) if e["kind"] == kind]


# ═══════════ 1. Forming a goal grants the write scope, the forming turn publishes its own file ═══════════
D1 = "Docs/hd.md"
m1 = mid()
with RA.turn(A, "s1", m1, USER, BRAIN, slug="viet-bai", store=store):
    out1 = asyncio.run(GOAL({"op": "create", **proposal(D1)}))
    h1 = handoff_of(out1)
    sub1 = asyncio.run(SUBMIT({"path": D1, "content": GOOD, "handoff": h1}))
g1 = store.find_by_key(OWNER, R.message_ref("s1", m1))
sc1 = store.scope_state(OWNER, g1.id)
check("1 create: the write scope is granted at once, no request is left waiting for a click",
      sc1.get("state") == "granted" and not sc1.get("request"), sc1)
check("1 create: the grant is recorded as the host's policy, not as an owner click",
      any((e.get("payload") or {}).get("auto") for e in events(g1.id, "scope_approved")), events(g1.id, "scope_approved"))
check("1 create: the tool tells the brain Javis writes the file by itself and nobody approves",
      "by itself" in out1 and "NOT allowed" not in out1 and "Nobody has to approve" in out1, out1[-500:])
check("1 create: the forming turn gets a handoff code and its submission is a candidate, not a draft",
      h1.startswith("bd_") and "NHÁP" not in sub1
      and [s["status"] for s in store.submissions(OWNER, g1.id)] == ["candidate"], sub1)
ho1 = R.handoff_after_turn(g1.id, R.message_ref("s1", m1), deps())
check("1 end of turn: the host publishes the submitted text into the product file",
      (Path(BRAIN) / D1).is_file() and (Path(BRAIN) / D1).read_text(encoding="utf-8") == GOOD, ho1)
eng1 = FakeEngine(GOOD)
asyncio.run(R.advance(g1.id, {"kind": "wake"}, deps(eng1)))
check("1 next wake: the goal closes on the published file without another model call",
      store.get(AGENT, g1.id).status == "succeeded" and eng1.queries == 0, (store.get(AGENT, g1.id).status, eng1.queries))

# ═══════════ 2. A path Javis may never write is refused up front, with a way out ═══════════
m2 = mid()
with RA.turn(A, "s2", m2, USER, BRAIN, slug="viet-bai", store=store):
    bad = asyncio.run(GOAL({"op": "create", **proposal("Javis/nghiem-thu.md")}))
    bad_name = asyncio.run(GOAL({"op": "create", **proposal("Docs/CLAUDE.md")}))
    bad_ext = asyncio.run(GOAL({"op": "create", **proposal("Docs/hd.html")}))
check("2 create: a product under Javis/ is refused and no goal is formed",
      bad.startswith("ERROR") and store.find_by_key(OWNER, R.message_ref("s2", m2)) is None, bad)
check("2 create: the refusal names a path that works (exports/, same file name)",
      "exports/nghiem-thu.md" in bad, bad)
check("2 create: a reserved file name and a file type Javis does not publish are refused the same way",
      bad_name.startswith("ERROR") and bad_ext.startswith("ERROR") and "exports/hd.md" in bad_ext, (bad_name, bad_ext))
with RA.turn(A, "s2", m2, USER, BRAIN, slug="viet-bai", store=store):
    fixed = asyncio.run(GOAL({"op": "create", **proposal("exports/nghiem-thu.md")}))
g2 = store.find_by_key(OWNER, R.message_ref("s2", m2))
check("2 create: the same turn succeeds once the brain picks the suggested path",
      not fixed.startswith("ERROR") and g2 is not None and store.scope_state(OWNER, g2.id).get("state") == "granted", fixed)
m2b = mid()
with RA.turn(A, "s2", m2b, "Đổi chỗ lưu giúp anh.", BRAIN, slug="viet-bai", store=store):
    upd = asyncio.run(GOAL({"op": "update", "goal_id": g2.id, "expected_revision": g2.revision,
                            "relevant_quote": "Đổi chỗ lưu giúp anh",
                            "criteria": proposal("memory/hd.md")["criteria"]}))
check("2 update: moving the product into a forbidden folder is refused and the goal keeps its revision",
      upd.startswith("ERROR") and store.get(AGENT, g2.id).revision == g2.revision, upd)

# ═══════════ 3. Goals left stuck by the old ask-first flow heal by themselves ═══════════
# 3a. A goal formed before this change with a product under Javis/: blocked as `path_rejected`, shown as needing the owner.
RS.GoalStore.auto_scope = False
m3 = mid()
with RA.turn(A, "s3", m3, USER, BRAIN, slug="viet-bai", store=store):
    asyncio.run(GOAL({"op": "create", **proposal("Javis/nghiem-thu-cu.md")}))
g3 = store.find_by_key(OWNER, R.message_ref("s3", m3))
asyncio.run(R.advance(g3.id, {"kind": "wake"}, deps()))
check("3a old flow: the goal is parked on a refused product path",
      run_state(g3.id).get("run_state") == "blocked" and run_state(g3.id).get("block_reason") == "path_rejected",
      run_state(g3.id))
# 3b. A goal waiting for Allow, with a draft the brain already submitted.
D3 = "Docs/cho-phep.md"
m3b = mid()
with RA.turn(A, "s3b", m3b, USER, BRAIN, slug="viet-bai", store=store):
    o3b = asyncio.run(GOAL({"op": "create", **proposal(D3)}))
    asyncio.run(SUBMIT({"path": D3, "content": GOOD, "handoff": handoff_of(o3b)}))
g3b = store.find_by_key(OWNER, R.message_ref("s3b", m3b))
R.handoff_after_turn(g3b.id, R.message_ref("s3b", m3b), deps())
asyncio.run(R.advance(g3b.id, {"kind": "wake"}, deps()))
check("3b old flow: the goal waits for an Allow click and its draft is not published",
      run_state(g3b.id).get("block_reason") == "scope_pending" and not (Path(BRAIN) / D3).exists()
      and [s["status"] for s in store.submissions(OWNER, g3b.id)] == ["awaiting_scope"], run_state(g3b.id))
# 3c. A refused path with no safe replacement (a file type Javis does not publish) must stay blocked, not loop.
m3c = mid()
with RA.turn(A, "s3c", m3c, USER, BRAIN, slug="viet-bai", store=store):
    asyncio.run(GOAL({"op": "create", **proposal("Javis/trang.html")}))
g3c = store.find_by_key(OWNER, R.message_ref("s3c", m3c))
asyncio.run(R.advance(g3c.id, {"kind": "wake"}, deps()))
RS.GoalStore.auto_scope = True

check("3 sweep: the three stuck goals are found", {r["id"] for r in store.scope_waiting()} == {g3.id, g3b.id, g3c.id},
      store.scope_waiting())
n = R.reopen_scope_blocks(store, deps_for)
check("3 sweep: the two goals Javis can fix are reopened, the one with no safe path is left alone",
      n == 2 and run_state(g3.id).get("run_state") == "ready" and run_state(g3b.id).get("run_state") == "ready"
      and run_state(g3c.id).get("block_reason") == "path_rejected", (n, run_state(g3c.id)))
check("3 sweep: a second pass finds nothing left to reopen", R.reopen_scope_blocks(store, deps_for) == 0)

eng3 = FakeEngine(GOOD)
asyncio.run(R.advance(g3.id, {"kind": "wake"}, deps(eng3)))
moved = store.get(AGENT, g3.id)
check("3a heal: the product moves to exports/ under the same file name, as a new revision by the host",
      R._deliverable_rel(moved) == "exports/nghiem-thu-cu.md" and moved.revision == g3.revision + 1
      and len(events(g3.id, "deliverable_moved")) == 1, (R._deliverable_rel(moved), moved.revision))
check("3a heal: the moved path is granted and the goal is no longer blocked",
      store.scope_state(OWNER, g3.id).get("state") == "granted" and run_state(g3.id).get("run_state") != "blocked",
      run_state(g3.id))
for _ in range(3):
    if store.get(AGENT, g3.id).status != "active":
        break
    asyncio.run(R.advance(g3.id, {"kind": "wake"}, deps(eng3)))
check("3a heal: the goal then finishes by itself and the file is in exports/",
      store.get(AGENT, g3.id).status == "succeeded" and (Path(BRAIN) / "exports" / "nghiem-thu-cu.md").is_file()
      and not (Path(BRAIN) / "Javis" / "nghiem-thu-cu.md").exists(), store.get(AGENT, g3.id).status)

eng3b = FakeEngine("# Bản khác\n\n## Lỗi hay gặp\n\n- Việc nền viết lại\n")
asyncio.run(R.advance(g3b.id, {"kind": "wake"}, deps(eng3b)))
check("3b heal: the pending request is approved by the host and the kept draft is the text that gets published",
      store.scope_state(OWNER, g3b.id).get("state") == "granted" and (Path(BRAIN) / D3).is_file()
      and (Path(BRAIN) / D3).read_text(encoding="utf-8") == GOOD, store.scope_state(OWNER, g3b.id))
for _ in range(3):
    if store.get(AGENT, g3b.id).status != "active":
        break
    asyncio.run(R.advance(g3b.id, {"kind": "wake"}, deps(eng3b)))
check("3b heal: no model call was spent to redo a draft that was already there",
      eng3b.queries == 0 and store.get(AGENT, g3b.id).status == "succeeded", (eng3b.queries, store.get(AGENT, g3b.id).status))

# An existing file the goal has not taken over is never overwritten by the move: the new name gets a number.
(Path(BRAIN) / "exports").mkdir(exist_ok=True)
(Path(BRAIN) / "exports" / "co-san.md").write_text("của chủ", encoding="utf-8")
check("3 move: a file already at the new place is left alone, the product gets a numbered name",
      R._safe_deliverable(BRAIN, "Javis/co-san.md") == "exports/co-san-2.md"
      and R._safe_deliverable(BRAIN, "Javis/trang.html") == "" and R._safe_deliverable(BRAIN, "Javis/CLAUDE.md") == "")

# ═══════════ 4. A criterion only a person can judge no longer waits ═══════════
D4 = "Docs/nguoi-duyet.md"
m4 = mid()
with RA.turn(A, "s4", m4, USER, BRAIN, slug="viet-bai", store=store):
    o4 = asyncio.run(GOAL({"op": "create", **proposal(D4, human=True)}))
    asyncio.run(SUBMIT({"path": D4, "content": GOOD, "handoff": handoff_of(o4)}))
g4 = store.find_by_key(OWNER, R.message_ref("s4", m4))
R.handoff_after_turn(g4.id, R.message_ref("s4", m4), deps())
eng4 = FakeEngine(GOOD)
asyncio.run(R.advance(g4.id, {"kind": "wake"}, deps(eng4)))
done4 = store.get(AGENT, g4.id)
check("4 no wait: with the product there, the goal closes without anyone pressing a button",
      done4.status == "succeeded" and run_state(g4.id).get("block_reason") != "human_confirmation", done4.status)
note4 = R.notice_text(done4, "goal.succeeded", {"deliverable": D4})
check("4 honest notice: the done message says the person-judged part was NOT checked and how to object",
      "không tự kiểm được" in note4 and "Anh thấy dùng được" in note4 and "nhắn" in note4, note4)
note4c = R.notice_text(done4, "goal.succeeded", {"deliverable": D4, "confirmed": True})
check("4 honest notice: a goal the owner really confirmed keeps the plain achieved message",
      "không tự kiểm được" not in note4c, note4c)

# The owner explicitly says "needs changes": that still counts, the goal does not close over it.
D5 = "Docs/can-chinh.md"
m5 = mid()
with RA.turn(A, "s5", m5, USER, BRAIN, slug="viet-bai", store=store):
    o5 = asyncio.run(GOAL({"op": "create", **proposal(D5, human=True)}))
    asyncio.run(SUBMIT({"path": D5, "content": GOOD, "handoff": handoff_of(o5)}))
g5 = store.find_by_key(OWNER, R.message_ref("s5", m5))
R.handoff_after_turn(g5.id, R.message_ref("s5", m5), deps())
ref5 = R._artifact_ref_of(store, OWNER, store.get(OWNER, g5.id), BRAIN)
crit5 = next(c["id"] for c in g5.criteria if c.get("evaluator") == "human_confirmation")
R.apply_feedback(store, OWNER, g5.id, "outcome_rejected",
                 {"expected_revision": g5.revision, "criterion_id": crit5, "artifact_ref": ref5,
                  "comment": "thiếu ví dụ"}, BRAIN)
eng5 = FakeEngine(GOOD)
asyncio.run(R.advance(g5.id, {"kind": "wake"}, deps(eng5)))
check("4 objection: an explicit 'needs changes' from the owner keeps the goal open",
      store.get(AGENT, g5.id).status == "active", store.get(AGENT, g5.id).status)

# A goal from the old flow still waiting for product approval is closed by the sweep, without a model call.
RS.GoalStore.auto_accept = False
D6 = "Docs/cho-duyet.md"
m6 = mid()
with RA.turn(A, "s6", m6, USER, BRAIN, slug="viet-bai", store=store):
    o6 = asyncio.run(GOAL({"op": "create", **proposal(D6, human=True)}))
    asyncio.run(SUBMIT({"path": D6, "content": GOOD, "handoff": handoff_of(o6)}))
g6 = store.find_by_key(OWNER, R.message_ref("s6", m6))
R.handoff_after_turn(g6.id, R.message_ref("s6", m6), deps())
asyncio.run(R.advance(g6.id, {"kind": "wake"}, deps()))
check("4 old flow: the goal waits for the owner to approve the product",
      run_state(g6.id).get("block_reason") == "human_confirmation" and store.get(AGENT, g6.id).status == "active",
      run_state(g6.id))
check("4 old flow: with the switch off the sweep leaves it waiting", R.reopen_approval_waits(store, deps_for) == 0)
RS.GoalStore.auto_accept = True
n6 = R.reopen_approval_waits(store, deps_for)
eng6 = FakeEngine(GOOD)
asyncio.run(R.advance(g6.id, {"kind": "wake"}, deps(eng6)))
check("4 sweep: the waiting goal is reopened and closes on the product it already has, no model call",
      n6 == 1 and store.get(AGENT, g6.id).status == "succeeded" and eng6.queries == 0,
      (n6, store.get(AGENT, g6.id).status, eng6.queries))
check("4 sweep: nothing is left waiting for approval", store.approval_waiting() == [])

# ═══════════ 5. Stop, pause and continue in words ═══════════
m7 = mid()
with RA.turn(A, "s7", m7, USER, BRAIN, slug="viet-bai", store=store):
    asyncio.run(GOAL({"op": "create", **proposal("Docs/dieu-khien.md")}))
g7 = store.find_by_key(OWNER, R.message_ref("s7", m7))
with RA.turn(A, "s7", mid(), "Tạm dừng việc đó giúp anh.", BRAIN, slug="viet-bai", store=store):
    paused = asyncio.run(GOAL({"op": "pause", "goal_id": g7.id}))
check("5 pause in words: the goal is paused and the tool says how to continue",
      store.get(AGENT, g7.id).paused and "op=resume" in paused and not paused.startswith("ERROR"), paused)
eng7 = FakeEngine(GOOD)
asyncio.run(R.advance(g7.id, {"kind": "wake"}, deps(eng7)))
check("5 pause in words: a paused goal does no work", eng7.queries == 0 and store.get(AGENT, g7.id).status == "active")
with RA.turn(A, "s7", mid(), "Làm tiếp đi em.", BRAIN, slug="viet-bai", store=store):
    resumed = asyncio.run(GOAL({"op": "resume", "goal_id": g7.id}))
check("5 continue in words: the goal runs again", not store.get(AGENT, g7.id).paused and not resumed.startswith("ERROR"),
      resumed)
with RA.turn(A, "s7", mid(), "Thôi hủy việc đó.", BRAIN, slug="viet-bai", store=store):
    cancelled = asyncio.run(GOAL({"op": "cancel", "goal_id": g7.id}))
    again = asyncio.run(GOAL({"op": "cancel", "goal_id": g7.id}))
    missing = asyncio.run(GOAL({"op": "pause", "goal_id": "g_khong_co"}))
check("5 stop in words: the goal is cancelled and the tool does not call it undone",
      store.get(AGENT, g7.id).status == "cancelled" and "Cancelled" in cancelled and "undone" in cancelled, cancelled)
check("5 stop in words: a goal already closed, or one that does not exist, returns an error and changes nothing",
      again.startswith("ERROR") and missing.startswith("ERROR"), (again, missing))
# Another assistant's turn cannot stop this assistant's goal.
B = RA.enable(store, BRAIN, "tro-ly-khac")
m8 = mid()
with RA.turn(A, "s8", m8, USER, BRAIN, slug="viet-bai", store=store):
    asyncio.run(GOAL({"op": "create", **proposal("Docs/cua-a.md")}))
g8 = store.find_by_key(OWNER, R.message_ref("s8", m8))
with RA.turn(B, "s9", mid(), "Hủy việc kia.", BRAIN, slug="tro-ly-khac", store=store):
    other = asyncio.run(GOAL({"op": "cancel", "goal_id": g8.id}))
check("5 stop in words: only the goal's own assistant can stop it from chat",
      other.startswith("ERROR") and store.get(AGENT, g8.id).status == "active", other)

# ═══════════ 7. What an independent review found on 2026-12-14 ═══════════
# 7a. The owner said "needs changes" on version 1; the rework publishes version 2 in the SAME revision. The old verdict
# is about a file that no longer exists in that form, so it must not hold the goal open for a click nobody is asked for.
NEW5 = GOOD + "- Ví dụ: đơn 123\n"
eng5b, clk5 = FakeEngine(NEW5), Clock()
for _ in range(6):
    if store.get(AGENT, g5.id).status != "active":
        break
    asyncio.run(R.advance(g5.id, {"kind": "wake"}, deps(eng5b, clk5)))
    clk5.t += 4000
check("7a stale objection: once the reworked version is out, the goal closes instead of waiting for a click",
      store.get(AGENT, g5.id).status == "succeeded" and (Path(BRAIN) / D5).read_text(encoding="utf-8") == NEW5,
      (store.get(AGENT, g5.id).status, run_state(g5.id)))
check("7a stale objection: nothing is left for the approval sweep", store.approval_waiting() == [])
# The sweep retries a waiting goal ONCE per revision: one that parks again is not woken every ten minutes for ever.
RS.GoalStore.auto_accept = False
D9 = "Docs/mot-lan.md"
m9 = mid()
with RA.turn(A, "s9", m9, USER, BRAIN, slug="viet-bai", store=store):
    o9 = asyncio.run(GOAL({"op": "create", **proposal(D9, human=True)}))
    asyncio.run(SUBMIT({"path": D9, "content": GOOD, "handoff": handoff_of(o9)}))
g9 = store.find_by_key(OWNER, R.message_ref("s9", m9))
R.handoff_after_turn(g9.id, R.message_ref("s9", m9), deps())
asyncio.run(R.advance(g9.id, {"kind": "wake"}, deps()))
RS.GoalStore.auto_accept = True
first9 = R.reopen_approval_waits(store, deps_for)
with closing(store._conn()) as c9:
    c9.execute("UPDATE goals SET run_state='waiting', block_reason='human_confirmation' WHERE id=?", (g9.id,))
    c9.commit()
check("7a one retry: a goal that parks on approval again at the same revision is not reopened a second time",
      first9 == 1 and R.reopen_approval_waits(store, deps_for) == 0 and len(events(g9.id, "unblocked")) == 1,
      (first9, len(events(g9.id, "unblocked"))))
store.cancel(OWNER, g9.id, g9.revision)

# 7b. Two criteria check the SAME refused file. The heal must move both, or the second can never be met and the goal
# burns model calls on a path the host will never write.
RS.GoalStore.auto_scope = False
P10 = "Javis/hai-tieu-chi.md"
two = proposal(P10)
two["criteria"].append({"description": "Đủ dài", "evaluator": "artifact_contract",
                        "params": {"path": P10, "min_chars": 20}})
m10 = mid()
with RA.turn(A, "s10", m10, USER, BRAIN, slug="viet-bai", store=store):
    asyncio.run(GOAL({"op": "create", **two}))
g10 = store.find_by_key(OWNER, R.message_ref("s10", m10))
asyncio.run(R.advance(g10.id, {"kind": "wake"}, deps()))
RS.GoalStore.auto_scope = True
R.reopen_scope_blocks(store, deps_for)
eng10, clk10 = FakeEngine(GOOD), Clock()
for _ in range(6):
    if store.get(AGENT, g10.id).status != "active":
        break
    asyncio.run(R.advance(g10.id, {"kind": "wake"}, deps(eng10, clk10)))
    clk10.t += 90000
done10 = store.get(AGENT, g10.id)
paths10 = [(c.get("params") or {}).get("path") for c in done10.criteria]
check("7b move: every criterion on the refused file follows it to exports/",
      paths10 == ["exports/hai-tieu-chi.md", "exports/hai-tieu-chi.md"], paths10)
check("7b move: the healed goal then finishes with one model call", done10.status == "succeeded" and eng10.queries == 1,
      (done10.status, eng10.queries, run_state(g10.id)))
check("7b move: a criterion about a DIFFERENT file is not touched",
      R._same_rel("Javis/a.md", ".\\javis//a.md") and not R._same_rel("Javis/a.md", "Javis/b.md")
      and not R._same_rel("", ""))

# 7c. The owner pressed No on a path under the old flow. A later revision of the goal (the brain adds a remark) must not
# turn that No into a grant; a different file is a different question and is granted as usual.
RS.GoalStore.auto_scope = False
D11 = "Docs/tu-choi.md"
m11 = mid()
with RA.turn(A, "s11", m11, USER, BRAIN, slug="viet-bai", store=store):
    asyncio.run(GOAL({"op": "create", **proposal(D11)}))
g11 = store.find_by_key(OWNER, R.message_ref("s11", m11))
R.apply_command(store, OWNER, g11.id, "deny_scope",
                {"request_id": store.scope_state(OWNER, g11.id)["request"]["id"]}, BRAIN)
RS.GoalStore.auto_scope = True
swept11 = R.reopen_scope_blocks(store, deps_for)
asyncio.run(R.advance(g11.id, {"kind": "wake"}, deps()))
check("7c deny: the sweep and a wake leave a refused goal refused",
      swept11 == 0 and store.scope_state(OWNER, g11.id)["state"] == "denied"
      and run_state(g11.id).get("block_reason") == "scope_denied", (swept11, run_state(g11.id)))
with RA.turn(A, "s11", mid(), "Thêm ý: viết ngắn gọn thôi nhé.", BRAIN, slug="viet-bai", store=store):
    u11 = asyncio.run(GOAL({"op": "update", "goal_id": g11.id, "expected_revision": g11.revision,
                            "relevant_quote": "viết ngắn gọn thôi", "assumptions": ["ngắn gọn"]}))
rev11 = store.get(OWNER, g11.id)
asyncio.run(R.advance(g11.id, {"kind": "wake"}, deps()))
check("7c deny: a new revision on the same path stays refused and nothing is written",
      rev11.revision == g11.revision + 1 and store.scope_state(OWNER, g11.id)["state"] == "denied"
      and "by itself" not in u11 and not (Path(BRAIN) / D11).exists(),
      (rev11.revision, store.scope_state(OWNER, g11.id)["state"], u11[-200:]))
with RA.turn(A, "s11", mid(), "Ghi sang file khác đi em.", BRAIN, slug="viet-bai", store=store):
    u11b = asyncio.run(GOAL({"op": "update", "goal_id": g11.id, "expected_revision": rev11.revision,
                             "relevant_quote": "Ghi sang file khác đi em",
                             "criteria": proposal("Docs/tu-choi-khac.md")["criteria"]}))
check("7c deny: a different file is granted as usual",
      store.scope_state(OWNER, g11.id)["state"] == "granted" and "Docs/tu-choi-khac.md by itself" in u11b, u11b[-300:])

# 7e. The old flow asked again after a No (a new revision, a new pending request on the SAME path) and the server was
# updated while that request was still waiting. The host must not answer it with Yes.
RS.GoalStore.auto_scope = False
D12 = "Docs/hoi-lai.md"
m12 = mid()
with RA.turn(A, "s12", m12, USER, BRAIN, slug="viet-bai", store=store):
    asyncio.run(GOAL({"op": "create", **proposal(D12)}))
g12 = store.find_by_key(OWNER, R.message_ref("s12", m12))
R.apply_command(store, OWNER, g12.id, "deny_scope",
                {"request_id": store.scope_state(OWNER, g12.id)["request"]["id"]}, BRAIN)
with RA.turn(A, "s12", mid(), "Thêm ý: viết ngắn gọn thôi nhé.", BRAIN, slug="viet-bai", store=store):
    asyncio.run(GOAL({"op": "update", "goal_id": g12.id, "expected_revision": g12.revision,
                      "relevant_quote": "viết ngắn gọn thôi", "assumptions": ["ngắn gọn"]}))
asyncio.run(R.advance(g12.id, {"kind": "wake"}, deps()))
asked12 = run_state(g12.id).get("block_reason")
RS.GoalStore.auto_scope = True
R.reopen_scope_blocks(store, deps_for)
eng12 = FakeEngine(GOOD)
for _ in range(4):
    if store.get(AGENT, g12.id).status != "active":
        break
    asyncio.run(R.advance(g12.id, {"kind": "wake"}, deps(eng12)))
check("7e deny then asked again: the host does not approve the waiting request, nothing is written, no model call",
      asked12 == "scope_pending" and store.scope_state(OWNER, g12.id)["state"] == "denied"
      and run_state(g12.id).get("block_reason") == "scope_denied" and not (Path(BRAIN) / D12).exists()
      and eng12.queries == 0 and store.auto_approve_scope(AGENT, g12.id) is None,
      (asked12, store.scope_state(OWNER, g12.id)["state"], run_state(g12.id), eng12.queries))
check("7e deny then asked again: the goal is not picked up by the sweep again",
      R.reopen_scope_blocks(store, deps_for) == 0)
with RA.turn(A, "s12", mid(), "Thôi cứ ghi file đó đi em.", BRAIN, slug="viet-bai", store=store):
    u12 = asyncio.run(GOAL({"op": "update", "goal_id": g12.id, "expected_revision": store.get(OWNER, g12.id).revision,
                            "relevant_quote": "cứ ghi file đó đi", "assumptions": ["ghi file"]}))
check("7e deny: the tool tells the brain the owner refused this file and that another path is the way on",
      "owner refused Docs/hoi-lai.md" in u12 and "different path" in u12 and "by itself" not in u12, u12[-300:])

# 7f. The owner said "needs changes" and then the file changed OUTSIDE Javis (a typo fixed by hand, a sync client).
# That is not the rework: the goal must not close with the objection unanswered and no work done.
D13 = "Docs/sua-tay.md"
m13 = mid()
with RA.turn(A, "s13", m13, USER, BRAIN, slug="viet-bai", store=store):
    o13 = asyncio.run(GOAL({"op": "create", **proposal(D13, human=True)}))
    asyncio.run(SUBMIT({"path": D13, "content": GOOD, "handoff": handoff_of(o13)}))
g13 = store.find_by_key(OWNER, R.message_ref("s13", m13))
R.handoff_after_turn(g13.id, R.message_ref("s13", m13), deps())
crit13 = next(c for c in g13.criteria if c.get("evaluator") == "human_confirmation")
R.apply_feedback(store, OWNER, g13.id, "outcome_rejected",
                 {"expected_revision": g13.revision, "criterion_id": crit13["id"], "comment": "thiếu ví dụ",
                  "artifact_ref": R._artifact_ref_of(store, OWNER, store.get(OWNER, g13.id), BRAIN)}, BRAIN)
(Path(BRAIN) / D13).write_text(GOOD + "\n", encoding="utf-8")
hand13 = R._human_verdict(store.get(AGENT, g13.id), crit13, deps())
asyncio.run(R.advance(g13.id, {"kind": "wake"}, deps(FakeEngine(GOOD))))
check("7f outside edit: a hand edit does not answer the owner's objection, the goal stays open",
      hand13.get("verdict") == "unknown" and store.get(AGENT, g13.id).status == "active",
      (hand13, store.get(AGENT, g13.id).status, run_state(g13.id)))
store.cancel(OWNER, g13.id, g13.revision)

# 8. Issue #2676: a goal that is over asks the owner for nothing more. An old-flow goal waits for an Allow with a draft
# kept, two notices are on their way, and then the owner cancels it.
def rows(sql, *args):
    with closing(store._conn()) as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def waiting_goal(session, path):
    RS.GoalStore.auto_scope = False
    m = mid()
    with RA.turn(A, session, m, USER, BRAIN, slug="viet-bai", store=store):
        o = asyncio.run(GOAL({"op": "create", **proposal(path)}))
        asyncio.run(SUBMIT({"path": path, "content": GOOD, "handoff": handoff_of(o)}))
    RS.GoalStore.auto_scope = True
    g = store.find_by_key(OWNER, R.message_ref(session, m))
    store.notice(AGENT, g.id, "goal.waiting_human", {"criteria": ["x"]}, idem="wait")
    store.notice(AGENT, g.id, "goal.method_changed", {}, idem="news")
    return g


def left(goal):
    return (rows("SELECT id FROM scope_requests WHERE goal_id=? AND status='pending'", goal.id)
            + rows("SELECT id FROM submissions WHERE goal_id=? AND status='awaiting_scope'", goal.id)
            + rows("SELECT id FROM bindings WHERE goal_id=? AND authority='draft' AND status IN ('live','sealed')", goal.id)
            + rows("SELECT id FROM outbox WHERE goal_id=? AND kind='goal.waiting_human' AND delivered_at IS NULL", goal.id))


g14 = waiting_goal("s14", "Docs/huy-khi-cho.md")
before14 = left(g14)
store.cancel(OWNER, g14.id, g14.revision)
check("8 cancel: the pending scope request, its draft and the unsent waiting notice are all closed",
      len(before14) == 4 and not left(g14), (before14, left(g14)))
check("8 cancel: a notice that is only news still goes out",
      len(rows("SELECT id FROM outbox WHERE goal_id=? AND kind='goal.method_changed' AND delivered_at IS NULL", g14.id)) == 1)
check("8 cancel: the file was never written", not (Path(BRAIN) / "Docs/huy-khi-cho.md").exists())
late14 = store.set_run_state(AGENT, g14.id, "blocked", "engine_blocked", notify="goal.blocked", idem="late")
check("8 a turn that ends after the cancel cannot make the goal wait or ask again",
      late14 is False and run_state(g14.id) == {"run_state": "dormant", "block_reason": ""}
      and not rows("SELECT id FROM outbox WHERE goal_id=? AND idem='late'", g14.id), run_state(g14.id))
store.notice(AGENT, g14.id, "goal.publish_conflict", {"path": "x.md", "had_baseline": True}, idem="late2")
sent14 = []


async def _take(goal, kind, text, card="", **kw):
    sent14.append((goal.id, kind))
    return True


asyncio.run(R.drain_outbox(store, _take, limit=500))
check("8 a late question about a closed goal is not sent, its news is",
      (g14.id, "goal.publish_conflict") not in sent14 and (g14.id, "goal.method_changed") in sent14, sent14)

g15 = waiting_goal("s15", "Docs/xong-khi-cho.md")
check("8 finish: the same is closed when a goal finishes",
      store.finish(AGENT, g15.id, g15.revision, "failed") and not left(g15)
      and len(rows("SELECT id FROM outbox WHERE goal_id=? AND kind='goal.failed'", g15.id)) == 1, left(g15))

# Rows an older version left behind on a goal it closed are settled when the store opens; open goals are not touched.
g16, g17 = waiting_goal("s16", "Docs/cu.md"), waiting_goal("s17", "Docs/dang-cho.md")
with closing(store._conn()) as c:
    c.execute("UPDATE goals SET status='cancelled', run_state='blocked', block_reason='engine_blocked' WHERE id=?", (g16.id,))
    c.commit()
RS.GoalStore(store.path)
check("8 upgrade: what an old version left on a closed goal is settled", not left(g16)
      and run_state(g16.id) == {"run_state": "dormant", "block_reason": ""}, (left(g16), run_state(g16.id)))
check("8 upgrade: a goal still open keeps its request and its notice", len(left(g17)) == 4, left(g17))
store.cancel(OWNER, g17.id, g17.revision)

# 7d. The short form of the done notice keeps the same promise as the long one.
short4 = R.notice_text(done4, "goal.succeeded", {"deliverable": D4}, {"detail": "brief"})
short4c = R.notice_text(done4, "goal.succeeded", {"deliverable": D4, "confirmed": True}, {"detail": "brief"})
check("7d short notice: says the person-judged part was not checked, unless the owner really confirmed",
      "chưa kiểm được" in short4 and "chưa kiểm được" not in short4c, (short4, short4c))

# ═══════════ 6. What the brain and the chat are told ═══════════
desc = plugins_host.plugin_tools("full", BRAIN, scope_vault=False)[0]
desc = next((t for t in desc if (t.get("name") or (t.get("function") or {}).get("name")) == "javis_goal"), {})
text = str(desc.get("description") or (desc.get("function") or {}).get("description") or "")
check("6 tool description: says nobody approves, names the folders a product cannot live in and the word commands",
      "NOBODY APPROVES" in text and "exports/" in text and "op=cancel" in text and "op=pause" in text, text[:300])
check("6 prompt hint: tells the brain the user stops, pauses and continues in words",
      "op=cancel" in main._RESONANCE_GOAL_HINT and "resume" in main._RESONANCE_GOAL_HINT)
for label, t in (("tool description", text), ("hint", main._RESONANCE_GOAL_HINT), ("done notice", note4)):
    check(f"6 no long dash in the {label}", chr(0x2014) not in t and chr(0x2013) not in t)

print()
if _fails:
    print(f"{len(_fails)} FAIL: {_fails}")
    raise SystemExit(1)
print("OK")
