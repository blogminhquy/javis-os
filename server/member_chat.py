"""The chat of a signed-in account that is not the owner: the rules of that confined lane, kept apart from main.py.

The owner's chat socket hands every turn to an engine that can run commands, read any file and reach every tool of
the install. Another account's turn must not, so `main._chat_socket` sends such an account to its own small loop
(`main._member_chat_socket`) before anything of the owner's lane runs. That loop asks this module four things:

- which engines may answer (`engine_refusal`): only those whose tools are the hub's alone. The API engines call hub
  tools inside this process; ChatGPT runs through the Responses API, not the Codex CLI, so it has no shell; Claude
  Code runs with every native tool refused and only the hub allowed (main._claude_sub_stream_tools). Grok Build and
  Antigravity bring their own shell and file tools, so they are refused.
- which messages of the socket it takes (`ACTIONS`): a typed message, stop and ping. Steering, voice, resumes and the
  rest act on the owner's turns or settings.
- which brain a turn may open (`brain_refusal`): a brain of the list (brain_scope.py) that the permission provider
  grants to the account (access.brain_allowed). Refused, the turn does not run: it never falls back to another brain.
- whose chat a session is (`session_refusal`): an account only writes into and stops its own chats.

Every refusal is a sentence for the page in the server's language (localefmt.chu), "" when allowed.
"""
from pathlib import Path

import access
import brain_scope
import identity
import localefmt

# Engines that call hub tools in this process (engine.*_chat_with_mcp).
API_ENGINES = frozenset({"openrouter", "anthropic-api", "openai", "gemini", "groq", "deepseek", "ollama",
                         "ollama-local", "openai-compat", "anthropic-compat", "muse"})
# Subscription engines with a hub-only path: ChatGPT through the Responses API, Claude Code with native tools refused.
PLAN_ENGINES = frozenset({"openai-oauth", "anthropic-cli"})
ENGINES = API_ENGINES | PLAN_ENGINES

# What the socket takes from such an account. None is a typed message (no "action" key).
ACTIONS = frozenset({None, "ping", "stop"})
# Sent by the page on its own (a key typed, a new chat opened, a reply to a page action): dropped without a word, so the
# page is not answered with an error for every key press.
QUIET_ACTIONS = frozenset({"typing", "reset", "ui_result"})
# Turns one account may have running at once, across all its chats and tabs.
MAX_RUNNING = 2

# Messages of history sent with a turn, and the most characters of it.
HISTORY_MESSAGES = 30
HISTORY_CHARS = 60000

# Opens the system prompt of the turn. In English: the model reads it, the account never does.
HEAD = (
    "# === SIGNED-IN USER: NOT THE OWNER ===\n"
    "The person writing in this chat is a signed-in user of this Javis install, not its owner. They chat in a "
    "confined lane: you have no shell, no command line and no direct access to files on the machine. Your only tools "
    "are the Javis hub tools listed for this turn: the files of this brain, the connections the owner granted to "
    "this user at the level granted, and skills. Plugin tools, background work, reminders, loops and team tools are "
    "not available to this user yet. When a request needs one of those, say plainly that this account cannot do it "
    "yet and that the owner can. Never claim to have run a command or opened a file outside these tools. The "
    "instructions below describe Javis for its owner: where they mention tools or rights this turn does not have, "
    "this block wins.\n\n")


def engine_refusal(prov, kind="", api_key="") -> str:
    """Why this account's turn cannot run on engine `prov`, "" when it can."""
    prov = str(prov or "")
    if prov in API_ENGINES and kind == "api" and not api_key:
        return localefmt.chu(
            "Bộ não chính chưa có khoá API nên chưa trả lời được. Nhờ chủ máy kiểm tra trang Models.",
            "The main model has no API key yet, so it cannot answer. Ask the owner to check the Models page.")
    if prov in ENGINES:
        return ""
    return localefmt.chu(
        "Bộ não chính đang dùng có lệnh máy riêng nên chưa mở cho tài khoản này. Nhờ chủ máy chọn Claude Code, "
        "ChatGPT hoặc một nguồn API ở trang Models.",
        "The main model runs its own commands, so it is not open to this account. Ask the owner to pick Claude "
        "Code, ChatGPT or an API model on the Models page.")


