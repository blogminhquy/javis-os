#!/usr/bin/env python
"""Updater tách rời của Javis cho bản GIT checkout (Windows + systemd + launchd + nohup).
Server spawn DETACHED:

    python updater.py --old-sha <sha> --old-version <v> --target <v> --port <p> --server-pid <pid>

Chuỗi: stop server -> fetch/merge bản phát hành (stash nếu cây bẩn) -> pip -> start -> health.
/health không lên → git reset --hard <old-sha> -> pip -> start (rollback tự động).
4 chế độ restart (service_mode): windows (bat/vbs), systemd (systemctl), launchd (Mac có
job KeepAlive: KHÔNG kill PID mà `launchctl kickstart -k` - xem has_launchd_job), nohup
(Mac không launchd hoặc Linux không systemd: kill PID rồi tự chạy lại uvicorn nền).
Chỉ dùng stdlib (chạy được cả khi bản mới hỏng dependency)."""
import argparse
import datetime
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
import update_state as us  # noqa: E402
import update_merge  # noqa: E402
import winproc  # noqa: E402

# Updater được server spawn DETACHED, tức nó chạy KHÔNG CÓ console. Trên Windows, một tiến trình
# không console mà gọi chương trình console (git, pip, systemctl...) thì hệ điều hành tự cấp cho
# đứa con một cửa sổ mới - người dùng thấy màn hình nháy đen liên tục suốt lượt cập nhật. Nên
# mọi lời gọi dưới đây đều truyền cờ này. Hai chỗ CỐ Ý không truyền là lúc khởi động lại Javis,
# vì tiến trình đó phải sống lâu hơn updater.
_CAM = winproc.no_window()


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _chu(vi, en):
    """Câu hiện trên màn hình cập nhật, theo ngôn ngữ giao diện của máy (`locale.ui_lang`).

    Nạp `localefmt` LƯỜI và nuốt mọi lỗi: updater phải chạy được cả khi cây mã đang dở dang giữa
    hai bản, nên hỏng ở đây thì rơi về tiếng Việt chứ không được làm gãy lượt cập nhật."""
    try:
        import localefmt
        return localefmt.chu(vi, en)
    except Exception:
        return vi


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        with open(us.STATE_DIR / "update.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def run(cmd):
    log("$ " + " ".join(cmd))
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                       creationflags=_CAM)
    if r.returncode != 0:
        log(f"  (rc={r.returncode}) " + (r.stderr or r.stdout or "").strip()[:500])
    return r


def venv_python():
    p = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(p) if p.exists() else sys.executable


def has_systemd():
    unit = f"{systemd_service_name()}.service"
    try:
        r = subprocess.run(["systemctl", "list-unit-files"], capture_output=True, text=True,
                           creationflags=_CAM)
        return r.returncode == 0 and re.search(
            rf"^{re.escape(unit)}\s", r.stdout or "", re.MULTILINE) is not None
    except Exception:
        return False


def systemd_service_name(env_name=None, cgroup=None):
    """Resolve this installation's unit, including instances installed under a custom name."""
    name = os.getenv("JAVIS_NAME", "") if env_name is None else env_name
    if name and re.fullmatch(r"[A-Za-z0-9._-]+", name):
        return name
    if cgroup is None:
        try:
            cgroup = Path("/proc/self/cgroup").read_text(encoding="utf-8")
        except OSError:
            cgroup = ""
    match = re.search(r"(?:^|/)([A-Za-z0-9._-]+)\.service(?:/|$)", cgroup or "", re.MULTILINE)
    return match.group(1) if match else "javis"


LAUNCHD_LABEL = os.getenv("JAVIS_LAUNCHD_LABEL", "com.javis.os")


def _launchd_target():
    return f"gui/{os.getuid()}/{LAUNCHD_LABEL}"


def has_launchd_job():
    """Mac chạy Javis dưới launchd (job KeepAlive) thì restart PHẢI qua launchd.

    Bài học 14/08/2026: updater kill PID server -> launchd KeepAlive respawn ngay tức thì,
    trong khi updater cũng Popen một bản uvicorn của riêng nó -> hai tiến trình giành cổng
    7777, javis.log đầy "[Errno 48] address already in use". Nhãn job đổi được qua env
    JAVIS_LAUNCHD_LABEL (mặc định com.javis.os)."""
    if sys.platform != "darwin":
        return False
    try:
        r = subprocess.run(["launchctl", "print", _launchd_target()],
                           capture_output=True, text=True, creationflags=_CAM)
        if r.returncode == 0:
            return True
    except Exception:
        pass
    # 2026-11-19: `launchctl print` can fail when the updater runs outside the login session (started from a
    # remote shell, for one). The updater then fell back to nohup and started a uvicorn launchd did not know about;
    # that copy held port 7777 for 8 days while launchd's KeepAlive copy failed to bind every 10 s. Our own plist
    # on disk is enough to know launchd owns this install.
    return launchd_plist_path() is not None


def launchd_plist_path(home=None):
    """This install's LaunchAgent plist, or None when there is none or it points at another checkout."""
    p = Path(home or Path.home()) / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    return p if str(ROOT / "server") in text else None


def service_mode(osname=None, systemd=None, launchd=None):
    """windows | systemd | launchd | nohup - cách stop/start server theo nền tảng. Mac không
    có launchd job (và Linux không systemd) chạy kiểu nohup: kill PID + tự chạy lại uvicorn."""
    osname = osname or os.name
    if osname == "nt":
        return "windows"
    if launchd is None:
        launchd = has_launchd_job()
    if launchd:
        return "launchd"
    if systemd is None:
        systemd = has_systemd()
    return "systemd" if systemd else "nohup"


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _kill_pid(pid, timeout_s=15):
    import signal
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if not _pid_alive(pid):
            return
        time.sleep(0.5)
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


