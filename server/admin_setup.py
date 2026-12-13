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
ATTEMPTS = 5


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


def _generation():
    # A code issued before a new recovery request must not authorize that request.
    try:
        return config._reopen_path().stat().st_mtime_ns
    except FileNotFoundError:
        return 0


def _digest(code, salt):
    return hashlib.pbkdf2_hmac("sha256", code.encode("ascii"), salt, 300_000)


def issue():
    with claim() as (db, cfg):
        if config.auth_enabled(cfg) or config.setup_locked(cfg) or os.getenv("JAVIS_ADMIN_PASSWORD", "").strip():
            raise ValueError(localefmt.chu(
                "Tài khoản đã được thiết lập hoặc bị khóa. Hãy dùng chức năng khôi phục tài khoản.",
                "Account already configured or locked. Use account recovery."))
        code = f"{secrets.randbelow(10**9):09d}"
        salt = secrets.token_bytes(16)
        db.execute("DELETE FROM activation")
        db.execute("INSERT INTO activation VALUES (?,?,?,?,?)",
                   (salt, _digest(code, salt), time.time() + LIFETIME, ATTEMPTS, _generation()))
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


if __name__ == "__main__":
    try:
        print(localefmt.chu("Mã Javis OS (15 phút)", "Javis OS code (15 min)"), issue())
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
