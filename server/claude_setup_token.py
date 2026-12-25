"""`claude setup-token` run by Javis, so a long-lived Claude Code token takes one button and a pasted code (2026-11-22).

Owner's report that day: Claude Code's sign-in "reached its time limit and cannot be renewed", and every bot and
background job stopped with it. Anthropic's own answer for unattended runs is a one-year token made by
`claude setup-token`, handed to the CLI as CLAUDE_CODE_OAUTH_TOKEN (claude_auth.TOKEN). Most owners run Javis on a VPS
with no terminal at hand, so the Models card runs the command for them, the same way it already runs
`claude auth login` (claude_cli.auth_login_ui_start): it shows the sign-in link, takes the code the page shows, and
keeps the token the command prints.

Unlike `claude auth login`, `setup-token` draws a full-screen terminal UI and prints nothing without a terminal, so it
runs in a pseudo-terminal here (POSIX only). The terminal is very wide so the token is never wrapped across lines.
On Windows `supported()` is False and the card asks for the token to be pasted instead.

Kept free of imports from the app (only localefmt for sentences) so it can be tested alone with a fake `claude`.
"""
from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import threading
import time

import localefmt

# The link the command prints for the browser sign-in, and the token it prints at the end.
URL_RE = re.compile(r"https://[^\s\x07\x1b]*oauth/authorize[^\s\x07\x1b]*")
TOKEN_RE = re.compile(r"sk-ant-oat01-[A-Za-z0-9_-]{20,}")
# Terminal escapes: OSC (hyperlinks, titles) first, then CSI (colours, cursor moves) and the lone ESC ones left over.
_OSC = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_CSI = re.compile(r"\x1b\[[0-9;?<>=]*[ -/]*[@-~]")
_ESC = re.compile(r"\x1b[@-_]")
# What the command prints for a code it does not take.
_BAD = ("invalid code", "invalid authorization", "oauth error", "failed to", "error:", "expired")

COLUMNS, ROWS = 500, 60
# 45 s, not 20 (customer report 2026-12-02): on a busy VPS a cold `claude` printed nothing in 20 s, right after the
# full sign-in of step 1, and the card called the whole sign-in failed. The request stays well under a tunnel's ~100 s.
START_WAIT_S = 45
CODE_WAIT_S = 45
SESSION_MAX_S = 15 * 60

_lock = threading.Lock()
# `who` names the sign-in the running command belongs to (2026-12-22): "card" for account 1 on the Models card, the
# account id for an extra account. Only that sign-in may read the command's output, type into it or stop it, and a new
# one is refused while it runs: the token it prints signs in to whoever started it.
# `claim` marks the slot taken by a start still launching its command (taken under the lock before the command runs,
# so two starts never both run one); `born` is when this sign-in first started: a restart of the same sign-in keeps
# it, so one sign-in holds the slot SESSION_MAX_S at most however often it restarts.
_S = {"proc": None, "fd": None, "raw": "", "url": "", "token": "", "error": "", "started": 0.0, "code_sent": False,
      "who": "", "claim": None, "born": 0.0}


def _live() -> bool:
    """A command runs (or is being launched) and its sign-in has not outlived SESSION_MAX_S. Call under _lock."""
    proc = _S["proc"]
    alive = (proc is not None and proc.poll() is None) or _S["claim"] is not None
    return alive and time.time() - (_S["born"] or _S["started"]) <= SESSION_MAX_S


def holder() -> str:
    """`who` of the running command, "" when none runs."""
    with _lock:
        return _S["who"] if _live() else ""


def owner():
    """Whose sign-in the slot holds, its command running or ended; None when the slot is empty."""
    with _lock:
        if _S["proc"] is None and _S["claim"] is None:
            return None
        return _S["who"]


def live_holder():
    """`who` of the live command, None when none runs (so "" means account 1's)."""
    with _lock:
        return _S["who"] if _live() else None


def busy_for(who: str = "") -> bool:
    """Is a command of ANOTHER sign-in running now (a new start for `who` is then refused)."""
    with _lock:
        return _live() and _S["who"] != str(who or "")


def _busy() -> dict:
    return {"ok": False, "busy": True, "error": localefmt.chu(
        "Đang có người khác đăng nhập Claude trên máy này. Đợi vài phút rồi thử lại.",
        "Someone else is signing in to Claude on this machine. Wait a few minutes and try again.")}