def _pids_on_port(port):
    """PID đang giữ cổng (lsof có sẵn trên Mac lẫn đa số Linux). Fallback khi thiếu --server-pid.

    Only the LISTENING process: plain `lsof -ti tcp:<port>` also lists every client connected to the port
    (cloudflared, the browser), and stopping those is not stopping the server."""
    try:
        r = subprocess.run(["lsof", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True, text=True,
                           creationflags=_CAM)
        return [int(x) for x in (r.stdout or "").split() if x.strip().isdigit()]
    except Exception:
        return []


def _unit_property(service_name, prop):
    """One property of the systemd unit (`systemctl show` needs no privileges), "" when unknown."""
    try:
        r = subprocess.run(["systemctl", "show", "-p", prop, "--value", f"{service_name}.service"],
                           capture_output=True, text=True, creationflags=_CAM, timeout=15)
        return (r.stdout or "").strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def _unit_main_pid(service_name):
    v = _unit_property(service_name, "MainPID")
    return int(v) if v.isdigit() else 0


def stop_server(mode, server_pid=0, port=""):
    if mode == "systemd-signal":
        # No right to stop a system unit as a normal user: the old server keeps serving while the release is merged
        # and installed; start_server swaps it by signal and systemd's Restart= brings up the new code.
        log("Không có quyền dừng service hệ thống: server cũ chạy tiếp tới bước khởi động lại.")
    elif mode == "windows":
        run(["cmd", "/c", str(ROOT / "stop-javis.bat")])
    elif mode == "systemd":
        subprocess.run(["systemctl", "stop", systemd_service_name()], capture_output=True, text=True,
                       creationflags=_CAM)
    elif mode == "launchd":
        # CỐ Ý không dừng gì: kill lúc này thì KeepAlive respawn ngay và bản respawn đó sẽ
        # giành cổng với bản mình bật sau. Server cũ cứ phục vụ tiếp trong lúc pull + pip
        # (git không đụng tiến trình đang chạy); cú đổi ca duy nhất là kickstart -k ở bước start.
        log(f"launchd đang giữ job {_launchd_target()} → bỏ qua bước dừng, "
            "đổi ca bằng launchctl kickstart -k ở bước khởi động.")
    else:  # nohup: kill đúng PID server (mình là session riêng nên không chết theo)
        pids = [server_pid] if server_pid else []
        pids += [p for p in _pids_on_port(port) if p not in pids and p != os.getpid()]
        if not pids:
            log("Không tìm thấy tiến trình server để dừng (có thể đã tắt).")
        for p in pids:
            log(f"Dừng PID {p}…")
            _kill_pid(p)


def start_server(mode, port=""):
    if mode == "systemd-signal":
        # Same user as the service, so a signal needs no privileges. Wait until the old process is gone, or
        # poll_health would answer from it; then systemd restarts the unit (Restart=, RestartSec=) on the new code.
        name = systemd_service_name()
        pids = [p for p in [_unit_main_pid(name)] if p] or [p for p in _pids_on_port(port) if p != os.getpid()]
        if not pids:
            log(f"{name}.service không có tiến trình đang chạy, chờ systemd tự bật lại.")
        for p in pids:
            log(f"Khởi động lại {name}.service bằng tín hiệu (PID {p})…")
            _kill_pid(p, 30)
    elif mode == "windows":
        subprocess.Popen(["wscript.exe", "//nologo", str(ROOT / "start-javis.vbs")],
                         cwd=str(ROOT), creationflags=0x00000008)  # DETACHED_PROCESS
    elif mode == "systemd":
        subprocess.run(["systemctl", "start", systemd_service_name()], capture_output=True, text=True,
                       creationflags=_CAM)
    elif mode == "launchd":
        # kickstart -k: launchd tự hạ bản đang chạy rồi bật bản mới - MỘT người điều phối,
        # không còn cửa cho hai tiến trình cùng bind cổng.
        if run(["launchctl", "kickstart", "-k", _launchd_target()]).returncode == 0:
            return
        # The job is not loaded in this session (or launchctl cannot reach it): load our plist, then try again.
        plist = launchd_plist_path()
        if plist is not None:
            run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)])
            if run(["launchctl", "kickstart", "-k", _launchd_target()]).returncode == 0:
                return
        # Still nothing: stop the running copy and let KeepAlive bring the new code up. Do not start a uvicorn of our
        # own while launchd may still do it, a copy outside launchd is exactly what held the port on 2026-11-19.
        pids = [p for p in _pids_on_port(port or "7777") if p != os.getpid()]
        log(_chu("launchctl không đổi ca được: dừng bản đang chạy để launchd KeepAlive tự bật lại.",
                 "launchctl could not swap the server: stopping the running copy so launchd KeepAlive restarts it.")
            if pids else _chu("launchctl không đổi ca được và không có bản nào đang chạy.",
                              "launchctl could not swap the server and no copy is running."))
        for p in pids:
            _kill_pid(p)
        # Last resort: if launchd does not bring a server up (the plist is left over from an old install, or the
        # agent was switched off), Javis must not stay down until someone opens it by hand. A copy outside launchd
        # is still better than none, and port_guard hands the port back to launchd once its own copy starts.
        if not _wait_for_listener(port or "7777", LAUNCHD_RESPAWN_WAIT_S):
            log(_chu("launchd không bật lại Javis: khởi động trực tiếp để Javis không nằm chết.",
                     "launchd did not bring Javis back: starting it directly so it does not stay down."))
            _start_nohup(port)
    else:  # nohup: chạy lại uvicorn nền y như install.sh (fallback không systemd)
        _start_nohup(port)


# How long the launchd path waits for KeepAlive to bring a server up before starting one itself.
LAUNCHD_RESPAWN_WAIT_S = 45


def _wait_for_listener(port, timeout_s):
    """True once some process listens on `port` again, False after `timeout_s` seconds of nothing."""
    deadline = time.monotonic() + max(0.0, float(timeout_s))
    while True:
        if [p for p in _pids_on_port(port) if p != os.getpid()]:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(1)


def _start_nohup(port=""):
    """Start uvicorn in the background exactly as install.sh does (the fallback with no service manager)."""
    host = os.getenv("JAVIS_HOST", "127.0.0.1")
    logf = open(us.STATE_DIR / "javis.log", "a", encoding="utf-8")
    subprocess.Popen(   # noqa: JAVIS_CONSOLE - server mới phải sống lâu hơn updater
        [venv_python(), "-m", "uvicorn", "main:app", "--host", host, "--port", str(port or "7777")],
        cwd=str(ROOT / "server"), stdout=logf, stderr=subprocess.STDOUT,
        start_new_session=True,
        env={**os.environ, "JAVIS_STATE_DIR": os.getenv("JAVIS_STATE_DIR", str(us.STATE_DIR))})


def git_dirty():
    r = run(["git", "status", "--porcelain", "--untracked-files=no"])
    return bool((r.stdout or "").strip())


def _stash_head():
    r = run(["git", "rev-parse", "--verify", "-q", "refs/stash"])
    return (r.stdout or "").strip() if r.returncode == 0 else ""


