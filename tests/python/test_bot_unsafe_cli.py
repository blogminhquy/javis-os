"""A customer bot never runs on Antigravity CLI, and an empty Antigravity turn names the right cause (issue #2314).

    python tests/run.py bot_unsafe_cli      (no network)

`agy` always loads the shared HOME MCP config, whose `javis` entry is whatever the last Antigravity engine wrote
(often the owner's brain at the owner's level), and keeps its own file and terminal tools. A stranger must never
drive that, so both bot paths refuse it before any engine starts, and the turn may hop to the next route only when
the owner allowed the bot to answer on the next model.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import sys

import antigravity_cli  # noqa: E402
import main  # noqa: E402

_fails = []


def check(name, ok, extra=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  [{extra}]" if (not ok and extra) else ""))
    if not ok:
        _fails.append(name)


def _no_engine(*a, **k):
    raise AssertionError("an engine was started for a customer bot on Antigravity CLI")


main._api_stream = _no_engine
main._api_stream_mcp = _no_engine
notice = main._bot_unsafe_cli_notice("antigravity-cli")
common = dict(sess={}, sysprompt="Agent role", prov="antigravity-cli", api_key="", api_model="gemini",
              reasoning="off", progress=None, runtime_trace=None, brain=None, chat_id="c1")
try:
    out = asyncio.run(main._bot_tra_loi("Tư vấn máy 10 triệu", **common))
    check("Read-only bot on Antigravity is refused before any engine runs", out == notice, out)
except AssertionError as e:
    check("Read-only bot on Antigravity is refused before any engine runs", False, e)
try:
    out = asyncio.run(main._bot_tra_loi_co_tool("Tư vấn máy 10 triệu", muc_quyen="read_docs", **common))
    check("a bot with tools on Antigravity is refused too", out == notice, out)
except AssertionError as e:
    check("a bot with tools on Antigravity is refused too", False, e)
check("the notice starts with the warning mark the bot runtime treats as a technical error",
      notice.startswith("⚠ "))
check("Grok Build is not refused (hub in the working folder, tools denied by flag)",
      "grok-cli" not in main.BOT_UNSAFE_CLI)

# The refusal must never read as a quota, overload or sign-in error: the reroute loop would rest the owner's
# Antigravity account(s) for an hour and hop with the wrong reason (review of the first draft of this fix).
import aux_engine  # noqa: E402
import localefmt  # noqa: E402
for lang in ("vi", "en"):
    tok = localefmt._UI_YEU_CAU.set(lang)
    try:
        n = main._bot_unsafe_cli_notice("antigravity-cli")
        check(f"[{lang}] the refusal is not a quota error", not aux_engine.cooldown_for(n), n)
        check(f"[{lang}] the refusal is not an overload error", not main._tg_busy_out(n), n)
        check(f"[{lang}] the refusal is not a sign-in error",
              not main._tg_signin_out(n, main._tg_signin_card("antigravity-cli", "cli", "")), n)
    finally:
        localefmt._UI_YEU_CAU.reset(tok)

src = (SERVER / "main.py").read_text(encoding="utf-8")
loop = src[src.index("_tried = []\n        while isinstance(out, str)"):]
loop = loop[:loop.index("_nxt = _chat_next_route(")]
check("the refusal hops only when the owner allowed the next model for this bot",
      "_why = \"unsupported\"" in loop and "BOT_UNSAFE_CLI" in loop and "quota_fallback_on(bot)" in loop)
check("the refusal is matched before the quota and sign-in checks",
      loop.index("BOT_UNSAFE_CLI") < loop.index("_tg_quota_out(") < loop.index("_tg_signin_out("))
route = src[src.index("def _chat_next_route("):src.index("def _chat_next_route(") + 9000]
check("the hop goes to the next card, never another Google account of the same CLI",
      'reason in ("overload", "unsupported")' in route)


# An Antigravity turn that ran tools and ended empty is not the old lost-stdout bug.
async def _run(co_tool):
    cli = antigravity_cli.AntigravityCLI(tag="test")
    cli.cli_path = sys.executable     # any existing binary: the turn itself is replaced below
    cli._chon_duong = lambda full: "argv"

    async def _mot_luot(full, prompt, duong, ket, giu_loi=False):
        ket.update({"text": "", "co_tool": co_tool, "loi": False, "cac_loi": []})
        if False:
            yield {}
    cli._mot_luot = _mot_luot
    return [ev async for ev in cli.query("hi")]


evs = asyncio.run(_run(True))
msg = " ".join(str(e.get("content")) for e in evs if e.get("type") == "error")
check("an empty turn after tool steps says so", "agy" not in msg and ("công cụ" in msg or "tools" in msg), msg)
check("and does not tell the owner to upgrade the CLI", "--version" not in msg and "install" not in msg.lower()
      and "nâng cấp" not in msg and "upgrad" not in msg.lower(), msg)
evs = asyncio.run(_run(False))
msg = " ".join(str(e.get("content")) for e in evs if e.get("type") == "error")
check("an empty turn with no step at all keeps the lost-stdout hint", "nâng cấp" in msg or "upgrad" in msg.lower(), msg)

print()
if _fails:
    print(f"{len(_fails)} FAIL")
    raise SystemExit(1)
print("ALL PASS")
