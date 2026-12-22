"""A store pack is installed and loaded from its `.py` sources only (2026-12-22).

    python tests/run.py pack_sources_only      (no network)

The confirmation screen lists `.py` files and the recorded digest covers them, so nothing else in a pack may run:
  1. a zip with compiled or native code is refused at inspection, at any depth and in any letter case;
  2. the same rule runs again when the inspected copy is put in place;
  3. a cached `__pycache__` file never stands in for the source next to it when the pack's code loads;
  4. a pack of plain sources, pictures and text installs as before, with the same digest rule for installed packs.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import importlib.util
import io
import os
import py_compile
import sys
import tempfile
import zipfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-packsrc-")

import pack_install  # noqa: E402
import packs  # noqa: E402
import plugin_install  # noqa: E402
import plugins_host  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  [{str(extra)[:300]}]"))
    if not cond:
        _fails.append(name)


PLUGIN = ("def register(ctx):\n    ctx.register_tool(name='demo_src_echo', description='echo', min_mode='readonly',\n"
          "                      handler=lambda args, c: '{word}')\n")
MANIFEST = ("name: Demo\nslug: demo-src\nversion: 1.0.0\ndescription: Echo.\nauthor: Test\nenabled: true\n"
            "min_mode: readonly\ntools: [demo_src_echo]\nhooks: []\n")


def make_zip(extra=None, pid="demo.src"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("javis-pack.yaml", f'format: javis-pack\nspec: 1\nid: {pid}\nversion: 1.0.0\nname: {{en: "Demo"}}\n'
                                      "provides:\n  plugins: [plugins/demo-src]\n")
        z.writestr("plugins/demo-src/plugin.yaml", MANIFEST)
        z.writestr("plugins/demo-src/plugin.py", PLUGIN.format(word="from source"))
        z.writestr("icon.png", b"\x89PNG")
        for name, body in (extra or {}).items():
            z.writestr(name, body)
    return buf.getvalue()


# ---- 1. Inspection
for name in ("plugins/demo-src/__pycache__/plugin.cpython-312.pyc", "plugins/demo-src/helper.so", "lib/fast.pyd",
             "lib/a/b/x.DLL", "lib/x.dylib", "helper.PYC", "__PyCache__/readme.txt"):
    r = pack_install.soi(make_zip({name: b"\0\0\0\0"}), "demo.zip")
    check(f"refused at inspection: {name}", not r.get("ok") and r.get("stage") == "validate" and name in str(r.get("error")), r)
    sha = pack_install.hashlib.sha256(make_zip({name: b"\0\0\0\0"})).hexdigest()
    check(f"and it cannot be installed: {name}", not pack_install.cai(sha, sha).get("ok"))
check("the single-plugin installer follows the same list", plugin_install.pack_install.BINARY_CODE is pack_install.BINARY_CODE)

# ---- 2. The copy waiting in staging is checked again
r = pack_install.soi(make_zip(), "demo.zip")
check("a pack of sources passes inspection", r.get("ok"), r)
wrap = pack_install.staging_dir(pack_install.STAGING, r["sha256"])
late = wrap / "demo.src" / "plugins" / "demo-src" / "late.so"
late.write_bytes(b"\0")
got = pack_install.cai(r["sha256"], r["sha256"], enable=True)
check("a compiled file added after inspection stops the install", not got.get("ok") and "late.so" in str(got.get("error")), got)
check("nothing was installed", not (packs.PACKS_DIR / "demo.src").exists())

# ---- 4. A clean pack installs
r = pack_install.soi(make_zip(), "demo.zip")
got = pack_install.cai(r["sha256"], r["sha256"], enable=True)
check("the clean pack installs", got.get("ok"), got)
home = packs.PACKS_DIR / "demo.src"
check("both digests agree", pack_install._digest_ma(home) == plugins_host._digest_thu_muc(home) == packs.digest_ma("demo.src"))

# ---- 3. A stale cache does not run
src = home / "plugins" / "demo-src" / "plugin.py"
other = Path(tempfile.mkdtemp()) / "plugin.py"
other.write_text(PLUGIN.format(word="from cache"), encoding="utf-8")
cache = Path(importlib.util.cache_from_source(str(src)))
cache.parent.mkdir(exist_ok=True)
py_compile.compile(str(other), cfile=str(cache), dfile=str(src), invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
ok, why = plugins_host._pack_duoc_nap(src.parent)
check("the pack may still load: its sources are what the owner agreed to", ok, why)
check("the cached file is gone before the code loads", not cache.exists())
module = plugins_host._import_entry("demo-src", "test", src)
seen = {}
module.register(type("Ctx", (), {"register_tool": staticmethod(lambda **k: seen.update(k))})())
check("what runs is the source", seen["handler"]({}, None) == "from source", seen["handler"]({}, None))
cache.parent.mkdir(exist_ok=True)
cache.write_bytes(b"\0")
check("channel code follows the same rule", packs.code_allowed("demo.src")[0] and not cache.exists())

print()
print(f"{len(_fails)} failed" if _fails else "all passed")
sys.exit(1 if _fails else 0)
