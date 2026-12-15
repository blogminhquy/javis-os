"""Keep only the worktrees chats are working in (worktree_janitor, 2026-12-15).

    python tests/run.py worktree_janitor      (no network: a local fake GitHub, bare repos as remotes; needs git)

Covered: a turn in one chat takes the worktrees of the other quiet chats (ignored build output does not keep one);
kept when dirty, unpushed, busy, recent, or with a GitHub job in flight; a settled merge and an archive release one
chat at once; the next turn rebuilds the worktree on the branch it was on (a post-merge `-r2` branch included);
folders no chat points to; a binding outside the worktrees folder; dry run; settings; the report.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
import time
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-wtj-")
os.environ["JAVIS_STATE_DIR"] = _STATE
for _k in ("JAVIS_WORKTREE_CLEANUP", "JAVIS_WORKTREE_KEEP_MINUTES"):
    os.environ.pop(_k, None)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from _fake_github import FakeGitHub, GOOD_TOKEN, git  # noqa: E402

fake = FakeGitHub()
os.environ["JAVIS_GITHUB_API"] = fake.url

import coding_store  # noqa: E402
import github_repos  # noqa: E402
import github_store  # noqa: E402
import worktree_janitor as wj  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


BRAIN = tempfile.mkdtemp(prefix="brain-")
fake.add_repo("acme/app", files={"README.md": "app\n", "src/main.py": "print('hi')\n"})
github_repos.connect(GOOD_TOKEN)


def attach(sid):
    v = github_repos.attach(sid, BRAIN, BRAIN, ["acme/app"])
    return Path(v["repos"][0]["worktree"])


# ---- Before main configures it, nothing a chat points to is ever removed ----
wt_active = attach("chat-active")
wt_old = attach("chat-old")
rep = wj.release_others("chat-active", now=time.time() + 86400)
check("unconfigured, every chat counts as busy", not rep["removed"] and wt_old.is_dir())

wt_dirty = attach("chat-dirty")
wt_unpushed = attach("chat-unpushed")
wt_busy = attach("chat-busy")
wt_recent = attach("chat-recent")
wt_job = attach("chat-job")
clone = Path(github_repos.session_repos("chat-old", BRAIN)[0]["clone"])

# Ignored build output (a virtualenv, node_modules...) is exactly what fills the disk; it must not count as work.
(clone / ".git" / "info").mkdir(parents=True, exist_ok=True)
(clone / ".git" / "info" / "exclude").write_text("build/\n", encoding="utf-8")
(wt_old / "build").mkdir()
(wt_old / "build" / "big.bin").write_bytes(b"x" * 200_000)
(wt_dirty / "notes.txt").write_text("not committed\n", encoding="utf-8")
(wt_unpushed / "src" / "main.py").write_text("print('local')\n", encoding="utf-8")
git(["add", "-A"], wt_unpushed)
git(["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "local only"], wt_unpushed)
github_store.store().ensure("chat-job", "acme/app", brain=BRAIN, worktree=str(wt_job))
github_store.store().update("chat-job", "acme/app", integ="pr_open", head_sha="abc")

T0 = time.time()
NOW = T0 + 3600                       # an hour later: past the 30-minute keep time
ACTIVE = {"chat-recent": NOW - 60}    # this one had a turn a minute ago
wj.configure(lambda sid: ACTIVE.get(sid, T0), lambda sid: sid == "chat-busy")

# ---- A turn starts in chat-active: the other quiet chats give their worktree back ----
rep = wj.release_others("chat-active", now=NOW)
reasons = {k["sid"]: k["reason"] for k in rep["kept"] if k.get("sid")}
check("the quiet clean worktree goes", not wt_old.exists() and [r["sid"] for r in rep["removed"]] == ["chat-old"])
check("the working chat's own worktree stays", wt_active.is_dir() and "chat-active" not in reasons)
check("its ignored build output does not keep it, and is counted as freed", rep["freed"] >= 200_000)
check("the chat's binding no longer points at it", github_repos.missing_worktrees("chat-old") != [])
check("the repo itself stays attached to the chat", [r["full_name"] for r in github_repos.session_repos("chat-old", BRAIN)] == ["acme/app"])
check("the branch it was on is remembered", github_repos.parked_branch("chat-old", "acme/app") == "javis/chatold")
check("the chat's branch stays in the clone", "javis/chatold" in coding_store.danh_sach_nhanh(str(clone)))
check("git no longer lists the removed worktree", str(wt_old) not in git(["worktree", "list"], clone).stdout)
check("uncommitted work keeps a worktree", reasons.get("chat-dirty") == "dirty" and wt_dirty.is_dir())
check("a commit GitHub does not have keeps a worktree", reasons.get("chat-unpushed") == "unpushed" and wt_unpushed.is_dir())
check("a chat with a turn running keeps its worktree", reasons.get("chat-busy") == "busy" and wt_busy.is_dir())
check("a chat used within the keep time keeps its worktree", reasons.get("chat-recent") == "recent" and wt_recent.is_dir())
check("an open PR keeps the worktree its jobs work in", reasons.get("chat-job") == "job" and wt_job.is_dir())
kept_dirty = next(k for k in rep["kept"] if k.get("sid") == "chat-dirty")
check("work kept for safety is measured for the report", kept_dirty.get("bytes", 0) > 0)
check("the report is saved", wj.last_report().get("removed") == rep["removed"] and wj.last_report()["trigger"] == "turn")

# ---- The next turn gets the worktree back on the same branch ----
check("revive rebuilds it", github_repos.revive_worktrees("chat-old", BRAIN) == ["acme/app"])
check("the engine runs in the rebuilt worktree, not the shared clone",
      coding_store.cwd_cua_phien("chat-old") == str(wt_old) and wt_old.is_dir())
check("on the chat's own branch", coding_store.nhanh_hien_tai(str(wt_old)) == "javis/chatold")
check("the remembered branch is cleared once used", github_repos.parked_branch("chat-old", "acme/app") == "")
check("revive of a chat with nothing missing does nothing", github_repos.revive_worktrees("chat-old", BRAIN) == [])

# ---- After a merge the worktree sits on javis/<chat>-r2; it must come back there, not on the merged branch ----
git(["checkout", "-q", "-b", "javis/chatold-r2"], wt_old)
rep = wj.release_chat("chat-old")
check("release_chat ignores the keep time", [r["sid"] for r in rep["removed"]] == ["chat-old"])
check("the -r2 branch is remembered", github_repos.parked_branch("chat-old", "acme/app") == "javis/chatold-r2")
github_repos.revive_worktrees("chat-old", BRAIN)
check("and the worktree comes back on it", coding_store.nhanh_hien_tai(str(wt_old)) == "javis/chatold-r2")

# ---- A settled merge releases the chat; an open PR does not ----
rep = wj.release_chat("chat-job")
check("release_chat still keeps a chat whose PR is open", not rep["removed"] and wt_job.is_dir())
github_store.store().update("chat-job", "acme/app", integ="merged", post_merge="pending")
check("nor while the post-merge check is pending", not wj.release_chat("chat-job")["removed"])
github_store.store().update("chat-job", "acme/app", post_merge="green")
rep = wj.release_chat("chat-job", trigger="merged")
check("once merged and checked, it goes", [r["sid"] for r in rep["removed"]] == ["chat-job"] and not wt_job.exists())
check("the report names what triggered it", wj.last_report()["trigger"] == "merged")
rep = wj.release_chat("chat-dirty", trigger="archive")
check("an archived chat with unsaved work keeps it", not rep["removed"] and wt_dirty.is_dir())

# ---- The GitHub watcher releases a chat once all its PRs are merged and checked and no next job waits ----
import asyncio  # noqa: E402
import github_work  # noqa: E402
asked = []
_real_soon = wj.release_chat_soon
wj.release_chat_soon = lambda sid, trigger="chat": asked.append((sid, trigger))
try:
    asyncio.run(github_work.maybe_next("chat-job"))
    check("a settled merge with nothing queued asks for the chat's worktree", asked == [("chat-job", "merged")])
    asked.clear()
    github_store.store().update("chat-job", "acme/app", post_merge="pending")
    asyncio.run(github_work.maybe_next("chat-job"))
    check("a merge still being checked does not", asked == [])
    github_store.store().update("chat-job", "acme/app", post_merge="green")
finally:
    wj.release_chat_soon = _real_soon

# ---- Background helpers do nothing when cleanup is off ----
os.environ["JAVIS_WORKTREE_CLEANUP"] = "0"
check("JAVIS_WORKTREE_CLEANUP=0 turns it off", wj.enabled() is False)
wj.release_others_soon("chat-active")
time.sleep(0.2)
check("and no background run starts", wt_recent.is_dir())
os.environ.pop("JAVIS_WORKTREE_CLEANUP", None)

# ---- A run already going on: a turn's release is skipped, never waits ----
wj._run_lock.acquire()
try:
    rep = wj.release_others("chat-active", now=NOW)
finally:
    wj._run_lock.release()
check("a turn never waits for another run", rep.get("skipped") and not rep["removed"])

# ---- Folders no chat points to (the daily sweep) ----
root = coding_store.WORKTREE_DIR
junk = root / "leftover-junk"
(junk / "sub").mkdir(parents=True)
(junk / "sub" / "f.txt").write_text("x", encoding="utf-8")
broken = root / "gh-gone-repo"
broken.mkdir()
(broken / ".git").write_text("gitdir: /nowhere/.git/worktrees/x\n", encoding="utf-8")
(broken / "work.py").write_text("only copy\n", encoding="utf-8")
orphan = attach("chat-orphan")
coding_store.xoa_rang_buoc("chat-orphan")           # a binding lost (crash, old version): the folder stays behind
dry = wj.sweep(now=time.time() + 2 * 86400, dry_run=True)
check("a dry run lists without removing", junk.exists() and orphan.exists() and
      {"leftover-junk", orphan.name} <= {Path(r["path"]).name for r in dry["removed"]})
rep = wj.sweep(now=time.time() + 2 * 86400)
gone = {Path(r["path"]).name for r in rep["removed"]}
kept = {Path(k["path"]).name: k["reason"] for k in rep["kept"]}
check("a folder with no .git is leftover junk and goes", "leftover-junk" in gone and not junk.exists())
check("a clean worktree no chat points to goes", orphan.name in gone and not orphan.exists())
check("a worktree whose repo is gone is kept (it may be the only copy)", kept.get("gh-gone-repo") == "broken" and broken.exists())
check("the daily sweep also takes the last quiet chat", "chat-recent" in {r["sid"] for r in rep["removed"]})
fresh = root / "being-born"
fresh.mkdir()
rep = wj.sweep()
check("a folder just created is never touched", fresh.exists() and
      {Path(k["path"]).name: k["reason"] for k in rep["kept"]}.get("being-born") == "recent")

# ---- A binding pointing outside the worktrees folder (edited by hand) is never deleted ----
elsewhere = Path(tempfile.mkdtemp(prefix="not-a-worktree-"))
(elsewhere / "precious.txt").write_text("keep me\n", encoding="utf-8")
fid = github_repos.session_repos("chat-old", BRAIN)[0]["folder_id"]
coding_store.dat_worktree_thu_muc("chat-outside", fid, str(elsewhere))
rep = wj.sweep(now=time.time() + 2 * 86400)
check("a folder outside the worktrees folder is never removed",
      (elsewhere / "precious.txt").exists() and
      {k["sid"]: k["reason"] for k in rep["kept"] if k.get("sid")}.get("chat-outside") == "outside")

# ---- Settings ----
check("keep time defaults to 30 minutes", wj.keep_seconds() == 1800)
os.environ["JAVIS_WORKTREE_KEEP_MINUTES"] = "0"
check("0 keeps only the chat working right now", wj.keep_seconds() == 0)
os.environ["JAVIS_WORKTREE_KEEP_MINUTES"] = "nonsense"
check("a bad value falls back to the default", wj.keep_seconds() == 1800)
os.environ.pop("JAVIS_WORKTREE_KEEP_MINUTES", None)
check("the safety sweep runs once a day", wj.INTERVAL_SECONDS == 86400)
check("sizes read for a phone", wj.human(29 * 1024**3) == "29.0 GB" and wj.human(512) == "512 B")
u = wj.usage()
check("usage reports the folder, its size and the settings", u["dir"] == str(root) and u["bytes"] > 0 and u["enabled"])

fake.close()
print()
if _fails:
    print(f"FAIL {len(_fails)} test: " + ", ".join(_fails))
    sys.exit(1)
print("TẤT CẢ PASS")
