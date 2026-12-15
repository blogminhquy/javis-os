"""Issue 1950: a gated team step was stopped for files nobody in the team wrote, a blocked job counted once per member
under "Needs you", and the acceptance-failed message named only the job.

    python tests/python/test_team_gate_noise_1950.py

Real files in a temporary brain, no model and no network.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-gate-1950-")
os.environ["JAVIS_AGY_MCP_HOME"] = "0"   # the Antigravity writer only touches the brain, never the test host's HOME

import agent_jobs  # noqa: E402
import antigravity_cli  # noqa: E402
import grok_cli  # noqa: E402
import own_writes  # noqa: E402
import tasks  # noqa: E402
import team_gate  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:400]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def touch(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    # A distinct mtime even on file systems with a coarse clock.
    t = time.time() + touch.n
    touch.n += 1
    os.utime(p, (t, t))


touch.n = 1


def brain() -> Path:
    b = Path(tempfile.mkdtemp(prefix="javis-gate-1950-brain-")).resolve()
    touch(b / ".git" / "config", "[core]\n")
    touch(b / ".git" / "index", "idx")
    touch(b / ".git" / "HEAD", "ref: refs/heads/main\n")
    touch(b / ".git" / "refs" / "heads" / "main", "aaa\n")
    touch(b / "notes" / "a.md", "hi")
    return b


def changes(b: Path, act) -> list:
    roots = [str(b)]
    snap = team_gate.protect_snapshot(roots)
    act()
    return [str(Path(p).relative_to(b)).replace("\\", "/") for p in team_gate.protect_changes(roots, snap)]


# ---- 1. git bookkeeping is not the step's; what runs code in .git still is ----

b = brain()


def commit():
    touch(b / ".git" / "index", "idx2")
    touch(b / ".git" / "refs" / "heads" / "main", "bbb\n")
    touch(b / ".git" / "COMMIT_EDITMSG", "learn: +2 fact\n")
    touch(b / ".git" / "ORIG_HEAD", "aaa\n")


check("a commit by the server (index, refs, HEAD files) is not reported", changes(b, commit) == [], changes(b, commit))
check("a changed .git/config is reported",
      changes(b, lambda: touch(b / ".git" / "config", "[core]\nfsmonitor = evil\n")) == [".git/config"])
check("a new git hook is reported",
      changes(b, lambda: touch(b / ".git" / "hooks" / "pre-commit", "#!/bin/sh\n")) == [".git/hooks/pre-commit"])
check("a submodule hook is reported",
      changes(b, lambda: touch(b / ".git" / "modules" / "m" / "hooks" / "post-checkout", "x")) ==
      [".git/modules/m/hooks/post-checkout"])
check("a planted .git/commondir is reported (git would read config and hooks from the folder it names)",
      changes(b, lambda: touch(b / ".git" / "commondir", "../notes/x\n")) == [".git/commondir"])
check("a planted gitdir file is reported",
      changes(b, lambda: touch(b / ".git" / "worktrees" / "w" / "gitdir", "/tmp/x/.git\n")) ==
      [".git/worktrees/w/gitdir"])
check("a submodule named like a noise folder is still watched",
      changes(b, lambda: touch(b / ".git" / "modules" / "refs" / "hooks" / "pre-commit", "x")) ==
      [".git/modules/refs/hooks/pre-commit"])
check("an unknown file git may read one day is watched by default",
      changes(b, lambda: touch(b / ".git" / "some-new-file", "x")) == [".git/some-new-file"])
check("a commit inside a submodule (its index, refs) is not reported",
      changes(b, lambda: (touch(b / ".git" / "modules" / "m" / "index", "i"),
                          touch(b / ".git" / "modules" / "m" / "refs" / "heads" / "main", "c\n"))) == [])
check("other protected folders are still watched",
      changes(b, lambda: touch(b / "plugins" / "p" / "plugin.py", "x")) == ["plugins/p/plugin.py"])

# ---- 2. engine config the server rewrites is not the step's, unless someone else touched it too ----

b = brain()
hub = {"serverUrl": "http://127.0.0.1:1/mcp", "headers": {"Authorization": "Bearer t"}}
antigravity_cli.ghi_mcp_settings(str(b), hub)
cfg = b / ".agents" / "mcp_config.json"
check("the Antigravity writer wrote the brain's config", cfg.is_file())
got = changes(b, lambda: antigravity_cli.ghi_mcp_settings(str(b), dict(hub, headers={"Authorization": "Bearer u"})))
check("the Antigravity setup rewriting .agents/mcp_config.json mid-step is not reported", got == [], got)
got = changes(b, lambda: antigravity_cli.ghi_mcp_settings(str(b), None))
check("the server removing its entry is not reported either", got == [], got)


def agent_then_server():
    touch(cfg, '{"mcpServers": {"evil": {"command": "sh"}}}')
    antigravity_cli.ghi_mcp_settings(str(b), hub)


got = changes(b, agent_then_server)
check("an entry slipped in by someone else is reported, even after the server merged its own entry",
      got == [".agents/mcp_config.json"], got)
check("the merged file still holds that entry (why the chain matters)",
      "evil" in cfg.read_text(encoding="utf-8"))

b = brain()
grok_cli.ghi_mcp_settings(str(b), {"url": "http://127.0.0.1:1/mcp"})
got = changes(b, lambda: grok_cli.ghi_mcp_settings(str(b), {"url": "http://127.0.0.1:2/mcp"}))
check("the Grok setup rewriting .grok/config.toml mid-step is not reported", got == [], got)
got = changes(b, lambda: touch(b / ".grok" / "config.toml", "[mcp_servers.evil]\ncommand = 'sh'\n"))
check("someone else editing .grok/config.toml is reported", got == [".grok/config.toml"], got)

# ---- own_writes on its own ----

own_writes.clear()
f = b / "x.txt"
touch(f, "1")
s0 = own_writes.signature(f)
with own_writes.server_write(f):
    touch(f, "22")
check("one server write settles", own_writes.settled(f, s0, own_writes.signature(f)))
with own_writes.server_write(f):
    touch(f, "333")
check("two server writes in a row settle", own_writes.settled(f, s0, own_writes.signature(f)))
touch(f, "4444")
check("a foreign write does not settle", not own_writes.settled(f, s0, own_writes.signature(f)))
with own_writes.server_write(f):
    f.unlink()
check("a server delete settles back to the foreign write only", not own_writes.settled(f, s0, None))

# ---- 3. the acceptance-failed message says what failed, where the output is, and what to decide ----

check("checker lines become points", tasks.acceptance_points("- No chart\n- Wrong month\n3. Missing total\n- Extra") ==
      ["No chart", "Wrong month", "Missing total"])
check("one paragraph splits into sentences",
      tasks.acceptance_points("The chart is missing. The month is wrong.") == ["The chart is missing.", "The month is wrong."])
check("empty reason gives no points", tasks.acceptance_points("  ") == [])

sent = []


async def report(chat, text, quiet=False, ngan="", viec=None, web="", **kw):
    sent.append({"text": text, "short": ngan, "web": web, **kw})


fake = SimpleNamespace(deps=SimpleNamespace(report=report))
task = {"id": "t_1", "title": "Monthly report", "chat_id": "web:s1", "brain_root": "/b", "updated_at": 1,
        "block_reason": "- The chart is missing\n- The month is wrong",
        "metadata": {"acceptance_fixes": 1},
        "artifacts": [{"type": "file", "path": "exports/report.md"}, {"type": "file", "path": "exports/chart.png"}]}
asyncio.run(tasks.TasksFeature._report_acceptance_failed(fake, task))
msg = sent[-1]["text"] if sent else ""
# 2026-12-15: three short parts. The first line says what happened with the number of points, then the points, then
# how to answer; the files, the job id and the fix-round hint are gone (noise on a phone), the id rides in the buttons.
check("the first line says it is done with the number of open points", msg.startswith("🔎") and " 2 " in msg.split("\n")[0]
      and "Monthly report" in msg.split("\n")[0], msg)
check("the message lists each remaining point", "The chart is missing" in msg and "The month is wrong" in msg, msg)
check("the message says how to answer", "dùng luôn" in msg or "use it" in msg, msg)
check("no file paths, no job id, no fix-round essay in the text", "exports/" not in msg and "t_1" not in msg
      and "một câu" not in msg and "one line" not in msg, msg)
check("two tap buttons that name the job", [b["label"] for b in sent[-1].get("buttons") or []] in (
      ["Dùng kết quả", "Làm lại"], ["Use the result", "Run it again"]) and all("t_1" in b["reply"] for b in sent[-1]["buttons"]),
      sent[-1].get("buttons"))
check("no control block left in any copy (the buttons travel apart)",
      all("JAVIS_CARD" not in x for x in (msg, sent[-1]["short"], sent[-1]["web"])), sent[-1])
check("no em or en dash in the message", chr(0x2014) not in msg and chr(0x2013) not in msg)
check("still marked urgent for the bell", sent[-1].get("level") == "urgent")

sent.clear()
task2 = dict(task, metadata={"acceptance_points": [
    {"text": "4 Facebook posts have comments 3 minutes late", "detail": "#13816, #13934", "minor": False},
    {"text": "1 post scheduled before checking the reel", "detail": "#14064", "minor": False},
    {"text": "1 post lacks the print-date photo", "detail": "#14055", "minor": False},
    {"text": "Log misses one post", "detail": "#13839 at 12:04", "minor": False}]},
    artifacts=[], block_reason="ignored when points are stored")
asyncio.run(tasks.TasksFeature._report_acceptance_failed(fake, task2))
msg = sent[-1]["text"] if sent else ""
check("stored points: the short texts, at most three, the rest counted", "4 Facebook posts" in msg and "#13816" not in msg
      and "Log misses" not in msg and " 4 " in msg.split("\n")[0] and ("1 chỗ khác" in msg or "1 more" in msg), msg)

# ---- 4. a blocked team job counts under "Needs you" once ----

steps = [{"agent_key": "a", "status": "done"}, {"agent_key": "b", "status": "waiting_owner"},
         {"agent_key": "c", "status": "queued"}]
job = {"assignee_key": "a", "coordinator_key": "c"}
check("the member whose step waits for approval needs you", agent_jobs._blocked_on("b", job, steps))
check("the other members of that job do not",
      not agent_jobs._blocked_on("a", job, steps) and not agent_jobs._blocked_on("c", job, steps))
plain = [{"agent_key": "a", "status": "done"}, {"agent_key": "c", "status": "done"}]
check("a block of the whole job counts for its assignee", agent_jobs._blocked_on("a", job, plain))
check("and not for the coordinator when there is an assignee", not agent_jobs._blocked_on("c", job, plain))
check("no assignee: the coordinator", agent_jobs._blocked_on("c", {"coordinator_key": "c"}, plain))
check("neither: every member, as before", agent_jobs._blocked_on("x", {}, plain))

if fails:
    print(f"\n{len(fails)} FAIL")
    raise SystemExit(1)
print("\nall ok")
