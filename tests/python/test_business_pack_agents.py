"""The real javis.business pack on this core: agents and handed channels are live (2026-12-22).

    python tests/run.py business_pack_agents      (no network; skipped when the pack's repo is not next to this one)

The paid plugin is not part of this repo. When its checkout is found (JAVIS_BUSINESS_DIR, default ../w-biz-license or
../javis-business next to this repo), the pack is installed with the core's real installer, on a throwaway licence key
from the pack's own test helpers, and:
1. the plugin sees the kinds "agent" and "channel_account" on this core: `agents_declared` and `channels_declared`
   become true, and the provider declared both;
2. an agent "use" question for a person of a team with that right is answered yes by the pack through
   access.agent_allowed, and no for a person without it; the owner is always yes.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import importlib.util
import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

CANDIDATES = [os.environ.get("JAVIS_BUSINESS_DIR") or "", str(ROOT.parent / "w-biz-license"),
              str(ROOT.parent / "javis-business")]
REPO = next((Path(p) for p in CANDIDATES if p and (Path(p) / "packs" / "javis.business").is_dir()), None)
if REPO is None:
    print("skip: the javis.business pack is not next to this repo (set JAVIS_BUSINESS_DIR)")
    print("\nALL OK")
    raise SystemExit(0)
PACK = REPO / "packs" / "javis.business"

_STATE = Path(tempfile.mkdtemp(prefix="javis-business-pack-agents-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ["BRAINS_DIR"] = str(_STATE / "brains")
(_STATE / "brains" / "Shop").mkdir(parents=True)

import config as c      # noqa: E402
import main             # noqa: E402,F401
import access           # noqa: E402
import identity         # noqa: E402
import pack_install     # noqa: E402
import plugins_host     # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


s = c.read_settings()
s["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(s)

spec = importlib.util.spec_from_file_location("javis_business_test_license", REPO / "tests" / "javis.business" /
                                              "_license.py")
lic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lic)
key = lic.Key("core-test")
lic.trust(key)
lic.seed(_STATE, key)


def zip_dir(d: Path) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for f in sorted(d.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.writestr(f.relative_to(d).as_posix(), f.read_bytes())
    return b.getvalue()


st = pack_install.soi(zip_dir(PACK), "javis-business.zip")
check("the pack is staged", st.get("ok"), st)
r = pack_install.cai(st["staging_id"], st["sha256"], enable=True)
check("the pack is installed", r.get("ok"), r)
plugins_host.invalidate()
ent = plugins_host._load_all(None, scope_vault=False)
business = next((getattr(lp.ctx, "business", None) for lp in ent["plugins"] if lp.slug == "javis.business"), None)
check("the plugin loaded", business is not None, ent.get("errors"))
if business is None:
    print(f"\nFAILED: {_fails}")
    raise SystemExit(1)

# 1. the kinds are live
check("agents_declared is true on this core", business.agents_declared is True)
check("channels_declared is true on this core", business.channels_declared is True)
check("the provider declared both kinds", {"agent", "channel_account"} <= set(access.provider_kinds()),
      access.provider_kinds())

# 2. an agent question answered by the pack
business.set_settings("owner", {"sub_brain_parent": "Shop"})
made = business.create_team("owner", "Du an")
business.update_team("owner", made["id"], rights={"agents": {"agents": "use"}, "brain": {"read": {"Shop": True}}})
business.create_person("owner", "tam", name="Tam", password="matkhau-tam-1", level="staff", teams=[made["id"]])
business.create_person("owner", "an", name="An", password="matkhau-an-1", level="staff")
TAM, AN = identity.user("tam", "session"), identity.user("an", "session")
check("a person with the right: use yes", access.agent_allowed(TAM, "agent", "use", "Shop", "ban-hang") is True)
check("... edit no", access.agent_allowed(TAM, "agent", "edit", "Shop", "ban-hang") is False)
check("a person without it: no", access.agent_allowed(AN, "agent", "use", "Shop", "ban-hang") is False)
check("the owner: yes", access.agent_allowed(identity.owner("session"), "agent", "delete", "Shop", "x") is True)
check("a channel not handed: manage no", access.channel_account_allowed(TAM, "telegram:acc_a") is False)

if _fails:
    print(f"\nFAILED: {_fails}")
    raise SystemExit(1)
print("\nALL OK")
