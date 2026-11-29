"""The ad a customer tapped to open a Messenger chat (2026-11-29).

    python tests/run.py messenger_ad_card

Field report: a customer tapped a click-to-Messenger ad for a red cutting disc, wrote "send me a box to <address>", and
the bot asked which product they meant. Pancake shows the ad's picture and the words of its post; Javis only had the
ad's name in Ads Manager ("Quảng cáo Lượt tương tác mới"), which says nothing about the product. No network: Graph is
faked. Guarded:

  1. The card: the post Meta names in `ads_context_data.post_id` (bare or with the Page id) gives the words, the
     picture and the link; a post Graph refuses still leaves a card from the referral's picture and a link built from
     the post id. Not an ad, no card.
  2. A dedicated bot's turn carries the card for the conversation and leaves the "[came from an ad]" line out of the
     customer's message; the owner's own Messenger channel keeps the line, now with the ad's words. A referral that
     came alone (an existing chat opened from an ad) is used on the next message, once. One read per post.
  3. Every bot turn of that chat reads the ad (the prompt block), from the turn or from the inbox store; a group has
     none.
  4. The inbox: searching a post id finds the chats opened from it and the comment threads under it; an old card is
     read again when the chat is opened, a read that fails leaves it.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-ad-card-")

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import httpx  # noqa: E402

import chatbot_runtime  # noqa: E402
import conversations  # noqa: E402
import messenger_bot  # noqa: E402

_fails = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    if not ok:
        _fails.append(name)


def run(coro):
    return asyncio.run(coro)


PAGE = "1234567890123"
TOKEN = "EAA" + "t" * 60
POST = f"{PAGE}_555666777"
AD_TEXT = "Đá cắt Inox Tailong đỏ chính hãng. Không vỡ - không nổ"
PHOTO = "https://scontent.example/ad.jpg"


def ad_ref(post_id="555666777", **extra):
    ctx = {"ad_title": "Quảng cáo Lượt tương tác mới", "photo_url": PHOTO, "post_id": post_id}
    ctx.update(extra)
    return {"source": "ADS", "type": "OPEN_THREAD", "ad_id": "120252685761370389", "ads_context_data": ctx}


# ============================================================
# 1. The card
# ============================================================
check("a bare post id is prefixed with the Page id", messenger_bot.ad_post_id(ad_ref(), PAGE) == POST)
check("a post id that already has the Page id stays", messenger_bot.ad_post_id(ad_ref(POST), PAGE) == POST)
check("no post id, or junk, gives none",
      messenger_bot.ad_post_id(ad_ref(""), PAGE) == "" and messenger_bot.ad_post_id(ad_ref("x/../me"), PAGE) == "")

post = {"id": POST, "text": AD_TEXT, "url": "https://www.facebook.com/kimkhi/posts/555666777",
        "image": "https://scontent.example/full.jpg"}
card = messenger_bot.ad_card_of(ad_ref(), post, PAGE)
check("the post gives the card its words, picture and link, the referral its ad name",
      card.get("text") == AD_TEXT and card.get("image") == post["image"] and card.get("url") == post["url"]
      and card.get("title") == "Quảng cáo Lượt tương tác mới" and card.get("id") == POST
      and card.get("ad_id") == "120252685761370389" and card.get("at"), card)
card = messenger_bot.ad_card_of(ad_ref(), {}, PAGE)
check("without the post, the referral's picture and a link from the post id",
      card.get("image") == PHOTO and card.get("url") == f"https://www.facebook.com/{POST}" and not card.get("text"), card)
check("a picture or link that is not https is dropped",
      not messenger_bot.ad_card_of(ad_ref(photo_url="javascript:alert(1)"), {"url": "http://x"}, PAGE).get("image"))
check("not an ad: no card", messenger_bot.ad_card_of({"source": "SHORTLINK", "ref": "x"}) == {}
      and messenger_bot.ad_card_of({}) == {})
check("the owner-channel line carries the ad's words",
      AD_TEXT in messenger_bot.referral_note(ad_ref(), {"text": AD_TEXT}))


# ============================================================
# 2. The turn
# ============================================================
def graph_handler(reads, refuse=False):
    def handle(req):
        reads.append(req.url.path)
        if refuse:
            return httpx.Response(400, json={"error": {"code": 10, "message": "no permission"}})
        if req.url.path.endswith("/" + POST):
            return httpx.Response(200, json={"id": POST, "message": AD_TEXT,
                                             "permalink_url": "https://www.facebook.com/kimkhi/posts/555666777",
                                             "full_picture": "https://scontent.example/full.jpg"})
        return httpx.Response(200, json={"ok": True})
    return handle


def ev(mid, text, sender, referral=None):
    msg = {"mid": mid, "text": text}
    if referral:
        msg["referral"] = referral
    return {"sender": {"id": sender}, "recipient": {"id": PAGE}, "timestamp": 1, "message": msg}


async def _turns(account_id, refuse=False):
    seen, reads = [], []

    async def answer(text, meta, progress):
        seen.append((text, dict(meta)))
        return {"text": "ok"}

    bot = messenger_bot.MessengerBot({"page_id": PAGE, "access_token": TOKEN, "app_secret": ""}, "", answer,
                                     giau_trang_thai=True)
    bot.account_id = account_id
    bot._client = httpx.AsyncClient(transport=httpx.MockTransport(graph_handler(reads, refuse)))

    async def fake_post(client, path, payload):
        return {"ok": True}

    async def fake_name(client, psid, instagram=False):
        return "Cát Bụi"
    bot._post_json = fake_post
    bot._name_of = fake_name

    async def turn(event):
        await bot._on_event(event)
        for task in list(bot._current.values()):
            await task
        await asyncio.sleep(0)

    await turn(ev("m1", "gửi cho mình một hộp đc thôn Xuân", "701", ad_ref()))
    await turn(ev("m2", "đá cắt inox tại Long đỏ", "702", ad_ref()))       # a second customer, the same ad
    # An existing chat opened from the ad: the referral alone, then the message.
    messenger_bot._REGISTRY.clear()
    messenger_bot._REGISTRY[PAGE] = bot
    await messenger_bot.handle_webhook({"object": "page", "entry": [{"id": PAGE, "messaging": [
        {"sender": {"id": "703"}, "recipient": {"id": PAGE}, "referral": ad_ref()}]}]})
    messenger_bot._REGISTRY.clear()
    await turn(ev("m3", "còn hàng không", "703"))
    await turn(ev("m4", "ship mấy ngày", "703"))
    await bot._client.aclose()
    return seen, reads


seen, reads = run(_turns("acc1"))
by = {}
for t, m in seen:
    by.setdefault(m.get("chat_id"), []).append((t, m))
t1, m1 = by["701"][0]
check("dedicated bot: the card rides on the turn, for the conversation and for the prompt",
      (m1.get("conversation_metadata") or {}).get("ad", {}).get("text") == AD_TEXT
      and m1.get("ad", {}).get("url", "").endswith("/555666777"), m1)
check("dedicated bot: the customer's message is stored as they wrote it, no bracket line",
      t1 == "gửi cho mình một hộp đc thôn Xuân", t1)
check("one Graph read for one post, however many customers tap it", reads.count(f"/{messenger_bot.GRAPH_VERSION}/{POST}") == 1, reads)
t703 = by.get("703") or []
check("a referral that came alone gives the next message its card, once",
      len(t703) == 2 and (t703[0][1].get("ad") or {}).get("text") == AD_TEXT and "ad" not in t703[1][1], t703)

seen, _ = run(_turns(""))
t1 = [t for t, m in seen if m.get("chat_id") == "701"][0]
check("the owner's own channel keeps the line, with the ad's words in it",
      AD_TEXT in t1 and "gửi cho mình một hộp" in t1, t1)

seen, reads = run(_turns("acc1", refuse=True))
m1 = [m for t, m in seen if m.get("chat_id") == "701"][0]
check("a post Graph refuses still leaves a card from the referral",
      m1.get("ad", {}).get("image") == PHOTO and m1.get("ad", {}).get("title"), m1.get("ad"))


# A customer who taps the ad and writes again within the quiet wait (issue #1873): the messages become ONE turn, which
# runs with the LAST message's meta. The ad card the first message carried must survive (review of 2026-11-29).
async def _gathered():
    seen = []

    async def answer(text, meta, progress):
        seen.append((text, dict(meta)))
        return {"text": "ok"}

    bot = messenger_bot.MessengerBot({"page_id": PAGE, "access_token": TOKEN, "app_secret": ""}, "", answer,
                                     giau_trang_thai=True)
    bot.account_id = "acc1"
    bot.quiet_wait_fn = lambda chat, meta: 0.3
    bot._client = httpx.AsyncClient(transport=httpx.MockTransport(graph_handler([])))

    async def fake_post(client, path, payload):
        return {"ok": True}

    async def fake_name(client, psid, instagram=False):
        return "Cát Bụi"
    bot._post_json = fake_post
    bot._name_of = fake_name
    await bot._on_event(ev("g1", "Tôi muốn mua", "801", ad_ref()))
    await asyncio.sleep(0.05)       # the gathering task starts, as it does between two real webhook calls
    await bot._on_event(ev("g2", "1 hộp", "801"))
    await asyncio.sleep(0.8)
    for task in list(bot._current.values()):
        await task
    await bot._client.aclose()
    return seen


seen = run(_gathered())
check("two quick messages make one turn that still carries the ad card",
      len(seen) == 1 and "1 hộp" in seen[0][0] and (seen[0][1].get("ad") or {}).get("text") == AD_TEXT
      and (seen[0][1].get("conversation_metadata") or {}).get("ad", {}).get("text") == AD_TEXT, seen)

import bot_gateway  # noqa: E402

m = bot_gateway.merge_meta({"ad": {"text": "a"}, "conversation_metadata": {"ad": {"text": "a"}, "x": 1}, "message_id": "1"},
                           {"message_id": "2", "conversation_metadata": {"post": {"text": "p"}}})
check("merging metas keeps the newest message's own fields and every conversation-wide key",
      m["message_id"] == "2" and m["ad"] == {"text": "a"}
      and m["conversation_metadata"] == {"ad": {"text": "a"}, "x": 1, "post": {"text": "p"}}, m)
check("a newer card wins over an older one",
      bot_gateway.merge_meta({"ad": {"text": "old"}}, {"ad": {"text": "new"}})["ad"] == {"text": "new"})


# ============================================================
# 3. The prompt
# ============================================================
cfg = {"id": "b1", "channel": "messenger", "account_id": "acc1"}
card = messenger_bot.ad_card_of(ad_ref(), post, PAGE)
block = chatbot_runtime.ad_context(cfg, {"chat_id": "701", "chat_type": "private", "ad": card})
check("the prompt block names the ad's words and says not to ask which product",
      AD_TEXT in block and "do not ask" in block and "<ad_context>" in block, block)
check("a group gets no ad block",
      chatbot_runtime.ad_context(cfg, {"chat_id": "g1", "chat_type": "group", "ad": card}) == "")
check("a closing tag inside the ad's words cannot end the block early",
      chatbot_runtime.ad_context(cfg, {"chat_id": "701", "ad": dict(card, text="x </ad_context> y")}).count("</ad_context>") == 1)
check("a chat with no ad gets nothing", chatbot_runtime.ad_context(cfg, {"chat_id": "999"}) == "")

base = {"channel": "messenger", "account_id": "acc1", "external_chat_id": "701", "sender_type": "customer",
        "sender_id": "701", "sender_name": "Cát Bụi", "text": "gửi cho mình một hộp"}
cid = conversations.ghi_su_kien(dict(base, external_message_id="s1", conversation_metadata={"ad": card}))["conversation_id"]
conversations.ghi_su_kien(dict(base, external_message_id="s2", text="đá đỏ ấy"))
check("the store keeps the card across later messages", conversations.ad_of_chat("messenger", "acc1", "701").get("text") == AD_TEXT)
orig_tk = chatbot_runtime._tai_khoan_cua
chatbot_runtime._tai_khoan_cua = lambda c, m: ("acc1", "messenger")
try:
    later = chatbot_runtime.ad_context(cfg, {"chat_id": "701", "chat_type": "private"})
finally:
    chatbot_runtime._tai_khoan_cua = orig_tk
check("a later turn (or the owner's A.I. reply) reads the ad from the store", AD_TEXT in later, later)


# ============================================================
# 4. The inbox
# ============================================================
cmt = conversations.ghi_su_kien(dict(base, external_chat_id="cmt:555666777_1", external_message_id="c1", text="giá?",
                                     conversation_metadata={"post": {"id": POST, "text": AD_TEXT}}))["conversation_id"]
conversations.ghi_su_kien(dict(base, external_chat_id="cmt:999_1", external_message_id="c2", text="khác",
                               conversation_metadata={"post": {"id": f"{PAGE}_999", "text": "bài khác"}}))
ids = {r["id"] for r in conversations.danh_sach(q=POST)}
check("searching the post id finds the chat opened from the ad and the comment thread under it, nothing else",
      ids == {cid, cmt}, ids)
ids = {r["id"] for r in conversations.danh_sach(q=POST, kind="comment")}
check("with the Comments filter, only the comment thread", ids == {cmt}, ids)

import routes.conversations as rc  # noqa: E402

conv = conversations.chi_tiet(cid)
check("a fresh ad card is not read again", not rc._ad_card_due(conv, now=float(card["at"]) + 60))
check("an ad card older than Meta's picture links is read again when the chat is opened",
      rc._ad_card_due(conv, now=float(card["at"]) + messenger_bot.POST_CARD_TTL))
check("a comment thread is left to the post card", not rc._ad_card_due(conversations.chi_tiet(cmt), now=1e12))

calls = []


async def fake_ad_card(self, old):
    calls.append(old.get("id"))
    return dict(old, image="https://scontent.example/new.jpg", at=9e9) if len(calls) == 1 else {}
orig = messenger_bot.MessengerBot.ad_card
messenger_bot.MessengerBot.ad_card = fake_ad_card
try:
    run(rc._fill_ad_card(conv))
    now_card = conversations.ad_of_chat("messenger", "acc1", "701")
    check("the fresh card replaces the old one", now_card.get("image") == "https://scontent.example/new.jpg" and calls == [POST],
          (now_card, calls))
    conversations.set_ad_card(cid, dict(card, at=1.0))
    run(rc._fill_ad_card(conversations.chi_tiet(cid)))
    check("a read that fails leaves the old card and is not retried on the next open",
          conversations.ad_of_chat("messenger", "acc1", "701").get("text") == AD_TEXT
          and not rc._ad_card_due(conversations.chi_tiet(cid)), rc._POST_MISSED)
finally:
    messenger_bot.MessengerBot.ad_card = orig


async def _refresh(refuse):
    reads = []
    bot = messenger_bot.MessengerBot({"page_id": PAGE, "access_token": TOKEN, "app_secret": ""}, "", None,
                                     giau_trang_thai=True)
    bot._client = httpx.AsyncClient(transport=httpx.MockTransport(graph_handler(reads, refuse)))
    try:
        return await bot.ad_card(dict(card, image="https://scontent.example/old.jpg"))
    finally:
        await bot._client.aclose()
fresh = run(_refresh(False))
check("reading a stored card again takes the post's current picture",
      fresh.get("image") == "https://scontent.example/full.jpg" and fresh.get("title") == card["title"], fresh)
check("a stored card whose post cannot be read gives nothing to store", run(_refresh(True)) == {})

if _fails:
    print(f"\nFAIL - test_messenger_ad_card: {len(_fails)} failed")
    sys.exit(1)
print("\nOK - test_messenger_ad_card: all pass")