def stash_local_changes():
    """Return (stash commit, error), retaining a recoverable backup on failure."""
    status = run(["git", "status", "--porcelain", "--untracked-files=no"])
    if status.returncode != 0:
        return "", _chu("Không kiểm tra được các sửa đổi cục bộ; dừng cập nhật để tránh mất dữ liệu.",
                         "Could not check local changes; update stopped to avoid losing data.")
    if not (status.stdout or "").strip():
        return "", ""
    previous = _stash_head()
    saved = run(["git", "stash", "push", "-m", "javis-auto-update"])
    current = _stash_head()
    if saved.returncode != 0 or not current or current == previous:
        return "", _chu("Không cất được sửa đổi cục bộ; dừng cập nhật. Kiểm tra git stash list "
                        "và update.log trước khi thử lại.",
                        "Could not stash local changes; update stopped. Check git stash list "
                        "and update.log before trying again.")
    return current, ""


def restore_local_changes(stash_oid):
    """Apply our exact backup. On conflict, clean the index but keep the backup."""
    restored = run(["git", "stash", "apply", "--index", stash_oid])
    if restored.returncode == 0:
        return True, ""
    cleaned = run(["git", "reset", "--hard", "HEAD"])
    detail = (restored.stderr or restored.stdout
              or _chu("Xung đột khi khôi phục.", "Conflict while restoring.")).strip()[:500]
    if cleaned.returncode != 0:
        detail += _chu(" Không dọn được xung đột; cần kiểm tra cây git bằng tay.",
                       " Could not clean up the conflict; check the git tree by hand.")
    return False, detail


# Runtime state the server writes into STATE_DIR (server/ by default) but that older releases tracked in git (#2090).
# Releases kept committing new copies, so the stash of a running install conflicted with the release on every update.
# Only these exact paths are handled; a conflict on any other file keeps the stash behaviour above.
RUNTIME_STATE_FILES = (
    "server/engine_down_notified.json",
    "server/mcp-stdio-pids.json",
    "server/push_policy.json",
)


def set_aside_runtime_state():
    """Keep this machine's copy of each tracked runtime state file out of the stash and the merge.

    Return {path: bytes} for each listed file that is tracked in HEAD and changed locally, after putting the HEAD copy
    back on disk. put_back_runtime_state writes the saved bytes back once the merge or rollback is done."""
    saved = {}
    for rel in RUNTIME_STATE_FILES:
        path = ROOT / rel
        if path.is_symlink() or not path.is_file():
            continue
        if run(["git", "cat-file", "-e", f"HEAD:{rel}"]).returncode != 0:
            continue   # not tracked: the stash and the merge leave it alone already
        if run(["git", "diff", "--quiet", "HEAD", "--", rel]).returncode != 1:
            continue   # same as HEAD (or git could not tell): nothing of this machine's to keep
        try:
            data = path.read_bytes()
        except OSError:
            continue
        saved[rel] = data
        if run(["git", "checkout", "HEAD", "--", rel]).returncode != 0:
            log(f"Could not set {rel} aside; it goes into the stash as before.")
            _write_runtime_file(rel, data)
            saved.pop(rel)
    return saved


def _write_runtime_file(rel, data):
    path = ROOT / rel
    try:
        path.parent.mkdir(parents=True, exist_ok=True)   # git drops a folder the merge left empty
        path.write_bytes(data)
        return True
    except OSError as e:
        log(f"Could not write {rel} back: {e}")
        return False


def put_back_runtime_state(saved):
    """Write the bytes set_aside_runtime_state kept back to disk, whether the file is still tracked or not."""
    for rel, data in (saved or {}).items():
        if (run(["git", "ls-files", "-u", "--", rel]).stdout or "").strip():
            log(f"{rel} is in a git conflict; not overwritten.")
            continue
        _write_runtime_file(rel, data)


def drop_update_stash(stash_oid, restored):
    """Delete only a successfully applied backup, if it is still the top stash."""
    if not restored or _stash_head() != stash_oid:
        return False
    return run(["git", "stash", "drop", "stash@{0}"]).returncode == 0


def release_source():
    """The same official release branch that /version checks in main.py.

    git.javisos.com (0.685.0) serves the branch from GitHub, GitLab or the Cloudflare R2 copy, whichever answers, so
    updates keep working when one provider is down or locks the account."""
    return "https://git.javisos.com/javis-os.git", "main"


def _switch_to_rebuilt_history(branch):
    """Move onto a release branch whose history was rebuilt, when nothing local would be lost.

    The release history moved once (0.685.0: from GitHub to git.javisos.com, rebuilt from 0.671.4), so a plain merge
    refuses it as unrelated. When this checkout's tree is exactly the tree of one commit in the new history, the
    checkout holds no local commit the release lacks, and switching the branch to the release loses nothing. The old
    commits stay in the reflog, so the automatic rollback still finds them. Return the git result, or None when the
    trees do not match (local commits, or a release older than the new history) and the merge error stands.
    """
    tree = run(["git", "rev-parse", "HEAD^{tree}"])
    trees = run(["git", "log", "--format=%T", "FETCH_HEAD"])
    if not branch or tree.returncode != 0 or trees.returncode != 0:
        return None
    if (tree.stdout or "").strip() not in (trees.stdout or "").split():
        return None
    # checkout (not reset --hard): it refuses to overwrite an untracked file the release adds.
    return run(["git", "checkout", "-B", branch, "FETCH_HEAD"])


def _clean_tracked_tree():
    status = run(["git", "status", "--porcelain", "--untracked-files=no"])
    return status.returncode == 0 and not (status.stdout or "").strip()


# Files _move_blockers_and_retry moved out of a merge that then went through. A rollback to the old commit removes the
# release's copies again, so these go back to where they were (see main()).
_MOVED_ASIDE = []


def _backup_dir():
    return us.STATE_DIR / "update-backup" / datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")


def _move_blockers_and_retry(merged):
    """An untracked file sits where the release adds one (an old local draft of a feature the release now ships):
    move it under update-backup/ and merge again. Returns (git result, [(original, backup)])."""
    text = (merged.stderr or "") + "\n" + (merged.stdout or "")
    paths = update_merge.untracked_blockers(text)
    if not paths or run(["git", "rev-parse", "--verify", "-q", "MERGE_HEAD"]).returncode == 0:
        return merged, []
    where = _backup_dir()
    moved = update_merge.move_aside(ROOT, paths, where, flags=_CAM)
    if not moved:
        return merged, []
    log(f"Moved {len(moved)} local file(s) the release adds to {where}: " + ", ".join(paths[:10]))
    return run(["git", "merge", "--no-edit", "FETCH_HEAD"]), moved


