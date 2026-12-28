"""Reports, reminders and background results reach the owner's Telegram formatted like a chat reply (issue #2470).

    python tests/run.py telegram_report_format

Before, `main._gui_qua_kenh` and `main._tg_send_to` posted {chat_id, text} with no parse_mode, so **bold** and
### headings arrived as literal symbols, and a long report was cut at 3900 characters. They now go through
`telegram_bot.send_message`: chunks that fit, MarkdownV2 first, the same chunk as plain text when Telegram cannot
parse it, buttons on the last chunk. Also: markdown tables, [[wikilinks]] and links to files inside the brain no
longer arrive as literal pipes and brackets. No network: the HTTP client is an httpx.MockTransport.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-tg-report-format-")

import httpx  # noqa: E402
import telegram_bot as tb  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(extra)[:300]}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


# ---- 1. md_to_mdv2: tables, wikilinks, local links ----
TABLE = "Doanh thu:\n\n| Kênh | Tuần này | Tuần trước |\n|---|---:|---|\n| Shopee | 12tr | 10tr |\n| Web | 3tr | 4tr |\n\nHết."
out = tb.md_to_mdv2(TABLE)
check("a table row becomes a label: value line", "Shopee: Tuần này: 12tr; Tuần trước: 10tr" in out, out)
check("no pipes or separator row left", "|" not in out and "\\-\\-\\-" not in out, out)
out2 = tb.md_to_mdv2("| A | B |\n|---|---|\n| x | 1 |")
check("a two-column table: plain label: value", "x: 1" in out2 and "B:" not in out2, out2)
check("a pipe in plain text is not a table", "a \\| b" in tb.md_to_mdv2("a | b"))
check("a table inside a code block is left alone",
      "| A |" in tb.md_to_mdv2("```\n| A | B |\n|---|---|\n| x | 1 |\n```"))
wl = tb.md_to_mdv2("Xem [[wiki/Phễu bán hàng]] và [[Ghi chú#Mục|ghi chú này]].")
check("a wikilink keeps its label only", "Phễu bán hàng" in wl and "ghi chú này" in wl
      and "[[" not in wl and "\\[" not in wl, wl)
loc = tb.md_to_mdv2("File: [bao-cao.pdf](exports/bao-cao.pdf) ![anh](attachments/a.jpg)")
check("a link to a brain file keeps its label only",
      "bao\\-cao\\.pdf" in loc and "exports" not in loc and "attachments" not in loc and "\\!" not in loc, loc)
web = tb.md_to_mdv2("[Javis](https://example.com/a_(b))")
check("a web link is still a MarkdownV2 link", web == "[Javis](https://example.com/a_(b\\))", web)
check("bold and headings still convert", tb.md_to_mdv2("### Tóm tắt\n**12tr**") == "*Tóm tắt*\n*12tr*")

# Code inside bold, a heading or a link came out as a bare number (issue #2849). Telegram allows no code inside bold or a
# link, so the bold is split around the code and a link label keeps the words only.
for name, md, want in (
        ("code alone in bold", "Máy chính là **`may-a`** (qua **`Ket noi 1`**), máy phụ là `may-b`.",
         "Máy chính là `may-a` \\(qua `Ket noi 1`\\), máy phụ là `may-b`\\."),
        ("code between bold words", "**Chạy `npm i` nhé**", "*Chạy *`npm i`* nhé*"),
        ("code in a heading", "### Bước `npm i`", "*Bước *`npm i`"),
        ("bold in a heading", "### **Tóm tắt**", "*Tóm tắt*"),
        ("a bold link", "**[Javis](https://example.com/a_(b))**", "*[Javis](https://example.com/a_(b\\))*"),
        ("code in a link label", "[mở `a_b`](https://example.com)", "[mở a\\_b](https://example.com)"),
        ("plain numbers next to code", "12 `a` **b** 0", "12 `a` *b* 0"),
        ("the mark itself in the text", "a\x000\x00b `c`", "a0b `c`")):
    check(f"{name}: the words arrive", tb.md_to_mdv2(md) == want, tb.md_to_mdv2(md))
import share_render  # noqa: E402
page = share_render._inline("[mở `a<b`](https://e.com) [![sơ đồ](a.png)](https://e.com) [x](`b.md`) ![`q`](a.png)", "/s/T/")
check("a shared page: code and an image inside a link are shown, and no tag lands in an address",
      "mở <code>a&lt;b</code></a>" in page and 'alt="sơ đồ"' in page and "\x00" not in page
      and 'href="<' not in page and 'alt="q"' in page and page.count("<code>") == 1, page)


# ---- 2. send_message: MarkdownV2, plain fallback, chunks, buttons on the last ----
calls = []
reply = {"fn": lambda body: (200, {"ok": True, "result": {"message_id": 1}})}


def handler(request):
    body = json.loads(request.content or b"{}")
    calls.append((request.url.path.rsplit("/", 1)[-1], body))
    code, data = reply["fn"](body)
    return httpx.Response(code, json=data)


real_client = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: real_client(transport=httpx.MockTransport(handler))
try:
    ok, err = asyncio.run(tb.send_message("t", "42", "### Báo cáo\n**Doanh thu** 12tr"))
    check("one short report: one MarkdownV2 message", ok and len(calls) == 1
          and calls[0][1].get("parse_mode") == "MarkdownV2" and calls[0][1]["text"].startswith("*Báo cáo*"), calls)

    calls.clear()
    reply["fn"] = lambda body: ((400, {"ok": False, "error_code": 400,
                                       "description": "Bad Request: can't parse entities"})
                                if body.get("parse_mode") else (200, {"ok": True}))
    ok, err = asyncio.run(tb.send_message("t", "42", "**x** _y"))
    check("a MarkdownV2 parse error resends the same chunk as plain text",
          ok and len(calls) == 2 and "parse_mode" not in calls[1][1] and calls[1][1]["text"] == "**x** _y", calls)

    calls.clear()
    reply["fn"] = lambda body: (403, {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked"})
    ok, err = asyncio.run(tb.send_message("t", "42", "hi"))
    check("a refusal that is not a parse error: no plain retry, the reason comes back",
          not ok and len(calls) == 1 and "blocked" in err, (calls, err))

    calls.clear()
    reply["fn"] = lambda body: (200, {"ok": True})
    long_text = "\n\n".join(f"**Mục {i}** " + "nội dung dài " * 40 for i in range(40))
    keys = {"inline_keyboard": [[{"text": "OK", "callback_data": "rp:1:0"}]]}
    ok, err = asyncio.run(tb.send_message("t", "42", long_text, reply_markup=keys))
    sends = [b for m, b in calls if m == "sendMessage"]
    check("a long report goes as several messages, nothing cut", ok and len(sends) > 3
          and all(len(b["text"]) <= tb.TG_TEXT_MAX for b in sends)
          and "Mục 39" in sends[-1]["text"], (ok, len(sends)))
    check("buttons only on the last message",
          sends[-1].get("reply_markup") == keys and not any(b.get("reply_markup") for b in sends[:-1]))

    calls.clear()
    ok, err = asyncio.run(tb.send_message("t", "42", long_text, max_parts=2, more_note="(more in the inbox)"))
    check("max_parts caps the messages and says where the rest is",
          ok and len(calls) == 2 and "more in the inbox" in calls[-1][1]["text"], len(calls))
finally:
    httpx.AsyncClient = real_client


# ---- 3. The owner paths in main.py use it ----
import main  # noqa: E402

cfg = main.cfgmod.read_settings()
cfg["telegram"] = {"enabled": True, "token": "123:abc", "chat_id": "42"}
main.cfgmod.write_settings(cfg)
calls.clear()
reply["fn"] = lambda body: (200, {"ok": True})
httpx.AsyncClient = lambda *a, **kw: real_client(transport=httpx.MockTransport(handler))
try:
    ok, err = asyncio.run(main._gui_qua_kenh("42", "### Kết quả\n**Xong** việc"))
    check("background report to Telegram: MarkdownV2", ok and calls
          and calls[0][1].get("parse_mode") == "MarkdownV2" and calls[0][1]["text"].startswith("*Kết quả*"), calls)
    calls.clear()
    ok, err = asyncio.run(main._gui_qua_kenh("42", long_text))
    check("a long background report is not cut at one message", ok and 1 < len(calls) <= main._TG_REPORT_MAX_PARTS
          and all(len(b["text"]) <= tb.TG_TEXT_MAX for _, b in calls), len(calls))
    calls.clear()
    ok, err = asyncio.run(main._tg_send_to("42", "**Nhắc** họp"))
    check("_tg_send_to: MarkdownV2 too", ok and calls and calls[0][1].get("parse_mode") == "MarkdownV2", calls)
    calls.clear()
    ok, err = asyncio.run(main._gui_qua_kenh("99", "x"))
    check("a chat off the allow-list still gets nothing", not ok and not calls, (ok, err, calls))
finally:
    httpx.AsyncClient = real_client

# Every sendMessage in main.py goes through the shared helper, except the fixed one-line connection test.
src = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
raw = [ln for ln in src.splitlines() if "api.telegram.org" in ln and "sendMessage" in ln]
check("no other raw Telegram sendMessage in main.py", len(raw) == 1 and "t['token']" in raw[0], raw)


# ---- 4. A dedicated bot's send_text keeps its MarkdownV2 + plain behaviour ----
class Client:
    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


bot = tb.TelegramBot.__new__(tb.TelegramBot)
bot.token = "t"
posted = []


async def fake_post(client, method, **kw):
    posted.append(kw["json"])
    md = "parse_mode" in kw["json"]
    return httpx.Response(400 if md else 200, json={"ok": not md, "error_code": 400 if md else None,
                                                  "description": "can't parse entities" if md else ""})

bot._post = fake_post
httpx.AsyncClient = Client
try:
    ok, err = asyncio.run(bot.send_text("7", "**hi**"))
finally:
    httpx.AsyncClient = real_client
check("TelegramBot.send_text: MarkdownV2 first, plain on a parse error",
      ok and len(posted) == 2 and posted[0].get("parse_mode") == "MarkdownV2" and "parse_mode" not in posted[1], posted)
check("TelegramBot.send_text: empty text still refused", asyncio.run(bot.send_text("7", "  "))[0] is False)

print()
if fails:
    print(f"{len(fails)} FAIL")
    raise SystemExit(1)
print("all ok")
