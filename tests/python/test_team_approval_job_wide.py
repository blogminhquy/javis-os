"""A read the owner approved in one step of a team job holds for the whole job (issue 1950, point 2).

    python tests/run.py team_approval_job_wide      (no network)

Report 29/11/2026: the owner approved a WebFetch of a public documentation page; on the rerun the same fetch came from
another member's step and was stopped again with a new card. Owner decision 29/11/2026: approvals of plain reads apply
to the whole job; actions that write, send, publish or order stay bound to their step and are used once.

Checks:
  1. job_wide_read: only a native WebFetch of a plain http(s) address; an address with an action word, a hub tool, a
     shell command or a file write is not.
  2. WebFetch is fingerprinted on its address only, so a different question about the same page is the same action.
  3. An approved read is reused by another step of the same job, and again after it was used.
  4. It is NOT reused by another job, nor by the same job id of another team, nor after the request was revoked.
  5. A write action approved for one step is NOT reused by another step of the same job, nor twice in its own step.
  6. The dashboard view says which actions were approved for the whole job.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-team-job-wide-")
STATE = Path(os.environ["JAVIS_STATE_DIR"])

import team_approval  # noqa: E402
import team_gate  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


DOCS = "https://docs.example.com/guide/install"

# ---- 1. what counts as a read for the whole job ----
jw = team_gate.job_wide_read
check("a WebFetch of a public page is a job-wide read", jw("native", "WebFetch", {"url": DOCS}))
check("a query string alone does not stop it", jw("native", "WebFetch", {"url": DOCS + "?lang=vi&page=2"}))
check("a bot sendMessage address is not",
      not jw("native", "WebFetch", {"url": "https://api.telegram.org/bot123:abc/sendMessage?chat_id=1&text=hi"}))
check("an address with a delete link is not", not jw("native", "WebFetch", {"url": "https://shop.example.com/x/delete?id=3"}))
check("an address carrying a key is not", not jw("native", "WebFetch", {"url": "https://x.example.com/a?api_key=1"}))
check("user info in the host is not", not jw("native", "WebFetch", {"url": "https://u:p@x.example.com/a"}))
check("a non-http scheme is not", not jw("native", "WebFetch", {"url": "file:///etc/passwd"}))
check("a hub tool is not", not jw("hub", "zalo_send_message", {"text": "hi"}))
# From the PR review: percent-encoded action words, GET triggers (Apps Script, ntfy) and action query keys.
check("a percent-encoded bot sendMessage is not",
      not jw("native", "WebFetch", {"url": "https://api.telegram.org/%62ot1:AA/%73endMessage?chat_id=1&text=hi"}))
check("a double-encoded action word is not", not jw("native", "WebFetch", {"url": "https://x.example.com/%2573end"}))
check("an Apps Script /exec is not",
      not jw("native", "WebFetch", {"url": "https://script.google.com/macros/s/ID/exec?row=1"}))
check("an ntfy publish by GET is not", not jw("native", "WebFetch", {"url": "https://ntfy.sh/alerts/trigger?message=hi"}))
check("an api run endpoint is not", not jw("native", "WebFetch", {"url": "https://x.example.com/api/v1/run?job=deploy"}))
check("a query key outside paging, search and display is not",
      not jw("native", "WebFetch", {"url": "https://x.example.com/docs?message=x"}))
check("a search page is", jw("native", "WebFetch", {"url": "https://x.example.com/search?q=xin+chao"}))
check("an API reference page is", jw("native", "WebFetch", {"url": "https://docs.example.com/api/reference?lang=en"}))

check("a shell command is not", not jw("native", "Bash", {"command": "curl https://docs.example.com"}))
check("a file write is not", not jw("native", "Write", {"file_path": "/tmp/a"}))

# ---- 2. WebFetch fingerprinted on its address ----
a1 = team_gate._native_args("WebFetch", {"url": DOCS, "prompt": "How do I install it?"})
a2 = team_gate._native_args("WebFetch", {"url": DOCS, "prompt": "List the requirements"})
check("WebFetch arguments keep only the address", a1 == {"url": DOCS} and a1 == a2, (a1, a2))

# ---- helpers ----
store = team_approval.ApprovalStore(STATE / "team.sqlite3")
_keys = iter(range(10 ** 6))


def approve(team, task, step, calls):
    """Card for `calls` [(kind, name, args)] on `step`, approved by the owner and granted to that step."""
    fps = [{"fp": team_approval.fingerprint(k, n, a), "label": n, "call": f"{n} {a}",
            "job_wide": team_gate.job_wide_read(k, n, a)} for k, n, a in calls]
    ap = store.create(team_id=team, task_id=task, step_id=step, team_rev=1, requested_by="agent", kind="action",
                      title="t", action="a", fingerprints=fps)
    r = store.decide(ap["approval_id"], "approve", by="owner", decision_key=f"k{next(_keys)}")
    store.granted_step(ap["approval_id"], step)
    return ap["approval_id"], r


def try_native(team, task, step, tool, inp):
    g = team_gate.open_gate(store, team, task, step)
    try:
        args = team_gate._native_args(tool, inp)
        ok, _ = team_gate.decide(g, "native", tool, args, tool)
        return ok
    finally:
        team_gate.close_gate(g.gate_id)


def try_hub(team, task, step, name, args):
    g = team_gate.open_gate(store, team, task, step)
    try:
        ok, _ = team_gate.decide(g, "hub", name, args, name)
        return ok
    finally:
        team_gate.close_gate(g.gate_id)


# ---- 3. a read is reused across the steps of its job ----
aid, r = approve("tm1", "job1", "step-a", [("native", "WebFetch", {"url": DOCS})])
check("the owner's approval went through", r.get("ok"), r)
check("the step it was granted to fetches the page", try_native("tm1", "job1", "step-a", "WebFetch",
                                                               {"url": DOCS, "prompt": "first question"}))
check("another member's step of the same job fetches it without a new card",
      try_native("tm1", "job1", "step-b", "WebFetch", {"url": DOCS, "prompt": "another question"}))
check("and again later in the same job", try_native("tm1", "job1", "step-c", "WebFetch", {"url": DOCS}))
check("the view marks it as approved for the whole job",
      [x.get("job_wide") for x in team_approval.view(store.get(aid))["actions"]] == [True])
check("each reuse is recorded", sum(1 for e in store.events(aid) if e.get("kind") == "reused") == 2)
for i in range(team_approval.JOB_WIDE_MAX_REUSES - 2):
    try_native("tm1", "job1", f"step-r{i}", "WebFetch", {"url": DOCS})
check("reuse stops at the cap, so one approval cannot fetch the address without end",
      not try_native("tm1", "job1", "step-over", "WebFetch", {"url": DOCS}))

# ---- 4. never outside that job ----
check("another job of the same team is stopped", not try_native("tm1", "job2", "step-x", "WebFetch", {"url": DOCS}))
check("the same job id in another team is stopped", not try_native("tm2", "job1", "step-x", "WebFetch", {"url": DOCS}))
check("a different page in the same job is stopped",
      not try_native("tm1", "job1", "step-b", "WebFetch", {"url": "https://docs.example.com/other"}))
aid3, _ = approve("tm1", "job3", "step-a", [("native", "WebFetch", {"url": DOCS})])
store.close_task("job3", "revoked", "owner revoked", from_statuses=("approved", "consumed"))
check("after the request was revoked the read is stopped again",
      not try_native("tm1", "job3", "step-b", "WebFetch", {"url": DOCS}))

# ---- 5. actions stay per step and single use ----
SEND = {"thread": "1", "text": "hello"}
approve("tm1", "job4", "step-a", [("hub", "zalo_send_message", SEND)])
check("the approved send runs once in its step", try_hub("tm1", "job4", "step-a", "zalo_send_message", SEND))
check("not a second time in its step", not try_hub("tm1", "job4", "step-a", "zalo_send_message", SEND))
check("not in another step of the same job", not try_hub("tm1", "job4", "step-b", "zalo_send_message", SEND))
TG = {"url": "https://api.telegram.org/bot1:x/sendMessage?chat_id=1&text=hi"}
approve("tm1", "job5", "step-a", [("native", "WebFetch", TG)])
check("a fetch that may act is approved for its step only",
      try_native("tm1", "job5", "step-a", "WebFetch", TG)
      and not try_native("tm1", "job5", "step-b", "WebFetch", TG)
      and not try_native("tm1", "job5", "step-a", "WebFetch", TG))

print()
if _fails:
    print(f"{len(_fails)} FAILED")
    raise SystemExit(1)
print("all ok")
