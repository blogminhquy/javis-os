"""A Store pack channel names and draws the networks it reaches (`NETWORK_LOGOS`), for the inbox's chat logos.

    python tests/run.py pack_network_logos

No network. A pack channel bridging marketplaces (Pancake: Shopee, Lazada, TikTok Shop...) declares a logo and a
display name per network; the channel list (`cho_giao_dien`, served to the inbox and the Chatbot page) carries them
as `network_logos`, cleaned entry by entry:
1. a good entry keeps its filtered logo, name and color,
2. a logo with a script is refused but the network keeps its name; a bad color is dropped,
3. a bad network id, a non-dict entry, and an entry with neither name nor logo are dropped,
4. core channels carry an empty list, and a module whose table is not a dict carries none.
"""
from _paths import ROOT, SERVER  # noqa: F401
import json
import os
import tempfile
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="javis-pack-net-logos-")
os.environ["JAVIS_STATE_DIR"] = STATE

import main  # noqa: E402,F401
import packs  # noqa: E402
import channels  # noqa: E402
from plugins_host import _digest_thu_muc  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


DEMO = '''
from channels import KenhSpec
SPEC = KenhSpec(id="marketbridge", nhan="Market Bridge", kind="bot")

class Transport:
    pass

NETWORK_LOGOS = {
    "shopee": {"nhan": "Shopee", "mau": "#EE4D2D", "logo_svg": '<path fill="#EE4D2D" d="M2 2h20v20H2z"/>'},
    "tiktok_shop": {"nhan": {"vi": "TikTok Shop", "en": "TikTok Shop"}, "mau": "red;x",
                    "logo_svg": '<path d="M1 1h2v2H1z" onload="alert(1)"/>'},
    "tokopedia": {"nhan": "Tokopedia"},
    "Bad Id!": {"nhan": "Nope", "logo_svg": '<path d="M1 1h1v1H1z"/>'},
    "empty": {"mau": "#000"},
    "notadict": "Shopee",
}
'''
d = Path(STATE) / "packs" / "market-pack"
(d / "channels").mkdir(parents=True)
(d / "javis-pack.yaml").write_text(
    "format: javis-pack\nspec: 1\nid: market-pack\nversion: 1.0.0\nname: {vi: M, en: M}\ndescription: {vi: M}\n"
    "compat: {app: \">=0.1.0\"}\nprovides:\n  channels: [channels/marketbridge.py]\n", encoding="utf-8")
(d / "channels" / "marketbridge.py").write_text(DEMO, encoding="utf-8")
packs.LEDGER.write_text(json.dumps({"market-pack": {"enabled": True, "code_digest": _digest_thu_muc(d)}}))
packs.invalidate()

ui = {k["id"]: k for k in channels.cho_giao_dien()}
check("0. the pack channel is listed", "marketbridge" in ui, list(ui))
nets = {n["id"]: n for n in (ui.get("marketbridge") or {}).get("network_logos") or []}
sh = nets.get("shopee") or {}
check("1. a good entry keeps its filtered logo, name and color", sh.get("nhan") == "Shopee" and sh.get("mau") == "#EE4D2D"
      and sh.get("logo_svg", "").startswith("<path") and 'd="M2 2h20v20H2z"' in sh["logo_svg"], sh)
ts = nets.get("tiktok_shop") or {}
check("2. a logo with a script is refused, the {vi, en} name stays", ts.get("logo_svg") == "" and ts.get("nhan") == "TikTok Shop",
      ts)
check("2. a color that is not a hex color is dropped", ts.get("mau") == "", ts)
check("2. a name-only network is kept", (nets.get("tokopedia") or {}).get("nhan") == "Tokopedia"
      and nets["tokopedia"]["logo_svg"] == "", nets.get("tokopedia"))
check("3. bad ids, non-dicts and empty entries are dropped", set(nets) == {"shopee", "tiktok_shop", "tokopedia"},
      sorted(nets))
check("4. core channels carry an empty list", all(ui[k].get("network_logos") == [] for k in ui if not ui[k].get("pack")),
      [k for k in ui if not ui[k].get("pack") and ui[k].get("network_logos")])
check("4. a table that is not a dict gives nothing", channels._network_logos(type("M", (), {"NETWORK_LOGOS": [1]})) == [])

print()
print("FAILED: " + ", ".join(fails) if fails else "all ok")
raise SystemExit(1 if fails else 0)
