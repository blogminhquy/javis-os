"""The Channels tab's "Groups and people" list loads quickly (owner, 2026-11-30: "phần đang tải bên khung này quá chậm").

    python tests/run.py channels_pane_brief

No network. The list pages through one nick's chats 20 at a time, yet it used the inbox's full first page: the state of
every matching row, the state of every row of the WHOLE inbox (for the "needs you" badges), the filter counts, the tags
and the channel list. And it asked up to three times on open (first paint, bots arriving, the account list reloading).
Now:
1. `count_list` counts in SQL exactly what `danh_sach` lists, with and without a search,
2. `brief=1` returns the same page of rows, with their state, and `total`, and nothing else,
3. a later page of `brief=1` has rows but no `total`; `who` or a full phone number still take the full path,
4. on a 3,000-chat inbox, `brief=1` is far quicker than the full first page,
5. inbox-channels.js asks with `brief=1` and does not ask again for a page already loading.
"""
from _paths import ROOT, SERVER, DASHBOARD  # noqa: F401
import os
import tempfile
import time

STATE = tempfile.mkdtemp(prefix="javis-channels-brief-")
os.environ["JAVIS_STATE_DIR"] = STATE

import main  # noqa: E402
import conversations  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:300] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


if STATE not in str(conversations.DB_PATH):
    print(f"FAIL the inbox store is not in the temp dir: {conversations.DB_PATH}. STOP.")
    raise SystemExit(1)

# One busy nick (2,500 chats, a few groups) and a second account (500 chats).
T0 = time.time() - 86400
db = conversations._conn()
for i in range(3000):
    acc = "nick-a" if i < 2500 else "nick-b"
    conversations.ghi_su_kien({"channel": "telegram", "account_id": acc, "external_chat_id": f"c{i}",
                               "chat_type": "group" if i % 7 == 0 else "private",
                               "sender_type": "customer", "sender_id": f"u{i}", "sender_name": f"Khach {i}",
                               "text": f"xin chao {i}", "created_at": T0 + i})
KEY = "telegram:nick-a"

# ---- 1. the SQL count ----------------------------------------------------------------------------------------------------
n_all = len(conversations.danh_sach(account_ids=[KEY], hidden="exclude", limit=5000, _light=True))
check("1. count_list counts the nick's chats like danh_sach lists them",
      conversations.count_list(account_ids=[KEY], hidden="exclude") == n_all == 2500, n_all)
n_q = len(conversations.danh_sach(account_ids=[KEY], q="Khach 12", limit=5000, _light=True))
check("1. ...and with a search", conversations.count_list(account_ids=[KEY], q="Khach 12") == n_q and n_q > 0, n_q)

# ---- 2/3. the API --------------------------------------------------------------------------------------------------------
c = TestClient(main.app, base_url="http://127.0.0.1:8080")
p = {"limit": 20, "offset": 0, "account_ids": KEY}
full = c.get("/conversations", params=p).json()
brief = c.get("/conversations", params=dict(p, brief=1)).json()
check("2. brief=1 returns the same page of rows", [x["id"] for x in brief.get("items", [])] == [x["id"] for x in full["items"]],
      sorted(brief))
check("2. ...with the same total", brief.get("total") == full["total"] == 2500, (brief.get("total"), full["total"]))
check("2. ...each row with its state, bot name and need_reply", all(
    all(k in x for k in ("who", "ai_allowed", "ai_pending", "bot_name", "need_reply", "chat_type", "title"))
    for x in brief["items"]), brief["items"][:1])
check("2. ...and nothing of the inbox's first page", not any(
    k in brief for k in ("who_counts", "quick_counts", "facets", "stats", "tags", "channels", "bots")), sorted(brief))
b2 = c.get("/conversations", params=dict(p, brief=1, offset=20)).json()
check("3. a later page has rows and no total", len(b2.get("items", [])) == 20 and "total" not in b2
      and b2["items"][0]["id"] != brief["items"][0]["id"], sorted(b2))
bq = c.get("/conversations", params=dict(p, brief=1, q="Khach 12")).json()
check("3. a search gives its own total", bq.get("total") == n_q, (bq.get("total"), n_q))
bw = c.get("/conversations", params=dict(p, brief=1, who="you")).json()
check("3. with `who` the full first page comes back", "who_counts" in bw, sorted(bw))


# ---- 4. the speed --------------------------------------------------------------------------------------------------------
def took(params, n=3):
    best = 1e9
    for _ in range(n):
        t = time.perf_counter()
        r = c.get("/conversations", params=params)
        best = min(best, time.perf_counter() - t)
        assert r.status_code == 200
    return best


t_full, t_brief = took(p), took(dict(p, brief=1))
print(f"     full first page {t_full * 1000:.0f} ms, brief {t_brief * 1000:.0f} ms")
check("4. brief=1 is at least twice as quick on a 3,000-chat inbox", t_brief * 2 < t_full, (t_full, t_brief))

# ---- 5. the dashboard ----------------------------------------------------------------------------------------------------
src = (DASHBOARD / "inbox-channels.js").read_text(encoding="utf-8")
check("5. the pane asks with brief=1", '"/conversations?brief=1&limit=" + PAGE' in src)
check("5. a repaint does not ask again for the page already loading",
      "_loading !== a.account_key) loadChats" in src and "_loading = key;" in src)
check("5. only the newest request draws, and picking the row or saving a bot asks afresh",
      src.count("if (me !== _seq) return;") == 2 and src.count('_loading = "";') >= 4)

print()
print("FAILED: " + ", ".join(fails) if fails else "all ok")
raise SystemExit(1 if fails else 0)
