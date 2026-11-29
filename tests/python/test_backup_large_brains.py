"""A large brains folder still syncs to GitHub, and a sync that keeps failing reaches the bell (issue #1928).

The report: `git add -A` in the backup mirror was killed after 30 seconds on about 14,500 files, every round, for weeks,
and the owner only found out by opening the Self-learning page. Most of the files were temporary folders and the
`.claude/skills` copy that Javis regenerates from `skills/`.

Pinned here:
  - the whole-tree git steps of the sync get a long timeout, short git calls keep 30 s
  - a step that still runs out of time comes back as a sentence, not a command line
  - scratch folders (tmp, node_modules...) and the regenerated skill copy stay out of the backup, both ways, and a
    copy an older version already pushed is not deleted from the repo
  - a legacy skill that only lives in `.claude/skills` is still backed up
  - two failures in a row file one bell notice a day; a success resets the count and marks it read

Run: python tests/python/test_backup_large_brains.py (needs git for the integration part, uses a file:// remote).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import subprocess
import sys
import tempfile
from pathlib import Path

import backup_alert  # noqa: E402
import git_brain as gb  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


# ---- scratch folders ----
skip = gb._backup_skip
check("tmp folder: scratch files skipped", skip("Shop/tmp/run-123.json"))
check("nested temp folder: scratch files skipped", skip("Shop/projects/a/temp/x.png"))
# The PR review: a person may call their own folder Temp. Their notes stay in the backup, both ways.
check("a note in a folder named Temp is still backed up", not skip("Work/Temp/meeting.md"))
check("a note in a nested tmp folder is still backed up", not skip("Shop/projects/a/tmp/x.md"))
check("a note in a brain named temp is still backed up", not skip("temp/wiki/a.md"))
check("build output skipped even for .md", skip("Shop/venv/lib/README.md"))
check("node_modules skipped", skip("Shop/tools/node_modules/pkg/readme.md"))
check("__pycache__ skipped", skip("Shop/scripts/__pycache__/a.txt"))
check("upper case TMP: scratch files skipped", skip("Shop/TMP/a.log"))
check("file named tmp.md still backed up", not skip("Shop/wiki/tmp.md"))
check("folder named template still backed up", not skip("Shop/template/a.md"))
check("folder named attempts still backed up", not skip("Shop/attempts/a.md"))
check("ordinary note still backed up", not skip("Shop/wiki/note.md"))

# ---- the regenerated skill copy ----
TMP = Path(tempfile.mkdtemp(prefix="jv-bigsync-")).resolve()
brains = TMP / "unit"
(brains / "Shop" / "skills" / "viet-email").mkdir(parents=True)
(brains / "Shop" / "skills" / "viet-email" / "SKILL.md").write_text("x", encoding="utf-8")
derived = gb._derived_skill_copy
check("mirror copy of a canonical skill is derived",
      derived("Shop/.claude/skills/viet-email/SKILL.md", brains))
check("mirror copy reference file is derived",
      derived("Shop/.claude/skills/viet-email/references/a.md", brains))
check("legacy skill only in .claude/skills is not derived",
      not derived("Shop/.claude/skills/legacy/SKILL.md", brains))
check(".disabled folder is not derived", not derived("Shop/.claude/skills/.disabled/x/SKILL.md", brains))
check("canonical skill itself is not derived", not derived("Shop/skills/viet-email/SKILL.md", brains))
check("other brain does not borrow the canonical", not derived("Other/.claude/skills/viet-email/SKILL.md", brains))

# ---- timeouts ----
check("bulk timeout is several minutes", gb.BULK_GIT_TIMEOUT >= 300)
e = subprocess.TimeoutExpired(cmd=["git", "-C", "/x/brains-backup", "add", "-A"], timeout=900)
msg = gb._timeout_message(e)
check("timeout message names the step", "add" in msg)
check("timeout message gives minutes", "15" in msg)
check("timeout message is not a command line", "-C" not in msg and "[" not in msg)

_orig_locked = gb._sync_brains_locked


def _raise_timeout(*a, **k):
    raise subprocess.TimeoutExpired(cmd=["git", "-C", "m", "push", "https://x:SECRET@github.com/a/b"], timeout=900)


gb._sync_brains_locked = _raise_timeout
if gb.has_git():
    r = gb.sync_brains(str(brains), str(TMP / "m0"), "https://github.com/a/b", "SECRET", "main")
    check("sync turns a timeout into a readable error", r.get("ok") is False and "push" in (r.get("error") or ""))
    check("timeout error never carries the token", "SECRET" not in (r.get("error") or ""))
gb._sync_brains_locked = _orig_locked

# ---- bell notice on repeated failures ----


class FakeInbox:
    def __init__(self):
        self.added, self.read = [], []

    def add(self, text, **kw):
        item = {"text": text, **kw}
        self.added.append(item)
        return item

    def read_by_dedup(self, key):
        self.read.append(key)
        return 1


ib, cfg = FakeInbox(), {}
backup_alert.record(cfg, {"ok": False, "error": "fetch: boom"}, inbox=ib, today="2026-11-29")
check("one failure does not ring", not ib.added and cfg["fail_streak"] == 1)
backup_alert.record(cfg, {"ok": False, "error": "fetch: boom"}, inbox=ib, today="2026-11-29")
check("second failure in a row rings", len(ib.added) == 1 and cfg["fail_streak"] == 2)
check("notice carries the error", "fetch: boom" in ib.added[0]["text"])
check("notice is deduplicated per day", ib.added[0].get("dedup") == "backup-failing:2026-11-29")
check("notice is marked important", ib.added[0].get("level") == "important")
backup_alert.record(cfg, {"ok": True}, inbox=ib, today="2026-11-29")
check("success resets the count", cfg["fail_streak"] == 0)
check("success marks the notice read", ib.read == ["backup-failing:2026-11-29"])
# From the PR review: recovery the next day still marks the notice filed the day before; a busy sync is no failure.
ib3, cfg3 = FakeInbox(), {}
for _ in range(2):
    backup_alert.record(cfg3, {"ok": False, "error": "push: boom"}, inbox=ib3, today="2026-11-29")
backup_alert.record(cfg3, {"ok": True}, inbox=ib3, today="2026-11-30")
check("recovery the next day marks yesterday's notice read", ib3.read == ["backup-failing:2026-11-29"])
ib4, cfg4 = FakeInbox(), {}
backup_alert.record(cfg4, {"ok": False, "error": "push: boom"}, inbox=ib4, today="2026-11-29")
backup_alert.record(cfg4, {"ok": False, "busy": True, "error": "Another sync is running"}, inbox=ib4,
                    today="2026-11-29")
check("a sync that found another one running is not counted", cfg4["fail_streak"] == 1 and not ib4.added)
ib2, cfg2 = FakeInbox(), {"fail_streak": 0}
backup_alert.record(cfg2, {"ok": True}, inbox=ib2)
check("success without earlier failures touches nothing", not ib2.read and not ib2.added)
main_src = (Path(SERVER) / "main.py").read_text(encoding="utf-8")
body = main_src.split("def _do_backup(", 1)[1].split("\n@app.", 1)[0]
check("_do_backup hands its result to backup_alert", "backup_alert.record(cfg[\"backup\"], res)" in body)

if not gb.has_git():
    print("SKIP integration: git is not installed")
    sys.exit(1 if _fails else 0)

# ---- integration: a real sync against a file:// remote ----
REMOTE = TMP / "remote.git"
subprocess.run(["git", "init", "--bare", str(REMOTE)], capture_output=True)
URL = "file:///" + str(REMOTE).replace("\\", "/").lstrip("/")


def w(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


def remote_files():
    r = subprocess.run(["git", "--git-dir", str(REMOTE), "ls-tree", "-r", "--name-only", "main"],
                       capture_output=True, text=True)
    return set((r.stdout or "").split("\n")) - {""}


def remote_show(rel):
    r = subprocess.run(["git", "--git-dir", str(REMOTE), "show", f"main:{rel}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


A = TMP / "a"
b, m, t = A / "brains", A / "mirror", A / "trash"
b.mkdir(parents=True)
w(b / "Shop" / "wiki" / "note.md", "note")
w(b / "Shop" / "tmp" / "scratch.json", "scratch")
w(b / "Shop" / "Temp" / "meeting.md", "meeting notes")
w(b / "Shop" / "node_modules" / "pkg" / "readme.md", "dep")
w(b / "Shop" / ".claude" / "skills" / "old-skill" / "SKILL.md", "legacy v1")   # no canonical twin yet
w(b / "Shop" / ".claude" / "skills" / "legacy" / "SKILL.md", "legacy only")

timeouts = {}
_orig_git = gb._git


def _rec_git(root, *args, timeout=30):
    if args and args[0] in ("add", "commit", "fetch", "push"):
        timeouts.setdefault(args[0], timeout)
    return _orig_git(root, *args, timeout=timeout)


gb._git = _rec_git
r1 = gb.sync_brains(str(b), str(m), URL, "x", "main", trash_dir=str(t), protected_names=set())
gb._git = _orig_git
check("first sync ok", r1.get("ok") is True)
check("git add -A gets the long timeout", timeouts.get("add") == gb.BULK_GIT_TIMEOUT)
check("commit gets the long timeout", timeouts.get("commit") == gb.BULK_GIT_TIMEOUT)
check("push gets the long timeout", timeouts.get("push") == gb.BULK_GIT_TIMEOUT)
rf = remote_files()
check("note pushed", "Shop/wiki/note.md" in rf)
check("tmp scratch file not pushed", "Shop/tmp/scratch.json" not in rf)
check("a note in a Temp folder is pushed", "Shop/Temp/meeting.md" in rf)
check("node_modules not pushed", "Shop/node_modules/pkg/readme.md" not in rf)
check("legacy .claude skill pushed", "Shop/.claude/skills/legacy/SKILL.md" in rf)
check("skill without canonical pushed", "Shop/.claude/skills/old-skill/SKILL.md" in rf)

# The skill moves to skills/ (what Javis's migration does); its .claude copy becomes the regenerated mirror.
w(b / "Shop" / "skills" / "old-skill" / "SKILL.md", "canonical v2")
w(b / "Shop" / ".claude" / "skills" / "old-skill" / "SKILL.md", "mirror v2")
w(b / "Shop" / ".claude" / "skills" / "old-skill" / "references" / "r.md", "ref")
r2 = gb.sync_brains(str(b), str(m), URL, "x", "main", trash_dir=str(t), protected_names=set())
check("second sync ok", r2.get("ok") is True)
rf = remote_files()
check("canonical skill pushed", "Shop/skills/old-skill/SKILL.md" in rf)
check("regenerated copy not updated", remote_show("Shop/.claude/skills/old-skill/SKILL.md") == "legacy v1")
check("regenerated copy's new file not pushed", "Shop/.claude/skills/old-skill/references/r.md" not in rf)
check("copy already in the repo is not deleted", "Shop/.claude/skills/old-skill/SKILL.md" in rf)

# A second machine that already has the canonical skill never takes the stale copy over its own mirror.
B = TMP / "b"
b2, m2, t2 = B / "brains", B / "mirror", B / "trash"
w(b2 / "Shop" / "skills" / "old-skill" / "SKILL.md", "canonical v2")
w(b2 / "Shop" / ".claude" / "skills" / "old-skill" / "SKILL.md", "mirror on b")
r3 = gb.sync_brains(str(b2), str(m2), URL, "x", "main", trash_dir=str(t2), protected_names=set())
check("machine b sync ok", r3.get("ok") is True)
check("machine b keeps its own mirror copy",
      (b2 / "Shop" / ".claude" / "skills" / "old-skill" / "SKILL.md").read_text(encoding="utf-8") == "mirror on b")
check("machine b receives the note", (b2 / "Shop" / "wiki" / "note.md").is_file())
check("machine b receives the legacy skill", (b2 / "Shop" / ".claude" / "skills" / "legacy" / "SKILL.md").is_file())

print("\nPASS" if not _fails else f"\n{len(_fails)} FAIL")
sys.exit(1 if _fails else 0)