def _not_yours() -> dict:
    return {"ok": False, "error": localefmt.chu("Chưa bắt đầu lấy token (bấm Lấy token trước).",
                                                "Getting a token has not started (click Get token first).")}


def supported() -> bool:
    """A pseudo-terminal exists here (Linux, macOS)."""
    if os.name != "posix":
        return False
    try:
        import pty  # noqa: F401
        return True
    except ImportError:
        return False


def plain(raw: str) -> str:
    """Terminal output with every escape removed. A hyperlink's target is dropped with its OSC, its visible text stays."""
    t = _OSC.sub("", raw or "")
    t = _CSI.sub("", t)
    return _ESC.sub("", t)


def find_url(raw: str) -> str:
    """The sign-in link: the target of a terminal hyperlink when there is one (never cut by the screen width), else
    the visible text."""
    for target in re.findall(r"\x1b\]8;[^;]*;([^\x07\x1b]*)(?:\x07|\x1b\\)", raw or ""):
        m = URL_RE.search(target)
        if m:
            return m.group(0)
    m = URL_RE.search(plain(raw))
    return m.group(0) if m else ""


_TOKEN_CHARS = re.compile(r"[A-Za-z0-9_-]+")


def find_token(raw: str, final: bool = False) -> str:
    """The token, once its line is complete.

    Output arrives in pieces, and a piece can end in the middle of the token: only lines followed by a line break count
    (`final`: the command has exited, so the last line is complete too). A screen narrower than the token wraps it, so
    a match that runs to the end of its line takes the next lines while they are nothing but token characters."""
    # A pseudo-terminal turns "\n" into "\r\n", so a program's "\r\n" arrives as "\r\r\n": one line break, not two.
    txt = re.sub(r"\r*\n", "\n", plain(raw)).replace("\r", "\n")
    lines = txt.split("\n")
    if not final:
        lines = lines[:-1]
    for i, line in enumerate(lines):
        m = TOKEN_RE.search(line)
        if not m:
            continue
        tok = m.group(0)
        if m.end() == len(line.rstrip()):
            # It may go on on the next line: take it only once a line that is not token characters (a blank line, a
            # sentence) shows where it ends, or once the command has exited.
            ended = final
            for nxt in lines[i + 1:]:
                part = nxt.strip()
                if not part or not _TOKEN_CHARS.fullmatch(part):
                    ended = True
                    break
                tok += part
            if not ended:
                return ""
        return tok
    return ""


def _tail(n: int = 2) -> str:
    """The last lines the command printed that say something, without the link or the token."""
    lines = []
    for line in plain(_S["raw"]).replace("\r", "\n").split("\n"):
        line = " ".join(line.split()).lstrip("✘✗✔✓×·•*>- ")
        if len(line) < 4 or URL_RE.search(line) or TOKEN_RE.search(line):
            continue
        if not any(ch.isalpha() for ch in line):
            continue          # spinner frames and box borders
        lines.append(line)
    out = " ".join(lines[-n:])
    # "Press Enter to retry" speaks to someone at the terminal; on the card a new link is the retry.
    cut = re.search(r"\bpress\s*enter", out, re.IGNORECASE)
    return (out[:cut.start()] if cut else out).strip(" .")[:300]


def _reader(fd: int, proc) -> None:
    while True:
        try:
            chunk = os.read(fd, 4096)
        except OSError:
            break
        if not chunk:
            break
        with _lock:
            if _S["proc"] is not proc:
                return
            _S["raw"] = (_S["raw"] + chunk.decode("utf-8", "replace"))[-200_000:]
            if not _S["url"]:
                _S["url"] = find_url(_S["raw"])
            if not _S["token"]:
                _S["token"] = find_token(_S["raw"])
            if _S["code_sent"] and not _S["token"]:
                low = plain(chunk.decode("utf-8", "replace")).lower()
                if any(b in low for b in _BAD):
                    _S["error"] = _tail() or " ".join(low.split())[:300]


def _end(proc, fd) -> None:
    """Kill one command and close its terminal."""
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
    if fd is not None:
        try:
            os.close(fd)
        except OSError:
            pass


