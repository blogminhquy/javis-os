"""Each account has its own bell: a notice for one account never reaches another's.

    python tests/run.py account_notices      (no network)

The bell (inbox.py) was one store with one "read" flag for the whole install, and a push rang every signed-in
device. With accounts besides the owner's (accounts.py) that would put other people's results in the owner's bell,
and the owner's in theirs.

Contract:
1. An item is for one account: the one named, else whoever is acting; a system notice is always the owner's. An
   item with no account on it is the owner's, so a single-user install stores and shows what it always did.
2. Listing, the unread count, mark read (one, many, a chat, all), delete and react only touch the items of the
   account asking. The cap on stored items is per account.
3. The routes of the bell answer for the account that is signed in.
4. A push rings only the devices signed in as the account the notice is for. A device registered with no login is
   the owner's.
5. A report for an account that is not the owner goes to that account only: its own chat when that is where the
   work was asked, the outside channel that asked when it is its own linked chat, and its bell. Never into a chat of
   someone else, never into Javis Core, never to the owner's Telegram.
6. A background job reports to the account that queued it, named explicitly by the runner.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-account-notices-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

from fastapi.testclient import TestClient     # noqa: E402
import access               # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import inbox                # noqa: E402
import tasks                # noqa: E402
import webpush              # noqa: E402
import main                 # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:300]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def titles(user):
    return sorted(it["title"] for it in inbox.danh_sach(400, user=user))


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
accounts.create("lan", "Lan")
accounts.create("minh", "Minh")

# 1. Who an item is for
mine = inbox.add("Owner result", kind="answer")
hers = inbox.add("Lan result", kind="answer", user_id="lan")
check("an item with no account is the owner's and stores nothing new", "user_id" not in mine and inbox.recipient(mine) == "owner")
check("an item for another account names it", hers.get("user_id") == "lan" and inbox.recipient(hers) == "lan")
check("an item from before the field existed reads as the owner's", inbox.recipient({"id": "x"}) == "owner")
_bound = identity.bind_connection(identity.user("lan", "session"))
try:
    acted = inbox.add("Made while Lan acts", kind="report")
    raised = inbox.add("Backup failed", kind="system")
finally:
    identity.reset_connection(_bound)
check("left out, the item is for whoever is acting", inbox.recipient(acted) == "lan")
check("a system notice is the owner's whoever was acting", inbox.recipient(raised) == "owner")
check("unless it names an account", inbox.recipient(inbox.add("For Minh", kind="system", user_id="minh")) == "minh")

# 2. One account's bell
check("the owner lists the owner's items only", titles("owner") == ["Backup failed", "Owner result"], titles("owner"))
check("another account lists its own only", titles("lan") == ["Lan result", "Made while Lan acts"], titles("lan"))
check("with no account given the whole store is listed, as the server needs it", len(inbox.danh_sach(400)) == 5)
check("unread is counted per account",
      (inbox.so_chua_doc("owner"), inbox.so_chua_doc("lan"), inbox.so_chua_doc("minh"), inbox.so_chua_doc()) == (2, 2, 1, 5))
check("one account cannot mark another's item read",
      inbox.danh_dau_doc(hers["id"], "owner") is False and inbox.so_chua_doc("lan") == 2)
check("nor in a batch", inbox.mark_read_many([hers["id"], mine["id"]], "owner") == 1 and inbox.so_chua_doc("lan") == 2)
check("nor delete it", inbox.xoa(hers["id"], "minh") is False and inbox.get(hers["id"], "lan") is not None)
check("nor read or react to it",
      inbox.get(hers["id"], "owner") is None and inbox.lay(hers["id"], "owner") == {}
      and inbox.phan_hoi(hers["id"], "👍", "", user="owner") == {})
check("its own account can", inbox.phan_hoi(hers["id"], "👍", "", user="lan").get("reaction", {}).get("value") == "👍")
check("read all is this account's all", inbox.doc_het("owner") == 1 and inbox.so_chua_doc("owner") == 0
      and inbox.so_chua_doc("lan") == 2 and inbox.so_chua_doc("minh") == 1)
in_chat = inbox.add("In chat s1", session_id="s1", user_id="lan")
inbox.add("Owner in chat s1", session_id="s1")
check("opening a chat marks only this account's items of it",
      inbox.doc_theo_phien("s1", "lan") == 1 and inbox.so_chua_doc("owner") == 1 and inbox.get(in_chat["id"])["read"])
inbox.doc_het()
_cap, inbox.MAX_ITEMS = inbox.MAX_ITEMS, 5
try:
    before_owner = titles("owner")
    for i in range(9):
        inbox.add(f"Lan noise {i}", user_id="lan", read=True)
    check("the cap is per account", len(inbox.danh_sach(400, user="lan")) == 5 and titles("owner") == before_owner,
          (len(inbox.danh_sach(400, user="lan")), titles("owner")))
finally:
    inbox.MAX_ITEMS = _cap

# 3. The routes
for key in ("GET /inbox", "POST /inbox/read", "POST /inbox/delete", "GET /push/key", "POST /push/unsubscribe"):
    access.table()[key] = access.MEMBER      # for this test: a provider may open the bell to an account
access.set_provider(lambda q: q.get("need") == access.MEMBER, "test-team")
_LOCAL = {"host": "localhost"}
owner_tok, lan_tok, minh_tok = c.new_session("", ""), c.new_session("", "", user="lan"), c.new_session("", "", user="minh")


def browser(tok):
    cl = TestClient(main.app)
    cl.cookies.set("javis_session", tok)
    return cl


owner_cl, lan_cl = browser(owner_tok), browser(lan_tok)
fresh_owner = inbox.add("Fresh for the owner")
fresh_lan = inbox.add("Fresh for Lan", user_id="lan")
got_owner, got_lan = owner_cl.get("/inbox", headers=_LOCAL).json(), lan_cl.get("/inbox", headers=_LOCAL).json()
check("the owner's bell shows no item of another account",
      got_owner["unread"] == 1 and all("Lan" not in it["title"] for it in got_owner["items"]),
      [it["title"] for it in got_owner["items"]])
check("another account's bell shows its own only",
      got_lan["unread"] == 1 and all(inbox.recipient(it) == "lan" for it in got_lan["items"]),
      [it["title"] for it in got_lan["items"]])
r = lan_cl.post("/inbox/read", json={"all": True}, headers=_LOCAL).json()
check("read all from one browser leaves the other bell alone",
      r["unread"] == 0 and owner_cl.get("/inbox", headers=_LOCAL).json()["unread"] == 1, r)
r = lan_cl.post("/inbox/delete", json={"id": fresh_owner["id"]}, headers=_LOCAL).json()
check("an account cannot delete the owner's item by id", r["ok"] is False and inbox.get(fresh_owner["id"]) is not None)
r = lan_cl.post("/inbox/read", json={"id": fresh_owner["id"]}, headers=_LOCAL).json()
check("nor mark it read", r["ok"] is False and not inbox.get(fresh_owner["id"])["read"])

# 4. Whose devices ring


def device(name, tok=""):
    return {"endpoint": f"https://push.example/{name}", "p256dh": "k", "auth": "a", "nhan": name,
            **({"phien": main._phien_bam(tok)} if tok else {})}


webpush._save_subs({"subs": [device("owner-phone", owner_tok), device("lan-phone", lan_tok),
                             device("minh-laptop", minh_tok), device("old-device")]})


def names(user):
    return sorted(x["nhan"] for x in main._push_devices(user))


check("the owner's devices: signed in as the owner, and those registered with no login",
      names("owner") == ["old-device", "owner-phone"], names("owner"))
check("another account's devices: only those signed in as it", names("lan") == ["lan-phone"], names("lan"))
aim = main._push_to("lan")
check("a push for another account is bound to its logins",
      aim["bound_only"] is True and aim["phien_hop_le"] == {main._phien_bam(lan_tok)}, aim)
check("a push for the owner is not", main._push_to("owner")["bound_only"] is False
      and main._phien_bam(lan_tok) not in main._push_to("owner")["phien_hop_le"])
check("the device list of the bell is this account's",
      [d["nhan"] for d in lan_cl.get("/push/key", headers=_LOCAL).json()["devices"]] == ["lan-phone"])
r = lan_cl.post("/push/unsubscribe", json={"endpoint": "https://push.example/owner-phone"}, headers=_LOCAL).json()
check("an account cannot remove the owner's device", r["ok"] is False and names("owner") == ["old-device", "owner-phone"], r)
accounts.set_status("minh", accounts.LOCKED)
check("a locked account has no device to ring", names("minh") == [] and main._push_to("minh")["phien_hop_le"] == set())
accounts.set_status("minh", accounts.ACTIVE)

sent = []


async def fake_push(*a, **k):
    sent.append((a, k))
    return 1, 0, []


async def real_filter():
    """webpush.gui_het itself, with the network taken away: which endpoints it would post to."""
    posted = []

    class Reply:
        status_code, text = 201, ""

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, ep, **k):
            posted.append(ep.rsplit("/", 1)[-1])
            return Reply()

    import httpx
    keep, keep_enc, keep_hdr = httpx.AsyncClient, webpush.ma_hoa, webpush.header_vapid
    httpx.AsyncClient, webpush.ma_hoa, webpush.header_vapid = Client, (lambda *a, **k: b"x"), (lambda ep: {})
    try:
        await webpush.gui_het("t", "b", **main._push_to("lan"))
        for_lan = sorted(posted)
        posted.clear()
        await webpush.gui_het("t", "b", **main._push_to("owner"))
        return for_lan, sorted(posted)
    finally:
        httpx.AsyncClient, webpush.ma_hoa, webpush.header_vapid = keep, keep_enc, keep_hdr


for_lan, for_owner = asyncio.run(real_filter())
check("the sender posts a notice for another account to its devices only", for_lan == ["lan-phone"], for_lan)
check("and the owner's to the owner's", for_owner == ["old-device", "owner-phone"], for_owner)

# 5. Where a report goes
store = main.get_store()
lan_chat = store.create_session("brain", title="Lan chat", channel="web", user_id="lan")
owner_chat = store.create_session("brain", title="Owner chat", channel="web")
posted, outside = [], []


async def fake_chat(sid, text, **k):
    posted.append(sid)
    return True


async def fake_channel(cid, text, **k):
    if str(cid).startswith(main.WEB_CHAT_PREFIX):
        return await fake_chat(cid[len(main.WEB_CHAT_PREFIX):], text), ""
    outside.append(cid)
    return True, ""


main.webpush.gui_het = fake_push
main.webpush.so_sub = lambda: 4
async def fake_account_chat(user, cid, text):
    # C11: an account's report to its own linked chat leaves through its own sender, not the owner's.
    outside.append(cid)
    return True, ""


main._gui_qua_kenh = fake_channel
main._account_chat_send = fake_account_chat
main._owner_telegram_id = lambda: "111"


async def report(chat, text, **k):
    posted.clear(), outside.clear(), sent.clear()
    before = {it["id"] for it in inbox.danh_sach(400, include_hidden=True)}
    await main._notify_owner(chat, text, level="urgent", **k)
    await asyncio.sleep(0.05)
    new = [it for it in inbox.danh_sach(400, include_hidden=True) if it["id"] not in before]
    return new, list(posted), list(outside), list(sent)


async def reports():
    new, chats, out, pushes = await report("", "Lan job blocked, needs Lan", user_id="lan", brain="brain")
    check("a report with no target for another account lands in its bell only",
          len(new) == 1 and inbox.recipient(new[0]) == "lan", new)
    check("not in Javis Core and not on the owner's Telegram", chats == [] and out == [], (chats, out))
    check("its push is aimed at that account",
          bool(pushes) and all(k.get("bound_only") is True and k.get("phien_hop_le") == {main._phien_bam(lan_tok)}
                               for _, k in pushes), pushes)
    new, chats, out, pushes = await report(f"web:{lan_chat}", "Lan job blocked again", user_id="lan", brain="brain")
    check("asked from its own chat: the report goes back to that chat", chats == [lan_chat] and out == [], (chats, out))
    check("and the item is its own", new and all(inbox.recipient(it) == "lan" for it in new), new)
    new, chats, out, pushes = await report(f"web:{owner_chat}", "Lan job pointing at the owner's chat", user_id="lan")
    check("a report for another account is never posted into the owner's chat",
          chats == [] and out == [] and len(new) == 1 and inbox.recipient(new[0]) == "lan", (chats, out, new))
    # C7 (2026-12-20): an outside chat is the account's own only when it linked that chat to itself (channel_links).
    import channel_links
    channel_links.redeem("zalo", "999", channel_links.issue_code("lan", "zalo")["code"], name="Lan", private=True)
    new, chats, out, pushes = await report("zalo:999", "Lan job asked from Zalo", user_id="lan")
    check("the outside channel that asked (its own linked chat) still gets it", out == ["zalo:999"] and chats == [],
          (chats, out))
    new, chats, out, pushes = await report("zalo:4242", "Lan job pointing at a chat that is not its own", user_id="lan")
    check("an outside chat that is not its own gets nothing: the account's bell only",
          out == [] and chats == [] and len(new) == 1 and inbox.recipient(new[0]) == "lan", (chats, out, new))

    _bound = identity.bind_connection(identity.user("minh", "session"))
    try:
        new, chats, out, pushes = await report("", "Minh result with nobody named", brain="brain")
    finally:
        identity.reset_connection(_bound)
    check("with nobody named the report is for whoever is acting",
          len(new) == 1 and inbox.recipient(new[0]) == "minh" and out == [], (new, out))
    _bound = identity.bind_connection(identity.user("minh", "session"))
    try:
        new, chats, out, pushes = await report("", "An engine signed out", kind="system")
    finally:
        identity.reset_connection(_bound)
    check("a system notice raised while another account acts is still the owner's, on the owner's channels",
          len(new) == 1 and inbox.recipient(new[0]) == "owner" and out == ["111"], (new, out))
    new, chats, out, pushes = await report("", "Owner job blocked", brain="brain")
    check("the owner's own report goes where it always went: the bell and the owner's Telegram",
          len(new) == 1 and inbox.recipient(new[0]) == "owner" and out == ["111"], (new, out))
    check("and its push is the owner's", bool(pushes) and all(k.get("bound_only") is False for _, k in pushes), pushes)


asyncio.run(reports())

# 6. The Kanban runner names the account


async def hook(chat, text, *, brain="", dedup="", level="", user_id=None, **k):
    return True, ""


async def old_hook(chat, text, **k):
    return True, ""


check("the runner passes the job's account to a hook that takes it",
      tasks._report_extra(hook, "b", "d", user="lan").get("user_id") == "lan"
      and tasks._report_extra(hook, "b", "d", user="").get("user_id") == "owner")
check("a hook that does not take it is called as before",
      "user_id" not in tasks._report_extra(old_hook, "b", "d", user="lan")
      and "user_id" not in tasks._report_extra(hook, "b", "d"))
check("the real report hook takes it", "user_id" in tasks._report_extra(main._notify_owner, "b", "d", user="lan"))
src = (Path(SERVER) / "tasks.py").read_text(encoding="utf-8")
check("every report of the runner names the job's account",
      src.count('user=task.get("user_id")') == 3 and src.count("user=who)") == 1)

access.clear_provider()
if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL OK")
