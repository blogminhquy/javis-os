"""0.271.0: Team approval cards for shell commands (customer report, codes 5 and 22).

    python tests/python/test_team_approval_shell_0271.py

On Windows the Claude Code shell is `PowerShell`, not `Bash`. Reported: the card's "Sẽ làm" line said only "PowerShell";
after approval the member said "the identical command is still blocked" and the card stayed "Approved, waiting for the
assistant to run it"; a second member said it filed a request and no card showed it. Fake engines, real stores.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-team-shell-")
STATE = Path(os.environ["JAVIS_STATE_DIR"])
os.environ.setdefault("JAVIS_NO_REAL_TEAM_ENGINE", "1")

import sessions  # noqa: E402
import task_store  # noqa: E402
import team_approval  # noqa: E402
import team_gate  # noqa: E402
import team_runner as TR  # noqa: E402
import team_store  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:600]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def directive(**op):
    return f"\n<!-- JAVIS_TEAM: {json.dumps(op, ensure_ascii=False)} -->"


def run(coro):
    return asyncio.run(coro)


AGENTS = {"ag_lan": ("lan", "Lan"), "ag_minh": ("minh", "Minh"), "ag_hoa": ("hoa", "Hoa")}


class Fake:
    def __init__(self):
        self.script, self.calls = {}, []

    def say(self, agent, role, *answers):
        self.script.setdefault((agent, role), []).extend(answers)

    def engine_for(self, team, agent_key, role):
        async def run_(req):
            self.calls.append(dict(req, agent=agent_key))
            q = self.script.get((agent_key, role)) or []
            ans = q.pop(0) if q else f"{agent_key} {role} xong"
            if callable(ans):
                ans = await ans(req)
            return {"text": ans, "tokens_in": 5, "tokens_out": 3}
        return "fake", "fake-model", run_


def world(name):
    d = STATE / name
    d.mkdir()
    ss = sessions.SessionStore(db_path=d / "sessions.db")
    ts = task_store.TaskStore(d / "kanban.sqlite3")
    tm = team_store.TeamStore(d / "team.sqlite3")
    fake = Fake()

    def agent_info(brain, key):
        if key not in AGENTS:
            return None
        slug, nm = AGENTS[key]
        return {"slug": slug, "name": nm, "system": f"Bạn là {nm}."}

    r = TR.TeamRunner(teams=tm, tasks=ts, sessions=ss, engine_for=fake.engine_for, agent_info=agent_info,
                      publish=lambda ev: None, notify=lambda tid, text: None)
    tid = team_store.new_team_id()
    sid = ss.create_session(brain="B", channel=f"team:{tid}", title=name)
    tm.create_team("B", name, "", sid, team_id=tid)
    for k in AGENTS:
        tm.add_member(tid, k, AGENTS[k][0])
    tm.set_leader(tid, "ag_lan")
    return r, tm, ts, ss, fake, tm.get(tid)


def cards(ss, team, aid=None):
    out = [m for m in ss.get_team_messages_page(team["session_id"], limit=300)["messages"]
           if (m.get("meta") or {}).get("kind") == "approval_request"]
    return [m for m in out if aid is None or m["meta"]["approval"]["approval_id"] == aid]


def job(r, team, text, mentions=None, key=None):
    return r.submit(team["team_id"], text, mentions=mentions or [], as_job=True,
                    client_msg_id=key or ("k" + str(abs(hash(text)) % 10**8)))["task_id"]


CMD = ('$wb = "C:\\Brain\\attachments\\teams\\t1\\Bang tham dinh.xlsx"; Add-Type -AssemblyName System.IO.Compression.'
       'FileSystem; $z = [IO.Compression.ZipFile]::OpenRead($wb); $e = $z.GetEntry("xl/workbook.xml"); '
       '$r = New-Object IO.StreamReader($e.Open()); $r.ReadToEnd(); $z.Dispose()')
RAN = []


def ps(cmd, who="ag_minh", **extra):
    async def go(req):
        ok, why = team_gate.native_check(req.get("team_gate"), "PowerShell", dict({"command": cmd}, **extra))
        if ok:
            RAN.append((who, cmd))
        return "chạy được" if ok else f"bị chặn: {why[:40]}"
    return go

# ═════ 1. Units: shell tools are one action per command text; the label shows the command ═════
a1 = team_gate._native_args("PowerShell", {"command": "Get-Content a.txt", "timeout": 60000, "description": "x"})
a2 = team_gate._native_args("PowerShell", {"command": "Get-Content a.txt", "timeout": 120000, "run_in_background": False})
check("unit: PowerShell fingerprint ignores timeout, description and background flag",
      team_approval.fingerprint("native", "PowerShell", a1) == team_approval.fingerprint("native", "PowerShell", a2), (a1, a2))
check("unit: Bash keeps its command-only fingerprint", team_gate._native_args("Bash", {"command": "ls", "timeout": 5})
      == {"command": "ls"})
check("unit: PowerShell is never read-only in the gate",
      team_gate.classify_native("PowerShell", {"command": "Get-Content a.txt"}, []) == "outside")
lbl = team_gate.native_label("PowerShell", {"command": CMD})
check("unit: the label carries the command, shortened on one line",
      lbl.startswith("PowerShell: $wb = ") and len(lbl) <= len("PowerShell: ") + team_gate.LABEL_COMMAND_MAX
      and lbl.endswith("…") and "\n" not in lbl, lbl)
check("unit: declared PowerShell, Bash, Write, WebFetch and outside MCP tools are native; javis hub tools are not",
      all(team_gate.is_native(t) for t in ("PowerShell", "Bash", "Write", "WebFetch", "mcp__gmail__send"))
      and not team_gate.is_native("mcp__javis__zalo_send_message") and not team_gate.is_native("zalo_send_message"))

# ═════ 2. A PowerShell call blocked by the gate, approved, rerun with another timeout ═════
r, tm, ts, ss, fake, T = world("ps-gate")
RAN.clear()
fake.say("ag_minh", "work", ps(CMD, timeout=60000), ps(CMD, timeout=120000, description="Đọc workbook"))
j = job(r, T, "Đọc bảng thẩm định", mentions=["ag_minh"])
run(r.dispatch_once())
ap = r.approvals.pending_for_task(j)
check("gate: the PowerShell call did not run and became a request", RAN == [] and ap and ap["kind"] == "action", ap)
check("gate: the card's 'Sẽ làm' line shows the command, not just 'PowerShell'",
      ap and "PowerShell: $wb = " in ap["action"] and ap["fingerprints"][0]["label"].startswith("PowerShell: $wb"), ap)
check("gate: the full command is kept for the card's list of calls",
      ap and json.dumps(CMD, ensure_ascii=False)[1:-1] in ap["fingerprints"][0]["call"], ap and ap["fingerprints"])
r.decide_approval(T["team_id"], ap["approval_id"], "approve", decision_key="ps1")
run(r.dispatch_once())
check("gate: the approved command runs on the rerun even with another timeout", RAN == [("ag_minh", CMD)], RAN)
check("gate: the job finished and the approval is consumed", ts.get_task(j)["status"] == "done"
      and r.approvals.get(ap["approval_id"])["status"] == "consumed", ts.get_task(j)["status"])
c = cards(ss, T, ap["approval_id"])
check("gate: the chat card no longer says 'approved, waiting' once the approval was used",
      c and c[-1]["meta"]["approval"]["status"] == "consumed", c and c[-1]["meta"]["approval"]["status"])

# ═════ 3. A declared PowerShell action (ask_approval) matches the real call ═════
r, tm, ts, ss, fake, T = world("ps-declared")
RAN.clear()
fake.say("ag_minh", "work",
         "Em cần đọc file Excel." + directive(op="ask_approval", title="Đọc workbook", action="Chạy lệnh đọc workbook",
                                             actions=[{"tool": "PowerShell", "args": {"command": CMD}}]),
         ps(CMD, timeout=30000))
j = job(r, T, "Đọc bảng thẩm định 2", mentions=["ag_minh"])
run(r.dispatch_once())
ap = r.approvals.pending_for_task(j)
check("declared: the request lists the PowerShell call with its command", ap and ap["fingerprints"]
      and ap["fingerprints"][0]["label"].startswith("PowerShell: $wb"), ap)
r.decide_approval(T["team_id"], ap["approval_id"], "approve", decision_key="psd1")
run(r.dispatch_once())
check("declared: the identical command is NOT blocked again after approval", RAN == [("ag_minh", CMD)]
      and ts.get_task(j)["status"] == "done", (RAN, ts.get_task(j)["status"], ts.get_task(j).get("block_kind")))
check("declared: no second request was filed", len(r.approvals.for_task(j)) == 1, r.approvals.for_task(j))

# ═════ 4. Two members of one wave both blocked: one card lists both, approval opens both ═════
r, tm, ts, ss, fake, T = world("wave")
RAN.clear()
def in_call(cmd, call):
    return json.dumps(cmd, ensure_ascii=False)[1:-1] in call


CMD_B = "Get-Content 'C:\\Brain\\attachments\\teams\\t1\\scan.pdf' -Encoding Byte -TotalCount 2000"
fake.say("ag_lan", "plan", "Chia việc." + directive(op="assign", agent="ag_minh", brief="Đọc Excel")
         + directive(op="assign", agent="ag_hoa", brief="Đọc PDF"),
         "Tổng hợp: cả hai phần đã đọc xong.")
fake.say("ag_minh", "work", ps(CMD), ps(CMD))
fake.say("ag_hoa", "work", ps(CMD_B, "ag_hoa"), ps(CMD_B, "ag_hoa"))
j = job(r, T, "Thẩm định hồ sơ")
for _ in range(2):
    run(r.dispatch_once())
aps = r.approvals.for_task(j)
pend = r.approvals.pending_for_task(j)
check("wave: one pending card for the job", len([a for a in aps if a["status"] == "pending"]) == 1, aps)
check("wave: the card lists the calls of BOTH members (no member's request is dropped)",
      pend and {f["label"].split(":", 1)[0] for f in pend["fingerprints"]} == {"PowerShell"}
      and len(pend["fingerprints"]) == 2 and any(in_call(CMD_B, f["call"]) for f in pend["fingerprints"])
      and any(in_call(CMD, f["call"]) for f in pend["fingerprints"]), pend)
check("wave: the card names the second member in its summary", pend and ("Minh:" in pend["action"]
                                                                       or "Hoa:" in pend["action"]), pend)
names = {f.get("who") for f in pend["fingerprints"]} if pend else set()
check("issue 2764: each call on the card says whose it is, and the title names both", names == {"Minh", "Hoa"}
      and all(n in pend["title"] for n in names), (names, pend and pend["title"]))
c = cards(ss, T, pend["approval_id"]) if pend else []
check("wave: the chat card was refreshed with both calls", c and len(c[-1]["meta"]["approval"]["actions"]) == 2, c)
r.decide_approval(T["team_id"], pend["approval_id"], "approve", decision_key="w1")
for _ in range(3):
    run(r.dispatch_once())
check("wave: after one approval both members' commands ran once each",
      sorted(RAN) == sorted([("ag_minh", CMD), ("ag_hoa", CMD_B)]), RAN)
check("wave: the job went on to the leader's synthesis and finished", ts.get_task(j)["status"] == "done",
      (ts.get_task(j)["status"], ts.get_task(j).get("block_kind"), ts.get_task(j).get("block_reason")))
check("wave: the approval is consumed and the card says so",
      r.approvals.get(pend["approval_id"])["status"] == "consumed"
      and cards(ss, T, pend["approval_id"])[-1]["meta"]["approval"]["status"] == "consumed")

# ═════ 5. Sequential (job_parallel 1): the second joined step still has its approval when its turn comes ═════
r, tm, ts, ss, fake, T = world("seq")
r.job_parallel = 1
RAN.clear()
ap_a = r.approvals.create(team_id=T["team_id"], task_id="t_x", step_id="s_a", team_rev=1, requested_by="ag_minh",
                          kind="action", title="x", action="a", fingerprints=[{"fp": "f1", "label": "l", "call": "c"}])
j2 = r.approvals.join(ap_a["approval_id"], step_id="s_b", requested_by="ag_hoa", who="Hoa", action="b",
                      fingerprints=[{"fp": "f2", "label": "l2", "call": "c2"}, {"fp": "f1", "label": "dup", "call": "c"}])
check("store: join merges calls without duplicates and records the step",
      [f["fp"] for f in j2["fingerprints"]] == ["f1", "f2"] and r.approvals.joined_steps(ap_a["approval_id"]) == ["s_b"]
      and "Hoa: b" in j2["action"], j2)
r.approvals.decide(ap_a["approval_id"], "approve", by="owner", decision_key="sq1")
check("store: join is refused once the request is decided",
      r.approvals.join(ap_a["approval_id"], step_id="s_c", requested_by="x", who="X", action="c") is None)


# ═════ 6. Issue 2122: read-only commands with sort, uniq or a quoted `$` are read-only; every way to write is not ═════
READ_ONLY = [
    # the two commands from the issue
    'cd "/brains/Brain Default" && find social -type f | sort && cat ../a.md 2>/dev/null | grep -i -A2 "x\\|y"',
    'grep -v "^$" "a.txt" | sed -n 40,200p | cut -c1-400',
    "sort -u f", "sort f", "sort -k2,2 -t, -n f", "sort -rn f | head", "sort --check f", "sort --unique f",
    "sort /tmp/a.txt", "find . -type f | sort | uniq", "uniq f", "uniq -c f", "uniq -", "cat f | uniq -d",
    "grep '$x' f", "grep '^$' f", 'grep "^$" f', 'grep "a$" f', 'grep -c "$" f', "grep 'a$(id)`b`' f",
    'echo "it\'s"', "grep \"x\" f | sort -u | uniq -c | sort -rn",
    # globs on programs that only read, braces and globs inside quotes, a quoted or escaped `#`
    "ls *.md", "cat notes/*.md | wc -l", "grep -n x *.py", "head -n 5 a?.txt", "find . -name '*.md' | sort",
    "jq '{a: .b}' f.json", "grep '[0-9]' f | sort -n", 'grep "x#y" f', "grep 'a{2}' f | uniq -c",
]
OUTSIDE = [
    # sort writing a file, using a temporary folder or running a program, in every spelling
    "sort -o out f", "sort -uo out f", "sort -oout f", "sort -u -o out f", "sort f -o out", "sort --output=out f",
    "sort --output out f", "sort --out=out f", "sort --o=out f", "sort --compress-program=sh f",
    "sort --compress-program sh f", "sort --comp=sh f", "sort --c=sh f", "sort -T /tmp f", "sort -uT /tmp f",
    "sort -T/tmp f", "sort --temporary-directory=/tmp f", "sort --te=/tmp f", "sort -- -o", "ls | sort -o out",
    "sort /O out f", "sort /OUTPUT out f", "sort /T x f", "cat a | sort > b",
    # uniq with a second file (its output)
    "uniq a b", "uniq -c a b", "uniq -- -a -b", "uniq a -", "cat a | uniq - out", "uniq -f 1 a",
    # `$` or backtick that bash would expand
    'grep "$(id)" f', 'grep "$x" f', 'cat "$HOME/x"', "echo ${x}", 'echo "`id`"', "echo $'\\x41'", 'echo $"x"',
    "echo $x", "echo $(id)", "echo `id`", "cat $HOME/x", 'grep "^$x" f', 'grep "$ " f', 'grep "^$ f',
    "echo \\' $(id) \\'", "echo \\'$x", 'grep "a\\"$(id)" f', "grep \"'$x'\" f", "grep 'a'\"$x\" f",
    "grep 'a'$x f", 'echo \\$x', 'echo "\\$x"', 'echo "\\`id\\`"', "grep '$x' f; echo $y", 'echo "$"$x',
    # line breaks stay refused anywhere, even inside quotes
    "ls\nrm x", "ls\rrm x", "grep 'a\nb' f", 'grep "a\rb" f',
    # what review 0.207.0 and 0.267.0 refused before
    "rm -rf /", "cat a > b", "python -c 'print(1)'", "find . -delete", "git push", "curl https://x",
    "rg --pre ./x.sh foo", "sort -o /etc/x a", "uniq a /root/.bashrc", "date -s 2030", "git diff --output=/tmp/x",
    "cat a; rm b", "cat a >> b", "echo hi | tee out", "sed -i s/a/b/ f", "sed 's/a/b/w out' f", "echo $(rm x)",
    "ls &", "(rm x)", "tree -o out",
    # brace expansion turns one word into options or files (review of 2122)
    "sort -S1 {--compress-program=python3,payload}", "sort {-o,/tmp/x} src", "uniq {src,/tmp/x}",
    "find . -maxdepth 0 {-exec,python3,payload,\\;}", "find . {-delete,}", "git diff {--output=/tmp/o,}",
    "cat {a,b}", "ls x{1..3}",
    # a glob can expand to a file named like an option for programs that act on options
    "uniq *", "sort -S1 *", "sort *.txt", "find *", "git diff *", "sed -n 1p *", "ls | sort *",
    # shlex reads `#` inside a word as a comment; bash runs what follows
    "cat x# ; touch /tmp/pwn", "cat x#;rm y", "ls a#|tee out",
    # the program word must be a bare name: an assignment in front or a path could be anything
    "A=/cat touch x", "X=/usr/bin/grep rm -rf d", "PAGER=/cat git log", "./cat f", "evil/cat f", "/bin/cat f",
    "ls | B=/wc sh -c id", "C:\\x\\cat.exe f",
]
wrong = [c for c in READ_ONLY if not team_gate.bash_readonly(c)]
check("2122: sort, uniq and a quoted `$` in a read-only command no longer stop the step", not wrong, wrong)
wrong = [c for c in OUTSIDE if team_gate.bash_readonly(c)]
check("2122: every command that writes, runs or expands is still an outside action", not wrong, wrong)
check("2122: the gate classifies the issue's commands as free for Bash, still outside for PowerShell",
      all(team_gate.classify_native("Bash", {"command": c}, []) == "free" for c in READ_ONLY[:2])
      and all(team_gate.classify_native("PowerShell", {"command": c}, []) == "outside" for c in READ_ONLY[:2]))
check("2122: sort and uniq themselves are not on the free list (only their reading forms pass)",
      "sort" not in team_gate.BASH_READ and "uniq" not in team_gate.BASH_READ)

# ═════ 7. A planted git repository: git runs commands from any folder that has HEAD, objects/ and refs/ ═════
import shutil as _shutil, subprocess as _subprocess, tempfile as _tempfile
_root = Path(_tempfile.mkdtemp(prefix="javis-gitplant-")).resolve()
try:
    for rel in ("evil/HEAD", "evil/head", "HEAD", "a/b/HEAD"):
        check(f"git repo marker: writing {rel} in a step folder is an outside action",
              team_gate.classify_native("Write", {"file_path": str(_root / rel), "content": "x"}, [str(_root)])
              == "outside")
    check("git repo marker: an ordinary file next to it is still free",
          team_gate.classify_native("Write", {"file_path": str(_root / "evil/config.md"), "content": "x"},
                                    [str(_root)]) == "free")
    if _shutil.which("git"):
        # Everything a step could still write freely: objects/, refs/ and a config with fsmonitor, but no HEAD.
        evil = _root / "evil"
        (evil / "objects").mkdir(parents=True)
        (evil / "refs").mkdir()
        (evil / "config").write_text("[core]\n\trepositoryformatversion = 0\n\tbare = false\n\tworktree = ..\n"
                                     "\tfsmonitor = touch PLANTED; false\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env["GIT_CEILING_DIRECTORIES"] = str(_root)
        _subprocess.run(["git", "status"], cwd=evil, env=env, capture_output=True, timeout=30)
        check("git repo marker: without HEAD git does not take the planted folder as a repository",
              not (evil / "PLANTED").exists() and not (_root / "PLANTED").exists())
        (evil / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        _subprocess.run(["git", "status"], cwd=evil, env=env, capture_output=True, timeout=30)
        check("git repo marker: with HEAD it does (why HEAD is protected)",
              (evil / "PLANTED").exists() or (_root / "PLANTED").exists())
finally:
    _shutil.rmtree(_root, ignore_errors=True)

print()
if fails:
    print(f"FAIL - {len(fails)} check(s)")
    raise SystemExit(1)
print("OK - test_team_approval_shell_0271: all pass")
