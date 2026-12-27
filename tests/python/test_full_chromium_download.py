"""The full Chromium that extensions on the Browser page need: found, downloaded and removed next to the light one."""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path

import pytest

import optional_tools as ot


def _build(root, name, files):
    for f in files:
        p = root / name / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * 1000)
        p.chmod(0o755)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(ot, "BROWSERS_DIR", tmp_path)
    monkeypatch.setattr(ot, "_chrome_he_thong", lambda: "")
    monkeypatch.setattr(ot, "_viec", {})
    monkeypatch.setattr(ot.sys, "platform", "linux")
    _build(tmp_path, "chromium_headless_shell-1260", ["chrome-headless-shell-linux64/chrome-headless-shell"])
    return tmp_path


def test_the_light_version_does_not_count(folder):
    assert ot.full_browser() == ""
    card = ot.trang_thai("browser_full")
    assert card["trang_thai"] == "chua_cai" and card["go_duoc"] is False
    assert not ot.go("browser_full")["ok"], "nothing of its own to remove"


def test_downloaded_then_removed_without_touching_the_light_version(folder):
    _build(folder, "chromium-1260", ["chrome-linux64/chrome"])
    assert ot.full_browser().endswith("chromium-1260/chrome-linux64/chrome")
    card = ot.trang_thai("browser_full")
    assert card["trang_thai"] == "san_sang" and card["go_duoc"] is True
    assert ot.go("browser_full")["ok"]
    assert [p.name for p in folder.iterdir()] == ["chromium_headless_shell-1260"]


def test_found_on_a_mac_too(folder):
    app = "Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
    for i, place in enumerate(("chrome-mac-arm64", "chrome-mac-x64", "a-new-name")):
        _build(folder, f"chromium-{1300 + i}", [f"{place}/{app}"])
        assert ot._binary_trong(folder / f"chromium-{1300 + i}").endswith(app), place


def test_a_chrome_of_the_machine_is_enough(folder, monkeypatch):
    monkeypatch.setattr(ot, "_chrome_he_thong", lambda: "/usr/bin/google-chrome")
    card = ot.trang_thai("browser_full")
    assert card["trang_thai"] == "san_sang" and card["go_duoc"] is False, "Javis never removes the machine's own"


def test_a_broken_download_can_be_removed(folder):
    _build(folder, "chromium-1260", ["half.zip"])
    card = ot.trang_thai("browser_full")
    assert card["trang_thai"] == "chua_cai" and card["go_duoc"] is True


def test_not_removed_while_downloading(folder):
    _build(folder, "chromium-1260", ["chrome-linux64/chrome"])
    ot._viec["browser_full"] = {"dang_chay": True}
    assert not ot.go("browser_full")["ok"] and ot.full_browser()


def test_the_install_command_asks_for_the_right_build():
    assert "--no-shell" in ot._lenh_cai("browser_full")[0] and "--only-shell" not in ot._lenh_cai("browser_full")[0]
    assert "--only-shell" in ot._lenh_cai("browser")[0]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
