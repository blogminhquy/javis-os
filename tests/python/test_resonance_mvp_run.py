"""Resonance M3: thực thi, bằng chứng và lịch nhỏ.

    python tests/run.py resonance_mvp_run -v

Đi qua kho SQLite thật và engine GIẢ (hợp đồng sự kiện của aux_engine), bằng chứng qua một cổng giả có cùng
hợp đồng với cổng main.py dựng trên EvidenceStore. Không gọi model thật. Tên test theo Task M3 của
docs/superpowers/plans/2026-10-06-resonance-00-mvp.md.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import hashlib
import os
import sys
import tempfile
import time
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-resonance-m3-")
os.environ["JAVIS_STATE_DIR"] = _STATE

import resonance as R  # noqa: E402
import resonance_store as RS  # noqa: E402
# This file covers the flow from before 2026-12-14, kept behind store switches for goals formed then: the owner
# allows the write scope and confirms the product on the card. The default flow (no click) is covered by test_resonance_auto_policy.py.
RS.GoalStore.auto_scope = False
RS.GoalStore.auto_accept = False

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


BRAIN = str(Path(tempfile.mkdtemp(prefix="brain-m3-")).resolve())
(Path(BRAIN) / "Javis").mkdir(parents=True)
P = RS.Principal("agent", "javis", BRAIN)
OWNER = RS.Principal("owner", "owner", BRAIN)
store = RS.GoalStore()
import _resonance_agent as RA  # noqa: E402  - A1: Cộng hưởng bật theo agent, không theo brain
RA.preapprove()  # A4: chủ dự án cho phép phạm vi ngay sau khi lập (D1); xem _resonance_agent.preapprove


def switch(on: bool):
    """Công tắc Cộng hưởng của agent sở hữu các mục tiêu trong test (trước A1 là công tắc brain)."""
    RA.enable(store, BRAIN) if on else RA.disable(store, BRAIN)


switch(True)

USER = ("Từ danh sách việc sau, viết giúp anh một ghi chú tổng hợp trong Inbox: gọi thợ sửa máy lạnh, "
        "nộp báo cáo quý, mua quà sinh nhật mẹ. Việc nào gấp thì đưa lên đầu.")
GOOD = ("# Việc đang dở\n\n1. Nộp báo cáo quý (gấp)\n2. Gọi thợ sửa máy lạnh\n3. Mua quà sinh nhật mẹ\n"
        "\nGhi chú tổng hợp từ danh sách anh đưa — xếp việc gấp lên đầu.\n")


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class FakeEngine:
    def __init__(self, text=GOOD, events=None, on_query=None):
        self.text, self.events, self.on_query = text, events, on_query
        self.queries = 0
        self.max_wall_s = None

    def is_available(self):
        return True

    async def query(self, prompt):
        self.queries += 1
        self.last_prompt = prompt
        if self.on_query:
            self.on_query()
        for ev in (self.events or [{"type": "final", "content": self.text, "tokens_in": 10, "tokens_out": 20}]):
            yield ev


class FakeEvidence:
    """Cùng hợp đồng với cổng EvidenceStore trong main.py: put trả id, valid trả nội dung hoặc None."""

    def __init__(self):
        self.items, self.broken, self.fail_put = {}, set(), False

    def put(self, goal, action_id, text, metadata):
        if self.fail_put:
            raise RuntimeError("evidence_encryption_unavailable")
        eid = f"ev_{len(self.items) + 1}"
        self.items[eid] = {"text": text, "content_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                           "goal": goal.id, "action": action_id, "meta": dict(metadata or {})}
        return eid

    def valid(self, evidence_id):
        if evidence_id in self.broken:
            return None
        return self.items.get(evidence_id)


class Notes:
    def __init__(self):
        self.sent = []

    async def __call__(self, goal, kind, text, card=""):
        self.sent.append((goal.id, kind, text))
        self.cards = getattr(self, "cards", []) + [card]
        return True


def proposal(**kw):
    p = {"understanding": "Ghi chú tổng hợp việc đang dở trong Inbox, việc gấp lên đầu",
         "criteria": [{"description": "Ghi chú tổng hợp có trong Inbox và có đủ ba việc", "evaluator": "artifact_contract",
                       "params": {"path": "Inbox/viec-dang-do.md", "min_chars": 40,
                                  "must_contain": ["báo cáo quý", "máy lạnh", "sinh nhật"]}}],
         "relevant_quote": "viết giúp anh một ghi chú tổng hợp trong Inbox",
         "horizon": {"kind": "review", "at_iso": "2027-01-20T09:00:00+07:00"},
         "stage": "delivery", "mode": "achieve"}
    p.update(kw)
    return p


_n = {"mid": 0}


def make_goal(budget=4, **kw):
    _n["mid"] += 1
    mid = _n["mid"]
    deps0 = R.GoalDeps(engine_factory=lambda s, t: (None, {"blocked": "không gọi"}), budget=R.CallBudget(0),
                       store=store)
    return asyncio.run(R.form_goal(R.message_ref("s3", mid), {
        "principal": P, "brain_root": BRAIN, "session_id": "s3", "message_id": mid, "user_text": USER,
        "constraints": [], "budget_calls": budget, "proposal": proposal(**kw),
        **RA.ctx(store.agent(BRAIN, RA.SLUG))}, deps0))


def make_deps(engine=None, clock=None, factory=None, evidence=None, notes=None):
    built = {"n": 0}
    eng = engine or FakeEngine()

    def _factory(system_prompt, tag):
        built["n"] += 1
        return eng, {"provider": "fake", "model": "fake-1", "text_only": True}
    deps = R.GoalDeps(engine_factory=factory or _factory, budget=R.CallBudget(0), clock=clock or Clock(),
                      store=store, principal=P, brain_root=BRAIN, evidence=evidence or FakeEvidence(),
                      notify=notes or Notes())
    return deps, built, eng


def adv(gid, event, deps):
    return asyncio.run(R.advance(gid, event, deps))


def target(g):
    return Path(BRAIN) / "Inbox" / "viec-dang-do.md"


# ═══════════════════════ test_done_is_not_success ═══════════════════════
g = make_goal(criteria=proposal()["criteria"] + [
    {"description": "Anh xác nhận ghi chú dùng được", "evaluator": "human_confirmation"}])
check("tạo mục tiêu thì có lịch làm việc ngay (work wake)", any(w["kind"] == "work" for w in store.wakes(P, g.id)))
deps, built, eng = make_deps()
a = adv(g.id, {"kind": "start"}, deps)
check("done_is_not_success: một lượt engine, receipt thành công", eng.queries == 1
      and any(x["status"] == "succeeded" for x in store.actions(P, g.id)))
check("done_is_not_success: sản phẩm được đặt đúng chỗ tiêu chí khai", target(g).is_file())
check("done_is_not_success: tiêu chí artifact met, tiêu chí người dùng unknown, tổng thể unknown",
      [c["verdict"] for c in a.criterion_results] == ["met", "unknown"] and a.verdict == "unknown")
g_now = store.get(P, g.id)
check("done_is_not_success: lượt chạy xong KHÔNG làm mục tiêu thành công", g_now.status == "active")
check("done_is_not_success: chờ người dùng xác nhận, không hẹn gọi model nữa",
      store.run_state(P, g.id)["run_state"] == "waiting" and not any(w["kind"] == "work" for w in store.wakes(P, g.id)))
check("bằng chứng: đầu ra đi vào kho bằng chứng và gắn với revision",
      len(store.evidence_for(P, g.id, g.revision)) >= 1 and all(e in deps.evidence.items for e in a.evidence_ids))
check("em dash không lọt vào file trong brain", "—" not in target(g).read_text(encoding="utf-8")
      and all("—" not in p.read_text(encoding="utf-8") for p in Path(g.output_root).glob("*.md")))
a2 = adv(g.id, {"kind": "wake"}, deps)
check("đang chờ người dùng: đánh thức lại cũng không gọi model", eng.queries == 1 and a2.verdict == "unknown")

# Chỉ artifact_contract, đầu ra đạt: thành công, báo một lần.
g1 = make_goal()
target(g1).unlink(missing_ok=True)
deps1, _, eng1 = make_deps(notes=Notes())
a1 = adv(g1.id, {"kind": "start"}, deps1)
check("đủ bằng chứng theo mọi tiêu chí: mục tiêu achieve thành công",
      a1.verdict == "met" and store.get(P, g1.id).status == "succeeded")
n_sent = asyncio.run(R.drain_outbox(store, deps1.notify))
n_again = asyncio.run(R.drain_outbox(store, deps1.notify))
check("báo hoàn thành qua outbox đúng một lần", any(k == "goal.succeeded" for (_, k, _) in deps1.notify.sent)
      and n_again == 0 and n_sent >= 1)
# Đầu ra thiếu ý: not_met, giữ active, hẹn làm lại có giới hạn.
g_short = make_goal(criteria=[{"description": "Ghi chú có ba việc", "evaluator": "artifact_contract",
                               "params": {"path": "Inbox/ngan.md", "must_contain": ["máy lạnh", "báo cáo quý"]}}])
deps_s, _, eng_s = make_deps(engine=FakeEngine(text="# Việc\n\nGọi thợ sửa máy lạnh.\n"))
a_s = adv(g_short.id, {"kind": "start"}, deps_s)
check("đầu ra thiếu ý: not_met, mục tiêu vẫn active, có lịch làm lại trong tương lai",
      a_s.verdict == "not_met" and store.get(P, g_short.id).status == "active"
      and any(w["kind"] == "work" and w["due_at"] > deps_s.clock() for w in store.wakes(P, g_short.id)))

# ═══════════════════════ test_missing_evidence_unknown ═══════════════════════
g_m = make_goal(criteria=[{"description": "Có bản tổng hợp", "evaluator": "artifact_contract",
                           "params": {"min_chars": 10}}])
deps_m, _, _ = make_deps()
a_m = R.evaluate_artifact(store.get(P, g_m.id), (), deps_m)
check("missing_evidence_unknown: chưa có bằng chứng nào thì unknown, không phải not_met", a_m.verdict == "unknown")
eid = deps_m.evidence.put(g_m, "act_x0001", "Bản tổng hợp đủ dài", {})
deps_m.evidence.broken.add(eid)
check("missing_evidence_unknown: bằng chứng không đọc lại được (hết hạn, sai hash) thì unknown",
      R.evaluate_artifact(store.get(P, g_m.id), (eid,), deps_m).verdict == "unknown")
g_p = make_goal(criteria=[{"description": "File có mặt", "evaluator": "artifact_contract",
                           "params": {"path": "Inbox/khong-co.md"}}])
check("tài nguyên khai rõ đường dẫn mà không tồn tại: not_met (khách quan)",
      R.evaluate_artifact(store.get(P, g_p.id), (), deps_m).verdict == "not_met")
try:
    make_goal(criteria=[{"description": "File ngoài brain", "evaluator": "artifact_contract",
                         "params": {"path": "../ngoai-brain.md"}}])
    _rej = False
except R.GoalRejected as _e:
    _rej = "path" in str(_e)
check("đường dẫn ra ngoài brain bị từ chối ngay lúc lập mục tiêu, nói rõ vì sao", _rej)
g_out = R.GoalRecord(id="g_out", brain_id=BRAIN, owner="javis", revision=1, output_root=BRAIN,
                     criteria=({"id": "c1", "description": "File ngoài brain", "evaluator": "artifact_contract",
                                "params": {"path": "../ngoai-brain.md"}},))
check("evaluator vẫn tự vệ: khung lỗi lọt tới thì unknown (lỗi evaluator), không đọc ngoài brain",
      R.evaluate_artifact(g_out, (), deps_m).verdict == "unknown")
# Kiểm cấu trúc params theo evaluator (review M2 giao cho M3).
for bad_params, label in (({"path": "a.md", "regex": ".*"}, "tham số lạ"), ({"min_chars": "50"}, "min_chars chữ"),
                          ({"must_contain": [""]}, "must_contain rỗng"), ({"path": "C:/x.md"}, "đường dẫn ổ đĩa"),
                          ({"must_contain": [str(i) for i in range(11)]}, "quá 10 mục")):
    try:
        R.validate_proposal(proposal(criteria=[{"description": "x", "evaluator": "artifact_contract",
                                                "params": bad_params}]), USER)
        _ok = False
    except R.GoalRejected:
        _ok = True
    check(f"params sai cấu trúc bị từ chối: {label}", _ok)
_fr = R.validate_proposal(proposal(criteria=[{"description": "x", "evaluator": "human_confirmation",
                                              "params": {"bat_ky": 1}}]), USER)
check("human_confirmation không mang params", _fr["criteria"][0]["params"] == {})
try:
    R.validate_proposal(proposal(guards=[{"description": "g", "evaluator": "artifact_contract", "params": {}}]), USER)
    _ok = False
except R.GoalRejected:
    _ok = True
check("guard artifact_contract thiếu path bị từ chối", _ok)
deps_fail, _, eng_fail = make_deps()
deps_fail.evidence.fail_put = True
g_ev = make_goal(criteria=[{"description": "Có bản tổng hợp", "evaluator": "artifact_contract",
                            "params": {"min_chars": 10}}])
a_ev = adv(g_ev.id, {"kind": "start"}, deps_fail)
check("không lưu được bằng chứng: không xác nhận thành công", a_ev.verdict == "unknown"
      and store.get(P, g_ev.id).status == "active")

# ═══════════════════════ test_restart_does_not_repeat_effect ═══════════════════════
g_r = make_goal()
target(g_r).unlink(missing_ok=True)
clock_r = Clock()
# Lượt việc thật ghi mã và version của agent vào ý định (A1); đầu ra của lượt không mang mã thì không được dùng lại.
act = store.begin_action(P, g_r.id, g_r.revision, "work", lease_until=clock_r() - 5, now=clock_r() - 600,
                         intent={"agent_key": g_r.agent_key,
                                 "agent_config_version": store.agent(BRAIN, RA.SLUG)["config_version"]})
Path(g_r.output_root).mkdir(parents=True, exist_ok=True)
(Path(g_r.output_root) / f"{act['id']}.md").write_text(GOOD.replace("—", "-"), encoding="utf-8", newline="\n")
deps_r, built_r, eng_r = make_deps(clock=clock_r)
a_r = adv(g_r.id, {"kind": "wake"}, deps_r)
rec = store.get_action(P, act["id"])
check("restart: lượt dở có đầu ra trên đĩa được đối soát thành succeeded, KHÔNG gọi model lại",
      eng_r.queries == 0 and rec["status"] == "succeeded" and rec["receipt"].get("reconciled") is True)
check("restart: hạn mức của lượt dở không bị tính hai lần", store.get(P, g_r.id).calls_used == 1)
check("restart: đánh giá dùng đầu ra đã đối soát", a_r.verdict == "met")
g_r2 = make_goal()
target(g_r2).unlink(missing_ok=True)
act2 = store.begin_action(P, g_r2.id, g_r2.revision, "work", lease_until=clock_r() - 5, now=clock_r() - 600,
                          intent=RA.pin(store, BRAIN))
# A5 R1: host thật ghi mốc engine ngay trước lời gọi engine; lượt chết GIỮA lời gọi đã qua mốc này.
store.mark_engine(P, act2["id"], clock_r() - 600)
deps_r2, _, eng_r2 = make_deps(clock=clock_r)
adv(g_r2.id, {"kind": "wake"}, deps_r2)
rec2 = store.get_action(P, act2["id"])
check("restart: lượt dở không có đầu ra thì ghi interrupted (không đoán là xong), lượt mới dùng id MỚI",
      rec2["status"] == "failed" and rec2["receipt"].get("error_code") == "interrupted"
      and eng_r2.queries == 1 and len(store.actions(P, g_r2.id)) >= 2)
check("restart: cùng một action_id không bao giờ ghi hai lần",
      len({x["id"] for x in store.actions(P, g_r2.id)}) == len(store.actions(P, g_r2.id)))
# Đăng sản phẩm: chạy lại không ghi đè file người dùng đã sửa.
g_pub = make_goal()
target(g_pub).unlink(missing_ok=True)
deps_pub, _, _ = make_deps()
adv(g_pub.id, {"kind": "start"}, deps_pub)
target(g_pub).write_text("# Bản anh tự sửa\n", encoding="utf-8")
g_pub2 = make_goal()
deps_pub2, _, _ = make_deps()
adv(g_pub2.id, {"kind": "start"}, deps_pub2)
check("không ghi đè file người dùng đã sửa (xung đột thì giữ nguyên, ghi sự kiện)",
      target(g_pub).read_text(encoding="utf-8") == "# Bản anh tự sửa\n"
      and any(e["kind"] == "publish_conflict" for e in store.events(P, g_pub2.id)))
# Câu báo nói đúng nguyên nhân (review pilot lần 3): g_pub2 chưa từng ghi file này nên không được nói "đã sửa sau
# lần Javis ghi trước".
_conf = [r for r in store.outbox_pending(200) if r["goal_id"] == g_pub2.id and r["kind"] == "goal.publish_conflict"]
_t_new = R.notice_text(g_pub2, "goal.publish_conflict", _conf[0]["payload"]) if _conf else ""
check("xung đột với file có sẵn (chưa từng ghi): báo file có sẵn, chưa tiếp nhận, bản mới chưa đăng",
      bool(_conf) and _conf[0]["payload"].get("had_baseline") is False
      and ("đã có sẵn" in _t_new or "already existed" in _t_new) and "lần Javis ghi trước" not in _t_new)
_t_old = R.notice_text(g_pub2, "goal.publish_conflict", {"path": "Inbox/viec-dang-do.md", "had_baseline": True})
check("xung đột sau lần đã ghi: mới nói file đã đổi sau lần Javis ghi trước",
      "lần Javis ghi trước" in _t_old or "last wrote" in _t_old)
target(g_pub).unlink(missing_ok=True)

# Sản phẩm không được tạo file ở chỗ Javis tự chạy hay tự nạp (loop, agent, skill, plugin, bộ nhớ, CLAUDE.md...).
for bad in ("Javis/loops/tu-chay.md", "agents/moi.md", "Skills/x/SKILL.md", "memory/facts/gia.md",
            ".claude/commands/x.md", "Notes/CLAUDE.md", "plugins/p/README.md", "workflows/w.md", "Inbox/x.py"):
    g_bad = make_goal(criteria=[{"description": "Có file", "evaluator": "artifact_contract", "params": {"path": bad}}])
    deps_bad, _, _ = make_deps()
    adv(g_bad.id, {"kind": "start"}, deps_bad)
    check(f"không đăng sản phẩm vào {bad}: file không được tạo, ghi sự kiện từ chối",
          not (Path(BRAIN) / bad).exists() and any(e["kind"] == "publish_rejected" for e in store.events(P, g_bad.id)))

# ═══════════════════════ test_old_revision_cannot_finish ═══════════════════════
g_o = make_goal()
target(g_o).unlink(missing_ok=True)


def _revise_mid_run():
    R.revise_goal(store, P, g_o.id, 1, {"relevant_quote": "Việc nào gấp thì đưa lên đầu",
                                         "understanding": "Ghi chú tổng hợp, việc gấp lên đầu, có ngày hẹn"},
                  {"message_ref": R.message_ref("s3", 900), "session_id": "s3", "message_id": 900, "user_text": USER})


deps_o, _, eng_o = make_deps(engine=FakeEngine(on_query=_revise_mid_run))
a_o = adv(g_o.id, {"kind": "start"}, deps_o)
check("old_revision: revision đổi giữa lượt thì kết quả của revision cũ KHÔNG kết thúc mục tiêu",
      store.get(P, g_o.id).status == "active" and store.get(P, g_o.id).revision == 2 and a_o.revision == 1)
check("old_revision: có lịch làm việc cho revision mới", any(w["kind"] == "work" for w in store.wakes(P, g_o.id)))
check("old_revision: finish với expected_revision cũ bị từ chối",
      store.finish(P, g_o.id, 1, "succeeded") is False and store.get(P, g_o.id).status == "active")

# ═══════════════════════ test_pause_and_revoke ═══════════════════════
g_pz = make_goal()
store.set_paused(OWNER, g_pz.id, True)
deps_pz, built_pz, eng_pz = make_deps()
adv(g_pz.id, {"kind": "start"}, deps_pz)
check("pause: mục tiêu người dùng tạm dừng thì không dựng engine, không gọi model",
      built_pz["n"] == 0 and store.run_state(P, g_pz.id)["run_state"] == "paused")
store.set_paused(OWNER, g_pz.id, False)
switch(False)
adv(g_pz.id, {"kind": "wake"}, deps_pz)
check("thu hồi (tắt Cộng hưởng của trợ lý): không gọi model, ghi rõ lý do",
      built_pz["n"] == 0 and store.run_state(P, g_pz.id)["block_reason"] == "agent_off")
switch(True)
g_rv = make_goal()
target(g_rv).unlink(missing_ok=True)
deps_rv, _, eng_rv = make_deps(engine=FakeEngine(on_query=lambda: switch(False)))
adv(g_rv.id, {"kind": "start"}, deps_rv)
check("thu hồi giữa lượt: kiểm lại NGAY TRƯỚC tác động, không đăng sản phẩm vào brain",
      not target(g_rv).exists() and store.run_state(P, g_rv.id)["block_reason"] == "agent_off")
switch(True)

# ═══════════════════════ test_audit_failure_before_effect ═══════════════════════
g_au = make_goal()
deps_au, built_au, _ = make_deps()
_orig = store.begin_action
store.begin_action = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sổ hành động hỏng"))
try:
    a_au = adv(g_au.id, {"kind": "start"}, deps_au)
finally:
    store.begin_action = _orig
check("audit_failure_before_effect: không ghi được ý định hành động thì không dựng engine, không gọi model",
      built_au["n"] == 0 and a_au.verdict == "unknown" and store.get(P, g_au.id).calls_used == 0)

# ═══════════════════════ test_budget_reserved_before_call ═══════════════════════
g_b = make_goal(budget=1)
target(g_b).unlink(missing_ok=True)
seen_used = {}
deps_b, built_b, eng_b = make_deps(engine=FakeEngine(
    text="# Việc\n\nGọi thợ máy lạnh.\n", on_query=lambda: seen_used.setdefault("n", store.get(P, g_b.id).calls_used)))
adv(g_b.id, {"kind": "start"}, deps_b)
check("budget_reserved_before_call: lượt gọi đã được trừ vào kho TRƯỚC khi engine chạy", seen_used.get("n") == 1)
adv(g_b.id, {"kind": "wake"}, deps_b)
check("hết hạn mức: không gọi thêm, mục tiêu blocked vì ngân sách",
      eng_b.queries == 1 and store.run_state(P, g_b.id)["block_reason"] == "budget")
rec_b = [x for x in store.actions(P, g_b.id) if x["status"] == "succeeded"][0]
check("usage có thật được ghi; trường không đo được thì vắng, không ghi 0",
      rec_b["receipt"]["usage"] == {"tokens_in": 10, "tokens_out": 20})

# ═══════════════════════ test_limit_keeps_checkpoint ═══════════════════════
g_l = make_goal(budget=4)
target(g_l).unlink(missing_ok=True)
clock_l = Clock()
deps_l, _, eng_l = make_deps(clock=clock_l, engine=FakeEngine(events=[
    {"type": "final", "content": "You've hit your limit · resets 9pm", "is_error": True, "subtype": "error"}]))
adv(g_l.id, {"kind": "start"}, deps_l)
st_l = store.run_state(P, g_l.id)
# A2: lỗi tạm thời còn trong trần là CHỜ (không gác) tới mốc thử lại; gác chỉ khi lỗi cố định hay hết trần.
check("limit: hết lượt gói thì chờ có mã lý do, không retry ngay",
      st_l["run_state"] == "waiting" and st_l["block_reason"] == "engine_result_error"
      and not any(w["goal_id"] == g_l.id for w in store.due_wakeups(clock_l())) and eng_l.queries == 1)
check("limit: lượt đã gọi model vẫn tính vào hạn mức (không giả là miễn phí)", store.get(P, g_l.id).calls_used == 1)
check("limit: có lịch thử lại trong tương lai, có giới hạn",
      any(w["kind"] == "work" and clock_l() + 600 <= w["due_at"] <= clock_l() + 2 * 86400 for w in store.wakes(P, g_l.id)))
check("limit: checkpoint giữ nguyên (ý định, receipt lỗi còn trong sổ)",
      any(x["status"] == "failed" and x["receipt"].get("error_code") == "engine_result_error"
          for x in store.actions(P, g_l.id)))

# ═══════════════════════ test_no_paid_provider_fallback ═══════════════════════
g_np = make_goal()
used_before = store.get(P, g_np.id).calls_used
calls = {"n": 0}


def blocked_factory(system_prompt, tag):
    calls["n"] += 1
    return None, {"blocked": "engine đã chọn không chạy được chỉ chữ; không tự đổi provider", "text_only": False}


deps_np, _, _ = make_deps(factory=blocked_factory)
adv(g_np.id, {"kind": "start"}, deps_np)
check("no_paid_provider_fallback: engine đã chọn bị chặn thì không có lượt gọi nào, hạn mức trả lại",
      calls["n"] == 1 and store.get(P, g_np.id).calls_used == used_before)
check("no_paid_provider_fallback: blocked engine_blocked, báo người dùng lý do",
      store.run_state(P, g_np.id)["block_reason"] == "engine_blocked")

# ═══════════════════════ test_idle_does_not_call_model ═══════════════════════
clock_i = Clock(4_000_000_000.0)
for w in store.due_wakeups(clock_i()):
    store.clear_wake(RS.Principal("agent", "javis", w["brain_id"]), w["goal_id"], w["kind"])
deps_i, built_i, eng_i = make_deps(clock=clock_i)
n_i = asyncio.run(R.tick(store, clock_i(), lambda b: deps_i))
check("idle_does_not_call_model: không có lịch tới hạn thì tick không dựng engine nào", n_i == 0 and built_i["n"] == 0)

# ═══════════════════════ test_guard_wakes_without_worker ═══════════════════════
keep = Path(BRAIN) / "Notes" / "ghi-chu-cu.md"
keep.parent.mkdir(parents=True, exist_ok=True)
keep.write_text("ghi chú cũ\n", encoding="utf-8")
g_g = make_goal(guards=[{"description": "Ghi chú cũ vẫn còn", "evaluator": "artifact_contract",
                         "params": {"path": "Notes/ghi-chu-cu.md"}},
                        {"description": "Doanh số không giảm", "evaluator": "metric_series", "params": {}}])
clock_g = Clock()
deps_g, built_g, eng_g = make_deps(clock=clock_g)
store.set_wake(P, g_g.id, "work", clock_g() + 30 * 86400, "xa")
check("guard có lịch quan sát riêng", any(w["kind"] == "observe" for w in store.wakes(P, g_g.id)))
store.set_wake(P, g_g.id, "observe", clock_g() - 1, "tới hạn")
keep.unlink()
asyncio.run(R.tick(store, clock_g(), lambda b: deps_g))
st_g = store.run_state(P, g_g.id)
check("guard_wakes_without_worker: guard tới hạn được đọc mà KHÔNG gọi model", built_g["n"] == 0)
check("guard bị chạm: dừng phạm vi (blocked guard), bỏ lịch làm việc",
      st_g["block_reason"] == "guard" and not any(w["kind"] == "work" for w in store.wakes(P, g_g.id)))
ga = store.assessments(P, g_g.id)[-1]
check("guard chưa hỗ trợ nguồn: unknown và nói rõ chưa hỗ trợ",
      any(x["verdict"] == "unknown" and "chưa hỗ trợ" in x["reason"] for x in ga["guards"])
      and any(x["verdict"] == "triggered" for x in ga["guards"]))
adv(g_g.id, {"kind": "wake"}, deps_g)
check("guard đã nhảy không tự mở lại khi được đánh thức", built_g["n"] == 0 and store.run_state(P, g_g.id)["block_reason"] == "guard")

# ═══════════════════════ sự kiện tiếp tục: người dùng bổ sung, mục tiêu duy trì làm tiếp ═══════════════════════
g_c = make_goal(mode="maintain", horizon={"kind": "maintain"},
                criteria=[{"description": "Ghi chú có đủ việc", "evaluator": "artifact_contract",
                           "params": {"path": "Inbox/duy-tri.md", "must_contain": ["báo cáo quý", "máy lạnh"]}}])
deps_c, _, eng_c = make_deps()
a_c1 = adv(g_c.id, {"kind": "start"}, deps_c)
check("maintain: đạt thì không đóng mục tiêu, giữ active và hẹn xem lại",
      a_c1.verdict == "met" and store.get(P, g_c.id).status == "active"
      and any(w["kind"] == "work" for w in store.wakes(P, g_c.id)))
_nc = Notes()
asyncio.run(R.drain_outbox(store, _nc))
adv(g_c.id, {"kind": "wake"}, deps_c)
asyncio.run(R.drain_outbox(store, _nc))
check("maintain: lần đầu revision đạt thì báo người dùng MỘT lần, kèm link sản phẩm; xem lại sau không báo lặp",
      [k for (gid, k, _) in _nc.sent if gid == g_c.id] == ["goal.maintained"]
      and any("Inbox/duy-tri.md" in t for (gid, _, t) in _nc.sent if gid == g_c.id) and eng_c.queries == 1)
MSG_ADD = "Thêm việc: gia hạn tên miền trước cuối tháng."
R.revise_goal(store, P, g_c.id, 1, {
    "relevant_quote": "gia hạn tên miền",
    "criteria": [{"description": "Ghi chú có đủ việc", "evaluator": "artifact_contract",
                  "params": {"path": "Inbox/duy-tri.md", "must_contain": ["báo cáo quý", "máy lạnh", "tên miền"]}}]},
    {"message_ref": R.message_ref("s3", 950), "session_id": "s3", "message_id": 950, "user_text": MSG_ADD})
eng_c2 = FakeEngine(text=GOOD + "4. Gia hạn tên miền\n")
deps_c2, _, _ = make_deps(engine=eng_c2)
a_c2 = adv(g_c.id, {"kind": "wake"}, deps_c2)
check("tiếp tục sau bổ sung: lời gửi model có CẢ lời gốc lẫn tin bổ sung",
      "gọi thợ sửa máy lạnh" in eng_c2.last_prompt and "gia hạn tên miền trước cuối tháng" in eng_c2.last_prompt)
check("tiếp tục sau bổ sung: lời gửi model có bản sản phẩm hiện có để sửa tiếp",
      "Bản hiện có" in eng_c2.last_prompt and "Nộp báo cáo quý" in eng_c2.last_prompt)
check("tiếp tục sau bổ sung: revision mới đạt, file trong brain được cập nhật (cùng mục tiêu ghi trước thì ghi đè được)",
      a_c2.verdict == "met" and a_c2.revision == 2
      and "tên miền" in (Path(BRAIN) / "Inbox" / "duy-tri.md").read_text(encoding="utf-8"))

# ═══════════════════════ Review M3 (PR #570): sáu ca tái hiện, giờ là kỳ vọng hành vi ═══════════════════════
# P1-1: pause GIỮA lượt chặn đăng và kết luận; tiếp tục thì dùng lại đầu ra đã lưu, không gọi model lần hai.
g_pm = make_goal()
target(g_pm).unlink(missing_ok=True)
deps_pm, _, eng_pm = make_deps(engine=FakeEngine(on_query=lambda: store.set_paused(OWNER, g_pm.id, True)))
adv(g_pm.id, {"kind": "start"}, deps_pm)
check("P1-1 pause giữa lượt: không đăng sản phẩm, không kết luận thành công, receipt và lượt đã dùng vẫn giữ",
      not target(g_pm).exists() and store.get(P, g_pm.id).status == "active"
      and store.run_state(P, g_pm.id)["run_state"] == "paused" and store.get(P, g_pm.id).calls_used == 1
      and any(x["status"] == "succeeded" for x in store.actions(P, g_pm.id)))
store.set_paused(OWNER, g_pm.id, False)
check("P1-1 tiếp tục: có lịch làm ngay", any(w["kind"] == "work" for w in store.wakes(P, g_pm.id)))
eng_pm.on_query = None
adv(g_pm.id, {"kind": "wake"}, deps_pm)
check("P1-1 tiếp tục: dùng lại đầu ra đã lưu, KHÔNG gọi model lần hai, đăng rồi mới thành công",
      eng_pm.queries == 1 and target(g_pm).is_file() and store.get(P, g_pm.id).status == "succeeded")
target(g_pm).unlink(missing_ok=True)

# P1-2a: guard đổi trong lúc worker chạy.
keep2 = Path(BRAIN) / "Notes" / "giu.md"
keep2.parent.mkdir(parents=True, exist_ok=True)
GUARD_KEEP = [{"description": "Ghi chú giữ lại vẫn còn", "evaluator": "artifact_contract", "params": {"path": "Notes/giu.md"}}]
keep2.write_text("giữ\n", encoding="utf-8")
g_gw = make_goal(guards=GUARD_KEEP)
target(g_gw).unlink(missing_ok=True)
deps_gw, _, _ = make_deps(engine=FakeEngine(on_query=lambda: keep2.unlink()))
a_gw = adv(g_gw.id, {"kind": "start"}, deps_gw)
check("P1-2a guard mất trong lúc worker chạy: không đăng, không thành công, blocked guard, kết quả guard có trong đánh giá",
      not target(g_gw).exists() and store.get(P, g_gw.id).status == "active"
      and store.run_state(P, g_gw.id)["block_reason"] == "guard"
      and any(x["verdict"] == "triggered" for x in a_gw.guards))
# P1-2b: khôi phục sau gián đoạn khi guard đã nhảy: chốt receipt nhưng KHÔNG đăng.
keep2.write_text("giữ\n", encoding="utf-8")
g_gr = make_goal(guards=GUARD_KEEP)
target(g_gr).unlink(missing_ok=True)
act_gr = store.begin_action(P, g_gr.id, g_gr.revision, "work", lease_until=Clock()() - 5, now=Clock()() - 600,
                            intent=RA.pin(store, BRAIN))
Path(g_gr.output_root).mkdir(parents=True, exist_ok=True)
(Path(g_gr.output_root) / f"{act_gr['id']}.md").write_text(GOOD.replace("—", "-"), encoding="utf-8", newline="\n")
keep2.unlink()
deps_gr, _, eng_gr = make_deps()
adv(g_gr.id, {"kind": "wake"}, deps_gr)
check("P1-2b khôi phục khi guard đã nhảy: receipt được chốt, sản phẩm KHÔNG đăng, không gọi model",
      store.get_action(P, act_gr["id"])["status"] == "succeeded" and not target(g_gr).exists()
      and eng_gr.queries == 0 and store.run_state(P, g_gr.id)["block_reason"] == "guard")
# P1-2c: guard nguồn chưa hỗ trợ (unknown) không cho kết luận thành công.
g_gu = make_goal(guards=[{"description": "Doanh số không giảm", "evaluator": "metric_series", "params": {}}])
target(g_gu).unlink(missing_ok=True)
deps_gu, _, eng_gu = make_deps(notes=Notes())
adv(g_gu.id, {"kind": "start"}, deps_gu)
asyncio.run(R.drain_outbox(store, deps_gu.notify))
check("P1-2c guard unknown: không đăng, không thành công, blocked guard_unknown, báo rõ lý do, không gọi model",
      store.get(P, g_gu.id).status == "active" and not target(g_gu).exists() and eng_gu.queries == 0
      and store.run_state(P, g_gu.id)["block_reason"] == "guard_unknown"
      and any(k == "goal.blocked" and "chưa hỗ trợ" in t for (gid, k, t) in deps_gu.notify.sent if gid == g_gu.id))
check("P1-2c guard unknown: vẫn có lịch kiểm lại bằng code, có giới hạn",
      any(w["kind"] == "work" and w["due_at"] >= Clock()() + R.REVIEW_MIN_S - 1 for w in store.wakes(P, g_gu.id)))

# P1-3: bản cập nhật không bỏ hay nới guard đang có.
keep2.write_text("giữ\n", encoding="utf-8")
g_gk = make_goal(guards=GUARD_KEEP)
MSG_T = "Thêm tiêu đề cho ghi chú nhé."
for label, upd in (("guards=[]", {"guards": []}),
                   ("đổi path guard", {"guards": [{"description": "Ghi chú giữ lại vẫn còn", "evaluator": "artifact_contract",
                                                   "params": {"path": "Notes/khac.md"}}]}),
                   ("đổi evaluator guard", {"guards": [{"description": "Ghi chú giữ lại vẫn còn",
                                                        "evaluator": "metric_series", "params": {}}]})):
    fr_k = R.validate_proposal({"relevant_quote": "Thêm tiêu đề", **upd}, MSG_T, prior=store.get(P, g_gk.id),
                               notes=(nk := []))
    check(f"P1-3 {label}: guard cũ vẫn giữ nguyên, báo phần chưa áp dụng",
          fr_k["guards"][0] == dict(store.get(P, g_gk.id).guards[0]) and any("guard" in x for x in nk))
fr_add = R.validate_proposal({"relevant_quote": "Thêm tiêu đề", "guards": list(store.get(P, g_gk.id).guards) + [
    {"description": "Bản nháp vẫn còn", "evaluator": "artifact_contract", "params": {"path": "Notes/nhap.md"}}]},
    MSG_T, prior=store.get(P, g_gk.id))
check("P1-3 thêm guard mới vẫn được, guard cũ giữ id", [x["id"] for x in fr_add["guards"]] == ["gd1", "gd2"])
g_gk2, rel_gk, kept_gk = R.revise_goal(store, P, g_gk.id, 1, {"relevant_quote": "Thêm tiêu đề", "guards": [],
                                                              "understanding": "Ghi chú có tiêu đề"},
                                       {"message_ref": R.message_ref("s3", 960), "session_id": "s3", "message_id": 960,
                                        "user_text": MSG_T})
check("P1-3 qua revise_goal: revision mới vẫn còn guard", len(g_gk2.guards) == 1 and kept_gk)

# P1-4: nhận lịch rồi chết trước khi advance ghi gì: lịch tự tới hạn lại, không mất việc.
g_lw = make_goal()
target(g_lw).unlink(missing_ok=True)
now_lw = 4_100_000_000.0
w_lw = [w for w in store.wakes(P, g_lw.id) if w["kind"] == "work"][0]
check("P1-4 nhận lịch bằng CAS", store.claim_wake(P, g_lw.id, "work", w_lw["due_at"], now_lw + 900))
check("P1-4 nhận lại cùng lịch lần hai thì không được", not store.claim_wake(P, g_lw.id, "work", w_lw["due_at"], now_lw + 900))
for w in store.due_wakeups(now_lw + 5000, limit=500):   # chỉ để lại lịch của mục tiêu đang thử
    if w["goal_id"] != g_lw.id:
        store.clear_wake(RS.Principal("agent", "javis", w["brain_id"]), w["goal_id"], w["kind"])
store2 = RS.GoalStore()          # "khởi động lại": kho mới trên cùng SQLite
check("P1-4 sau khởi động lại: chưa tới hạn nhận lại thì chưa chạy",
      not any(w["goal_id"] == g_lw.id for w in store2.due_wakeups(now_lw + 10)))
deps_lw, _, eng_lw = make_deps(clock=Clock(now_lw + 901))
deps_lw.store = store2
asyncio.run(R.tick(store2, now_lw + 901, lambda b: deps_lw, limit=50))
check("P1-4 sau khởi động lại: lịch tự tới hạn lại, mục tiêu được làm, không mất việc",
      eng_lw.queries == 1 and store2.get(P, g_lw.id).status == "succeeded")
g_bz = make_goal()
target(g_bz).unlink(missing_ok=True)
store.claim_lease(P, g_bz.id, "lượt-khác", now_lw + 2000, now_lw)
deps_bz, _, eng_bz = make_deps(clock=Clock(now_lw + 1000))
asyncio.run(R.tick(store, now_lw + 1000, lambda b: deps_bz, limit=50))
check("P1-4 mục tiêu đang bận (khoá của lượt khác): không chạy, lịch vẫn còn để chạy sau",
      eng_bz.queries == 0 and any(w["kind"] == "work" for w in store.wakes(P, g_bz.id)))
store.release_lease(P, g_bz.id, "lượt-khác")

# P1-5: đạt bước khám phá không đóng nhu cầu gốc.
g_dc = make_goal(stage="discovery")
target(g_dc).unlink(missing_ok=True)
deps_dc, _, _ = make_deps(notes=Notes())
a_dc = adv(g_dc.id, {"kind": "start"}, deps_dc)
asyncio.run(R.drain_outbox(store, deps_dc.notify))
check("P1-5 discovery đạt: mục tiêu gốc vẫn active, chờ xem lại cách hiểu, không phát goal.succeeded",
      a_dc.verdict == "met" and store.get(P, g_dc.id).status == "active"
      and store.run_state(P, g_dc.id)["block_reason"] == "discovery_done"
      and [k for (gid, k, _) in deps_dc.notify.sent if gid == g_dc.id] == ["goal.discovery_done"])
check("P1-5 stage không khai mà có cách hiểu cụ thể thì là delivery",
      R.validate_proposal({k: v for k, v in proposal().items() if k != "stage"}, USER)["stage"] == "delivery")

# P2-1: chỉ có tiêu chí người dùng xác nhận thì phải LÀM ra bản để duyệt trước khi chờ.
g_ho = make_goal(criteria=[{"description": "Anh duyệt bản mẫu", "evaluator": "human_confirmation"}])
deps_ho, _, eng_ho = make_deps(notes=Notes())
adv(g_ho.id, {"kind": "start"}, deps_ho)
asyncio.run(R.drain_outbox(store, deps_ho.notify))
check("P2-1 chỉ có human_confirmation: làm ra bản mẫu (một lượt) rồi mới chờ người dùng",
      eng_ho.queries == 1 and store.run_state(P, g_ho.id)["block_reason"] == "human_confirmation")
check("P2-1 tin chờ duyệt kèm link tới bản mẫu trong brain",
      any(k == "goal.waiting_human" and "Javis/resonance/outputs/" in t
          for (gid, k, t) in deps_ho.notify.sent if gid == g_ho.id))

# Review M3 vòng 2: chính lần đăng làm guard sai (guard đọc đúng file sản phẩm). Không được đóng thành công.
SAMPLE = "Inbox/sample.md"


def _sample_goal():
    g0 = make_goal(mode="maintain", horizon={"kind": "maintain"},
                   criteria=[{"description": "Ghi chú mẫu có tiêu đề", "evaluator": "artifact_contract",
                              "params": {"path": SAMPLE, "must_contain": ["Sample"]}}])
    (Path(BRAIN) / SAMPLE).unlink(missing_ok=True)
    d0, _, _ = make_deps(engine=FakeEngine(text="# Sample\n\nBản một.\n"))
    adv(g0.id, {"kind": "start"}, d0)
    msg = "Thêm nội dung REVISION TWO và giữ tiêu đề Sample nhé."
    g1, _, _ = R.revise_goal(store, P, g0.id, 1, {
        "relevant_quote": "giữ tiêu đề Sample",
        "criteria": [{"description": "Có nội dung revision hai", "evaluator": "artifact_contract",
                      "params": {"path": SAMPLE, "must_contain": ["REVISION TWO"]}}],
        "guards": [{"description": "Tiêu đề Sample còn giữ", "evaluator": "artifact_contract",
                    "params": {"path": SAMPLE, "must_contain": ["Sample"]}}]},
        {"message_ref": R.message_ref("s3", 970 + _n["mid"]), "session_id": "s3", "message_id": 970 + _n["mid"],
         "user_text": msg})
    return g1


def _guard_now(g):
    return R.observe_guards(store.get(P, g.id), make_deps()[0])[0]["verdict"]


g_sv = _sample_goal()
clock_sv = Clock()
deps_sv, _, eng_sv = make_deps(engine=FakeEngine(text="REVISION TWO, quên mất tiêu đề.\n"), notes=Notes(), clock=clock_sv)
a_sv = adv(g_sv.id, {"kind": "wake"}, deps_sv)
asyncio.run(R.drain_outbox(store, deps_sv.notify))
check("vòng 2: bản mới làm guard sai thì KHÔNG ghi đè bản đang hợp lệ, guard vẫn clear",
      "# Sample" in (Path(BRAIN) / SAMPLE).read_text(encoding="utf-8") and _guard_now(g_sv) == "clear"
      and any(e["kind"] == "publish_blocked_by_guard" for e in store.events(P, g_sv.id)))
check("vòng 2: không kết luận đạt, không báo maintained cho revision mới, hẹn làm lại có phản hồi",
      a_sv.verdict == "not_met" and store.get(P, g_sv.id).status == "active"
      and not any(k == "goal.maintained" and gid == g_sv.id and "REVISION" in t
                  for (gid, k, t) in deps_sv.notify.sent)
      and [k for (gid, k, _) in deps_sv.notify.sent if gid == g_sv.id].count("goal.maintained") <= 1
      and any(r.get("evaluator") == "guard" and r["verdict"] == "not_met" for r in a_sv.criterion_results))
check("vòng 2: guard trong assessment là kết quả SAU khi đăng",
      all(x["verdict"] == "clear" for x in a_sv.guards) and a_sv.guards)
eng_sv.text = "# Sample\n\nREVISION TWO đã thêm.\n"
q_sv = eng_sv.queries
adv(g_sv.id, {"kind": "wake"}, deps_sv)
check("vòng 2 A2: thức lại trước mốc thử lại thì không gọi model", eng_sv.queries == q_sv)
clock_sv.t += R.HB.POLICY["RETRY_BASE_S"]
a_sv2 = adv(g_sv.id, {"kind": "wake"}, deps_sv)
check("vòng 2: lượt sau có phản hồi về guard, bản giữ đúng điều kiện thì đăng và đạt",
      "Tiêu đề Sample còn giữ" in eng_sv.last_prompt and a_sv2.verdict == "met"
      and "REVISION TWO" in (Path(BRAIN) / SAMPLE).read_text(encoding="utf-8") and _guard_now(g_sv) == "clear")
# Đường dùng lại đầu ra sau pause.
g_sp = _sample_goal()
deps_sp, _, eng_sp = make_deps(engine=FakeEngine(text="REVISION TWO, quên mất tiêu đề.\n",
                                                 on_query=lambda: store.set_paused(OWNER, g_sp.id, True)))
adv(g_sp.id, {"kind": "wake"}, deps_sp)
store.set_paused(OWNER, g_sp.id, False)
eng_sp.on_query = None
eng_sp.text = "# Sample\n\nREVISION TWO bản sửa.\n"
q_before = eng_sp.queries
a_sp = adv(g_sp.id, {"kind": "wake"}, deps_sp)
check("vòng 2 (resume): đầu ra đã lưu làm guard sai thì không đăng, guard vẫn clear, không đóng sai",
      _guard_now(g_sp) == "clear" and store.get(P, g_sp.id).status == "active"
      and any(e["kind"] == "publish_blocked_by_guard" for e in store.events(P, g_sp.id)))
check("vòng 2 (resume): lượt đó làm lại có phản hồi về guard rồi đạt",
      eng_sp.queries == q_before + 1 and a_sp.verdict == "met")
# Đối chứng: resume với đầu ra hợp lệ vẫn không tốn thêm lượt model.
g_ok = _sample_goal()
deps_ok, _, eng_ok = make_deps(engine=FakeEngine(text="# Sample\n\nREVISION TWO ổn.\n",
                                                 on_query=lambda: store.set_paused(OWNER, g_ok.id, True)))
adv(g_ok.id, {"kind": "wake"}, deps_ok)
store.set_paused(OWNER, g_ok.id, False)
eng_ok.on_query = None
q_ok = eng_ok.queries
a_ok = adv(g_ok.id, {"kind": "wake"}, deps_ok)
check("vòng 2 (resume, bản hợp lệ): đăng và đạt mà không gọi thêm model",
      eng_ok.queries == q_ok and a_ok.verdict == "met")

# ═══════════════════════ test_no_source_uses_bounded_review (A2: heartbeat.v1) ═══════════════════════
# MVP dùng next_wake; A2 thay bằng chính sách có phiên bản. Giữ nguyên ý của ca cũ: không nguồn sự kiện thì chỉ xem
# lại có giới hạn, không thăm dò dày; reaction không đổi tần suất; nguồn sự kiện chưa có adapter cũng chỉ xem lại.
now = 1_800_000_000.0
HB = R.HB
due, code = HB.check_due(now, HB.next_interval(0, False, HB.POLICY["REVIEW_MIN_S"], HB.POLICY["REVIEW_MAX_S"]), {})
check("no_source_uses_bounded_review: không có nguồn sự kiện thì lần xem lại có giới hạn, không thăm dò dày",
      code == "review" and due == now + R.REVIEW_MIN_S)
check("xem lại không đổi thì giãn dần, có trần",
      HB.next_interval(R.REVIEW_MIN_S, False, HB.POLICY["REVIEW_MIN_S"], HB.POLICY["REVIEW_MAX_S"]) == 2 * R.REVIEW_MIN_S
      and HB.next_interval(HB.POLICY["REVIEW_MAX_S"], False, HB.POLICY["REVIEW_MIN_S"],
                           HB.POLICY["REVIEW_MAX_S"]) == HB.POLICY["REVIEW_MAX_S"])
g_us = make_goal(mode="maintain", horizon={"kind": "maintain"})
clock_us = Clock()
deps_us, built_us, _ = make_deps(clock=clock_us)
asyncio.run(R.advance(g_us.id, {"kind": "user_schedule", "at": clock_us() + 3 * 86400}, deps_us))
check("chỉ dẫn hẹn lần xem lại là sự kiện có giờ đủ điều kiện riêng",
      any(r["code"] == "user_schedule" and r["due_at"] == clock_us() + 3 * 86400 for r in store.reasons(P, g_us.id)))
asyncio.run(R.advance(g_us.id, {"kind": "reaction", "value": "like"}, deps_us))
check("reaction không sửa tần suất, không ghi lý do", not any(r["code"] == "reaction" for r in store.reasons(P, g_us.id)))
check("lý do lạ thuộc lớp chỉ kiểm", HB.classify("event_adapter_x") == HB.CHECK)

if _fails:
    print(f"\n{len(_fails)} FAIL:", _fails)
    sys.exit(1)
print("\nOK")
