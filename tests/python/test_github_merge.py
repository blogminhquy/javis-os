"""GitHub inside chat, phase G4: merge policy, merge queue, post-merge checks, next jobs, the javis_github tool.

    python tests/run.py github_merge      (no network: local fake GitHub and bare repos; needs git and bash)

Owner decision 2026-10-27: green CI merges on its own, with a per-repo switch. Acceptance criteria covered here:
  14. A PR merged whose post-merge check fails stays "merged", with a warning.
  15. A next job only starts once its dependency is met (merged and post-merge checks passed) and is the job asked for.
Plus: no auto-merge with the switch off, with a flagged change, or without CI; a person can merge; the repo's allowed
merge methods are followed; a branch behind its base is updated first; a conflict becomes a fix round; merges of one
repo run one at a time; after a merge the chat's next work starts on a fresh branch and a new PR.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-ghm-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from _fake_github import FakeGitHub, GOOD_TOKEN, git  # noqa: E402

fake = FakeGitHub()
os.environ["JAVIS_GITHUB_API"] = fake.url

import github_repos  # noqa: E402
import github_store  # noqa: E402
import github_work as w  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


posted, turns = [], []


async def notify(sid, text, ok):
    posted.append((sid, text, ok))


async def start_turn(sid, text):
    turns.append((sid, text))
    return True


w.configure(notify=notify, start_turn=start_turn, session_info=lambda sid: {"title": f"Việc {sid}", "engine": "x"})
run = lambda coro: asyncio.run(coro)  # noqa: E731
BRAIN = tempfile.mkdtemp(prefix="brain-")
github_repos.connect(GOOD_TOKEN)
S = github_store.store


def setup(chat, repo, files=None):
    if repo not in fake.repos:
        fake.add_repo(repo, files=files or {"README.md": "x\n", "src/a.py": "a = 1\n"})
    github_repos.attach(chat, BRAIN, BRAIN, [repo])
    github_repos.set_checks(BRAIN, repo, [])
    return Path(github_repos.session_repos(chat, BRAIN)[0]["worktree"])


def push_change(chat, repo, wt, name, text):
    (wt / name).parent.mkdir(parents=True, exist_ok=True)
    (wt / name).write_text(text, encoding="utf-8")
    run(w.after_turn(chat, BRAIN, f"đổi {name}"))
    return S().get(chat, repo)


def green(sha, name="test"):
    fake.set_checks(sha, [(name, "completed", "success")])


# ---- default: green merges on its own; next job waits for the post-merge checks ----
wt = setup("c1", "acme/app")
r = push_change("c1", "acme/app", wt, "src/a.py", "a = 2\n")
out = w.queue_next("c1", "Thêm trang đăng ký")
check("a next job can be queued for the chat", out["id"] > 0 and out["queue"][0]["text"] == "Thêm trang đăng ký")
check("criterion 15: nothing starts while the PR is not merged", turns == [])
green(r["head_sha"])
run(w.tick())
r = S().get("c1", "acme/app")
check("default policy: green CI merges on its own", r["integ"] == "merged" and fake.pulls["acme/app"][0]["merged"])
check("the repo's first allowed method is used (squash)", "(#1)" in git(["log", "-1", "--format=%s", "main"],
                                                                          fake.repos["acme/app"]["bare"]).stdout)
check("post-merge checks are now awaited", r["post_merge"] == "pending")
check("criterion 15: the next job still waits for the post-merge checks", turns == [])
green(r["merged_sha"])
run(w.tick())
check("post-merge green", S().get("c1", "acme/app")["post_merge"] == "green")
check("criterion 15: the next job starts once, as the job that was asked for",
      len(turns) == 1 and "Thêm trang đăng ký" in turns[0][1] and turns[0][1].startswith(w.FIX_MARKER))
run(w.tick())
check("the next job is never handed out twice", len(turns) == 1 and w.session_state("c1")["queue"] == [])
merge_calls = lambda: [c for c in fake.calls if c[0] == "PUT" and c[1] == "/repos/acme/app/pulls/1/merge"]  # noqa: E731
n_calls = len(merge_calls())
github_store._STORE = None          # a restart: the state is read back from disk
for _ in range(3):
    run(w.tick())
run(w.after_turn("c1", BRAIN, "không đổi gì"))
check("criterion 10: repeated ticks and a restart after the merge make no second PR, merge or next job",
      n_calls == 1 and len(merge_calls()) == 1 and len(fake.pulls["acme/app"]) == 1 and len(turns) == 1)
check("after the merge the worktree moved to a fresh branch from the new base",
      git(["rev-parse", "--abbrev-ref", "HEAD"], wt).stdout.strip() == "javis/c1-r2"
      and git(["merge-base", "--is-ancestor", "origin/main", "HEAD"], wt, check=False).returncode == 0)
r2 = push_change("c1", "acme/app", wt, "src/b.py", "b = 1\n")
check("new work after a merge opens a new PR on the fresh branch",
      r2["pr_number"] == 2 and r2["branch"] == "javis/c1-r2" and r2["integ"] == "pr_open" and r2["ci"] == "pending")

# ---- criterion 14: post-merge red keeps merged, with a warning; next job does not start ----
w.queue_next("c1", "Việc thứ ba")
green(r2["head_sha"])
run(w.tick())
r2 = S().get("c1", "acme/app")
fake.set_checks(r2["merged_sha"], [("test", "completed", "failure")])
n = len(turns)
run(w.tick())
r2 = S().get("c1", "acme/app")
check("criterion 14: merged stays merged when the post-merge check fails", r2["integ"] == "merged" and r2["post_merge"] == "red")
ic = github_store.icon(S().for_session("c1"))
check("criterion 14: the icon says merged, with the warning", ic["state"] == "merged" and ic["merged_warning"] is True)
check("criterion 15: a red base after merge holds the next job", len(turns) == n)
check("the chat hears about the red post-merge check", any("sau merge" in t or "after the merge" in t for _, t, _ in posted))

# ---- switch off: ready, not merged; a person merges ----
wt3 = setup("c3", "acme/off")
github_repos.set_auto_merge(BRAIN, "acme/off", False)
r = push_change("c3", "acme/off", wt3, "src/a.py", "a = 5\n")
green(r["head_sha"])
run(w.tick())
r = S().get("c3", "acme/off")
check("auto-merge off: ready, not merged", r["integ"] == "ready" and not fake.pulls["acme/off"][0]["merged"])
check("the chat is told why Javis did not merge", any("acme/off" in t and ("tắt" in t or "off" in t) for _, t, _ in posted))
out = run(w.merge_by_person("c3", "acme/off"))
check("a person can merge a ready PR", out["row"]["integ"] == "merged" and fake.pulls["acme/off"][0]["merged"])

# ---- a person's merge outlives the request: closing the panel or the tab no longer cancels it (2026-11-06) ----
wt9 = setup("c9", "acme/drop")
github_repos.set_auto_merge(BRAIN, "acme/drop", False)
r = push_change("c9", "acme/drop", wt9, "src/a.py", "a = 9\n")
green(r["head_sha"])
run(w.tick())
check("auto-merge off: the PR waits for a person", S().get("c9", "acme/drop")["integ"] == "ready")


async def drop_request():
    req = asyncio.ensure_future(w.merge_by_person("c9", "acme/drop"))
    twin = asyncio.ensure_future(w.merge_by_person("c9", "acme/drop"))
    await asyncio.sleep(0)
    seen = w.merging("c9", "acme/drop") and w.session_state("c9")["repos"][0]["merging"] is True
    req.cancel()                    # the browser went away mid-merge
    try:
        await req
    except asyncio.CancelledError:
        pass
    out = await twin
    while w.merging("c9", "acme/drop"):
        await asyncio.sleep(0.02)
    return seen, out


seen, out = run(drop_request())
check("the panel shows a merge in progress", seen)
check("a dropped request does not cancel the merge", S().get("c9", "acme/drop")["integ"] == "merged"
      and fake.pulls["acme/drop"][0]["merged"] and out["row"]["integ"] == "merged")
check("pressing Merge twice joins the running merge: one merge call",
      len([c for c in fake.calls if c[0] == "PUT" and c[1] == f"/repos/acme/drop/pulls/{r['pr_number']}/merge"]) == 1)
check("nothing is left marked as merging", not w.merging("c9", "acme/drop")
      and w.session_state("c9")["repos"][0]["merging"] is False)

# ---- a flagged change (7.4) never auto-merges ----
wt4 = setup("c4", "acme/flag", files={"README.md": "x\n", "tests/test_a.py": "def test_a():\n    assert 1\n"})
r = push_change("c4", "acme/flag", wt4, "tests/test_a.py", "import pytest\n@pytest.mark.skip\ndef test_a():\n    assert 1\n")
check("the skip is recorded on the job", any(x["kind"] == "test skipped" for x in r["merge_block"]))
green(r["head_sha"])
run(w.tick())
check("criterion 7: a skipped test blocks the auto-merge", S().get("c4", "acme/flag")["integ"] == "ready"
      and not fake.pulls["acme/flag"][0]["merged"])

# ---- no CI never auto-merges ----
wt5 = setup("c5", "acme/noci")
r = push_change("c5", "acme/noci", wt5, "src/a.py", "a = 6\n")
w.NO_CI_GRACE_S = 0
run(w.tick())
w.NO_CI_GRACE_S = 180
check("no CI: ready for a person, never merged by Javis", S().get("c5", "acme/noci")["integ"] == "ready"
      and not fake.pulls["acme/noci"][0]["merged"])

# ---- #2143: a person's merge of a draft PR on a repo with no CI, and the retry after GitHub refused it ----
def no_ci_row(chat, repo, text):
    wt_ = setup(chat, repo)
    r_ = push_change(chat, repo, wt_, "src/a.py", text)
    w.NO_CI_GRACE_S = 0
    run(w.tick())
    w.NO_CI_GRACE_S = 180
    return wt_, S().get(chat, repo)


merge_puts = lambda repo, n: [c for c in fake.calls if c[0] == "PUT" and c[1] == f"/repos/{repo}/pulls/{n}/merge"]  # noqa: E731
wt10, r = no_ci_row("c10", "acme/draft", "a = 10\n")
pr10 = fake.pulls["acme/draft"][0]
check("no CI: the PR stays a draft, ready for a person", r["integ"] == "ready" and r["ci"] == "no_ci" and pr10["draft"])
out = run(w.merge_by_person("c10", "acme/draft"))
check("a person's Merge marks the draft ready on the same head, then merges",
      out["row"]["integ"] == "merged" and pr10["merged"] and not pr10["draft"])

wt11, r = no_ci_row("c11", "acme/stuck", "a = 11\n")
pr11 = fake.pulls["acme/stuck"][0]
fake.ready_status = 403             # the token may not mark it ready: GitHub refuses to merge the draft
out = run(w.merge_by_person("c11", "acme/stuck"))
check("a draft GitHub refuses to merge ends in merge_failed, not merged",
      out["row"]["integ"] == "merge_failed" and not pr11["merged"] and "draft" in out["row"]["stuck_reason"])
calls = len(merge_puts("acme/stuck", r["pr_number"]))
out = run(w.review_skip("c11", "acme/stuck"))
check("a retry while the PR is still a draft does not merge it",
      out["row"]["integ"] == "merge_failed" and not pr11["merged"] and len(merge_puts("acme/stuck", r["pr_number"])) > calls)
fake.ready_status = None
pr11["draft"] = False               # a person marked it ready on GitHub; the head is the same
for _ in range(2):
    run(w.tick())
check("the watcher never merges it on its own: no CI stays a person's call",
      S().get("c11", "acme/stuck")["integ"] == "merge_failed" and not pr11["merged"])
n_posted = len(posted)
out = run(w.review_skip("c11", "acme/stuck"))
check("approving the merge again after merge_failed merges the PR on the same head",
      out["row"]["integ"] == "merged" and pr11["merged"] and out["row"]["head_sha"] == r["head_sha"])
check("a retry with no findings does not claim findings were skipped",
      not any("phát hiện" in t or "findings" in t for _, t, _ in posted[n_posted:]))

wt12, r = no_ci_row("c12", "acme/moved", "a = 12\n")
pr12 = fake.pulls["acme/moved"][0]
fake.ready_status = 403
run(w.merge_by_person("c12", "acme/moved"))
fake.ready_status = None
check("set-up: the first merge was refused", S().get("c12", "acme/moved")["integ"] == "merge_failed")
pr12["draft"] = False
(wt12 / "src/a.py").write_text("a = 13\n", encoding="utf-8")
git(["commit", "-qam", "newer"], wt12)
git(["push", "-q", "origin", f"HEAD:{r['branch']}"], wt12)
out = run(w.review_skip("c12", "acme/moved"))
check("a retry after the head moved goes back to CI on the new head instead of merging",
      out["row"]["integ"] == "pr_open" and out["row"]["ci"] == "pending" and not pr12["merged"]
      and out["row"]["head_sha"] == fake.branch_sha("acme/moved", r["branch"]) != r["head_sha"])

# ---- merge method not allowed: next allowed one ----
wt6 = setup("c6", "acme/meth")
fake.repos["acme/meth"]["disallowed_methods"] = ["squash"]
r = push_change("c6", "acme/meth", wt6, "src/a.py", "a = 7\n")
green(r["head_sha"])
run(w.tick())
check("a refused merge method falls through to the next one", S().get("c6", "acme/meth")["integ"] == "merged"
      and "Merge #" in git(["log", "-1", "--format=%s", "main"], fake.repos["acme/meth"]["bare"]).stdout)

# ---- behind the base: update the branch first ----
wt7 = setup("c7", "acme/behind")
r = push_change("c7", "acme/behind", wt7, "src/a.py", "a = 8\n")
fake.push_to_default("acme/behind", "other.txt", "o\n")
fake.pulls["acme/behind"][0]["mergeable_state"] = "behind"
green(r["head_sha"])
run(w.tick())
r7 = S().get("c7", "acme/behind")
check("a branch behind its base is updated, not merged stale", not fake.pulls["acme/behind"][0]["merged"]
      and r7["ci"] == "pending" and fake.branch_sha("acme/behind", r7["branch"]) != r["head_sha"])
run(w.tick())
new_head = S().get("c7", "acme/behind")["head_sha"]
check("the updated head is followed", new_head == fake.branch_sha("acme/behind", r7["branch"]))
green(new_head)
run(w.tick())
check("once green on the updated head it merges", S().get("c7", "acme/behind")["integ"] == "merged")

# ---- conflict: a fix round ----
wt8 = setup("c8", "acme/conf")
r = push_change("c8", "acme/conf", wt8, "src/a.py", "a = 9\n")
fake.pulls["acme/conf"][0]["mergeable"] = False
green(r["head_sha"])
n = len(turns)
run(w.tick())
check("a conflict marks the job broken and starts one fix round to merge the base in",
      S().get("c8", "acme/conf")["integ"] == "conflict" and len(turns) == n + 1 and "git merge origin/main" in turns[-1][1])
check("the conflict icon is 'broken'", github_store.icon(S().for_session("c8"))["state"] == "broken")

# ---- two chats on one repo: merges run one at a time ----
wa = setup("ca", "acme/q")
wb = setup("cb", "acme/q")
ra = push_change("ca", "acme/q", wa, "a.txt", "a\n")
rb = push_change("cb", "acme/q", wb, "b.txt", "b\n")
green(ra["head_sha"])
green(rb["head_sha"])
run(w.tick())
check("two ready PRs of one repo both merge, one after the other",
      S().get("ca", "acme/q")["integ"] == "merged" and S().get("cb", "acme/q")["integ"] == "merged"
      and len([p for p in fake.pulls["acme/q"] if p["merged"]]) == 2)

# ---- the javis_github tool ----
spec = importlib.util.spec_from_file_location("javis_github_plugin", ROOT / "system/plugins/javis-github/plugin.py")
plug = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plug)


class Ctx:
    vault_root = None


out = plug._chay({"op": "status", "chat_id": "web:c3"}, Ctx())
check("tool status lists the repo, CI and merge state", "acme/off" in out and "đã merge" in out)
out = plug._chay({"op": "next", "chat_id": "web:c3", "text": "Viết tài liệu"}, Ctx())
check("tool next queues the job and tells the model not to promise reports", "Đã xếp" in out and "đừng hứa" in out)
qid = w.session_state("c3")["queue"][0]["id"]
check("tool cancel drops it", "Đã bỏ" in plug._chay({"op": "cancel", "chat_id": "web:c3", "id": qid}, Ctx())
      and w.session_state("c3")["queue"] == [])
check("tool refuses outside a web chat", plug._chay({"op": "status"}, Ctx()).startswith("ERROR"))
check("a next job needs an attached repo", plug._chay({"op": "next", "chat_id": "web:nope", "text": "x"}, Ctx()).startswith("ERROR"))

# ---- who may call the acting ops (2026-12-23): the owner's own live chat, nobody else ----
import mcp_hub       # noqa: E402
import turn_context  # noqa: E402


def as_turn(turn, args):
    tok = turn_context.bind(turn)
    try:
        return plug._chay(args, Ctx())
    finally:
        turn_context.reset(tok)


OWNER = {"kenh": "dashboard", "la_chu": True, "session_id": "c3"}
for label, turn in (("a background job", dict(OWNER, kenh="", session_id="", job="loop:x")),
                    ("a turn that is not the owner's", dict(OWNER, la_chu=False))):
    for op in plug.OWNER_OPS:
        check(f"{label} is refused op={op}", as_turn(turn, {"op": op, "chat_id": "web:c3", "text": "x"}) == plug.NOT_OWNER)
    check(f"{label} may still read the state", "acme/off" in as_turn(turn, {"op": "status", "chat_id": "web:c3"}))
import memory_control
in_brain = type("Ctx", (), {"vault_root": BRAIN})()
with memory_control.background_writer(BRAIN):
    check("a call that names no turn is refused while a background job runs in the brain",
          plug._chay({"op": "next", "chat_id": "web:c3", "text": "x"}, in_brain) == plug.BUSY)
    check("it may still read the state", "acme/off" in plug._chay({"op": "status", "chat_id": "web:c3"}, in_brain))
check("a refused call queued nothing", w.session_state("c3")["queue"] == [])
check("the owner's own chat still queues a next job", "Đã xếp" in as_turn(OWNER, {"op": "next", "text": "Viết tài liệu"}))
check("cancel it", "Đã bỏ" in as_turn(OWNER, {"op": "cancel", "id": w.session_state("c3")["queue"][0]["id"]}))
as_turn(OWNER, {"op": "next", "chat_id": "web:cb", "text": "Việc của khung khác"})
check("a dashboard turn acts on its own chat, whatever id the model passed",
      w.session_state("cb")["queue"] == [] and len(w.session_state("c3")["queue"]) == 1)
as_turn(OWNER, {"op": "cancel", "id": w.session_state("c3")["queue"][0]["id"]})
check("a customer bot never sees the tool", "javis_github" in mcp_hub.OWNER_ONLY_TOOLS
      and "javis_github" in mcp_hub.hidden_tools("nhan-vien"))

# ---- a PR merged while Javis could not reach GitHub keeps the CI mark it had: merged still means merged ----
# Real case 2026-11-07 (PR #1120): the token dropped while CI ran, a person merged, Javis saw the merge after
# reconnecting, and the chat kept the "working / waiting for CI" icon with no way out.
S().ensure("c9", "acme/stale", brain=BRAIN, worktree="")
S().update("c9", "acme/stale", branch="javis/c9", head_sha="abc123", pr_number=7, ci="pending", integ="merged",
           post_merge="green", exec="done")
ic = github_store.icon(S().for_session("c9"))
check("a merged PR whose CI mark stayed 'pending' shows as merged, not working",
      ic["state"] == "merged" and ic["running"] == 0 and ic["sub"] == "")
check("the watcher stops polling a merged row with a stale CI mark",
      all(r["sid"] != "c9" for r in S().active()))
check("a merged row with a stale CI mark does not block removing the repo", w.busy_jobs(BRAIN, "acme/stale") == [])
out = plug._chay({"op": "status", "chat_id": "web:c9"}, Ctx())
check("tool status of that row says merged, not 'chờ CI'", "đã merge" in out and "chờ CI" not in out)

fake.close()
print()
if _fails:
    print(f"FAIL {len(_fails)} test: " + ", ".join(_fails))
    sys.exit(1)
print("TẤT CẢ PASS")
