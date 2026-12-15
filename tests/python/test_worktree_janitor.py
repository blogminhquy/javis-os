"""Automatic cleanup of chat worktrees (worktree_janitor, 2026-12-15).

    python tests/run.py worktree_janitor      (no network: a local fake GitHub, bare repos as remotes; needs git)

A quiet chat's worktree goes only when nothing can be lost; its next turn gets it back on the same branch. Covered:
removed when idle and clean (ignored build output does not count), kept when dirty, unpushed, busy, recent, or with a
GitHub job in flight; folders no chat points to; dry run; the low-disk rule; the report.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
import time
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-wtj-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ.pop("JAVIS_WORKTREE_IDLE_DAYS", None)
os.environ.pop("JAVIS_WORKTREE_LOW_DISK_GB", None)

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


wt_old = attach("chat-old")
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

NOW = time.time() + 10 * 86400       # ten days later: every chat is idle unless last_active says otherwise


def last_active(sid):
    return NOW if sid == "chat-recent" else time.time()


def busy(sid):
    return sid == "chat-busy"


# ---- Dry run touches nothing ----
dry = wj.sweep(last_active, busy, now=NOW, dry_run=True)
check("a dry run lists the idle clean worktree", [r["sid"] for r in dry["removed"]] == ["chat-old"])
check("a dry run removes nothing", wt_old.is_dir() and not wj.last_report())

# ---- The real run ----
rep = wj.sweep(last_active, busy, now=NOW)
reasons = {k["sid"]: k["reason"] for k in rep["kept"] if k.get("sid")}
check("the idle clean worktree is removed", not wt_old.exists() and [r["sid"] for r in rep["removed"]] == ["chat-old"])
check("its ignored build output does not keep it, and is counted as freed", rep["freed"] >= 200_000)
check("the chat's binding no longer points at it", coding_store.worktree_thu_muc(
    "chat-old", github_repos.session_repos("chat-old", BRAIN)[0]["folder_id"]) == "")
check("the repo itself stays attached to the chat", [r["full_name"] for r in github_repos.session_repos("chat-old", BRAIN)] == ["acme/app"])
check("the chat's branch stays in the clone", "javis/chatold" in coding_store.danh_sach_nhanh(str(clone)))
check("git no longer lists the removed worktree", str(wt_old) not in git(["worktree", "list"], clone).stdout)
check("uncommitted work keeps a worktree", reasons.get("chat-dirty") == "dirty" and wt_dirty.is_dir())
check("a commit GitHub does not have keeps a worktree", reasons.get("chat-unpushed") == "unpushed" and wt_unpushed.is_dir())
check("a chat with a turn running keeps its worktree", reasons.get("chat-busy") == "busy" and wt_busy.is_dir())
check("a chat active lately keeps its worktree", reasons.get("chat-recent") == "recent" and wt_recent.is_dir())
check("an open PR keeps the worktree its jobs work in", reasons.get("chat-job") == "job" and wt_job.is_dir())
kept_dirty = next(k for k in rep["kept"] if k.get("sid") == "chat-dirty")
check("work kept for safety is measured for the report", kept_dirty.get("bytes", 0) > 0)
check("the report is saved", wj.last_report().get("removed") == rep["removed"])

# ---- The next turn gets the worktree back on the same branch ----
check("the chat shows a missing worktree", [f["repo"] for f in github_repos.missing_worktrees("chat-old")] == ["acme/app"])
check("revive rebuilds it", github_repos.revive_worktrees("chat-old", BRAIN) == ["acme/app"])
check("the engine runs in the rebuilt worktree, not the shared clone",
      coding_store.cwd_cua_phien("chat-old") == str(wt_old) and wt_old.is_dir())
check("on the chat's own branch", coding_store.nhanh_hien_tai(str(wt_old)) == "javis/chatold")
check("nothing is missing after revive", github_repos.missing_worktrees("chat-old") == [])
check("revive of a chat with nothing missing does nothing", github_repos.revive_worktrees("chat-old", BRAIN) == [])

# ---- A merged PR no longer holds the worktree ----
github_store.store().update("chat-job", "acme/app", integ="merged")
rep = wj.sweep(last_active, busy, now=NOW)
check("once merged and idle, the job's worktree goes", "chat-job" in [r["sid"] for r in rep["removed"]] and not wt_job.exists())

# ---- Folders no chat points to ----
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
rep = wj.sweep(last_active, busy, now=time.time() + 5 * 86400)
gone = {Path(r["path"]).name for r in rep["removed"]}
kept = {Path(k["path"]).name: k["reason"] for k in rep["kept"]}
check("a folder with no .git is leftover junk and goes", "leftover-junk" in gone and not junk.exists())
check("a clean worktree no chat points to goes", orphan.name in gone and not orphan.exists())
check("a worktree whose repo is gone is kept (it may be the only copy)", kept.get("gh-gone-repo") == "broken" and broken.exists())
fresh = root / "being-born"
fresh.mkdir()
rep = wj.sweep(last_active, busy)
check("a folder just created is never touched", fresh.exists() and
      {Path(k["path"]).name: k["reason"] for k in rep["kept"]}.get("being-born") == "recent")

# ---- A binding pointing outside the worktrees folder (edited by hand) is never deleted ----
elsewhere = Path(tempfile.mkdtemp(prefix="not-a-worktree-"))
(elsewhere / "precious.txt").write_text("keep me\n", encoding="utf-8")
fid = github_repos.session_repos("chat-old", BRAIN)[0]["folder_id"]
coding_store.dat_worktree_thu_muc("chat-outside", fid, str(elsewhere))
rep = wj.sweep(last_active, busy, now=NOW)
check("a folder outside the worktrees folder is never removed",
      (elsewhere / "precious.txt").exists() and
      {k["sid"]: k["reason"] for k in rep["kept"] if k.get("sid")}.get("chat-outside") == "outside")

# ---- Settings ----
check("idle limit defaults to 3 days", wj.idle_limit(10**15) == 3 * 86400)
os.environ["JAVIS_WORKTREE_LOW_DISK_GB"] = "5"
check("below the low-disk mark two hours of quiet are enough", wj.idle_limit(10**9) == 2 * 3600)
check("and the loop runs every half hour", wj.LOW_DISK_INTERVAL_SECONDS == 1800)
os.environ["JAVIS_WORKTREE_IDLE_DAYS"] = "0"
check("JAVIS_WORKTREE_IDLE_DAYS=0 turns the automatic run off", wj.enabled() is False)
os.environ["JAVIS_WORKTREE_IDLE_DAYS"] = "nonsense"
check("a bad value falls back to the default", wj.idle_days() == wj.DEFAULT_IDLE_DAYS)
os.environ.pop("JAVIS_WORKTREE_IDLE_DAYS", None)
check("sizes read for a phone", wj.human(29 * 1024**3) == "29.0 GB" and wj.human(512) == "512 B")
u = wj.usage()
check("usage reports the folder, its size and the settings", u["dir"] == str(root) and u["bytes"] > 0 and u["enabled"])

fake.close()
print()
if _fails:
    print(f"FAIL {len(_fails)} test: " + ", ".join(_fails))
    sys.exit(1)
print("TẤT CẢ PASS")
