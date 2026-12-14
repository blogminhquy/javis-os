"""First-owner activation. Run python server/admin_setup.py in the server's environment."""
from contextlib import closing, contextmanager
import hashlib
import os
import secrets
import sqlite3
import time

if __name__ == "__main__":
    from pathlib import Path
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")

import config
import localefmt
from private_files import private_opener

LIFETIME = 15 * 60
# The code a new server prints to its own log at start (announce): long enough for someone who installs now and opens
# the page later today. Only a restart prints another one, so no visitor of the page can make the server issue codes.
START_LIFETIME = 24 * 60 * 60
ATTEMPTS = 5
# A fixed English label, whatever the language, so the help in the dashboard can name the line to look for in the log.
LOG_LABEL = "JAVIS ACTIVATION CODE"


@contextmanager
def claim():
    """Serialize code rotation, attempts and first-account writes across server processes."""
    path = config.SETTINGS_PATH.with_name(".admin_setup.sqlite3")
    os.close(private_opener(path, os.O_CREAT | os.O_RDWR))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS activation "
                   "(salt BLOB, digest BLOB, expires REAL, remaining INTEGER, reopened INTEGER)")
        with config._SETTINGS_LOCK:
            # A different worker might have just created the account.
            config._SETTINGS_SIG.drop()
            config._SETTINGS_CACHE["sig"] = None
            yield db, config.read_settings()


def code_required():
    """Whether a first account created from another device needs a code. Off by default since 2026-12-14.

    The owner decided on 2026-12-14 that a new install opens straight onto the account form, from any device: the code
    was the step new owners on a VPS could not get past. The cost is known and accepted: until the first account
    exists, whoever opens the link first becomes the owner. Two things stay closed whatever this says: a server that
    has had an owner and lost the password (config.setup_locked, the 2026-11-22 incident) only opens on the machine
    itself, and JAVIS_ADMIN_PASSWORD makes the account at start. JAVIS_REQUIRE_SETUP_CODE=1 brings the code back."""
    return (os.getenv("JAVIS_REQUIRE_SETUP_CODE", "") or "").strip().lower() in ("1", "true", "yes", "on")


def _generation():
    # A code issued before a new recovery request must not authorize that request.
    try:
        return config._reopen_path().stat().st_mtime_ns
    except FileNotFoundError:
        return 0


def _digest(code, salt):
    return hashlib.pbkdf2_hmac("sha256", code.encode("ascii"), salt, 300_000)


def issue(lifetime=LIFETIME):
    with claim() as (db, cfg):
        if config.auth_enabled(cfg) or config.setup_locked(cfg) or os.getenv("JAVIS_ADMIN_PASSWORD", "").strip():
            raise ValueError(localefmt.chu(
                "Tài khoản đã được thiết lập hoặc bị khóa. Hãy dùng chức năng khôi phục tài khoản.",
                "Account already configured or locked. Use account recovery."))
        code = f"{secrets.randbelow(10**9):09d}"
        salt = secrets.token_bytes(16)
        db.execute("DELETE FROM activation")
        db.execute("INSERT INTO activation VALUES (?,?,?,?,?)",
                   (salt, _digest(code, salt), time.time() + lifetime, ATTEMPTS, _generation()))
        return code


def verify(db, code):
    """Called inside claim(). A rejected attempt also commits its counter."""
    code = code.strip()
    if not (len(code) == 9 and code.isascii() and code.isdecimal()):
        return False
    row = db.execute("SELECT salt, digest, expires, remaining, reopened FROM activation").fetchone()
    if not row:
        return False
    salt, digest, expiry, remaining, generation = row
    if time.time() >= expiry or remaining <= 0 or generation != _generation():
        db.execute("DELETE FROM activation")
        return False
    if not secrets.compare_digest(_digest(code, salt), digest):
        db.execute("UPDATE activation SET remaining=remaining-1")
        return False
    return True


def announce():
    """At server start, when the first account still needs a code: put a fresh one in the server's log.

    A new owner on a VPS panel (Hostinger's Docker Manager, for one) opens the Logs of Javis with one click and copies
    the code, with no terminal and no command to remember. Only with JAVIS_REQUIRE_SETUP_CODE on (code_required); the
    server already has an owner, is locked, or takes its password from JAVIS_ADMIN_PASSWORD: nothing is printed.
    Returns the code, or None."""
    if not code_required():
        return None
    try:
        code = issue(START_LIFETIME)
    except ValueError:
        return None
    bar = "=" * 60
    print(f"\n{bar}\n  {LOG_LABEL}: {code}\n  " + localefmt.chu(
        "Nhập mã này ở trang Tạo tài khoản, trong 24 giờ. Khởi động lại Javis để có mã mới.",
        "Enter it on the Create account page within 24 hours. Restart Javis for a new one.") + f"\n{bar}\n",
        flush=True)
    return code


if __name__ == "__main__":
    try:
        print(localefmt.chu("Mã Javis OS (15 phút)", "Javis OS code (15 min)"), issue())
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
