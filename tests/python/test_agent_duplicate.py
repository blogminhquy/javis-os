"""Duplicating an assistant makes a new one with the same settings and none of the history (2026-12-21).

    python tests/run.py agent_duplicate

Real routes on a temporary brain, no engine. Checks that the copy keeps role, instructions, skills, model, thinking
level, tags, documents, links and picture; gets a new name and file; never overwrites an existing assistant; does not
carry the pin or the system mark; and that Javis Core, a bad slug and a missing assistant are refused.
"""
from _paths import ROOT, SERVER  # noqa: F401
import os
import tempfile
from pathlib import Path

state = tempfile.mkdtemp(prefix="javis-agent-dup-")
os.environ["JAVIS_STATE_DIR"] = state
os.environ["BRAINS_DIR"] = str(Path(state) / "brains")
os.environ["JAVIS_SESSIONS_DB"] = str(Path(state) / "sessions.db")

import main  # noqa: E402
import javis_core  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:400]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


app = FastAPI()
app.post("/agents")(main.save_agent)
app.get("/agents")(main.list_agents)
app.post("/agents/duplicate")(main.duplicate_agent)
client = TestClient(app)


def dup(slug):
    return client.post("/agents/duplicate", data={"slug": slug, "brain": "brain"})


def md(slug):
    return main._read_md(main._agents_dir("brain") / f"{slug}.md")


r = client.post("/agents", data={"name": "Báo giá", "role": "Viết báo giá cho khách", "skills": "notes, query-wiki",
                                 "prompt": "Bạn viết báo giá ngắn gọn.", "brain": "brain", "reasoning": "medium",
                                 "avatar_shape": "pentagon", "avatar_palette": "pink", "tags": '["ban-hang"]'})
check("the original is saved", r.status_code == 200 and r.json().get("ok"), r.text)
src = r.json()["slug"]
# What other screens write into the same file: a document, a link, the pin.
path = main._agents_dir("brain") / f"{src}.md"
meta, body = main._read_md(path)
meta.update({"pinned": True, "files": [{"id": "f1", "path": "sources/bang-gia.md", "name": "Bảng giá"}],
             "links": [{"id": "l1", "url": "https://example.invalid/gia", "title": "Giá"}], "custom_key": "kept"})
main._write_md(path, meta, body)
meta, body = md(src)

r = dup(src)
check("the copy is made", r.status_code == 200 and r.json().get("ok"), r.text)
new = r.json()
cm, cb = md(new["slug"])
check("it has a new file name", new["slug"] != src and (main._agents_dir("brain") / f"{new['slug']}.md").is_file(), new)
check("its name ends with the copy mark", new["name"].startswith("Báo giá (") and cm["name"] == new["name"], new)
check("the slug is plain ASCII", new["slug"].isascii() and " " not in new["slug"], new["slug"])
check("the instructions are the same", cb == body and body.strip())
for key in ("role", "skills", "model", "model_provider", "reasoning", "files", "links", "custom_key", "tags", "avatar"):
    check(f"it keeps {key}", cm.get(key) == meta.get(key), (cm.get(key), meta.get(key)))
check("the picture is the original's", cm["avatar"] == {"shape": "pentagon", "palette": "pink"}, cm.get("avatar"))
check("the pin is not carried over", "pinned" not in cm)
check("the copy says it is an agent with its own slug", cm["type"] == "agent" and cm["slug"] == new["slug"])
check("the original is untouched", md(src) == (meta, body))
listed = [a["slug"] for a in client.get("/agents", params={"brain": "brain"}).json()["agents"]]
check("both show in the list", src in listed and new["slug"] in listed, listed)

r2 = dup(src)
again = r2.json()
check("a second copy gets another file, the first copy is not overwritten",
      r2.status_code == 200 and again["slug"] not in (src, new["slug"]) and md(new["slug"]) == (cm, cb), again)
check("and another name", again["name"] != new["name"], again)

# A default picture comes from the slug: the copy still looks like the original.
r = client.post("/agents", data={"name": "Plain", "brain": "brain"})
plain = r.json()["slug"]
pm, pb = md(plain)
pm.pop("avatar", None)
main._write_md(main._agents_dir("brain") / f"{plain}.md", pm, pb)
import agent_avatar  # noqa: E402
want = agent_avatar.for_agent(pm, plain)
c = dup(plain).json()
check("a default picture is kept too", md(c["slug"])[0]["avatar"] == want, (md(c["slug"])[0].get("avatar"), want))

# An imported English label follows the copy.
em, eb = md(plain)
em["name_en"] = "Plain helper"
main._write_md(main._agents_dir("brain") / f"{plain}.md", em, eb)
c2 = dup(plain).json()
check("the English label is marked as a copy", md(c2["slug"])[0].get("name_en") == "Plain helper (copy)")

# Refusals.
check("a bad slug is refused", dup("../x").status_code == 400)
check("a missing assistant is 404", dup("khong-co").status_code == 404)
core = next(iter(getattr(javis_core, "CORE_SLUGS", None) or [getattr(javis_core, "CORE_SLUG", "javis-core")]))
before = sorted(p.name for p in main._agents_dir("brain").glob("*.md"))
rc = dup(core)
check("Javis Core cannot be duplicated", rc.status_code >= 400 and javis_core.is_core_slug(core), (core, rc.status_code))
check("and nothing was written", sorted(p.name for p in main._agents_dir("brain").glob("*.md")) == before)

# The dashboard has the button and both languages name it.
import json  # noqa: E402
ws = (Path(ROOT) / "dashboard" / "workspace.js").read_text(encoding="utf-8")
check("the Partners page has the button", 'id="wsDup"' in ws and '"/agents/duplicate"' in ws)
for lang in ("vi", "en"):
    d = json.loads((Path(ROOT) / "dashboard" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    check(f"{lang} names the button", d.get("ws.duplicate") and d.get("ws.duplicate_fail"))

print()
if fails:
    print(f"{len(fails)} FAIL: {fails}")
    raise SystemExit(1)
print("ALL OK")