def stop(who=None) -> None:
    """End the running command, if any, and forget its output (the token included). With `who`, only when the command
    belongs to that sign-in."""
    with _lock:
        if who is not None and (_S["proc"] is not None or _S["claim"] is not None) and _S["who"] != str(who or ""):
            return
        proc, fd = _S["proc"], _S["fd"]
        _S.update(proc=None, fd=None, raw="", url="", token="", error="", started=0.0, code_sent=False, who="",
                  claim=None, born=0.0)
    _end(proc, fd)



def _may_take(preempt, holder) -> bool:
    """May a start take the slot from the live sign-in `holder`: `preempt` True, or a function saying yes for it (the
    owner's start over a team member's sign-in, 2026-12-22)."""
    try:
        return preempt is True or (callable(preempt) and bool(preempt(holder)))
    except Exception:  # noqa: BLE001
        return False

def start(cli: str, env: dict = None, who: str = "", preempt: bool = False) -> dict:
    """Run `claude setup-token` for the sign-in `who` and wait for its sign-in link. {ok, url} or {ok: False, error}.
    Refused ({busy: True}) while another sign-in's command runs; that command is left alone, unless `preempt` (the
    owner's start, when the running one is a team member's: the caller cancels that sign-in and tells its holder)."""
    if not supported():
        return {"ok": False, "unsupported": True, "error": localefmt.chu(
            "Máy này không chạy được bước lấy token tự động. Mở terminal, gõ claude setup-token, rồi dán token vào đây.",
            "This machine cannot get the token automatically. Open a terminal, run claude setup-token, then paste the "
            "token here.")}
    if not cli:
        return {"ok": False, "error": localefmt.chu("Chưa cài Claude Code trên máy chạy Javis.",
                                                    "Claude Code is not installed on the machine running Javis.")}
    who = str(who or "")
    claim = object()
    with _lock:
        if _live() and _S["who"] != who and not _may_take(preempt, _S["who"]):
            return _busy()
        old_proc, old_fd = _S["proc"], _S["fd"]
        born = _S["born"] if _live() and _S["who"] == who else time.time()
        _S.update(proc=None, fd=None, raw="", url="", token="", error="", started=time.time(), code_sent=False,
                  who=who, claim=claim, born=born)
    _end(old_proc, old_fd)
    # Everything from here to the command running releases the slot if it fails (a pseudo-terminal that cannot be
    # opened, an environment that cannot be built), so a failed start never leaves it held (2026-12-22). There is no
    # flag to keep `setup-token` from opening a browser on this machine; an extra account's caller passes an
    # environment that stops it on Linux only (main._signin_env).
    proc, master, slave, err = None, None, None, None
    try:
        import fcntl
        import pty
        import struct
        import termios
        master, slave = pty.openpty()
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLUMNS, 0, 0))
        except OSError:
            pass
        e = dict(os.environ)
        e.update(env or {})
        # The command makes a token for the plan it signs in to, never with one already in the environment.
        for k in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"):
            e.pop(k, None)
        e.update(TERM="xterm-256color", COLUMNS=str(COLUMNS), LINES=str(ROWS))
        proc = subprocess.Popen([cli, "setup-token"], stdin=slave, stdout=slave, stderr=slave, env=e,
                                start_new_session=True, close_fds=True,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except Exception as ex:  # noqa: BLE001
        err = ex
    finally:
        if proc is None:
            for fd in (master, slave):
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
            with _lock:
                if _S["claim"] is claim:
                    _S.update(claim=None, who="", born=0.0)
    if proc is None:
        return {"ok": False, "error": f"{type(err).__name__}: {err}"}
    os.close(slave)
    with _lock:
        raced = _S["claim"] is not claim          # stopped or taken over while launching: this one gives way
        if not raced:
            _S.update(proc=proc, fd=master, claim=None)
    if raced:
        _end(proc, master)
        return _busy()
    threading.Thread(target=_reader, args=(master, proc), daemon=True, name="claude-setup-token").start()
    deadline = time.time() + START_WAIT_S
    while time.time() < deadline:
        with _lock:
            if _S["proc"] is not proc:
                return _busy()
            if _S["url"] or _S["token"]:
                return {"ok": True, "url": _S["url"], "done": bool(_S["token"])}
        if proc.poll() is not None:
            time.sleep(0.2)
            break
        time.sleep(0.2)
    with _lock:
        if _S["proc"] is not proc:
            return _busy()
        if _S["url"] or _S["token"]:
            return {"ok": True, "url": _S["url"], "done": bool(_S["token"])}
        tail = _tail()
    stop(who)
    if tail:
        return {"ok": False, "error": localefmt.chu("Claude Code không đưa ra link đăng nhập.",
                                                    "Claude Code gave no sign-in link.") + f" ({tail})"}
    # Nothing at all on screen: a slow machine or a Claude Code being updated, not a refused sign-in. Say so, so the
    # owner tries again instead of signing out and in (customer report 2026-12-02).
    return {"ok": False, "error": localefmt.chu(
        f"Claude Code chưa in ra gì sau {START_WAIT_S} giây (máy có thể đang bận hoặc Claude Code đang cập nhật). "
        "Đợi một phút rồi thử lại.",
        f"Claude Code printed nothing in {START_WAIT_S} seconds (the machine may be busy or Claude Code updating). "
        "Wait a minute and try again.")}


def send_code(code: str, who: str = "") -> dict:
    """Type the code the sign-in page showed and wait for the token. {ok, token} or {ok: False, error}. Only for the
    sign-in `who` that started the command."""
    code = "".join(str(code or "").split())
    with _lock:
        proc, fd = _S["proc"], _S["fd"]
        if proc is not None and _S["who"] != str(who or ""):
            return _not_yours()
    if proc is None or fd is None:
        return {"ok": False, "error": localefmt.chu("Chưa bắt đầu lấy token (bấm Lấy token trước).",
                                                    "Getting a token has not started (click Get token first).")}
    if not code:
        return {"ok": False, "error": localefmt.chu("Chưa có mã.", "No code yet.")}
    with _lock:
        if _S["token"]:
            return {"ok": True, "token": _S["token"]}
        _S["error"] = ""
        _S["code_sent"] = True
    try:
        os.write(fd, code.encode("utf-8"))
        time.sleep(0.15)
        os.write(fd, b"\r")
    except OSError as ex:
        return {"ok": False, "error": localefmt.chu(f"Không gửi được mã: {ex}", f"Could not send the code: {ex}")}
    deadline = time.time() + CODE_WAIT_S
    while time.time() < deadline:
        with _lock:
            if _S["proc"] is not proc:
                return _not_yours()
            if _S["token"]:
                return {"ok": True, "token": _S["token"]}
            if _S["error"]:
                return {"ok": False, "error": localefmt.chu("Claude không nhận mã này.", "Claude did not take this code.")
                        + f" ({_S['error']})"}
        if proc.poll() is not None:
            time.sleep(0.3)
            with _lock:
                if not _S["token"]:
                    _S["token"] = find_token(_S["raw"], final=True)
                if _S["token"]:
                    return {"ok": True, "token": _S["token"]}
                tail = _tail()
            return {"ok": False, "error": localefmt.chu("Lấy token không thành công, thử lại.",
                                                        "Getting the token did not work, try again.")
                    + (f" ({tail})" if tail else "")}
        time.sleep(0.2)
    return {"ok": False, "error": localefmt.chu("Claude chưa trả token sau 45 giây. Thử lại với một link mới.",
                                                "Claude gave no token after 45 seconds. Try again with a new link.")}


def poll(who: str = "") -> dict:
    """The token, when the command finished without a pasted code (a browser on the machine running Javis answers it
    over localhost), or whether it is still waiting. Only for the sign-in `who` that started the command."""
    with _lock:
        proc = _S["proc"]
        if proc is None or _S["who"] != str(who or ""):
            return {"waiting": False}
        if _S["token"]:
            return {"token": _S["token"]}
        if time.time() - _S["started"] > SESSION_MAX_S:
            ended = True
        else:
            ended = proc.poll() is not None
        if ended and not _S["token"]:
            _S["token"] = find_token(_S["raw"], final=True)
        if _S["token"]:
            return {"token": _S["token"]}
        tail = _tail() if ended else ""
    if ended:
        stop(who)
        return {"ended": True, "error": localefmt.chu("Phiên lấy token đã kết thúc. Bấm Lấy token để lấy link mới.",
                                                      "This token request has ended. Click Get token for a new link.")
                + (f" ({tail})" if tail else "")}
    return {"waiting": True}


def take_token(who: str = "") -> str:
    """The captured token, once, then the command is stopped and its output forgotten. "" for any sign-in but the one
    `who` that started the command."""
    with _lock:
        if _S["proc"] is None or _S["who"] != str(who or ""):
            return ""
        tok = _S["token"]
    stop(who)
    return tok
