"""#2137: an owner chat on the Claude Code engine gets the Claude in Chrome tools.

Print mode (what the Agent SDK runs) ignores Claude Code's own "Enabled by default" setting for Chrome and only adds
the browser tools with `--chrome`. Javis passes the flag for owner chat turns when that setting is on and the CLI
knows the flag; customer bots and gated background runs never get it.

    python tests/run.py claude_chrome
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-chrome-"))
import claude_cli  # noqa: E402
import main as srv  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


cfg = tempfile.mkdtemp(prefix="javis-claude-cfg-")
os.environ["CLAUDE_CONFIG_DIR"] = cfg
has_flag = {"v": True}
claude_cli.co_co = lambda co: has_flag["v"] if co == "--chrome" else False


def write_cfg(obj):
    with open(os.path.join(cfg, ".claude.json"), "w", encoding="utf-8") as f:
        f.write(obj if isinstance(obj, str) else json.dumps(obj))


try:
    import claude_chrome
except ImportError:
    claude_chrome = None
on = getattr(claude_chrome, "default_on", None)
check("claude_chrome.default_on exists", callable(on))
if callable(on):
    check("no .claude.json: off", on() is False)
    write_cfg({"claudeInChromeDefaultEnabled": True})
    check("Enabled by default on + CLI knows --chrome: on", on() is True)
    has_flag["v"] = False
    check("an old CLI without --chrome: off, so the turn never dies on an unknown option", on() is False)
    has_flag["v"] = True
    write_cfg({"claudeInChromeDefaultEnabled": False})
    check("Enabled by default off: off", on() is False)
    write_cfg("{broken")
    check("unreadable .claude.json: off", on() is False)
    write_cfg([1])
    check(".claude.json that is not an object: off", on() is False)

write_cfg({"claudeInChromeDefaultEnabled": True})


class _Cli:
    chrome = False


cli_chrome = getattr(srv, "_cli_chrome", None)
check("main._cli_chrome exists", callable(cli_chrome))
if callable(cli_chrome):
    c = _Cli()
    cli_chrome(c)
    check("owner chat turn: chrome on", c.chrome is True)
    cli_chrome(c, owner=False)
    check("customer bot turn on the same engine object: chrome switched back off", c.chrome is False)

# Every engine Javis builds (claude_cli.claude_engine) puts --chrome next to the system prompt file, never on a gated
# run. claude_sdk_engine.py itself stays byte for byte the qualified source: the flag is added from outside.
e = claude_cli.claude_engine(system_prompt="hello", tag="chat")
e.chrome = True
extra = getattr(e._options(), "extra_args", None) or {}
check("owner chat options carry --chrome", "chrome" in extra and extra["chrome"] is None, extra)
check("--chrome keeps the system prompt file", "append-system-prompt-file" in extra, extra)
e._cleanup_tmp()
plain = claude_cli.claude_engine(tag="loop:x")
check("a run nobody marked never passes --chrome",
      "chrome" not in (getattr(plain._options(), "extra_args", None) or {}))
g = claude_cli.claude_engine(tag="loop:x", allowed_tools=["Read"])
g.chrome = True
check("a gated run never passes --chrome", "chrome" not in (getattr(g._options(), "extra_args", None) or {}))
for mode in ("suggest", "auto"):
    m = claude_cli.claude_engine(tag="chat")
    m.chrome = True
    m.javis_mode = mode
    check(f"a {mode} turn never passes --chrome (browser tools are not hub tools)",
          "chrome" not in (getattr(m._options(), "extra_args", None) or {}))
    m._cleanup_tmp()
f = claude_cli.claude_engine(tag="chat")
f.chrome = True
f.javis_mode = "full"
check("a full-access turn passes --chrome", "chrome" in (getattr(f._options(), "extra_args", None) or {}))
f._cleanup_tmp()
t = claude_cli.claude_engine(tag="chat")
t.chrome = True
t.trial_profile = type("P", (), {"options": staticmethod(lambda eng: type("O", (), {"extra_args": {}})())})()
check("a qualification trial keeps its exact options", "chrome" not in (t._options().extra_args or {}))

# Both owner chat paths set it every turn; the channel path only for the owner, never for a customer bot. A discussion
# of the inbox agent panel carries a customer's words, so neither path gives it the tools (2026-12-13, the turn itself
# is covered by test_inbox_agent_read_only and test_inbox_discussion_partners).
src = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
check("dashboard chat turn calls _cli_chrome, off for an inbox panel discussion",
      "_cli_fast(cli)\n                _cli_chrome(cli, owner=not _inbox_discussion(_row0))" in src)
check("channel turn calls _cli_chrome only for the owner, off for a customer bot and a panel turn",
      "_cli_chrome(cli, owner=not (bot or read_only))" in src)

print(f"\n{'ALL OK' if not fails else str(len(fails)) + ' FAIL'}")
sys.exit(1 if fails else 0)