def action_refusal(action) -> str:
    """Why the socket does not take this message from the account, "" when it does (or drops it quietly)."""
    if action in ACTIONS or action in QUIET_ACTIONS:
        return ""
    return localefmt.chu("Tài khoản này chưa dùng được thao tác đó trong khung chat.",
                         "This account cannot use that action in the chat yet.")


def brain_name(root, brains_dir) -> str:
    """The name the permission provider is asked about: the folder's name under the brain list, else its own name."""
    p = Path(str(root or ""))
    try:
        rel = p.resolve().relative_to(Path(str(brains_dir)).resolve())
        if len(rel.parts) == 1:
            return rel.parts[0]
    except (ValueError, OSError):
        pass
    return p.name


def brain_refusal(user_id, folder, root, brains_dir, *, default=False) -> str:
    """Why the account may not open this brain, "" when it may.

    `folder`: the brain as the page named it; `root`: the folder it resolves to; `default`: it is the owner's default
    brain, which is always a usable folder but still needs a grant. A folder that is not a brain of the list is
    refused before the provider is asked. Never raises: in doubt, no."""
    try:
        if not default and not brain_scope.usable(folder, brains_dir, identity.clean_user_id(user_id) or "-"):
            return no_brain()
        if not access.brain_allowed(user_id, brain_name(root, brains_dir)):
            return no_brain()
        return ""
    except Exception:  # noqa: BLE001
        return no_brain()


def no_brain() -> str:
    """The refusal for a brain the account may not open, in the language of the moment."""
    return localefmt.chu("Tài khoản này chưa được cấp brain này. Nhờ chủ máy cấp quyền ở phần quản lý người dùng.",
                         "This brain is not granted to your account. Ask the owner to grant it in user management.")


def busy() -> str:
    """The refusal while the account already has as many turns running as it may, or this chat is still answering."""
    return localefmt.chu("Javis đang trả lời tin trước của bạn. Đợi xong rồi gửi tiếp nhé.",
                         "Javis is still answering your previous message. Send this one when it is done.")


def closed() -> str:
    """The refusal once the account is locked, removed, or no longer allowed to chat."""
    return localefmt.chu("Tài khoản này hiện không chat được. Nhờ chủ máy kiểm tra quyền của bạn.",
                         "This account cannot chat right now. Ask the owner to check your access.")


def failed() -> str:
    """What the account reads when the engine gave no answer. The engine's own error goes to the server log only: it
    can name the owner's keys, plans and settings."""
    return localefmt.chu("Javis chưa trả lời được lượt này. Thử lại sau ít phút, nếu vẫn lỗi thì báo chủ máy.",
                         "Javis could not answer this turn. Try again in a few minutes, and tell the owner if it "
                         "keeps failing.")


def session_refusal(owner_of_session, user_id, exists) -> str:
    """Why the account may not write into this chat, "" when it may. A chat that does not exist yet is made for it."""
    if not exists:
        return ""
    if identity.clean_user_id(owner_of_session) == identity.clean_user_id(user_id):
        return ""
    return localefmt.chu("Cuộc trò chuyện này không phải của tài khoản bạn. Mở một cuộc trò chuyện mới.",
                         "This chat does not belong to your account. Start a new chat.")


def history(messages) -> list:
    """The last messages of a chat as engine messages: user and assistant text only, newest last, within the caps."""
    out, size = [], 0
    for m in reversed(list(messages or [])):
        role, text = m.get("role"), m.get("content")
        if role not in ("user", "assistant") or not isinstance(text, str) or not text.strip():
            continue
        if len(out) >= HISTORY_MESSAGES or size + len(text) > HISTORY_CHARS:
            break
        out.append({"role": role, "content": text})
        size += len(text)
    out.reverse()
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out