def _settle_merge(merged):
    """Resolve the conflicts that need no judgement (update_merge.py). Returns a success result when every conflict
    was settled and the merge committed, else the original failure for the abort below."""
    settled, left = update_merge.settle_conflicts(ROOT, python=venv_python(), flags=_CAM, log=log)
    if left:
        log("Conflicts that need a person: " + ", ".join(left[:10]))
        return merged
    log("Settled the merge conflicts by themselves: " + ", ".join(settled))
    return subprocess.CompletedProcess(merged.args, 0, (merged.stdout or "") + "\nSettled: " + ", ".join(settled),
                                       "")


def merge_release():
    """Fetch and merge the release while preserving local commits.

    Return (git result, safe worktree). A failed merge is aborted before the caller
    reapplies its stash. If abort fails, leave the backup untouched for manual recovery.
    """
    remote, branch = release_source()
    before = _head_hien_tai()
    if not before or remote.startswith("-") or branch.startswith("-"):
        error = _chu("Không xác định được HEAD hoặc nguồn phát hành hợp lệ.",
                     "Could not determine HEAD or a valid release source.")
        return subprocess.CompletedProcess(["git", "fetch"], 1, "", error), True
    current_branch = run(["git", "symbolic-ref", "-q", "--short", "HEAD"])
    if current_branch.returncode != 0:
        error = _chu("detached HEAD: hãy chọn một nhánh trước khi cập nhật.",
                     "detached HEAD: check out a branch before updating.")
        return subprocess.CompletedProcess(["git", "merge"], 1, "", error), True
    if not _clean_tracked_tree():
        error = _chu("Cây git chưa sạch sau khi cất sửa đổi; dừng cập nhật để giữ dữ liệu.",
                     "The git tree is not clean after stashing changes; update stopped to keep your data.")
        return subprocess.CompletedProcess(["git", "merge"], 1, "", error), False
    fetched = run(["git", "fetch", remote, branch])
    if fetched.returncode != 0:
        return fetched, True
    merged = run(["git", "merge", "--no-edit", "FETCH_HEAD"])
    moved = []
    if merged.returncode != 0:
        merged, moved = _move_blockers_and_retry(merged)
    if merged.returncode != 0 and "unrelated histories" in ((merged.stderr or "") + (merged.stdout or "")).lower():
        switched = _switch_to_rebuilt_history((current_branch.stdout or "").strip())
        if switched is not None:
            if switched.returncode != 0:
                return switched, _head_hien_tai() == before and _clean_tracked_tree()
            merged = switched
    if merged.returncode != 0 and run(["git", "rev-parse", "--verify", "-q", "MERGE_HEAD"]).returncode == 0:
        merged = _settle_merge(merged)
    if merged.returncode == 0:
        _MOVED_ASIDE[:] = moved
        if _clean_tracked_tree():
            return merged, True
        error = _chu("Đã hợp nhất nhưng cây git còn sửa đổi ngoài dự kiến; dừng cập nhật.",
                         "Merged, but the git tree has unexpected changes; update stopped.")
        return subprocess.CompletedProcess(merged.args, 1, merged.stdout, error), False
    in_merge = run(["git", "rev-parse", "--verify", "-q", "MERGE_HEAD"]).returncode == 0
    if in_merge:
        aborted = run(["git", "merge", "--abort"])
        update_merge.put_back(moved)   # after the abort, which removes what the release had added
        return merged, (aborted.returncode == 0 and _head_hien_tai() == before
                        and _clean_tracked_tree())
    update_merge.put_back(moved)
    return merged, _head_hien_tai() == before and _clean_tracked_tree()


def chan_doan_pull(pull_out: str) -> str:
    """Explain a healthy server whose VERSION did not advance after release merge."""
    out = (pull_out or "").strip()
    remote, branch = release_source()
    if "up to date" in out.lower() or "up-to-date" in out.lower():
        return _chu(f"Nguồn phát hành {remote}/{branch} chưa có phiên bản mới hơn. Nếu chạy bằng "
                    "Docker hoặc bản đóng gói, hãy cập nhật image thay vì nút này.",
                    f"The release source {remote}/{branch} has no newer version yet. If you run "
                    "Docker or a packaged build, update the image instead of using this button.")
    return _chu(f"Đã hợp nhất {remote}/{branch} nhưng VERSION không tăng như dự kiến. "
                "Kiểm tra phiên bản trên nhánh phát hành và update.log.",
                f"Merged {remote}/{branch} but VERSION did not go up as expected. "
                "Check the version on the release branch and update.log.")


def chan_doan_pull_hong(loi: str, nhanh: str = "", theo_doi: str = "",
                        merge_aborted: bool = True) -> str:
    """Translate fetch/merge failures without advising users to discard commits."""
    out = (loi or "").strip()
    thap = out.lower()
    remote, branch = release_source()

    if "conflict" in thap or "automatic merge failed" in thap:
        files = list(dict.fromkeys(re.findall(r"Merge conflict in (\S+)", out, re.IGNORECASE)))
        names = (": " + ", ".join(files[:5])
                 + (_chu(f" và {len(files) - 5} file khác", f" and {len(files) - 5} other files")
                    if len(files) > 5 else "")) if files else ""
        if not merge_aborted:
            return _chu("Bản phát hành xung đột với code sửa riêng" + names
                        + ". Chưa hủy được lần hợp nhất; kiểm tra git status và giữ nguyên "
                          "git stash trước khi sửa bằng tay.",
                        "The release conflicts with your own code changes" + names
                        + ". The merge could not be aborted; check git status and keep "
                          "the git stash before fixing it by hand.")
        return _chu("Bản phát hành xung đột với code sửa riêng" + names
                    + f". Updater đã hủy lần hợp nhất; commit riêng giữ nguyên. Cần gộp tay: "
                      f"git fetch {remote} {branch} && git merge FETCH_HEAD, sửa xung đột rồi commit.",
                    "The release conflicts with your own code changes" + names
                    + f". The updater aborted the merge; your commits are kept. Merge by hand: "
                      f"git fetch {remote} {branch} && git merge FETCH_HEAD, fix the conflicts, then commit.")
    if "not possible to fast-forward" in thap or "diverging" in thap or "diverged" in thap:
        return _chu("Lịch sử nhánh phát hành và nhánh hiện tại khác nhau, Git chưa hợp nhất được. "
                    "Các commit riêng vẫn ở nhánh hiện tại; xem update.log để xử lý bằng tay.",
                    "The release branch history and the current branch have diverged, so Git could not "
                    "merge. Your commits are still on the current branch; see update.log to fix it by hand.")
    if "unrelated histories" in thap:
        return _chu("Nhánh phát hành đã chuyển sang lịch sử git mới (git.javisos.com) và máy này có commit riêng "
                    "hoặc đang ở bản cũ hơn 0.671.4, nên updater không tự chuyển. Commit riêng giữ nguyên. Chuyển "
                    f"bằng tay: git fetch {remote} {branch}, rồi git rebase --onto FETCH_HEAD <commit gốc> nếu có "
                    "commit riêng, hoặc git checkout -B main FETCH_HEAD nếu không có.",
                    "The release branch moved to a new git history (git.javisos.com) and this machine has its own "
                    "commits or runs a release older than 0.671.4, so the updater does not switch by itself. Your "
                    f"commits are kept. Switch by hand: git fetch {remote} {branch}, then git rebase --onto FETCH_HEAD "
                    "<base commit> if you have your own commits, or git checkout -B main FETCH_HEAD if not.")
    if "you are not currently on a branch" in thap or nhanh == "HEAD":
        return _chu("Máy đang ở trạng thái detached HEAD; hãy chọn một nhánh trước khi cập nhật.",
                    "This machine is on a detached HEAD; check out a branch before updating.")
    if "authentication" in thap or "permission denied" in thap or "403" in thap:
        return _chu("Nguồn phát hành từ chối quyền truy cập. Kiểm tra lại thông tin đăng nhập git của máy.",
                    "The release source denied access. Check this machine's git credentials.")
    if ("could not resolve host" in thap or "unable to access" in thap
            or "connection" in thap or "timed out" in thap):
        return _chu("Không nối được tới nguồn phát hành. Kiểm tra mạng rồi bấm cập nhật lại.",
                    "Could not reach the release source. Check the network, then press update again.")
    if "local changes" in thap or "would be overwritten" in thap:
        return _chu("Có file cục bộ chặn bản phát hành. Kiểm tra git status, cất hoặc đổi tên "
                    "file đó rồi cập nhật lại; bản sao sửa đổi đã cất vẫn ở git stash.",
                    "A local file is blocking the release. Check git status, stash or rename "
                    "that file, then update again; the stashed copy of your changes is still in git stash.")
    return ""


