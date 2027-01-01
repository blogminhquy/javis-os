"""The Partners page of an account on the owner's own page (2026-12-31, server/member_agents.py).

    python tests/run.py member_agents_page      (no network)

Contract:
1. GET /me/agents: only what the account may use, with its picture and tags, its OWN pin, last chat, unread and running
   marks, and `can` (may it make a partner in this brain). A workflow gives step names, never a step's task, and names a
   step's partner only when the account may use that partner. No instructions anywhere in the answer.
2. GET /me/agents/get: of a partner it may use but did not make, no instructions and no list of the brain's skills; of
   one it made and may edit, the whole form. No slug: the empty form, only with the right to make one. A partner it may
   not use, a brain it may not open, Javis Core and a bad slug answer 404.
3. POST /me/agents/save: a draft outside the brain, never a file in it; no right 403; a name already there 409; a partner
   it did not make 404; any field that is not the form's 400; the model and other keys of its own file stay.
4. Pins: its own, for an item it may use; another account and the brain's file never change.
5. Pictures: only one that a partner it may use wears.
6. Chats: `channel` keeps one partner's, "web" leaves out the listed partners' (one no longer usable comes back);
   unread counts from the first read mark, only on its own chats; another account's chat answers 404.
7. Search: only its own chats, only their words and answers, only in a brain it may open.
8. The partner's turn names its skills and documents, never a private one, one outside the brain, or a link.
9. Every new route answers the owner 400 and a stranger 401 or 403.
10. A new partner under the file name of one the account does not see gets the next free name and never hears of it; what
   nobody sees in a text is dropped; a form that is refused leaves no draft; the instructions hold what a turn is given.
11. A picture asks only about the partners wearing it, and a list of chats only about the partners it has chats with.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-member-agents-page-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
SHOP, KHO = _BRAINS / "Shop", _BRAINS / "Kho"
for d in (_STATE, SHOP / "agents", SHOP / "workflows", SHOP / "skills", SHOP / "notes", KHO / "agents", _BRAINS / "Brain Default"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import access               # noqa: E402
import account_agents       # noqa: E402
import accounts             # noqa: E402
import avatar_upload        # noqa: E402
import config as c          # noqa: E402
import main                 # noqa: E402
import member_agents        # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:500]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


SECRET = "GIA-VON-BI-MAT"
OWNER_PW = "matkhau-chu-1"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(OWNER_PW)))}
c.write_settings(cfg)
accounts.create("lan", "Lan", "matkhau-lan-1")
accounts.create("minh", "Minh", "matkhau-minh-1")
access.clear_provider()
access.set_loader(None)

PIC, OTHER_PIC = "a" * 20 + ".png", "b" * 20 + ".png"
avatar_upload.DIR.mkdir(parents=True, exist_ok=True)
for n in (PIC, OTHER_PIC):
    (avatar_upload.DIR / n).write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
(SHOP / "agents" / "ban-hang.md").write_text(
    "---\nname: Ban hang\nrole: Tu van khach\ntags: [Sale]\npinned: true\nmodel: secret-model\n"
    f"skills: [bao-gia]\navatar:\n  shape: circle\n  image: {PIC}\n---\n{SECRET} noi ngan gon.\n", encoding="utf-8")
(SHOP / "agents" / "ke-toan.md").write_text(f"---\nname: Ke toan\navatar:\n  image: {OTHER_PIC}\n---\n{SECRET}\n", encoding="utf-8")
(SHOP / "workflows" / "chot-don.md").write_text(
    "---\nname: Chot don\nstatus: active\nsteps:\n"
    f"- name: Doc tin\n  agent: ban-hang\n  task: {SECRET} buoc mot\n- name: Tinh tien\n  agent: ke-toan\n  task: {SECRET}\n---\n",
    encoding="utf-8")
(KHO / "agents" / "thu-kho.md").write_text(f"---\nname: Thu kho\n---\n{SECRET}\n", encoding="utf-8")

AGENT = {("minh", "agent", "use", "ban-hang"), ("minh", "agent", "use", "soan-bao-gia"), ("minh", "workflow", "use", "*"), ("minh", "agent", "edit", "*"),
         ("minh", "agent", "delete", "*"), ("lan", "agent", "use", "ban-hang")}
BRAIN = {("minh", "Shop"), ("lan", "Shop")}


ASKED = []


def provider(q):
    ASKED.append(dict(q))
    kind, uid = q.get("kind"), q.get("user_id")
    if kind == "agent":
        return any((uid, q["what"], q["action"], it) in AGENT for it in (q.get("item"), "*"))
    if kind == "brain":
        return (uid, q.get("brain")) in BRAIN
    if kind == "brain_write":
        return False
    return kind in ("route", "socket", "channel")


access.set_provider(provider, "biz", kinds=["agent"])
H = {"host": "localhost"}


def sign_in(user, pw):
    client = TestClient(main.app)
    return client, client.post("/auth/login", data={"username": user, "password": pw}, headers=H).status_code


minh, s1 = sign_in("minh", "matkhau-minh-1")
lan, s2 = sign_in("lan", "matkhau-lan-1")
owner, s3 = sign_in("admin", OWNER_PW)
check("everyone signs in", (s1, s2, s3) == (200, 200, 200), (s1, s2, s3))
B = str(SHOP)


def listed(cl=None, brain=B):
    return (cl or minh).get("/me/agents?brain=" + brain, headers=H)


# ---- 1. the list ----
r = listed()
d = r.json()
a = (d.get("agents") or [{}])[0]
check("1. only the partner it may use", [x["slug"] for x in d.get("agents", [])] == ["ban-hang"], r.text)
check("1. its picture and tags", a.get("tags") == ["Sale"] and a.get("avatar", {}).get("image") == PIC and a.get("tag_keys"), a)
check("1. the owner's pin is not its pin", a.get("pinned") is False, a)
check("1. no chat yet: no time, nothing unread, nothing running", (a.get("last_chat_at"), a.get("unread"), a.get("running")) == (0, 0, False), a)
check("1. may make a partner here", d.get("can", {}).get("agent") is True and d.get("can", {}).get("workflow") is False, d.get("can"))
check("1. ... lan may not", listed(lan).json().get("can", {}).get("agent") is False)
wf = (d.get("workflows") or [{}])[0]
check("1. a workflow gives its steps by name", [s["name"] for s in wf.get("steps", [])] == ["Doc tin", "Tinh tien"], wf)
check("1. a step names only a partner it may use", [s["agent"] for s in wf.get("steps", [])] == ["ban-hang", ""], wf)
check("1. no instructions, model or step task in the answer", SECRET not in r.text and "secret-model" not in r.text, r.text)
check("1. the folder its routes take back", d.get("brain_path") and Path(d["brain_path"]).resolve() == SHOP.resolve(), d.get("brain_path"))
r = minh.get("/me/agents?brain=*", headers=H)
check("1. every brain: no instructions either, and nothing of a brain it may not open", SECRET not in r.text
      and "Thu kho" not in r.text and r.json()["agents"][0].get("brain_ui", "").startswith("path:"), r.text)

# ---- 2. one partner ----
get = lambda cl, slug, brain=B: cl.get(f"/me/agents/get?brain={brain}&slug={slug}", headers=H)  # noqa: E731
r = get(minh, "ban-hang")
card = r.json().get("agent") or {}
check("2. a partner of the owner: a card", r.status_code == 200 and card.get("name") == "Ban hang" and card.get("editable") is False, r.text)
check("2. ... with no instructions, model or skills list of the brain", SECRET not in r.text and "secret-model" not in r.text
      and "prompt" not in card and r.json().get("skills") == [], r.text)
check("2. ... its skills by name", card.get("skill_names") == ["bao-gia"], card)
for slug in ("ke-toan", "khong-co", "javis-core", "..%2Fnotes%2Fx", "a%00b"):
    r = get(minh, slug)
    check(f"2. {slug}: 404", r.status_code == 404 and SECRET not in r.text, r.text)
check("2. a brain it may not open: 404", get(minh, "thu-kho", str(KHO)).status_code == 404)
check("2. the empty form with the right to make one", get(minh, "").json().get("agent", 1) is None)
check("2. ... without it 403", get(lan, "").status_code == 403)


# ---- 3. save ----
def save(cl=minh, brain=B, **form):
    return cl.post("/me/agents/save", json={"brain": brain, **form}, headers=H)


before = sorted(p.name for p in (SHOP / "agents").iterdir())
r = save(name="Soạn báo giá", role="Lap bao gia", prompt="Viet ngan.\nDong hai.", skills=["bao-gia"],
         avatar={"shape": "square", "palette": "cam", "color": "#112233", "eye": "trang", "eyeColor": "#112233", "eyeSize": 1})
new = r.json().get("slug")
check("3. a new partner is made", r.status_code == 200 and new and r.json().get("pending") is True, r.text)
check("3. ... as a draft: no file in the brain", sorted(p.name for p in (SHOP / "agents").iterdir()) == before)
mine = {x["slug"]: x for x in listed().json()["agents"]}.get(new) or {}
check("3. ... in its list, waiting, its own to edit and delete", mine.get("pending") and mine.get("edit") and mine.get("delete"), mine)
check("3. ... not in anyone else's", new not in listed(lan).text)
r = get(minh, new)
got = r.json().get("agent") or {}
check("3. ... the whole form comes back", got.get("editable") and got.get("prompt") == "Viet ngan.\nDong hai." and got.get("skills") == ["bao-gia"], r.text)
check("3. ... never to another account", get(lan, new).status_code == 404)
draft = account_agents.draft_file("Shop", "agent", new)
text = draft.read_text(encoding="utf-8").replace("---\n", "---\nmodel: giu-nguyen\n", 1)
draft.write_text(text, encoding="utf-8")
r = save(slug=new, name="Soạn báo giá", role="Moi", prompt="Khac", skills=[], avatar={})
kept = account_agents.draft_file("Shop", "agent", new).read_text(encoding="utf-8")
check("3. a change keeps the keys the form does not have", r.status_code == 200 and "model: giu-nguyen" in kept and "Khac" in kept, (r.text, kept))
for name, form, want in (
        ("no name", {"name": "  "}, 400), ("the name of Javis Core", {"name": "Javis Core"}, 400),
        ("the name of a partner of the brain", {"name": "Ban hang"}, 409), ("its own name again", {"name": "Soạn báo giá"}, 409),
        ("a partner it did not make", {"slug": "ban-hang", "name": "Ban hang", "prompt": "x"}, 404),
        ("a path as slug", {"slug": "../notes/x", "name": "X"}, 404), ("Javis Core", {"slug": "javis-core", "name": "X"}, 404),
        ("a field of the owner's form", {"name": "Y", "model": "x"}, 400), ("an uploaded picture", {"name": "Y", "avatar": {"image": OTHER_PIC}}, 400),
        ("a skill that is a path", {"name": "Y", "skills": ["../x"]}, 400), ("text that is not text", {"name": ["Y"]}, 400),
        ("a role of two lines", {"name": "Y", "role": "a\nskills: [x]"}, 400), ("a text too long", {"name": "Y", "prompt": "x" * 12001}, 400),
        ("a damaged color", {"name": "Y", "avatar": {"palette": "custom", "color": "red;}"}}, 400)):
    r = save(**form)
    check(f"3. {name}: {want}", r.status_code == want and r.json().get("ok") is False and r.json().get("error"), (r.status_code, r.text))
check("3. no right to make one: 403", save(lan, name="Cua Lan").status_code == 403)
check("3. a brain it may not open: 404", save(brain=str(KHO), name="Y").status_code == 404)
check("3. the owner's partner is as it was", "secret-model" in (SHOP / "agents" / "ban-hang.md").read_text(encoding="utf-8")
      and sorted(p.name for p in (SHOP / "agents").iterdir()) == before)
r = minh.post("/me/agents/delete", json={"brain": B, "what": "agent", "slug": new}, headers=H)
check("3. it deletes what it made", r.status_code == 200 and new not in listed().text, r.text)


# ---- 4. pins ----
def pin(cl=minh, **form):
    return cl.post("/me/agents/pin", json={"brain": B, "what": "agent", **form}, headers=H)


raw = (SHOP / "agents" / "ban-hang.md").read_bytes()
check("4. it pins one it may use", pin(slug="ban-hang", on=True).status_code == 200 and listed().json()["agents"][0]["pinned"] is True)
check("4. ... for itself only", listed(lan).json()["agents"][0]["pinned"] is False)
check("4. ... the brain's file is untouched", (SHOP / "agents" / "ban-hang.md").read_bytes() == raw)
check("4. one it may not use: 404", pin(slug="ke-toan", on=True).status_code == 404 and pin(slug="khong-co", on=True).status_code == 404)
check("4. a bad kind: 400", pin(slug="ban-hang", what="skill", on=True).status_code == 400)
check("4. and off again", pin(slug="ban-hang", on=False).status_code == 200 and listed().json()["agents"][0]["pinned"] is False)

# ---- 5. pictures ----
check("5. the picture of a partner it may use", minh.get("/me/agents/avatar/" + PIC, headers=H).status_code == 200)
check("5. ... of one it may not: 404", minh.get("/me/agents/avatar/" + OTHER_PIC, headers=H).status_code == 404)
check("5. a name that is no picture: 404", minh.get("/me/agents/avatar/settings.json", headers=H).status_code == 404)

# ---- 6. chats ----
store = main.get_store()


def chat(cl, agent=None):
    return cl.post("/me/sessions/new", json={"brain": B, **({"agent": agent} if agent else {})}, headers=H).json().get("id")


ids = lambda cl, extra="": [s["id"] for s in cl.get("/me/sessions?brain=" + B + extra, headers=H).json()["sessions"]]  # noqa: E731
with_partner, plain = chat(minh, "ban-hang"), chat(minh)
store.append_message(with_partner, "user", "gia bao nhieu")
store.append_message(with_partner, "assistant", "Dang la 100")
store.append_message(plain, "user", "chao")
lans = chat(lan, "ban-hang")
store.append_message(lans, "user", "cau hoi rieng cua lan")
owners = store.create_session(brain=str(SHOP.resolve()), engine="", channel="agent:ban-hang")
store.append_message(owners, "user", "loi chu noi rieng")
check("6. one partner's chats", ids(minh, "&channel=member-agent:ban-hang") == [with_partner], ids(minh, "&channel=member-agent:ban-hang"))
check("6. the Chat page leaves them out", ids(minh, "&channel=web") == [plain], ids(minh, "&channel=web"))
check("6. with no channel, all of its own", sorted(ids(minh)) == sorted([with_partner, plain]))
check("6. the owner's channel gives nothing", ids(minh, "&channel=agent:ban-hang") == [])
AGENT.discard(("minh", "agent", "use", "ban-hang"))
check("6. a partner taken back: its chat shows on the Chat page again", with_partner in ids(minh, "&channel=web"))
AGENT.add(("minh", "agent", "use", "ban-hang"))
now = listed().json()["agents"][0]
check("6. never opened since: a time, nothing unread", now["last_chat_at"] > 0 and now["unread"] == 0, now)
check("6. its read mark", minh.post(f"/me/sessions/{with_partner}/read", headers=H).status_code == 200)
store.append_message(with_partner, "assistant", "Con hang")
now = listed().json()["agents"][0]
check("6. an answer after it counts", now["unread"] == 1, now)
told = []


async def hear(frame):
    told.append(frame)


check("6. ... on its row too", [s.get("unread") for s in minh.get("/me/sessions?brain=" + B + "&channel=member-agent:ban-hang", headers=H).json()["sessions"]] == [True])
check("6. ... not when that chat is on screen", minh.get(f"/me/agents?brain={B}&skip={with_partner}", headers=H).json()["agents"][0]["unread"] == 0)
check("6. ... and not for another account", listed(lan).json()["agents"][0]["unread"] == 0)
main._MEMBER_SOCKETS["minh"], main._MEMBER_SOCKETS["lan"] = {"tab": hear}, {"tab": hear}
seen = [minh.post(f"/me/sessions/{with_partner}/read", headers=H).json().get("was_unread") for _ in range(2)]
check("6. reading it tells its own open pages, once", seen == [True, False] and told == [{"type": "session_read", "session_id": with_partner}], (seen, told))
main._MEMBER_SOCKETS.clear()
main._MEMBER_RUNNING.add(with_partner) if isinstance(main._MEMBER_RUNNING, set) else main._MEMBER_RUNNING.__setitem__(with_partner, 1)
check("6. a turn running now", listed().json()["agents"][0]["running"] is True and listed(lan).json()["agents"][0]["running"] is False)
main._MEMBER_RUNNING.discard(with_partner) if isinstance(main._MEMBER_RUNNING, set) else main._MEMBER_RUNNING.pop(with_partner, None)
for whose, sid in (("another account's", lans), ("the owner's", owners), ("no", "khong-co")):
    check(f"6. {whose} chat cannot be marked: 404", minh.post(f"/me/sessions/{sid}/read", headers=H).status_code == 404)
item = main._member_inbox_item("minh", {"id": "n1", "title": "x", "session_id": with_partner})
check("6. a notice of a chat with a partner names the partner and brain", item.get("channel") == "agent:ban-hang"
      and str(item.get("brain_ui", "")).startswith("path:"), item)
item = main._member_inbox_item("minh", {"id": "n1", "title": "x", "session_id": lans, "channel": "agent:ban-hang"})
check("6. ... never of another account's chat", not item.get("session_id") and "channel" not in item, item)

# ---- 7. search ----
find = lambda cl, q, brain=B: [h["session_id"] for h in (cl.get(f"/me/chat-search?q={q}&brain={brain}", headers=H).json().get("results") or [])]  # noqa: E731
store.append_message(with_partner, "tool", "ketquacongcu trong")
check("7. its own words", with_partner in find(minh, "nhieu"), find(minh, "nhieu"))
check("7. not another account's or the owner's", find(minh, "rieng") == [] and find(lan, "rieng") == [lans], (find(minh, "rieng"), find(lan, "rieng")))
check("7. not what a tool returned", find(minh, "ketquacongcu") == [])
check("7. one partner's chats only", minh.get(f"/me/chat-search?q=chao&brain={B}&channel=member-agent:ban-hang", headers=H).json()["results"] == [])
check("7. a brain it may not open: 404", minh.get(f"/me/chat-search?q=x&brain={KHO}", headers=H).status_code == 404)
check("7. the store: a malformed account finds nothing", store.search("nhieu", user_id="../x") == [] and store.search("nhieu", user_id="owner") == [])

# ---- 8. the partner's turn ----
(SHOP / "agents" / "ban-hang.md").write_text(
    "---\nname: Ban hang\nskills: [bao-gia]\nassets:\n  files:\n  - path: notes/gia.md\n  - path: memory/conversations/rieng.md\n"
    f"  - path: ../Kho/x.md\n  - path: {_TMP}/ngoai.md\n  links:\n  - url: https://vi-du.test/{SECRET}\n---\nNoi ngan.\n", encoding="utf-8")
block = account_agents.persona_block(SHOP, "ban-hang", "minh")
check("8. the turn names its skills", "javis_use_skill" in block and "bao-gia" in block, block)
check("8. ... and its documents of this brain", "notes/gia.md" in block, block)
check("8. ... never a link, a path out of the brain or a private folder", SECRET not in block and "ngoai.md" not in block
      and "../Kho" not in block and "rieng.md" not in block, block)

# ---- 10. names, texts and a refused form ----
made = lambda r: r.json().get("slug") if r.status_code == 200 else r.text  # noqa: E731
r = save(name="Ke toan", prompt="cua minh")
check("10. the name of a partner it does not see: the next free file name", made(r) == "ke-toan-2" and SECRET not in r.text, r.text)
AGENT.add(("minh", "agent", "use", "*"))
one, two = save(name="\U0001F600"), save(name="\U0001F680")
check("10. two names with no letter are two partners", one.status_code == two.status_code == 200 and made(one) != made(two), (one.text, two.text))
r = save(name="G\u200bia\u202e", role="a\ue000b", prompt="x\u200by \U0001F469\u200d\U0001F4BB")
got = get(minh, made(r)).json().get("agent") or {}
check("10. what nobody sees is dropped, an emoji stays whole", (got.get("name"), got.get("role"), got.get("prompt"))
      == ("Gia", "ab", "xy \U0001F469\u200d\U0001F4BB"), got)
r = minh.post("/me/agents/save", content=b'{"brain": "' + B.encode() + b'", "name": "Nua\\ud800", "prompt": "\\udfff z"}', headers={**H, "content-type": "application/json"})
check("10. half a character is dropped, and the owner's list still opens", r.status_code == 200 and get(minh, made(r)).json()["agent"]["name"] == "Nua"
      and owner.get("/account-items?brain=" + B, headers=H).status_code == 200, r.text)
n = len(list(account_agents.draft_path("Shop", "agent", "x").parent.glob("*.md")))
r = minh.post("/me/agents/save", content=b'{"brain": "' + B.encode() + b'", "name": "Mat to", "avatar": {"eyeSize": 1e400}}', headers={**H, "content-type": "application/json"})
check("10. a size that is no number: 400, and no draft is left", r.status_code == 400
      and len(list(account_agents.draft_path("Shop", "agent", "x").parent.glob("*.md"))) == n, r.text)
full = "x" * (account_agents.PERSONA_CHARS - 4) + "HET."
r = save(name="Dai vua du", prompt=full)
check("10. the longest instructions reach its turn whole", "HET." in account_agents.persona_block(SHOP, made(r), "minh"), r.text)

AGENT.discard(("minh", "agent", "use", "*"))

# ---- 11. what is asked ----
ASKED.clear()
ok = minh.get("/me/agents/avatar/" + PIC, headers=H).status_code
about = {q.get("item") for q in ASKED if q.get("kind") == "agent"}
check("11. a picture asks only about the partner wearing it", about <= {"ban-hang"}, (ok, about))
ASKED.clear()
ids(minh, "&channel=web")
about = {q.get("item") for q in ASKED if q.get("kind") == "agent"}
check("11. the Chat page's list asks only about partners it has a chat with", about == {"ban-hang"}, about)

# ---- 9. who may call ----
for method, path in (("GET", "/me/agents/get"), ("POST", "/me/agents/save"), ("POST", "/me/agents/pin"),
                     ("GET", "/me/agents/avatar/" + PIC), ("GET", "/me/chat-search?q=x"), ("POST", "/me/sessions/x/read")):
    call = (lambda cl: cl.get(path, headers=H)) if method == "GET" else (lambda cl: cl.post(path, json={}, headers=H))
    check(f"9. {method} {path.split('?')[0][:30]}: the owner 400, a stranger refused", call(owner).status_code == 400
          and call(TestClient(main.app)).status_code in (401, 403), (call(owner).status_code, call(TestClient(main.app)).status_code))
accounts.set_status("minh", accounts.LOCKED)
check("9. a locked account is refused", listed().status_code in (401, 403) and get(minh, "ban-hang").status_code in (401, 403))

print()
print("ALL PASS" if not _fails else f"FAILED {len(_fails)}: " + "; ".join(_fails))
sys.exit(1 if _fails else 0)
