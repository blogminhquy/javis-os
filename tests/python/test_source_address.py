"""Old GitHub addresses of Javis's own repositories start from git.javisos.com (0.685.0).

    python tests/run.py source_address

No network. Connections saved before the move, and Store packs built before it, keep the GitHub addresses they were
created with; the GitHub account behind them can go away, so a connector must start from git.javisos.com instead.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-source-address-"))

import source_address  # noqa: E402

_fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        _fails.append(name)


R = source_address.rewrite
check("a Store MCP package moves to the store's raw address",
      R("--package=https://raw.githubusercontent.com/blogminhquy/javis-store/main/mcp/nhanh-mcp-1.0.0-aa47d76.tgz")
      == "--package=https://git.javisos.com/javis-store/raw/mcp/nhanh-mcp-1.0.0-aa47d76.tgz")
check("a Javis OS raw file moves too",
      R("https://raw.githubusercontent.com/blogminhquy/javis-os/main/system/ucp-agent-profile.json")
      == "https://git.javisos.com/javis-os/raw/system/ucp-agent-profile.json")
check("a pinned javis-zalo tag becomes the archive of the same tag",
      R("https://codeload.github.com/blogminhquy/javis-zalo/tar.gz/refs/tags/v1.13.0")
      == "https://git.javisos.com/javis-zalo/archive/v1.13.0.tar.gz")
for other in ("https://raw.githubusercontent.com/someone/else/main/a.json",
              "https://codeload.github.com/someone/javis-like/tar.gz/refs/tags/v1.0.0",
              "git+https://github.com/googleads/google-ads-mcp.git", "-y", "", None, 3):
    check(f"other values are left alone: {other!r}", R(other) == other)

# The router behind git.javisos.com serves exactly these paths (see the javisos-git Worker).
catalog = json.loads((ROOT / "system" / "mcp-catalog.json").read_text(encoding="utf-8"))
zalo = next(c for c in catalog["connectors"] if c["id"] == "zalo")
check("the rewritten zalo address is the one the catalog pins",
      R("https://codeload.github.com/blogminhquy/javis-zalo/tar.gz/refs/tags/v1.16.0") in zalo["args"])

# Through the real launch path: a saved connection keeps its old args on disk, the launch gets the new address.
import mcp_store  # noqa: E402

old_pkg = "--package=https://raw.githubusercontent.com/blogminhquy/javis-store/main/mcp/haravan-mcp-0.1.0-c915ce0.tgz"
cid, _ = mcp_store.add_connection("custom", {
    "label": "haravan-old", "command": "npx", "args": ["-y", old_pkg, "haravan-mcp"],
    "env": {"PROFILE_URL": "https://raw.githubusercontent.com/blogminhquy/javis-os/main/system/ucp-agent-profile.json",
            "OTHER": "https://example.com/x"}})
r = next(x for x in mcp_store.resolved(enabled_only=False) if x["id"] == cid)
check("launch args of an old Store connector use git.javisos.com",
      r["args"] == ["-y", source_address.rewrite(old_pkg), "haravan-mcp"], r["args"])
check("launch env values are rewritten too, others kept",
      r["env"].get("PROFILE_URL") == "https://git.javisos.com/javis-os/raw/system/ucp-agent-profile.json"
      and r["env"].get("OTHER") == "https://example.com/x", r["env"])

if _fails:
    print(f"\nFAIL - test_source_address: {len(_fails)} failed: {_fails}")
    raise SystemExit(1)
print("\nOK - test_source_address")