def pip_install():
    """Cài thư viện. Mã lỗi TRẢ VỀ CHO NƠI GỌI KIỂM - trước đây không ai kiểm.

    pip hỏng (mất mạng giữa chừng, một gói bị gỡ khỏi PyPI, xung đột phiên bản giữa hai bản
    Javis) là một trong hai đường dẫn thẳng tới cảnh "cập nhật xong máy chết hẳn": server mới
    thiếu thư viện nên không lên, rồi đường lùi cũng chạy pip và cũng hỏng y hệt. Nuốt mã lỗi
    thì cả hai lần đều im lặng, và người dùng chỉ nhận được một câu chung chung."""
    # --prefer-binary: a package that drops its wheel for this machine (cryptography has none for 32-bit or ARM64
    # Windows since 49 and 47) resolves to its newest release that still has one, instead of a source build that a
    # PC without compilers cannot finish (customer report, 30/11/2026).
    r = run([venv_python(), "-m", "pip", "install", "-r", "requirements.txt", "-q", "--prefer-binary"])
    if r.returncode != 0:
        log(f"pip LỖI (rc={r.returncode}). Server sắp tới nhiều khả năng KHÔNG lên được.")
    return r


def _head_hien_tai() -> str:
    return (run(["git", "rev-parse", "HEAD"]).stdout or "").strip()


def read_current_version():
    try:
        return (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except Exception:
        return "0.0.0"


def poll_health(port, timeout_s=90):
    url = f"http://127.0.0.1:{port}/health"
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=4) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(3)
    return False


# ─── Why the new version did not start ───
# 27/11/2026: 0.646.0 died at startup on Python 3.15 (a TypeError in accept_guard). The updater rolled back, the old
# server's start rotated or appended its log over the failed one, and the screen said only "the new version failed".
# Nobody could tell why until someone ran the new version by hand. Now the failed start's own output is read BEFORE
# rolling back: its last lines go into update.log and its error line onto the screen.
LOG_TAIL_LINES = 40
_LOG_READ_MAX = 256 * 1024
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _server_log_files():
    """Where the server writes its output: start-javis.vbs, install.sh and javis-autostart.sh use server/javis.log,
    a nohup restart from here uses the state folder's javis.log (often the same file)."""
    out, seen = [], set()
    for p in (ROOT / "server" / "javis.log", us.STATE_DIR / "javis.log"):
        try:
            key = os.path.normcase(str(p.resolve()))
        except OSError:
            key = str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def mark_server_logs():
    """Remember where each server log ends right now, so the next start's lines can be told from older ones."""
    files = {}
    for p in _server_log_files():
        try:
            st = p.stat()
            files[str(p)] = (st.st_size, st.st_ino)
        except OSError:
            files[str(p)] = (0, None)
    return {"files": files, "since": time.time()}


def _read_new_log(mark):
    """Text written to the server logs since `mark`. A file that was rotated or rewritten (start-javis.vbs moves
    javis.log aside and starts a new one) is read from its beginning."""
    parts = []
    for path, (size, ino) in mark.get("files", {}).items():
        try:
            st = os.stat(path)
            start = size if (st.st_ino == ino and st.st_size >= size) else 0
            start = max(start, st.st_size - _LOG_READ_MAX)
            with open(path, "rb") as f:
                f.seek(start)
                text = f.read().decode("utf-8", "replace")
        except OSError:
            continue
        if text.strip():
            parts.append(text)
    return "\n".join(parts)


def _read_journal(since):
    """A systemd service logs to the journal, not to a file."""
    name = systemd_service_name()
    for scope in ([], ["--user"]):
        try:
            r = subprocess.run(["journalctl", *scope, "-u", name, "--since", f"@{int(since)}", "--no-pager",
                                "-o", "cat", "-n", "400"], capture_output=True, text=True, timeout=20,
                               creationflags=_CAM)
        except Exception:  # noqa: BLE001 - no journalctl, no journal: nothing to show
            continue
        if r.returncode == 0 and (r.stdout or "").strip():
            return r.stdout
    return ""


def startup_error(text):
    """The one line that says why a start failed: the exception line of the last traceback, else the last line that
    reports an error (uvicorn's "ERROR: [Errno 98] ..."). Empty when the output says nothing of the sort."""
    lines = [_ANSI.sub("", x).rstrip() for x in (text or "").splitlines()]
    last_tb = max((i for i, x in enumerate(lines) if "Traceback (most recent call last)" in x), default=-1)
    if last_tb >= 0:
        for x in lines[last_tb + 1:]:
            body = re.sub(r"^(ERROR|CRITICAL):\s*", "", x)
            if body and not body[0].isspace() and not body.startswith("Traceback"):
                if re.match(r"[A-Za-z_][\w.]*(:|$)", body):
                    return body.strip()[:300]
    for x in reversed(lines):
        if re.search(r"\b(ERROR|CRITICAL|Error|Exception)\b", x) and x.strip():
            return x.strip()[:300]
    return ""


