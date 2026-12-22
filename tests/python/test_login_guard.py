"""Wrong passwords are counted per visitor, and a rush of them holds back networks the owner never used.

    python tests/run.py login_guard      (no network)

Contract (server/login_guard.py, main._login_*):
1. One visitor is one IPv4 address or one IPv6 /64.
2. Many visitors failing together is a rush: while it lasts a network the owner never signed in from is not tried at
   all, a known network still signs in, and the owner is told once.
3. A known network is counted as one visitor during a rush.
4. The table of counts does not grow for ever. After the window everything is as before.
"""
from _paths import ROOT, SERVER  # noqa: F401

import os
import tempfile
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-lguard-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)
os.environ.pop("JAVIS_ADMIN_USER", None)

import pytest
from fastapi.testclient import TestClient

import config
import login_guard
import main
import security_log

PASSWORD = "dung-mat-khau-1"
HOME, STRANGER = "203.0.113.7", "198.51.100.9"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    cfg = config.read_settings()
    h, salt = config.hash_password(PASSWORD)
    cfg["auth"] = {"username": "chu", "password_hash": h, "salt": salt}
    config.write_settings(cfg)
    main._LOGIN_FAILS.clear()
    login_guard.reset()
    security_log.forget_networks()
    told = []
    real = security_log.record
    monkeypatch.setattr(security_log, "record", lambda ev, *a, **k: (told.append(ev), real(ev, *a, **k))[1])
    yield told
    main._LOGIN_FAILS.clear()
    login_guard.reset()


def sign_in(monkeypatch, ip, password=PASSWORD):
    monkeypatch.setattr(security_log, "client_ip", lambda request: ip)
    r = TestClient(main.app).post("/auth/login", data={"username": "chu", "password": password})
    return r.status_code


def rush(n=None):
    for i in range(n or login_guard.RUSH_FAILS):
        main._login_fail(f"192.0.2.{i % 250}" if i % 2 else f"100.64.{i % 250}.1", "chu")


def test_one_ipv6_home_is_one_visitor():
    for i in range(main._LOGIN_MAX_FAILS):
        assert not main._login_locked("2001:db8:1:2::ffff")
        main._login_fail(f"2001:db8:1:2::{i + 1:x}", "chu")
    assert main._login_locked("2001:db8:1:2:9:9:9:9")
    assert not main._login_locked("2001:db8:1:3::1"), "the next /64 is somebody else"


def test_two_ipv4_addresses_stay_two_visitors():
    for _ in range(main._LOGIN_MAX_FAILS):
        main._login_fail("203.0.113.8", "chu")
    assert main._login_locked("203.0.113.8") and not main._login_locked(HOME)
    assert login_guard.visitor("::ffff:203.0.113.8") == "::ffff:203.0.113.8"


def test_a_right_password_still_clears_the_count(monkeypatch):
    assert sign_in(monkeypatch, "2001:db8:1:2::5", "sai") == 401
    assert main._LOGIN_FAILS
    assert sign_in(monkeypatch, "2001:db8:1:2::6") == 200
    assert not main._LOGIN_FAILS


def test_a_rush_holds_back_unknown_networks_only(monkeypatch, clean):
    assert sign_in(monkeypatch, HOME) == 200                       # the owner's network is now on record
    rush(login_guard.RUSH_FAILS - 1)
    assert sign_in(monkeypatch, "198.51.100.1") == 200, "below the limit nobody is held back"
    security_log.forget_networks()
    security_log.note_login_network(HOME)
    rush(1)
    assert login_guard.rush()
    assert sign_in(monkeypatch, STRANGER) == 429, "even the right password is not tried from there"
    assert sign_in(monkeypatch, HOME) == 200
    assert sign_in(monkeypatch, "127.0.0.1") == 200, "the machine itself"
    rush(20)
    assert clean.count("login_rush") == 1, "told once, not once per guess"


def test_a_known_network_is_one_visitor_during_a_rush(monkeypatch):
    assert sign_in(monkeypatch, HOME) == 200
    rush()
    for i in range(main._LOGIN_MAX_FAILS):
        main._login_fail(f"203.0.113.{i + 20}", "chu")
    assert main._login_locked("203.0.113.99")


def test_an_install_with_no_network_on_record_is_not_shut(monkeypatch):
    rush()
    assert sign_in(monkeypatch, STRANGER) == 200


def test_a_long_attack_is_told_once_and_a_new_one_again(monkeypatch):
    now = [time.time()]
    monkeypatch.setattr(login_guard.time, "time", lambda: now[0])
    told = 0
    for _minute in range(6 * 60):
        for _ in range(0 if login_guard.rush() else 40):       # what is held back is not counted
            told += login_guard.note_failure()
        now[0] += 60
    assert told == 1
    now[0] += login_guard.QUIET + login_guard.WINDOW
    assert sum(login_guard.note_failure() for _ in range(login_guard.RUSH_FAILS)) == 1


def test_the_rush_ends_by_itself(monkeypatch):
    assert sign_in(monkeypatch, HOME) == 200
    rush()
    now = time.time()
    monkeypatch.setattr(login_guard.time, "time", lambda: now + login_guard.WINDOW + 5)
    assert not login_guard.rush() and not login_guard.held_back(STRANGER)


def test_the_table_does_not_grow_for_ever(monkeypatch):
    monkeypatch.setattr(main, "_LOGIN_MAX_TRACKED", 50)
    monkeypatch.setattr(login_guard, "RUSH_FAILS", 10 ** 6)
    for i in range(400):
        main._login_fail(f"100.64.{i // 250}.{i % 250}", "chu")
    assert len(main._LOGIN_FAILS) <= 50
    assert "100.64.1.149" in main._LOGIN_FAILS, "the newest stays"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
