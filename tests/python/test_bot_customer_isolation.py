"""A customer bot never runs as the owner's coding assistant, and never shows the server's folders (issue #2071).

    python tests/run.py bot_customer_isolation      (no model call: the engine is built, not run)

Issue #2071: a personal-Zalo bot on Claude Code answered a customer's sticker plus "onew" with "what do you want me to
do in E:\\JAVIS-OS?". Its chat-only turn ran in the server's own folder (the install, a git clone holding Javis's
CLAUDE.md) and the SDK loaded every settings source; the customer's words came bare; nothing checked the answer.
  1. a chat-only turn with no brain (a customer bot's default level, also a title or a summary) runs in an empty folder
     of Javis's own and loads no settings (`setting_sources=[]`); the tool level does the same, and has no Skill;
  2. a narrow bot turn carries "[Customer message]" under the clock line;
  3. an answer naming one of this server's folders is held back as a failed turn (not sent, the owner told); a path on
     the customer's own computer (C:\\Users, %APPDATA%) still goes out.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-bot-isolation-"))

import chatbot_runtime  # noqa: E402
import config as cfgmod  # noqa: E402
import main  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(extra)[:300]}]" if not cond and extra else ""))
    if not cond:
        fails.append(name)


built = []
real_engine = main.claude_engine
real_doc = main._claude_sub_doc
main.claude_engine = lambda *a, **k: built.append(real_engine(*a, **k)) or built[-1]
main._claude_sub_doc = lambda cli, prompt, model: cli
try:
    msgs = [{"role": "system", "content": "You are the shop's assistant."}, {"role": "user", "content": "onew"}]
    cli = main._claude_sub_stream("sonnet", msgs, tiet_kiem=True, tag="bot")
    bare = main._bare_claude_cwd()
    check("a chat-only turn with no brain runs in Javis's own empty folder, not the server's folder",
          cli.cwd == bare and Path(bare).parent == Path(cfgmod.STATE_DIR) and cli.cwd != os.getcwd(), cli.cwd)
    check("that folder holds no CLAUDE.md and is no git repo",
          not (Path(bare) / "CLAUDE.md").exists() and not (Path(bare) / ".git").exists())
    try:
        o = cli._options()
        check("it loads no settings from disk", getattr(o, "setting_sources", None) == [], getattr(o, "setting_sources", None))
    except ImportError:
        print("skip  setting_sources (claude-agent-sdk not installed here)")
    cli2 = main._claude_sub_stream_tools("sonnet", msgs, brain="brain", tag="bot", mode="auto")
    check("the tool level runs in the same empty folder", cli2.cwd == bare, cli2.cwd)
    check("the tool level has no Skill or slash command", "Skill" in cli2.disallowed_tools
          and "SlashCommand" in cli2.disallowed_tools)
    try:
        o2 = cli2._options()
        check("the tool level loads no settings from disk", getattr(o2, "setting_sources", None) == [])
    except ImportError:
        pass
    cli3 = main._claude_sub_stream("sonnet", msgs, brain="brain", tag="chat")
    check("an owner turn with a brain still runs in that brain", cli3.cwd == main._brain_root("brain"), cli3.cwd)
finally:
    main.claude_engine, main._claude_sub_doc = real_engine, real_doc

# 2. The label.
src = (SERVER / "main.py").read_text(encoding="utf-8")
check("a narrow bot turn labels the customer's words under the clock line",
      '_clock = _turn_block + context_compiler.dong_ho_ngan() + "\\n" + chatbot_runtime.turn_label(bot, meta)' in src)
check("the label says it is a customer's message", "khách" in chatbot_runtime.customer_label().lower()
      or "customer" in chatbot_runtime.customer_label().lower())

# 3. The guard.
root = str(Path(SERVER).parent.resolve())
check("an answer naming the install folder is held back",
      bool(chatbot_runtime.leak_notice(f"Bạn muốn mình làm gì trong `{root}`?")))
check("in Windows spelling too", bool(chatbot_runtime.leak_notice("Mở " + root.replace("/", "\\") + "\\server nhé")))
check("the state folder and the bot's brain count", bool(chatbot_runtime.leak_notice(f"xem {cfgmod.STATE_DIR}/x"))
      and bool(chatbot_runtime.leak_notice("file /srv/brains/shop/notes.md", {"brain": "/srv/brains/shop"})))
check("a path on the customer's own computer still goes out",
      chatbot_runtime.leak_notice("Anh mở %APPDATA%\\MuseGateway hoặc C:\\Users\\Ten\\Downloads nhé") == "")
check("a word that merely contains the folder name is not a leak",
      chatbot_runtime.leak_notice("Xem https://example.com" + root + "x/page") == "")
check("a clean answer passes", chatbot_runtime.leak_notice("Dạ shop còn hàng ạ") == "")
check("short folders every Docker install has (/app, /data) are not treated as this server's",
      chatbot_runtime.leak_notice("Anh chạy docker exec javis ls /data hoặc /app nhé", {"brain": "/data"}) == "")
rt = (SERVER / "chatbot_runtime.py").read_text(encoding="utf-8")
check("the guard sits with the engine-notice gate, so a hit is a failed turn the owner is told about",
      "if isinstance(out, dict) and leak_notice(out.get(\"text\"), cfg):" in rt
      and rt.index("leak_notice(out.get") > rt.index("out = engine_notice(out.get(\"text\"))"))

if fails:
    print(f"\nFAIL - test_bot_customer_isolation: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_bot_customer_isolation: all pass")