def record_startup_failure(mode, mark):
    """Save the failed start's output to update.log and return its error line (empty when nothing was found)."""
    text = _read_new_log(mark)
    if mode in ("systemd", "systemd-signal"):
        text = "\n".join(t for t in (text, _read_journal(mark.get("since", time.time()))) if t.strip())
    tail = [x.rstrip() for x in text.splitlines() if x.strip()][-LOG_TAIL_LINES:]
    if not tail:
        log(_chu("Bản mới không ghi gì ra log lúc khởi động.", "The new version wrote nothing to its log while starting."))
        return ""
    log(_chu(f"Log của bản mới lúc khởi động ({len(tail)} dòng cuối):",
             f"The new version's log while starting (last {len(tail)} lines):"))
    for x in tail:
        log("  | " + _ANSI.sub("", x)[:500])
    cause = startup_error(text)
    if cause:
        log(_chu("Lỗi khởi động: ", "Startup error: ") + cause)
    return cause


def _systemd_worker_command(a, service_name, user=False):
    """`user=True`: a unit of the user's own systemd manager, for a service running as a normal user, who may not
    create system units ("Interactive authentication required"). It lives outside the service's cgroup all the same."""
    unit = f"javis-update-{os.getpid()}"
    command = ["systemd-run", "--user"] if user else ["systemd-run"]
    command += ["--quiet", "--collect", f"--unit={unit}", "--property=Type=exec"]
    if not user:
        command += [f"--property=User={os.getuid()}", f"--property=Group={os.getgid()}"]
    command += [
        f"--working-directory={ROOT}",
        f"--setenv=JAVIS_NAME={service_name}",
        f"--setenv=JAVIS_PORT={a.port}",
        f"--setenv=JAVIS_STATE_DIR={us.STATE_DIR}",
        f"--setenv=JAVIS_HOST={os.getenv('JAVIS_HOST', '127.0.0.1')}",
        f"--setenv=HOME={os.getenv('HOME', str(Path.home()))}",
        f"--setenv=PATH={os.getenv('PATH', '')}",
        sys.executable, str(Path(__file__).resolve()),
        "--old-sha", a.old_sha, "--old-version", a.old_version,
        "--target", a.target, "--port", str(a.port),
        "--server-pid", str(a.server_pid), "--systemd-worker",
    ]
    if user:
        command.append("--restart-by-signal")
    return command


def _user_bus_env():
    """Environment for `systemd-run --user` from inside a system service, which has no session variables."""
    env = dict(os.environ)
    runtime = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    if Path(runtime).is_dir():
        env["XDG_RUNTIME_DIR"] = runtime
        if not env.get("DBUS_SESSION_BUS_ADDRESS") and Path(runtime, "bus").exists():
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime}/bus"
    return env


def _run_worker(command, env=None):
    """(ok, error text) of one systemd-run attempt."""
    try:
        result = subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True,
                                creationflags=_CAM, timeout=30, env=env)
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    return result.returncode == 0, (result.stderr or result.stdout or "").strip()


