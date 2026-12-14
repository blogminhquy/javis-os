"""A sign-in Javis cannot renew shows its end date and is reminded before it runs out (issue #1926 follow-up).

    python tests/run.py oauth_expiry_reminder      (no network)

The Facebook Pages / Meta Ads connections hold a ~60-day token with no refresh token. When it ran out, Page tools just
failed with "Session has expired". Now:
  1. expiry_info / renewable: Meta and refresh-less sign-ins are not renewable; a refresh-token sign-in is.
  2. The health record (what /connect/health returns to the card) carries expires_at and expires_soon for a
     non-renewable sign-in only.
  3. Within 7 days one bell notice is filed per connection and end date, never twice, never when far away, never for
     a renewable sign-in; Meta is first tried once to extend.
  4. No token appears in any of it.
  5. The card renders the date and the Reconnect button for an expiring sign-in (dashboard source check).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-oauth-expiry-")

import connect_health  # noqa: E402
import oauth_expiry  # noqa: E402
import oauth_mcp  # noqa: E402
import secrets_store  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


TOKEN = "EAAsecretPAGEtoken123456"
NOW = time.time()


def put(conn_id, provider, days, refresh=""):
    store = oauth_mcp._load()
    store[conn_id] = {"provider": provider, "access_token": secrets_store.encrypt(TOKEN),
                      "refresh_token": secrets_store.encrypt(refresh), "expires_at": NOW + days * 86400,
                      "token_endpoint": "https://graph.example/oauth/access_token", "client_id": "APP"}
    oauth_mcp._save(store)


class FakeInbox:
    def __init__(self):
        self.items = []

    def add(self, text, **kw):
        if kw.get("dedup") and any(i.get("dedup") == kw["dedup"] for i in self.items):
            return {"duplicate": True}
        item = {"text": text, **kw}
        self.items.append(item)
        return item


def run(coro):
    return asyncio.run(coro)


# ---- 1. what counts as renewable ----
put("meta_far", "meta", 40)
put("meta_soon", "meta", 3)
put("meta_gone", "meta", -1)
put("google", "google", 0.04, refresh="1//refresh")
put("norefresh", "", 5)
check("Meta is not renewable", oauth_mcp.expiry_info("meta_far")["renewable"] is False)
check("a refresh-token sign-in is renewable", oauth_mcp.expiry_info("google")["renewable"] is True)
# From the PR review: only Meta is reminded. Another provider without a refresh token stores a guessed one-hour
# expires_at, which would ring a false "expired" alarm right after connecting.
check("a non-Meta sign-in with no refresh token is left alone", oauth_mcp.expiry_info("norefresh")["renewable"] is True)
check("not signed in: no info", oauth_mcp.expiry_info("nobody") == {})
check("expiry_info holds no token", TOKEN not in json.dumps(oauth_mcp.expiry_info("meta_far")))

# Meta's extend attempt: count calls, keep the date (Meta handed back the same expiry, or refused).
extends = []


LONGLIVE = {"reply": None}


async def fake_longlive(endpoint, client_id, secret, token):
    extends.append(_current_conn[0])
    return LONGLIVE["reply"]
_current_conn = [""]
_orig_try_extend = oauth_mcp.try_extend


async def tracking_try_extend(conn_id):
    _current_conn[0] = conn_id
    return await _orig_try_extend(conn_id)
oauth_mcp._meta_longlive = fake_longlive
oauth_mcp.try_extend = tracking_try_extend

# ---- 2 + 3. review: card fields and the reminder ----
ib = FakeInbox()
far = run(oauth_expiry.review("meta_far", "Shop Page", oauth_mcp, inbox=ib, now=NOW))
check("far away: the card gets the end date, not soon",
      far.get("expires_at") and far.get("expires_soon") is False, far)
check("far away: no notice", not ib.items)
check("far away: no extend attempt", "meta_far" not in extends)

soon = run(oauth_expiry.review("meta_soon", "Shop Page", oauth_mcp, inbox=ib, now=NOW))
check("within 7 days: the card says soon", soon.get("expires_soon") is True, soon)
check("within 7 days: Meta is tried once to extend", extends.count("meta_soon") == 1, extends)
check("within 7 days: one notice", len(ib.items) == 1, ib.items)
n = ib.items[0] if ib.items else {}
check("the notice names the account and says reconnect",
      "Shop Page" in n.get("text", "") and ("Kết nối lại" in n.get("text", "") or "Reconnect" in n.get("text", "")))
check("the notice is deduplicated per connection and end date",
      n.get("dedup") == oauth_expiry.dedup_key("meta_soon", oauth_mcp.expiry_info("meta_soon")["expires_at"]))
run(oauth_expiry.review("meta_soon", "Shop Page", oauth_mcp, inbox=ib, now=NOW + 600))
check("the next sweep files nothing new", len(ib.items) == 1, ib.items)
check("and does not try to extend again the same day", extends.count("meta_soon") == 1, extends)

gone = run(oauth_expiry.review("meta_gone", "Ads", oauth_mcp, inbox=ib, now=NOW))
check("already expired: a notice that says so", len(ib.items) == 2 and gone.get("expires_soon") is True)
check("an expired token is not sent to Meta to extend", "meta_gone" not in extends, extends)

g = run(oauth_expiry.review("google", "Gmail", oauth_mcp, inbox=ib, now=NOW))
check("a renewable sign-in: no card date, no notice", g == {} and len(ib.items) == 2, g)

check("no token in any notice", all(TOKEN not in json.dumps(i, ensure_ascii=False) for i in ib.items))

# A reconnect gives a new end date: the window rings again, once.
put("meta_soon", "meta", 2)
run(oauth_expiry.review("meta_soon", "Shop Page", oauth_mcp, inbox=ib, now=NOW + 2 * 86400))
check("a new end date (after a reconnect) is reminded again", len(ib.items) == 3, len(ib.items))

# ---- extend: the end date moves only when Meta states a real, later one ----
put("meta_x", "meta", 3)
before = oauth_mcp.expiry_info("meta_x")["expires_at"]
oauth_expiry._last_try.clear()
LONGLIVE["reply"] = {"access_token": "EAAnew" + "n" * 40}          # no expires_in
run(oauth_mcp.try_extend("meta_x"))
check("a reply without expires_in leaves the end date alone (no silent 60-day guess)",
      oauth_mcp.expiry_info("meta_x")["expires_at"] == before)
LONGLIVE["reply"] = {"access_token": "EAAsame" + "s" * 40, "expires_in": 3 * 86400 - 5}   # same remaining time
run(oauth_mcp.try_extend("meta_x"))
check("the same remaining time measured again does not move the date",
      oauth_mcp.expiry_info("meta_x")["expires_at"] == before)
LONGLIVE["reply"] = {"access_token": "EAAlong" + "l" * 40, "expires_in": 60 * 86400}
run(oauth_mcp.try_extend("meta_x"))
check("a real later end date from Meta is taken",
      oauth_mcp.expiry_info("meta_x")["expires_at"] > before + 50 * 86400)
LONGLIVE["reply"] = None
check("an end date that moves by seconds keeps the same reminder key",
      oauth_expiry.dedup_key("c", NOW + 10) == oauth_expiry.dedup_key("c", NOW + 12)
      or int((NOW + 10) // 86400) != int((NOW + 12) // 86400))

# ---- 2. through the health check, what /connect/health hands the card ----
oauth_expiry._last_try.clear()
oauth_expiry_inbox = FakeInbox()
_orig_review = oauth_expiry.review


async def review_with_fake_inbox(conn_id, label, mod, **kw):
    return await _orig_review(conn_id, label, mod, inbox=oauth_expiry_inbox)
oauth_expiry.review = review_with_fake_inbox
oauth_mcp.scope_report = lambda cid: {"known": True, "missing": []}
conn = {"id": "meta_far", "label": "Shop Page", "auth": "oauth", "connector_id": "facebook-pages"}
rec = run(connect_health.check_one(conn))
snap = connect_health.snapshot().get("meta_far") or {}
check("the health record carries the end date", snap.get("expires_at") and snap.get("expires_soon") is False, snap)
check("and the sign-in still reads as working", snap.get("ok") is True, snap)
check("no token in the health record", TOKEN not in json.dumps(snap))
oauth_expiry.review = _orig_review

# ---- 5. the card ----
# 2026-12-14: the accounts are rows drawn by connect-accounts.js (lazy group "packs"). The row's status sentence carries
# the server's line, and an expiring sign-in is one of the two cases that put Reconnect on the row.
js = (ROOT / "dashboard" / "connect-accounts.js").read_text(encoding="utf-8")
check("the card shows the server's line", "rec.expiry_note" in js)
check("an expiring sign-in gets the Reconnect button",
      '((!rec.ok && rec.kind === "auth") || !!rec.expires_soon);' in js and "st.fix" in js and 'data-fix="' in js)
check("the health snapshot carries a ready line with the date",
      "Signed in until" in snap.get("expiry_note", "") or "dùng được tới" in snap.get("expiry_note", ""), snap)
check("a close end date says how many days and to reconnect",
      "3" in oauth_expiry.card_note(NOW + 2.5 * 86400, True, NOW)
      and ("Reconnect" in oauth_expiry.card_note(NOW + 2.5 * 86400, True, NOW)
           or "Kết nối lại" in oauth_expiry.card_note(NOW + 2.5 * 86400, True, NOW)))

print()
if _fails:
    print(f"{len(_fails)} FAILED")
    raise SystemExit(1)
print("all ok")
