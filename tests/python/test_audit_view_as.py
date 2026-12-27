"""What accounts did without what they said, and the owner viewing a person's chats (C10 / T9, Javis Business v4).

    python tests/run.py audit_view_as      (no network)

Contract:
1. `ctx.connection_audit` (account_activity.connection_audit): connection calls from the hub audit, newest first, as
   {ts, user_id, connection, connector, label, tool, level, kind, ok, args_keys}. Never the argument values, the error
   text, the result, or the owner's terminal lines. Filtered by account ids ("owner" for lines with no account) and by
   `since`; `limit` caps it; ids that are not ids ask for nobody. Reads the rotated file too.
2. `ctx.usage_for` (account_activity.usage_for): per account per day turns, tokens, cost (estimated for API models,
   0 for plans, unpriced counted apart), a replayed observation counted once, lines outside the window or naming
   nobody left out, `last_used` from usage and chats. A real usage_store.record in an account's turn lands there.
3. Both ctx methods are for bundled and pack plugins only; a brain or user-folder plugin is refused.
4. View as (owner only): GET /accounts/{id}/sessions and /sessions/{sid}/messages answer the owner with that account's
   chats only (its words and Javis's, no tool lines); an account calling them, or the viewer page, gets 403; an unknown
   id, the owner's id and another account's chat get 404.
5. Every read writes a `viewed_as` security log line; the account gets ONE bell notice an hour in its own language,
   nobody else gets one, and a later hour sends another.
6. Read-only: no route writes for someone else, and reading changes nothing (messages, unread state).
7. D12: with no permission provider the owner still views (the account itself cannot sign in), and still logs.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-audit-view-as-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ["JAVIS_ALLOWED_HOSTS"] = "testserver"
os.environ["JAVIS_INSTALL_PING_URL"] = ""
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from fastapi.testclient import TestClient      # noqa: E402
import access            # noqa: E402
import account_activity  # noqa: E402
import accounts          # noqa: E402
import config as c       # noqa: E402
import identity          # noqa: E402
import inbox             # noqa: E402
import localefmt         # noqa: E402
import main              # noqa: E402
import mcp_hub           # noqa: E402
import member_chat       # noqa: E402
import plugins_host      # noqa: E402
import security_log      # noqa: E402
import turn_context      # noqa: E402
import usage_store       # noqa: E402
import user_prefs        # noqa: E402
import view_as           # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


STATE = Path(_STATE)
if str(mcp_hub._AUDIT_PATH.parent) != _STATE:
    print(f"FAIL the hub audit is not in the temp dir: {mcp_hub._AUDIT_PATH}. STOP.")
    sys.exit(1)

cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
cfg["ui_lang"] = "vi"
c.write_settings(cfg)
accounts.create("lan", "Lan Nguyen")
accounts.create("minh", "Minh")

# ---------------------------------------------------------------- 1. the action log
now = datetime.now()


def iso(minutes_ago):
    return (now - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds")


def guard_line(minutes_ago, user, tool, ok=True, conn="pos-1", mode="safe", cls="read"):
    rec = {"ts": iso(minutes_ago), "conn_id": conn, "connector": "kiotviet", "label": "Shop POS", "tool": tool,
           "mode": mode, "cls": cls, "ok": ok, "ms": 12, "err": "" if ok else "ERROR: customer Nguyen Van A 0912345678",
           "args_keys": ["phone", "query"]}
    if user:
        rec["user_id"] = user
    return rec


# The rotated file holds the oldest lines (the hub moves the full file aside, then appends to a new one).
mcp_hub._AUDIT_PATH.with_suffix(".jsonl.1").write_text(
    json.dumps(guard_line(600, "lan", "old_orders")) + "\n" + "{broken\n", encoding="utf-8")
for rec in (guard_line(50, "lan", "search_orders"),
            guard_line(40, "", "list_products"),                       # the owner's call: no user_id
            guard_line(30, "minh", "create_order", ok=False, mode="full", cls="write"),
            {"ts": iso(25), "conn_id": "javis-terminal", "tool": "javis_terminal", "session": "s1",
             "cmd": "cat /etc/secret", "ok": True, "head": "root:x"},
            guard_line(20, "lan", "send_message", cls="write", mode="full"),
            guard_line(10, "lan", "search_orders")):
    mcp_hub._audit_append(rec)

lan_log = account_activity.connection_audit(["lan"])
check("lan's calls only, newest first, the rotated file included",
      [e["tool"] for e in lan_log] == ["search_orders", "send_message", "search_orders", "old_orders"],
      [e["tool"] for e in lan_log])
check("an entry has exactly the promised keys", all(set(e) == set(account_activity.AUDIT_KEYS) for e in lan_log),
      lan_log[:1])
blob = json.dumps(account_activity.connection_audit(None, limit=1000), ensure_ascii=False)
check("no argument values, error text, commands or results anywhere",
      "0912345678" not in blob and "Nguyen Van A" not in blob and "/etc/secret" not in blob and "root:x" not in blob)
check("argument key names are kept", lan_log[0]["args_keys"] == ["phone", "query"])
check("the owner's terminal is not a connection call", "javis-terminal" not in blob)
check("a line with no account is the owner's",
      [e["tool"] for e in account_activity.connection_audit(["owner"])] == ["list_products"])
minh_log = account_activity.connection_audit(["minh"])
check("level, kind and ok are carried", minh_log and minh_log[0]["level"] == "full" and minh_log[0]["kind"] == "write"
      and minh_log[0]["ok"] is False, minh_log)
check("ts is epoch seconds", isinstance(lan_log[0]["ts"], int) and abs(lan_log[0]["ts"] - (time.time() - 600)) < 120)
check("several ids at once", {e["user_id"] for e in account_activity.connection_audit(["lan", "minh"])} == {"lan", "minh"})
since = (now - timedelta(minutes=35)).timestamp()
check("since (epoch) keeps only later calls",
      [e["tool"] for e in account_activity.connection_audit(["lan", "minh"], since=since)]
      == ["search_orders", "send_message", "create_order"])
check("since as an ISO time works the same",
      len(account_activity.connection_audit(["lan", "minh"], since=iso(35))) == 3)
check("limit caps it", len(account_activity.connection_audit(None, limit=2)) == 2)
check("ids that are not ids ask for nobody", account_activity.connection_audit(["../x", ""]) == [])
check("an empty list asks for nobody", account_activity.connection_audit([]) == [])
check("everybody when no ids", {e["user_id"] for e in account_activity.connection_audit(None)} == {"lan", "minh", "owner"})

check("limit 0 is clamped to one entry, as documented", len(account_activity.connection_audit(None, limit=0)) == 1)
check("a huge limit is clamped to 1000", len(account_activity.connection_audit(None, limit=10**9)) <= 1000)
# A turn stamped with nobody (identity.NO_ACCOUNT) is nobody's, never the owner's.
mcp_hub._audit_append(guard_line(5, identity.NO_ACCOUNT, "stray_call"))
everyone = account_activity.connection_audit(None)
check("a line stamped with no account keeps '-'", any(e["tool"] == "stray_call" and e["user_id"] == "-"
                                                     for e in everyone), everyone[:2])
check("and is not counted as the owner's", "stray_call" not in
      [e["tool"] for e in account_activity.connection_audit(["owner"])])

# A long log: the scan stops at the start of the window instead of reading everything.
reads = {"n": 0}
real_backwards = account_activity._lines_backwards


def counting(path):
    for line in real_backwards(path):
        reads["n"] += 1
        yield line


old = [json.dumps(guard_line(5000 + i, "lan", "ancient")) for i in range(3000)]
current = mcp_hub._AUDIT_PATH.read_text(encoding="utf-8")
mcp_hub._AUDIT_PATH.write_text("\n".join(reversed(old)) + "\n" + current, encoding="utf-8")
account_activity._lines_backwards = counting
got = account_activity.connection_audit(["lan"], since=iso(60))
account_activity._lines_backwards = real_backwards
check("a bounded scan: a window of an hour reads a few lines, not the whole history", reads["n"] < 50, reads)
check("and still finds them", len(got) == 3, got)

# ---------------------------------------------------------------- 2. usage per account
ev_path = STATE / "usage-events.jsonl"
today = localefmt.now().strftime("%Y-%m-%d")
yday = (localefmt.now() - timedelta(days=1)).strftime("%Y-%m-%d")
long_ago = (localefmt.now() - timedelta(days=40)).strftime("%Y-%m-%d")
t_now = int(time.time())
# Lines for "today" sit after local midnight: just after 0:00 local time, "now minus 50 minutes" is yesterday,
# which made this test fail every night between 0:00 and the UTC date change.
midnight = int(datetime.combine(localefmt.now().date(), datetime.min.time(), tzinfo=localefmt.tz()).timestamp())
t_today = max(t_now - 3000, midnight + 1)


def usage_line(ts, day, user, provider, tin, tout, cost, **extra):
    rec = {"ts": ts, "day": day, "provider": provider, "model": "m", "in": tin, "out": tout, "cost": cost, **extra}
    if user is not None:
        rec["who"] = {"user": user, "brain": "Shop"}
    return json.dumps(rec)


lines = [
    usage_line(t_now - 40 * 86400, long_ago, "lan", "openrouter", 999, 999, 9.0),        # outside the window
    usage_line(t_now - 86400, yday, "lan", "openrouter", 1000, 200, 0.01),
    usage_line(t_today, today, "lan", "claude", 500, 100, 0.5),                       # a plan: no cost to the owner
    usage_line(t_today + 1000, today, "lan", "deepseek", 300, 30, None),                     # not in the price table
    usage_line(t_today + 1500, today, "minh", "openai", 10, 10, 0.002),
    usage_line(t_today + 1800, today, None, "openai", 77, 77, 0.3),                          # the server's own work
    usage_line(t_today + 2000, today, "lan", "openrouter", 100, 10, 0.004, event_id="ev1"),
    usage_line(t_today + 2100, today, "lan", "openrouter", 120, 12, 0.005, event_id="ev1"),   # the same request again
]
ev_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
u = account_activity.usage_for(["lan", "minh", "nobody"], days=7)
lan_u = u["accounts"].get("lan") or {}
check("every account asked for has an entry, with the promised keys",
      set(u["accounts"]) == {"lan", "minh", "nobody"}
      and all(set(a) == set(account_activity.USAGE_ACCOUNT_KEYS) for a in u["accounts"].values()), u)
check("a day has the promised keys", set(lan_u["days"][today]) == set(account_activity.USAGE_KEYS), lan_u)
check("per day: yesterday and today", sorted(lan_u["days"]) == [yday, today], lan_u.get("days"))
tday = lan_u["days"][today]
check("today's turns: the plan call, the unpriced call, the replayed request once", tday["turns"] == 3, tday)
check("tokens from the newest copy of a replayed request", tday["tokens_in"] == 500 + 300 + 120, tday)
check("cost: the API estimate only, never the plan's figure", abs(tday["cost_usd"] - 0.005) < 1e-9, tday)
check("marked estimated, a plan call counted, an unpriced call counted",
      tday["estimated"] is True and tday["plan_turns"] == 1 and tday["unpriced_turns"] == 1, tday)
check("the total adds the days and leaves the old line out",
      lan_u["total"]["turns"] == 4 and lan_u["total"]["tokens_in"] == 1000 + 920, lan_u["total"])
check("last_used is the newest line", lan_u["last_used"] == t_today + 2100, lan_u["last_used"])
check("an account with no use: zeros and no last use",
      u["accounts"]["nobody"]["total"]["turns"] == 0 and u["accounts"]["nobody"]["last_used"] is None)
check("lines naming nobody are not counted for anyone",
      "" not in account_activity.usage_for(None, days=7)["accounts"])
check("days 0 is clamped to one day", account_activity.usage_for(["lan"], days=0)["from"] == today)
check("one day asks for today only", sorted(account_activity.usage_for(["lan"], days=1)["accounts"]["lan"]["days"])
      == [today])
check("from and to name the window", u["to"] == today and u["from"] == (localefmt.now() - timedelta(days=6)).strftime("%Y-%m-%d"))

turn = identity.stamp_turn(turn_context.make("web", session_id="s-real", la_chu=False), identity.user("minh", "session"))
tok = turn_context.bind(turn)
try:
    usage_store.record("openrouter", "anthropic/claude-sonnet", 2000, 400)
finally:
    turn_context.reset(tok)
minh_u = account_activity.usage_for(["minh"], days=1)["accounts"]["minh"]
check("a real usage_store.record in the account's turn is counted for it", minh_u["total"]["turns"] == 2
      and minh_u["total"]["tokens_in"] == 2010, minh_u)

# ---------------------------------------------------------------- 3. only bundled and pack plugins
for source in ("bundled", "pack"):
    ctx = plugins_host.PluginContext("p-" + source, source, STATE, None)
    check(f"a {source} plugin reads the action log and usage",
          len(ctx.connection_audit(["minh"])) == 1 and "minh" in ctx.usage_for(["minh"], 1)["accounts"])
for source in ("vault", "user"):
    ctx = plugins_host.PluginContext("p-" + source, source, STATE, None)
    for name, call in (("connection_audit", lambda: ctx.connection_audit(None)), ("usage_for", lambda: ctx.usage_for())):
        try:
            call()
            check(f"a {source} plugin is refused {name}", False)
        except PermissionError:
            check(f"a {source} plugin is refused {name}", True)

# ---------------------------------------------------------------- 4. view as
access.set_provider(lambda q: True, "test-provider")
store = main.get_store()
lan_a = store.create_session(brain="brain", engine="", channel="web", user_id="lan", title="Lan hỏi giá")
store.append_message(lan_a, "user", "Giá sỉ áo thun bao nhiêu?")
store.append_message(lan_a, "assistant", "Giá sỉ là 80.000 đồng.")
store.append_message(lan_a, "tool", "internal tool output", tool_calls=[{"name": "x"}])
lan_b = store.create_session(brain="brain", engine="", channel="telegram", user_id="lan", title="Lan Telegram")
store.append_message(lan_b, "user", "Chào")
minh_a = store.create_session(brain="brain", engine="", channel="web", user_id="minh", title="Minh riêng")
store.append_message(minh_a, "user", "Bí mật của Minh")
owner_a = store.create_session(brain="brain", engine="", channel="web", user_id="owner", title="Chủ")

cl = TestClient(main.app)
OWNER = c.new_session("", "")
LAN = c.new_session("", "", user="lan")
MINH = c.new_session("", "", user="minh")


def get(cookie, url):
    cl.cookies.set("javis_session", cookie)
    return cl.get(url)


def viewed():
    return [e for e in security_log.recent(500) if e.get("event") == "viewed_as"]


def lan_bell():
    return [i for i in inbox.danh_sach(100, user="lan") if i.get("source") == "view_as"]


user_prefs.update("lan", {"ui_lang": "en"})
view_as.forget()
r = get(OWNER, "/accounts/lan/sessions")
d = r.json()
check("the owner lists the account's chats", r.status_code == 200 and d.get("ok") and d.get("read_only"), d)
check("only that account's chats", {s["id"] for s in d.get("sessions") or []} == {lan_a, lan_b}, d)
check("with its name", d.get("account", {}).get("name") == "Lan Nguyen", d.get("account"))
check("a row has no folder path", all(set(s) == {"id", "title", "preview", "channel", "created_at", "updated_at",
                                                 "msg_count", "brain_name"} for s in d["sessions"]), d["sessions"][:1])
check("one viewed_as line for the list", len(viewed()) == 1 and viewed()[0].get("user") == "lan"
      and "list" in viewed()[0].get("detail", ""), viewed())
bell = lan_bell()
check("the account gets one notice", len(bell) == 1, bell)
check("in its own language, with the time", bell and bell[0]["body"].startswith("The owner viewed your chats at ")
      and ":" in bell[0]["body"], bell)
check("unread, so it shows", bell and bell[0]["read"] is False, bell)
check("nobody else is told", not [i for i in inbox.danh_sach(100, user="minh") if i.get("source") == "view_as"]
      and not [i for i in inbox.danh_sach(100, user="owner") if i.get("source") == "view_as"])

r = get(OWNER, f"/accounts/lan/sessions/{lan_a}/messages")
d = r.json()
check("the owner reads one chat", r.status_code == 200 and d.get("session", {}).get("id") == lan_a, d)
check("its words and Javis's, no tool lines", [m["role"] for m in d.get("messages") or []] == ["user", "assistant"]
      and all(set(m) <= set(member_chat.MESSAGE_KEYS) for m in d["messages"]), d.get("messages"))
check("the owner's view and the person's own page share one filter",
      main._member_messages is member_chat.visible_messages
      and view_as.messages(store.get_messages_page(lan_a, with_tools=False)["messages"])
      == main._member_messages(store.get_messages_page(lan_a, with_tools=False)["messages"]))
check("each read is logged", len(viewed()) == 2 and lan_a in viewed()[0].get("detail", ""), viewed()[:1])
check("but the hour's notice is not repeated", len(lan_bell()) == 1, lan_bell())
r = get(OWNER, f"/accounts/lan/sessions/{lan_a}/messages?limit=1")
p1 = r.json()
check("a page of only a tool line shows nothing but still has a cursor", p1.get("messages") == []
      and p1.get("has_more") is True and p1.get("before"), p1)
cur = p1.get("before") or {}
p2 = get(OWNER, f"/accounts/lan/sessions/{lan_a}/messages?limit=1&before_ts={cur.get('ts')}&before_id={cur.get('id')}").json()
check("the cursor moves back to the next message", [m["role"] for m in p2.get("messages") or []] == ["assistant"]
      and p2.get("has_more") is True, p2)
check("and are logged too", len(viewed()) == 4)

check("another account's chat under this id answers 404",
      get(OWNER, f"/accounts/lan/sessions/{minh_a}/messages").status_code == 404)
check("the owner's chat under an account answers 404",
      get(OWNER, f"/accounts/lan/sessions/{owner_a}/messages").status_code == 404)
check("an unknown account answers 404", get(OWNER, "/accounts/ghost/sessions").status_code == 404)
check("the owner's own id answers 404", get(OWNER, "/accounts/owner/sessions").status_code == 404)
check("a refused read is not logged as a view", len(viewed()) == 4, viewed())
check("an account cannot view another", get(MINH, "/accounts/lan/sessions").status_code == 403)
check("an account cannot view itself this way", get(LAN, "/accounts/lan/sessions").status_code == 403)
check("nor read a chat", get(MINH, f"/accounts/lan/sessions/{lan_a}/messages").status_code == 403)
check("nor open the viewer page", get(MINH, "/view-as?id=lan").status_code == 403)
check("accounts' refusals are not views", len(viewed()) == 4)
page = get(OWNER, "/view-as?id=lan")
check("the owner gets the viewer page", page.status_code == 200 and "view-as.js" in page.text
      and "no-store" in page.headers.get("cache-control", ""), page.status_code)

# 1. A link on another site cannot fake a view: refused, not logged, nobody told.
view_as.forget()
n_views, n_bell = len(viewed()), len(lan_bell())
cl.cookies.set("javis_session", OWNER)
for site in ("cross-site", "same-site"):
    for url in ("/accounts/lan/sessions", f"/accounts/lan/sessions/{lan_a}/messages"):
        r = cl.get(url, headers={"Sec-Fetch-Site": site})
        check(f"{site}: {url.split('/')[-1]} is refused", r.status_code == 403, r.status_code)
    r = cl.get("/view-as?id=lan", headers={"Sec-Fetch-Site": site, "Sec-Fetch-Mode": "navigate"})
    check(f"{site}: the viewer page is a refusal with one button to open it from here",
          r.status_code == 403 and 'href="/view-as?id=lan"' in r.text and "view-as.js" not in r.text, r.text[:300])
    check(f"{site}: the refusal page follows the saved theme (light by default)", "javis.theme" in r.text)
check("a refused cross-site read is not logged", len(viewed()) == n_views, viewed()[:1])
check("and tells nobody", len(lan_bell()) == n_bell, lan_bell())
for site in ("same-origin", "none"):
    r = cl.get("/accounts/lan/sessions", headers={"Sec-Fetch-Site": site})
    check(f"{site}: the owner still reads", r.status_code == 200, r.status_code)
    check(f"{site}: the viewer page still opens", cl.get("/view-as?id=lan", headers={"Sec-Fetch-Site": site})
          .status_code == 200)
check("same-origin and none reads are logged", len(viewed()) == n_views + 2, len(viewed()) - n_views)

# 2. A bell that fails to write does not silence the next hour: the next read tries again.
view_as.forget()
real_add = inbox.add


def broken_add(*a, **k):
    raise OSError("disk full")


inbox.add = broken_add
try:
    t0 = time.time() + 10 * 3600
    check("a failing bell gives no notice", view_as.notify("lan", now=t0) is None)
finally:
    inbox.add = real_add
retry = view_as.notify("lan", now=t0 + 30)
check("the next read within that hour tells the person after all", retry is not None and retry.get("source") == "view_as",
      retry)
check("and then the hour holds", view_as.notify("lan", now=t0 + 60) is None)
view_as.forget()

# 5. a later hour sends another notice, in the account's language.
user_prefs.update("lan", {"ui_lang": "vi"})
later = time.time() + 3 * 3600
view_as.notify("lan", now=later - 2 * 3600)    # the notice of an earlier hour
n_bell = len(lan_bell())
item = view_as.notify("lan", now=later)
check("an hour later another notice goes out", item is not None and len(lan_bell()) == n_bell + 1, lan_bell())
check("in Vietnamese now", item and item["body"].startswith("Chủ máy đã xem cuộc trò chuyện của bạn lúc "), item)
check("but not twice in that hour", view_as.notify("lan", now=later + 60) is None and len(lan_bell()) == n_bell + 1)
title, text = view_as.notice_text("lan", datetime(2026, 12, 20, 14, 5, tzinfo=localefmt.tz()).timestamp())
check("the text names the time and day", text == "Chủ máy đã xem cuộc trò chuyện của bạn lúc 14:05 ngày 20/12.", text)

# The notice follows the person's language, never the owner's browser: Minh chose nothing and was made with English
# as its language (accounts.create), while the install and the owner's page are Vietnamese.
view_as.forget()
cl.cookies.set("javis_lang", "vi")
get(OWNER, f"/accounts/minh/sessions")
cl.cookies.delete("javis_lang")
minh_bell = [i for i in inbox.danh_sach(100, user="minh") if i.get("source") == "view_as"]
check("the notice is in the person's language, not the owner's page language",
      len(minh_bell) == 1 and minh_bell[0]["body"].startswith("The owner viewed your chats at "), minh_bell)

# An account from before 0.770 has no language of its own: the install's language, still not the owner's page.
accounts.create("hoa", "Hoa")
with accounts._lock:
    recs = accounts._read_to_change()
    recs["hoa"]["default_language"] = ""
    accounts._write(recs)
cl.cookies.set("javis_lang", "en")
get(OWNER, "/accounts/hoa/sessions")
cl.cookies.delete("javis_lang")
hoa_bell = [i for i in inbox.danh_sach(100, user="hoa") if i.get("source") == "view_as"]
check("an account with no language gets the install's, not the owner's page language",
      len(hoa_bell) == 1 and hoa_bell[0]["body"].startswith("Chủ máy đã xem"), hoa_bell)

# The account sees the notice in its own bell.
r = get(LAN, "/me/inbox")
check("the account's bell shows the notice", any(i.get("title", "").startswith("Chủ máy đã xem")
                                                 or i.get("title", "").startswith("The owner viewed")
                                                 for i in r.json().get("items") or []), r.json())

# ---------------------------------------------------------------- 6. read-only
writes = [(m, rt.path) for rt in main.app.routes for m in (getattr(rt, "methods", None) or ())
          if m != "GET" and m != "HEAD" and str(getattr(rt, "path", "")).startswith("/accounts/{user_id}/sessions")]
check("no route writes into an account's chats", writes == [], writes)
cl.cookies.set("javis_session", OWNER)
check("POST on the read route is not allowed", cl.post(f"/accounts/lan/sessions/{lan_a}/messages", json={"text": "x"})
      .status_code in (404, 405))
before = store.count_messages(lan_a)
get(OWNER, f"/accounts/lan/sessions/{lan_a}/messages")
check("reading changes nothing in the chat", store.count_messages(lan_a) == before
      and store.session_user(lan_a) == "lan")
check("the account still owns and lists its chats", {s["id"] for s in get(LAN, "/me/sessions").json()["sessions"]}
      == {lan_a, lan_b})

# ---------------------------------------------------------------- 7. D12: no provider
access.clear_provider("test-provider")
n = len(viewed())
r = get(OWNER, "/accounts/lan/sessions")
check("without a provider the owner still views", r.status_code == 200 and len(r.json()["sessions"]) == 2, r.status_code)
check("and it is still logged", len(viewed()) == n + 1)
check("the account itself is closed", get(LAN, "/me/sessions").status_code in (401, 403))

if _fails:
    print(f"\n{len(_fails)} FAILED")
    sys.exit(1)
print("\nALL OK")
