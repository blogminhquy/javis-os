"""Text that Claude Code must only read, never act on.

Claude Code treats two things in a prompt as an order to itself, before the model sees a word of it: a file mention (`@path`
puts that file's content, or that folder's listing, into the turn) and a slash command at the very start. No tool runs for
either, so an allowlist does not stop them. Both are fine in what the owner types into their own chat. Every other turn may
carry words from outside (a customer, a webhook, a page, a job queued with their text) or is limited to the tools its gate
allows, so there the prompt is text (`reads_only_text`).

Wrapped around `ClaudeSDK`, because claude_sdk_engine.py is a pinned source (improvement_claude.py):
  - `verbatim_prompts`, the SDK's own switch, from Claude Code 2.1.248 on;
  - for an older one, which ignores the switch, `plain()`: an invisible character in front of the sign. Only there, since a
    model that reviews code sees that character and reports it.
"""
import asyncio
import re

_MARK = "_javis_plain_prompt"
VERBATIM_SINCE = "2.1.248"

# Turns that carry what the owner typed: the dashboard chat and the owner's Telegram.
_OWNER_CHATS = ("chat:", "telegram:")

INVISIBLE = "\u200b"   # zero width space: Claude Code starts no mention after it
# Only a sign inside a word (name@shop.vn) stays as it is. Claude Code starts a mention after white space and after some
# punctuation, and that list differs between versions.
_MENTION = re.compile(rf"(?<![\w{INVISIBLE}])@")
_COMMAND = re.compile(r"\A([\s\ufeff]*)/")


def plain(text) -> str:
    """`text` with no file mention and no leading slash command left in it. Running it twice changes nothing more."""
    return _MENTION.sub(INVISIBLE + "@", _COMMAND.sub(r"\1" + INVISIBLE + "/", str(text or "")))


def plain_prompt(prompt):
    """The same for a whole prompt: a string, or the content blocks of a turn with pictures."""
    if not isinstance(prompt, list):
        return plain(prompt)
    return [{**b, "text": plain(b.get("text"))} if isinstance(b, dict) and b.get("type") == "text" else b
            for b in prompt]


def reads_only_text(cli) -> bool:
    """True when Claude Code must take this run's prompt as text only: everything but the owner's own chat, whatever its
    permission level. `outside_text` marks a run under an owner's tag that carries other words: a customer bot (a Telegram
    tag too), a finished job's report, an earlier message (`mark_history`). A qualified trial keeps its exact options and
    prompt."""
    if getattr(cli, "trial_profile", None) is not None:
        return False
    return bool(getattr(cli, "allowed_tools", None) or getattr(cli, "outside_text", False)
                or not str(getattr(cli, "tag", "") or "").startswith(_OWNER_CHATS))


def mark_history(cli, messages, summary="") -> None:
    """The first turn of a new thread carries the conversation so far, where a customer's message may be quoted. Marked only
    when a mention is in it, because a marked turn cannot use the process opened ahead for it (claude_warm.py)."""
    texts = [m.get("content") for m in (messages or [])] + [summary]
    if any(_MENTION.search(str(t or "")) for t in texts):
        cli.outside_text = True


def set_verbatim(opts):
    """`opts` (ClaudeAgentOptions) with the SDK's switch on; unchanged when this SDK does not know it (it came after our
    lowest version)."""
    if hasattr(opts, "verbatim_prompts"):
        opts.verbatim_prompts = True
    return opts


def switch_works() -> bool:
    """Whether the SDK and the Claude Code it starts both know the switch. False when the version cannot be read. The first
    call in an hour starts `claude --version`."""
    try:
        import claude_agent_sdk
        import claude_cli
        import claude_update
        if not hasattr(claude_agent_sdk.ClaudeAgentOptions, "verbatim_prompts"):
            return False
        cli = claude_cli.claude_cli_for_sdk()
        if cli:
            version = claude_update.cli_version(cli)
        else:       # the SDK starts the binary it came with
            from claude_agent_sdk._cli_version import __cli_version__ as version
        have = claude_update.version_tuple(version)
        return bool(have) and have >= claude_update.version_tuple(VERBATIM_SINCE)
    except Exception:  # noqa: BLE001 - not known to work, so the text is made plain
        return False


async def readable(prompt):
    """`prompt` for a client whose options went through `set_verbatim`: as it is where the switch works, else plain."""
    return prompt if await asyncio.to_thread(switch_works) else plain_prompt(prompt)


def install() -> bool:
    """Wrap `ClaudeSDK._options` and `ClaudeSDK.query` once. Idempotent. Goes in before every other wrapper of `query`, so
    a prompt one of them builds passes here too."""
    import claude_sdk_engine as eng
    cls = eng.ClaudeSDK
    f = cls.query
    while f is not None:
        if getattr(f, _MARK, False):
            return True
        f = getattr(f, "__wrapped__", None)
    options, original = cls._options, cls.query

    def _options(self):
        opts = options(self)
        return set_verbatim(opts) if reads_only_text(self) else opts

    async def query(self, prompt):
        stream = original(self, await readable(prompt) if reads_only_text(self) else prompt)
        try:
            async for ev in stream:
                yield ev
        finally:
            await stream.aclose()

    _options.__wrapped__, query.__wrapped__ = options, original
    setattr(query, _MARK, True)
    cls._options, cls.query = _options, query
    return True
