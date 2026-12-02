"""An install still pulling the ghcr.io copy is shown the one-time move to git.javisos.com.

    python tests/run.py ghcr_move

Installs from before 0.686.0 name ghcr.io/blogminhquy/javis-os in their compose file. That copy is kept up to date by
.github/workflows/publish-image.yml, but it lives on GitHub: when GitHub locked the account in late 2026 those installs
could not update for days. Since 2026-12-02 the ghcr.io copy carries JAVIS_IMAGE_SOURCE=ghcr.io/blogminhquy/javis-os,
so /version knows and the version card shows how to move (a sed line for a VPS, the Docker Manager steps for Hostinger).

No network: the remote version and the Watchtower ping are replaced.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import re
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-ghcr-move-")
import deploy_info  # noqa: E402
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:500]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


async def _latest(cur):
    return cur, ""


async def _wt():
    return ""


main._latest_remote_version = _latest
main._watchtower_ly_do = _wt
real_mode = deploy_info.deploy_mode
client = TestClient(main.app, base_url="http://127.0.0.1:8080")


def version(mode, source):
    deploy_info.deploy_mode = lambda: mode
    if source is None:
        os.environ.pop("JAVIS_IMAGE_SOURCE", None)
    else:
        os.environ["JAVIS_IMAGE_SOURCE"] = source
    try:
        return client.get("/version").json()
    finally:
        deploy_info.deploy_mode = real_mode


j = version("docker", "ghcr.io/blogminhquy/javis-os")
check("pulling the ghcr.io copy: /version says to move, from and to",
      j.get("image_move") == {"from": "ghcr.io/blogminhquy/javis-os", "to": "git.javisos.com/javis-os"}, j)
check("the version card still gets everything else", "current" in j and j.get("mode") == "docker", j)
check("the official image: nothing to move", "image_move" not in version("docker", "git.javisos.com/javis-os"))
check("a self-built image: not this notice (it has its own)", "image_move" not in version("docker", None))
check("outside Docker: never", "image_move" not in version("native", "ghcr.io/blogminhquy/javis-os"))
check("the official name is the one the update check asks", deploy_info.OFFICIAL_IMAGE == "git.javisos.com/javis-os")
check("the server reads the old name from the image instead of naming it (test_image_tools keeps server/ free of it)",
      "ghcr.io/blogminhquy" not in (ROOT / "server/deploy_info.py").read_text(encoding="utf-8"))

# The card: words in both languages, a command that replaces exactly the image name.
js = (ROOT / "dashboard/console.js").read_text(encoding="utf-8")
vi = json.loads((ROOT / "dashboard/i18n/vi.json").read_text(encoding="utf-8"))
en = json.loads((ROOT / "dashboard/i18n/en.json").read_text(encoding="utf-8"))
keys = ("cs.ov_ghcr_move", "cs.ov_ghcr_move_info", "cs.ov_ghcr_move_vps", "cs.ov_ghcr_move_hpanel")
check("the notice exists in Vietnamese and English", all(vi.get(k) and en.get(k) for k in keys))
check("no long dash in it", not any(re.search("[\u2013\u2014]", vi[k] + en[k]) for k in keys if k in vi and k in en))
check("Hostinger steps name the tag to use", all("{to}:latest" in d.get("cs.ov_ghcr_move_hpanel", "") for d in (vi, en)))
check("the why sits behind (i), the line on the card stays short",
      len(vi.get("cs.ov_ghcr_move", "")) <= 100 and 'JavisInfo.pair(esc(window.t("cs.ov_ghcr_move_info"' in js)
check("the version card draws it from /version", "j.image_move" in js and 'window.t("cs.ov_ghcr_move"' in js
      and 'window.t("cs.ov_ghcr_move_hpanel"' in js)
check("the VPS line swaps the image name in the compose file, then restarts",
      'sed -i "s#' in js and "docker compose up -d" in js)

if fails:
    print(f"\nFAIL - test_ghcr_move: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_ghcr_move: all pass")
