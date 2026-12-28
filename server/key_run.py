"""Run a command that needs one of the owner's saved keys (key_box.py), for every engine Javis has.

The command gets a clean environment (`coding_terminal.env_sach`: nothing of the server's own) plus the keys it asked
for by name, runs in the working folder of the chat, and passes the same checks as the terminal of the API engines:
secret files of Javis, other brains, commands that wreck the machine, the wall between brains.

Its output goes through the mask (key_mask.py) on the way to the log file, so no file, chat or model ever holds a value
the command printed. Every command starts as a background process and is waited for: an engine cuts a tool call short
after about a minute (Codex), and by then the caller holds the id of a process that is still running.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Dict, List

import brain_wall
import coding_terminal as terminal
import key_mask

WAIT_S = 45.0
LOG_MAX = 20_000_000
_SPARE = "JAVIS_KEY_"          # the names the values travel under until the saved exports of the chat are loaded


def _with_keys(command: str, keys: Dict[str, str]) -> tuple:
    """(command, environment). On POSIX the terminal first loads what the chat exported earlier, and an old export of the
    same name must not win: the values travel under spare names and are exported right before the command."""
    env = terminal.env_sach()
    if not terminal._git_bash():
        env.update(keys)
        return command, env
    lines = []
    for i, (name, value) in enumerate(keys.items()):
        env[f"{_SPARE}{i}"] = value
        lines += [f'export {name}="${{{_SPARE}{i}}}"', f"unset {_SPARE}{i}"]
    return "\n".join(lines + [command]), env


def _drain(pipe, log: Path, stream: key_mask.Stream) -> None:
    """Move the output to the log file, masked. A log that grows past LOG_MAX starts over with a line saying so."""
    with open(log, "wb", opener=lambda path, flags: os.open(path, flags, 0o600)) as out:
        while chunk := pipe.read1(65_536):
            out.write(stream.feed(chunk))
            if out.tell() > LOG_MAX:
                out.seek(0)
                out.truncate()
                out.write(b"[older output dropped]\n")
            out.flush()
        out.write(stream.finish())
    pipe.close()


def _folder(workdir: str, sid: str, roots: List[str]) -> str:
    """The folder to run in, "" when `workdir` is not one inside the working folders of the chat."""
    cwd, _ = terminal._cwd_phien(sid, roots)
    if not str(workdir or "").strip():
        return cwd
    path = Path(str(workdir).strip())
    path = path if path.is_absolute() else Path(cwd) / path
    return str(path.resolve()) if path.is_dir() and terminal._trong_goc(str(path), roots) else ""


def _seconds(wait) -> float:
    """How long to wait for a command, from what a model wrote ("30", "30s", nonsense)."""
    try:
        return max(1.0, min(float(str(wait).strip().rstrip("s") or WAIT_S), WAIT_S))
    except ValueError:
        return WAIT_S


def refusal(command: str, brain_root: str, roots: List[str]) -> str:
    if not command:
        return "ERROR: command is empty."
    if not roots:
        return "ERROR: this chat has no working folder."
    touched = terminal._secret_hit(command) or terminal._other_brain_hit(command, brain_root, roots)
    if touched:
        return touched
    wrecks = terminal.kiem_rao_cung(command)
    return f"ERROR: refused at every level: {wrecks}." if wrecks else ""


def run(command: str, keys: Dict[str, str], masker: key_mask.Masker, sid: str, roots: List[str], *, workdir: str = "",
        brain_root: str = "", chat_id: str = "", background: bool = False, wait: float = WAIT_S) -> str:
    """Text for the model. Blocking: call it from a worker thread."""
    command = str(command or "").strip()
    why = refusal(command, brain_root, roots)
    if why:
        return why
    wait = 1.0 if background else _seconds(wait)
    terminal._don_nen()
    with terminal._NEN_KHOA:
        running = [t.sid for t in terminal._NEN.values() if t.dang_chay]
    if running.count(sid) >= terminal.NEN_MOI_PHIEN or len(running) >= terminal.NEN_TOAN_HE:
        return "ERROR: too many commands are still running. Stop some with op=job action=kill."
    cwd = _folder(workdir, sid, roots)
    if not cwd:
        return f"ERROR: workdir is not a folder inside the working folders of this chat ({', '.join(roots)})."
    script, env = _with_keys(command, keys)
    argv, script_file, why = terminal._argv(script, sid, cwd, roots[0], ghi_trang_thai=False)
    if why:
        return f"ERROR: {why}"
    folder = terminal.thu_muc_phien(sid)
    terminal._don_file_cu(folder)
    try:
        process = subprocess.Popen(brain_wall.command(argv, cwd, brain_root), cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=terminal.POSIX,
                                   creationflags=terminal._co_tao_tien_trinh())
    except OSError as e:
        return f"ERROR: the command did not start: {type(e).__name__}"
    terminal._yield_cpu(process)
    job = terminal.TienTrinh(sid, command, cwd, process, folder / "pending.log")
    job.log = folder / f"{job.id}.log"
    output = masker.stream()
    job.mask, job.waiting = masker.text, output.waiting
    reader = threading.Thread(target=_drain, args=(process.stdout, job.log, output), daemon=True)
    reader.start()
    with terminal._NEN_KHOA:
        terminal._NEN[job.id] = job
    try:
        process.wait(timeout=wait)
    except subprocess.TimeoutExpired:
        return _still_running(job, brain_root, chat_id)
    reader.join(timeout=3)             # a helper left behind may keep the pipe open
    job.cap_nhat()
    if script_file is not None:
        script_file.unlink(missing_ok=True)
    return _finished(job, reader.is_alive())


def _still_running(job, brain_root: str, chat_id: str) -> str:
    told = ""
    if terminal.POSIX and chat_id:
        try:
            import tien_trinh_nen
            job.job_id = tien_trinh_nen.theo_doi_nhom(job.p.pid, job.command[:200], job.cwd, brain_root, chat_id,
                                                      keep_text=True) or ""
        except Exception:  # noqa: BLE001 - without the watch the model can still ask for the state itself
            job.job_id = ""
        told = " Javis reports in this chat when it ends." if job.job_id else ""
    return (f"Still running as {job.id}.{told} See its output with op=job action=log process_id={job.id}, wait for it "
            f"with action=wait, stop it with action=kill.\n{terminal._duoi_log(job, 40)}")


def _finished(job, still_writing: bool) -> str:
    seconds = (job.ket_thuc or time.time()) - job.bat_dau
    try:
        text = job.mask(terminal.lam_sach(job.log.read_bytes().decode("utf-8", errors="replace")))
    except OSError:
        text = ""
    long = len(text) > terminal.OUTPUT_TOI_DA
    if not long and not still_writing:
        with terminal._NEN_KHOA:
            terminal._NEN.pop(job.id, None)
        try:
            job.log.unlink()
        except OSError:
            pass
    meaning = terminal._Y_NGHIA_MA.get(job.rc)
    head = f"exit={job.rc} ({seconds:.1f}s)" + (f" ({meaning})" if meaning else "")
    return head + "\n" + (terminal.cat_output(text, str(job.log) if long else "").rstrip() or "(no output)")


def manage(action: str, sid: str, process_id: str = "", offset: int = 0, limit: int = 0, timeout: float = 0) -> str:
    """list, poll, log, wait or kill, for the commands of this chat. A wait stays under what every engine allows."""
    if str(action or "").strip().lower() == "wait":
        timeout = _seconds(timeout or WAIT_S)
    return terminal.quan_ly(action, sid, process_id, offset, limit, timeout)
