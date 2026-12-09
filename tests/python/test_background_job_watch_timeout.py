"""A background job past its watch time can still be stopped, and never reads "still running" once it is gone (issue 2139).

After TRAN_THEO_DOI the watcher marks a job `bo_theo_doi` and stops watching it while the process keeps running (a
dev server never exits by itself). Before the fix `huy` only acted on `run` jobs, so `javis_job op=cancel` answered
"no such running job" for a process that was still alive, and `op=list` kept saying "still running" after the
group had died. Real processes, as in test_tien_trinh_nen.py.

    python tests/run.py background_job_watch_timeout
"""
import os
import sys
import tempfile
import time

from _paths import ROOT, SERVER  # noqa: E402,F401

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-ttn-timeout-")
import subprocess  # noqa: E402

import tien_trinh_nen as T  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


if os.name == "nt":
    print("SKIP: Windows has no process groups, every function is a no-op.")
    sys.exit(0)

WD = tempfile.mkdtemp(prefix="javis-ttn-timeout-wd-")


def engine_leaves(cmd: str) -> int:
    """A fake CLI engine: own session, starts `cmd` in the background, exits."""
    p = subprocess.Popen(["sh", "-c", "(" + cmd + ") &\nexit 0"], cwd=WD, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    p.wait()
    return p.pid


def adopt(tag: str, chat: str, cmd: str) -> dict:
    T.ghi_nhom(tag, engine_leaves(cmd))
    ds = T.nhan_nuoi_theo_tag(tag, WD, chat)
    return ds[0] if ds else {}


def time_out(v: dict) -> list:
    return T.kiem_mot_luot(now=float(v["bat_dau"]) + T.TRAN_THEO_DOI + 1)


def wait_dead(pgid: int, secs: float = 3.0) -> bool:
    end = time.time() + secs
    while time.time() < end:
        if not T.nhom_con_song(pgid):
            return True
        time.sleep(0.1)
    return False


# ---- 1. Past the watch time, the job can still be stopped and the stop is reported ----
v = adopt("chat:svc:1", "web:svc", "sleep 60")
check("the left-behind process is adopted", bool(v), v)
out = time_out(v)
check("past the watch time the job is unwatched once", len(out) == 1 and out[0]["trang_thai"] == "bo_theo_doi", out)
check("the group is still alive", T.nhom_con_song(v["pgid"]))
stopped = T.huy(v["id"])
check("stop still works on a job past its watch time", bool(stopped), stopped)
check("the group is really stopped", wait_dead(v["pgid"]))
out = T.kiem_mot_luot()
check("the stop is reported once as cancelled", len(out) == 1 and out[0]["trang_thai"] == "huy", out)
check("nothing is left running", T.dang_chay("web:svc") == [])

# ---- 2. A group gone after the watch time no longer reads as still running ----
v = adopt("chat:gone:1", "web:gone", "sleep 60")
time_out(v)
os.killpg(v["pgid"], 9)
check("group killed outside Javis", wait_dead(v["pgid"]))
st = {j["id"]: j["trang_thai"] for j in T.gan_day("web:gone")}
check("the recent list marks it gone, not still running", st.get(v["id"]) == "gone", st)
check("stopping a gone job answers None", T.huy(v["id"]) is None)

# ---- 3. A live pgid that is not the watched group any more is never stopped ----
v = adopt("chat:reuse:1", "web:reuse", "sleep 60")
time_out(v)
T._VIEC[v["id"]]["ids"] = ["1:0"]        # stands for a pgid reused by an unrelated group
check("a group that is not ours is not stopped", T.huy(v["id"]) is None)
check("that group keeps running", T.nhom_con_song(v["pgid"]))
os.killpg(v["pgid"], 9)

# ---- 3b. Without /proc (macOS) the fingerprint has no start time, so a reused pgid's leader would match: never stop ----
v = adopt("chat:mac:1", "web:mac", "sleep 60")
time_out(v)
_real_members = T._thanh_vien
T._thanh_vien = lambda pgid: [dict(m, start="") for m in _real_members(pgid)]   # what the ps fallback returns
T._VIEC[v["id"]]["ids"] = T._member_ids(T._thanh_vien(v["pgid"]))
try:
    check("a pid-only fingerprint is not enough to stop", T.huy(v["id"]) is None and T.nhom_con_song(v["pgid"]))
finally:
    T._thanh_vien = _real_members
os.killpg(v["pgid"], 9)
wait_dead(v["pgid"])

# ---- 4. A job unwatched before the fingerprint existed: never stopped blindly, never called gone while alive ----
v = adopt("chat:old:1", "web:old", "sleep 60")
time_out(v)
T._VIEC[v["id"]].pop("ids", None)
check("an old record without a fingerprint is not stopped", T.huy(v["id"]) is None and T.nhom_con_song(v["pgid"]))
st = {j["id"]: j["trang_thai"] for j in T.gan_day("web:old")}
check("an old record whose group lives is not called gone", st.get(v["id"]) == "bo_theo_doi", st)
os.killpg(v["pgid"], 9)
wait_dead(v["pgid"])
st = {j["id"]: j["trang_thai"] for j in T.gan_day("web:old")}
check("an old record whose group died is called gone", st.get(v["id"]) == "gone", st)

if fails:
    raise SystemExit(f"\nFAIL - test_background_job_watch_timeout: {len(fails)} failed")
print("\nOK - test_background_job_watch_timeout: all pass")