def _launch_systemd_worker(a):
    """Move the updater out of Javis's cgroup before stopping the systemd service."""
    service_name = systemd_service_name()
    command = _systemd_worker_command(a, service_name)
    log(f"Tách updater khỏi {service_name}.service bằng systemd-run…")
    ok, error = _run_worker(command)
    if ok:
        return True
    log(f"  systemd-run: {error[:400]}")
    # A service running as a normal user (User= in the unit) may neither create system units nor stop its own
    # service. Its own user manager can host the worker, which then restarts Javis by signal. Only Restart=always
    # brings the unit back after a SIGTERM: on-failure and friends count SIGTERM as a clean exit and leave it down.
    hint = ""
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        if _unit_property(service_name, "Restart") == "always":
            log("Thử systemd-run --user (service chạy dưới user thường)…")
            user_ok, user_error = _run_worker(_systemd_worker_command(a, service_name, user=True), _user_bus_env())
            if user_ok:
                return True
            log(f"  systemd-run --user: {user_error[:400]}")
            error = f"{error[:300]} | --user: {user_error[:200]}"
        user = os.getenv("USER") or os.getenv("LOGNAME") or str(os.getuid())
        hint = _chu(
            f" Cập nhật tay: cd {ROOT} && git pull --ff-only && .venv/bin/python -m pip install -r requirements.txt "
            f"&& sudo systemctl restart {service_name}. Để nút Cập nhật chạy được: sudo loginctl enable-linger {user}.",
            f" Update by hand: cd {ROOT} && git pull --ff-only && .venv/bin/python -m pip install -r requirements.txt "
            f"&& sudo systemctl restart {service_name}. To make the Update button work: sudo loginctl enable-linger {user}.")
    reason = _chu("Không chạy được updater độc lập; Javis vẫn được giữ nguyên. ",
                  "Could not start an independent updater; Javis has been left running. ")
    if error:
        reason += error[:400]
    reason += hint
    log(reason)
    us.write_state({"phase": "error", "result": "error", "error": reason,
                    "finished_at": _now()})
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old-sha", default="")
    ap.add_argument("--old-version", default="")
    ap.add_argument("--target", default="")
    ap.add_argument("--port", default=os.getenv("JAVIS_PORT", "7777"))
    ap.add_argument("--server-pid", type=int, default=0,
                    help="PID server đang chạy (để chế độ nohup kill đúng tiến trình)")
    ap.add_argument("--systemd-worker", action="store_true",
                    help="Updater đã được tách khỏi cgroup của Javis")
    ap.add_argument("--restart-by-signal", action="store_true",
                    help="Worker under the user's systemd: restart the service by signal, not systemctl")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    if a.dry_run:
        remote, branch = release_source()
        print(f"PLAN: stop -> fetch({remote}/{branch}) + merge(stash nếu bẩn) "
              f"-> pip -> start -> health({a.port}) "
              f"-> rollback(reset {a.old_sha or '?'}) nếu không lên")
        return 0

    mode = service_mode()
    if mode == "systemd" and not a.systemd_worker:
        return 0 if _launch_systemd_worker(a) else 1
    if mode == "systemd" and a.restart_by_signal:
        mode = "systemd-signal"

    target = a.target or None
    us.write_state({"phase": "preparing", "started_at": _now(), "finished_at": None,
                    "result": None, "error": None, "cause": None, "old_sha": a.old_sha,
                    "old_version": a.old_version, "target_version": target, "stashed": False})

    log(f"Chế độ restart: {mode}")

    log("Dừng server cũ…")
    stop_server(mode, a.server_pid, a.port)
    time.sleep(2)

    us.write_state({"phase": "pulling"})
    runtime_saved = set_aside_runtime_state()
    stash_oid, stash_error = stash_local_changes()
    if stash_error:
        log(stash_error)
        put_back_runtime_state(runtime_saved)
        start_server(mode, a.port)
        them = "" if poll_health(a.port, 60) else _chu(" Server cũ chưa lên lại.",
                                                        " The old server has not come back up.")
        us.write_state({"phase": "error", "result": "error", "error": stash_error + them,
                        "finished_at": _now()})
        return 1
    if stash_oid:
        us.write_state({"stashed": True})
    pull, tree_safe = merge_release()
    if pull.returncode != 0:
        git_error = "\n".join(x for x in (pull.stdout, pull.stderr) if x)
        log("Hợp nhất bản phát hành LỖI:\n" + git_error)
        if not tree_safe:
            note = (_chu(f"Không xác nhận được cây Git an toàn. Kiểm tra git status và update.log "
                         f"trước khi khởi động lại; "
                         f"bản sao sửa đổi {stash_oid[:12]} vẫn trong git stash.",
                         f"Could not confirm the Git tree is safe. Check git status and update.log "
                         f"before restarting; "
                         f"the copy of your changes {stash_oid[:12]} is still in git stash.")
                    if stash_oid else
                    _chu("Không xác nhận được cây Git an toàn. Kiểm tra git status và update.log "
                         "trước khi khởi động lại.",
                         "Could not confirm the Git tree is safe. Check git status and update.log "
                         "before restarting."))
            put_back_runtime_state(runtime_saved)
            us.write_state({"phase": "error", "result": "pull_failed", "error": note,
                            "finished_at": _now()})
            return 1
        stash_note = ""
        if stash_oid:
            restored, restore_error = restore_local_changes(stash_oid)
            if restored and drop_update_stash(stash_oid, restored):
                us.write_state({"stashed": False})
            elif restored:
                stash_note = _chu(f" Đã áp lại sửa đổi, nhưng bản sao {stash_oid[:12]} vẫn trong git stash.",
                                  f" Your changes were reapplied, but the copy {stash_oid[:12]} is still in git stash.")
            else:
                stash_note = _chu(f" Chưa khôi phục được sửa đổi; bản sao {stash_oid[:12]} vẫn "
                                  f"trong git stash: {restore_error}",
                                  f" Could not restore your changes; the copy {stash_oid[:12]} is still "
                                  f"in git stash: {restore_error}")
        put_back_runtime_state(runtime_saved)
        # Merge đã hủy hoặc fetch thất bại; xác nhận server cũ thật sự lên lại.
        start_server(mode, a.port)
        them = "" if poll_health(a.port, 60) else _chu(
            " Server cũ CŨNG chưa lên lại - mở Javis bằng tay để chạy tiếp.",
            " The old server has NOT come back up either - start Javis by hand to continue.")
        ly_do = chan_doan_pull_hong(git_error, merge_aborted=tree_safe)
        log("Chẩn đoán: " + (ly_do or "(không nhận ra nguyên nhân quen thuộc)"))
        tho = (git_error or _chu("Không hợp nhất được bản phát hành", "Could not merge the release")).strip()
        us.write_state({"phase": "error", "result": "pull_failed",
                        "error": ((ly_do + _chu(" (chi tiết trong update.log)", " (details in update.log)"))
                                  if ly_do else tho[:400])
                                 + stash_note + them,
                        "finished_at": _now()})
        return 1

    stash_restored = False
    stash_note = ""
    if stash_oid:
        stash_restored, restore_error = restore_local_changes(stash_oid)
        if stash_restored:
            log("Đã áp lại sửa đổi cục bộ; giữ bản sao tới khi bản mới chạy ổn.")
        else:
            stash_note = _chu(f"Sửa đổi cục bộ chưa khôi phục được trên bản mới; bản sao "
                              f"{stash_oid[:12]} vẫn trong git stash: {restore_error}",
                              f"Local changes could not be restored on the new version; the copy "
                              f"{stash_oid[:12]} is still in git stash: {restore_error}")
            log(stash_note)
    put_back_runtime_state(runtime_saved)

    us.write_state({"phase": "installing"})
    log("Cài thư viện…")
    pip_moi = pip_install()

    us.write_state({"phase": "restarting"})
    log("Khởi động bản mới…")
    log_mark = mark_server_logs()
    start_server(mode, a.port)

    us.write_state({"phase": "health_check"})
    log("Kiểm tra sức khoẻ…")
    healthy = poll_health(a.port, 90)
    current = read_current_version()
    outcome = us.update_outcome(healthy, current, a.old_version, target)
    log(f"health={healthy} current={current} → {outcome}")

    if outcome == "success":
        us.record_boot_version(current)
        if stash_oid and stash_restored:
            if drop_update_stash(stash_oid, stash_restored):
                us.write_state({"stashed": False})
            else:
                stash_note = _chu(f"Bản sao sửa đổi {stash_oid[:12]} vẫn trong git stash.",
                                  f"The copy of your changes {stash_oid[:12]} is still in git stash.")
        if stash_note:
            us.write_state({"phase": "done", "result": "error", "error": stash_note,
                            "finished_at": _now()})
            return 1
        us.write_state({"phase": "done", "result": "success", "finished_at": _now()})
        return 0
    if outcome == "version_mismatch":
        if stash_oid and stash_restored:
            if drop_update_stash(stash_oid, stash_restored):
                us.write_state({"stashed": False})
            else:
                stash_note = _chu(f"Bản sao sửa đổi {stash_oid[:12]} vẫn trong git stash.",
                                  f"The copy of your changes {stash_oid[:12]} is still in git stash.")
        ly_do = chan_doan_pull(pull.stdout or "")
        log("Phiên bản không đổi. Chẩn đoán: " + ly_do)
        us.write_state({"phase": "done", "result": "error",
                        "error": _chu(f"Vẫn đang chạy {current}, chưa lên {target}. {ly_do} {stash_note}",
                                      f"Still running {current}, not yet {target}. {ly_do} {stash_note}"),
                        "finished_at": _now()})
        return 1

    # need_rollback
    # Read the failed start's output now: the old version's start below rotates or appends to the same log.
    cause = record_startup_failure(mode, log_mark)
    log("Bản mới KHÔNG lên được → tự lùi về bản cũ…")
    us.write_state({"phase": "rolling_back", "cause": cause or None})
    if not a.old_sha:
        us.write_state({"phase": "error", "result": "rollback_failed",
                        "error": (_chu(f"Bản mới lỗi ({cause}). ", f"The new version failed ({cause}). ") if cause else "")
                                 + _chu("Không có commit cũ để lùi. ", "There is no old commit to roll back to. ")
                                 + (_chu(f"Bản sao sửa đổi {stash_oid[:12]} vẫn trong git stash.",
                                         f"The copy of your changes {stash_oid[:12]} is still in git stash.")
                                    if stash_oid else ""), "finished_at": _now()})
        return 1
    # Từ đây trở xuống mọi bước đều KIỂM MÃ LỖI. Trước đây không bước nào kiểm, nên khi đường
    # lùi hỏng người dùng nhận đúng một câu "Xem update.log" - vô dụng trên bản Windows và
    # Docker, nơi họ không biết log nằm ở đâu. Tệ hơn: không ai biết mã nguồn lúc đó đang là
    # bản CŨ hay vẫn là bản MỚI đang hỏng, mà hai tình huống ấy cần hai cách chữa khác hẳn.
    hong = []

    rs = run(["git", "reset", "--hard", a.old_sha])
    head = _head_hien_tai()
    if rs.returncode != 0 or not head.startswith(a.old_sha[:7]):
        # Reset trượt là chuyện NẶNG NHẤT ở đây: mã nguồn vẫn là bản mới đang hỏng, nên bật
        # lại bao nhiêu lần cũng hỏng y như vậy. Phải nói thẳng, kèm lệnh chữa.
        hong.append(_chu(f"lùi mã nguồn KHÔNG thành (git reset rc={rs.returncode}, "
                         f"HEAD={head[:7] or '?'}). Mã nguồn vẫn là bản mới đang lỗi. "
                         f"Chạy tay: git reset --hard {a.old_sha[:12]}",
                         f"rolling back the code FAILED (git reset rc={rs.returncode}, "
                         f"HEAD={head[:7] or '?'}). The code is still the broken new version. "
                         f"Run by hand: git reset --hard {a.old_sha[:12]}"))

    # Reset xóa cả sửa đổi đã áp trên bản mới; áp lại từ bản sao nếu đã về commit cũ.
    if stash_oid:
        stash_restored = False
        if rs.returncode == 0 and head.startswith(a.old_sha[:7]):
            stash_restored, restore_error = restore_local_changes(stash_oid)
            if stash_restored:
                stash_note = ""
            else:
                stash_note = _chu(f"Chưa khôi phục được sửa đổi sau rollback; bản sao "
                                  f"{stash_oid[:12]} vẫn trong git stash: {restore_error}",
                                  f"Could not restore your changes after rollback; the copy "
                                  f"{stash_oid[:12]} is still in git stash: {restore_error}")
        else:
            stash_note = _chu(f"Bản sao sửa đổi {stash_oid[:12]} vẫn trong git stash.",
                              f"The copy of your changes {stash_oid[:12]} is still in git stash.")
    put_back_runtime_state(runtime_saved)
    if _MOVED_ASIDE and rs.returncode == 0 and head.startswith(a.old_sha[:7]):
        update_merge.put_back(_MOVED_ASIDE)   # the old commit lacks the release's copies: the local files return
        _MOVED_ASIDE.clear()

    if pip_install().returncode != 0:
        hong.append(_chu("cài lại thư viện cho bản cũ thất bại - kiểm tra mạng rồi chạy lại: "
                         "pip install -r requirements.txt",
                         "reinstalling libraries for the old version failed - check the network, then run: "
                         "pip install -r requirements.txt"))

    # Bản mới có thể đang chạy dở (lên tiến trình nhưng /health đỏ) → dừng hẳn trước khi
    # bật bản cũ, kẻo nohup bind trùng cổng. Windows/systemd dừng lại cũng vô hại.
    stop_server(mode, 0, a.port)
    time.sleep(2)
    start_server(mode, a.port)
    if poll_health(a.port, 90):
        if stash_oid and stash_restored:
            if drop_update_stash(stash_oid, stash_restored):
                us.write_state({"stashed": False})
            else:
                stash_note = _chu(f"Bản sao sửa đổi {stash_oid[:12]} vẫn trong git stash.",
                                  f"The copy of your changes {stash_oid[:12]} is still in git stash.")
        if stash_note:
            us.write_state({"phase": "error", "result": "rollback_failed",
                            "error": _chu("Bản cũ đã chạy lại nhưng ", "The old version is running again, but ") + stash_note,
                            "finished_at": _now()})
            return 1
        us.write_state({"phase": "done", "result": "rolled_back",
                        "error": (_chu(f"Bản mới không khởi động được ({cause}), đã tự quay về bản cũ.",
                                       f"The new version did not start ({cause}), so Javis rolled back to the old one.")
                                  if cause else
                                  _chu("Bản mới lỗi, đã tự quay về bản cũ.",
                                       "The new version failed, so Javis rolled back to the old one.")),
                        "finished_at": _now()})
        return 0

    if pip_moi.returncode != 0:
        hong.append(_chu("bản mới cũng không cài nổi thư viện, nên nhiều khả năng lỗi nằm ở môi "
                         "trường chứ không ở mã nguồn",
                         "the new version could not install its libraries either, so the problem is "
                         "most likely the environment rather than the code"))
    if stash_note:
        hong.append(stash_note)
    us.write_state({"phase": "error", "result": "rollback_failed",
                    "error": ((_chu(f"Bản mới lỗi ({cause}) và bản cũ cũng chưa lên. ",
                                    f"The new version failed ({cause}) and the old one has not come up either. ")
                               if cause else
                               _chu("Bản mới lỗi và bản cũ cũng chưa lên. ",
                                    "The new version failed and the old one has not come up either. "))
                              + ("; ".join(hong) if hong else
                                 _chu("Mã nguồn đã lùi đúng và thư viện cài xong, nhưng server vẫn "
                                      "không lên - nhiều khả năng cổng đang bị tiến trình khác giữ.",
                                      "The code rolled back correctly and the libraries installed, but the "
                                      "server still does not start - most likely another process holds the port."))),
                    "finished_at": _now()})
    return 1


if __name__ == "__main__":
    sys.exit(main())
