"""Che bí mật (API key, token bot, JWT, mật khẩu trong chuỗi kết nối) trước khi chữ rời máy chủ.

Tách khỏi main.py ở 0.256.0 để terminal của engine API (`coding_terminal`) dùng chung đúng một
bộ mẫu với nhật ký hội thoại: hai bản sao của cùng một danh sách regex là hai danh sách sẽ lệch
nhau ở lần thêm nhà cung cấp mới đầu tiên. Không import main (main import module này).
"""
from __future__ import annotations

import re

# Redaction patterns - port subset từ hermes-agent/agent/redact.py.
# Bảo vệ log_conversation() khỏi việc ghi vĩnh viễn API key / Telegram bot token /
# JWT vào brain/memory/conversations/*.md khi user vô tình paste vào chat
# (file này thường bị commit lên git → leak vĩnh viễn).
_SECRET_PREFIX_RE = re.compile(
    r"(?<![A-Za-z0-9_-])("
    r"sk-[A-Za-z0-9_-]{10,}"             # OpenAI / Anthropic (sk-ant) / OpenRouter (sk-or)
    r"|xai-[A-Za-z0-9]{20,}"             # xAI Grok
    r"|gsk_[A-Za-z0-9]{10,}"             # Groq
    r"|ghp_[A-Za-z0-9]{10,}"             # GitHub PAT classic
    r"|gho_[A-Za-z0-9]{10,}"             # GitHub OAuth
    r"|github_pat_[A-Za-z0-9_]{10,}"     # GitHub PAT fine-grained
    r"|AIza[A-Za-z0-9_-]{30,}"           # Google API key
    r"|hf_[A-Za-z0-9]{10,}"              # HuggingFace
    r"|tvly-[A-Za-z0-9]{10,}"            # Tavily
    r"|glpat-[A-Za-z0-9_-]{16,}"         # GitLab
    r"|[sr]k_(?:live|test)_[A-Za-z0-9]{16,}"  # Stripe
    r"|whsec_[A-Za-z0-9+/=]{16,}"        # webhook signing secret
    r"|xox[abeprs]-[A-Za-z0-9-]{16,}"    # Slack
    r"|npm_[A-Za-z0-9]{30,}"             # npm
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}"        # AWS key id
    r")(?![A-Za-z0-9_-])"
)
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_=-]{4,}){0,2}")
_TELEGRAM_BOT_RE = re.compile(r"(bot)?(\d{8,}):([-A-Za-z0-9_]{30,})")
_AUTH_HEADER_RE = re.compile(r"(authorization\s*:\s*)([A-Za-z][\w.+-]*\s+)?(\S+)", re.IGNORECASE)
_DB_CONN_RE = re.compile(
    r"((?i:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^:/@\s]{0,200}:)"
    r"(?!\$\{\w+\}@|\{\w+\}@|\$[A-Z_][A-Z0-9_]*@|<[^<>@\s]*>@)([^@\s]{1,500})(@)")  # ${DB_PASS} is a place, no password

# Hides the values saved in the key box, set once by key_box.register: this module imports nothing of Javis.
_saved_keys = None


def hide_saved_keys(hide) -> None:
    global _saved_keys
    _saved_keys = hide


def _mask_secret(token: str) -> str:
    """head6...tail4 nếu đủ dài, ngược lại '***' để không leak token ngắn."""
    if not token or len(token) < 18:
        return "***"
    return f"{token[:6]}...{token[-4:]}"

def redact_secrets(text: str) -> str:
    """Mask API key / Telegram token / JWT / DB password trước khi ghi log.

    Cheap substring pre-check trước mỗi regex để không phí cycle trên dòng
    text bình thường (pattern Hermes - ~3x faster trên log thông thường).
    """
    if not text or not isinstance(text, str):
        return text
    text = _known(text)
    if "uthorization" in text:
        text = _AUTH_HEADER_RE.sub(
            lambda m: m.group(1) + (m.group(2) or "") + _mask_secret(m.group(3)),
            text,
        )
    return text


def _known(text: str) -> str:
    """The owner's saved keys and the formats that are a secret wherever they stand."""
    if _saved_keys is not None:
        text = _saved_keys(text)
    if "eyJ" in text:
        text = _JWT_RE.sub(lambda m: _mask_secret(m.group(0)), text)
    if any(s in text for s in ("sk-", "xai-", "gsk_", "ghp_", "gho_", "github_pat_", "AIza", "hf_", "tvly-",
                               "glpat-", "k_live_", "k_test_", "whsec_", "xox", "npm_", "AKIA", "ASIA")):
        text = _SECRET_PREFIX_RE.sub(lambda m: _mask_secret(m.group(1)), text)
    if ":" in text:
        def _redact_tg(m):
            prefix = m.group(1) or ""
            digits = m.group(2)
            return f"{prefix}{digits}:***"
        text = _TELEGRAM_BOT_RE.sub(_redact_tg, text)
    if "://" in text:
        text = _DB_CONN_RE.sub(lambda m: f"{m.group(1)}***{m.group(3)}", text)
    return text


# A value next to a name like `token` or `DB_PASSWORD`. An answer about code is full of such names, so only a value that
# can be nothing but the secret itself counts: `token = await login()` and `password: string` stay as they are.
_NAME = r"(?:token|secret|password|passwd|api_?key|access_?key|secret_?key|private_?key|cookie|authorization)"
_ENV_VALUE_RE = re.compile(
    r"\b((?:[A-Z0-9]+_)*(?:TOKEN|SECRET|PASSWORD|PASSWD|PASS|API_?KEY|ACCESS_KEY|SECRET_KEY|PRIVATE_KEY|COOKIE|"
    r"AUTHORIZATION)=[\"']?)([^\s\"'`$<>{}()\[\];,]{6,})")
_QUOTED_VALUE_RE = re.compile(_NAME + r"[\"']?\s*[:=]\s*([\"'`])([A-Za-z0-9_+/=.~-]{12,})\1", re.IGNORECASE)
_BARE_VALUE_RE = re.compile(_NAME + r"[\"']?\s*[:=]\s*()([A-Za-z0-9_+/=~-]{16,})(?![\w.(\[])", re.IGNORECASE)
_BEARER_RE = re.compile(r"\b(?:bearer|basic)\s+()([A-Za-z0-9._~+/=-]{16,})", re.IGNORECASE)
_CODE_PATH_RE = re.compile(r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)+")  # process.env.S3
_ASSIGNED_RE = re.compile(
    r"(" + _NAME + r")[\"']?(\s*[:=]\s*)([\"'`]?)"
    r"([^\s\"'`=<>{}()\[\];,][^\s\"'`<>{}()\[\];,]*)(?=(\{\w+\}|[(\[]?))", re.IGNORECASE)
_PLACE_RE = re.compile(
    r"\$\w+|[?]|%s|:\w+|(?i:none|null|undefined|true|false)|" + _CODE_PATH_RE.pattern)
REDACTED = "[redacted]"


def redact_values(text: str) -> str:
    """Mask the values that stand next to a secret's name, and nothing else on the line."""
    def value(m):
        found, bare = m.group(2), m.re is _BARE_VALUE_RE
        if (not any(c.isdigit() for c in found) or not any(c.isalpha() for c in found)
                or _CODE_PATH_RE.fullmatch(found) or bare and found.isidentifier()):
            return m.group(0)
        return m.group(0)[:m.start(2) - m.start()] + REDACTED + m.group(0)[m.end(2) - m.start():]

    for pattern in (_ENV_VALUE_RE, _QUOTED_VALUE_RE, _BARE_VALUE_RE, _BEARER_RE):
        text = pattern.sub(value, text)
    return text


def carries_secret(text: str) -> bool:
    """Before a message goes to an outside service. Stricter than for an answer: `password=abc` and `password: hunter2`
    are enough. A sentence like "the token: how to renew it" and code like `token = login()` are not."""
    for m in _ASSIGNED_RE.finditer(text):
        name, sign, quote, value, call = m.groups()
        own = re.search(r"\w*$", text[max(0, m.start() - 60):m.end(1)]).group()  # token=token, api_key=api_key
        # `$` and then {NAME}: a place. `${NAME:-abc}` brings a value along.
        place = call and (call in "([" or value == "$") or value == own or _PLACE_RE.fullmatch(value)
        if place or value.isdigit() and not name.lower().startswith(("pass", "secret")):
            continue
        if sign == "=" or quote and "=" in sign or len(value) > 5 and not value.isalpha() and re.search(
                r"\d|[!@#$%^&*?+~]\w", value):
            return True
    return redact_answer(text) != text


_FILE_VALUE_RE = re.compile(
    _NAME + r"[\"']?[ \t]*[:=][ \t]*(?:([\"'`])(?=[^\s\"'`]{6})[^\s\"'`$<{][^\s\"'`]*\1|[A-Za-z0-9_+/=~!@#%^&*-]{8,}[ \t]*$)|"
    r"authorization[\"']?[ \t]*[:=][ \t]*[\"']?(?:basic|bearer)[ \t]+[A-Za-z0-9+/=._~-]{6,}", re.IGNORECASE | re.MULTILINE)


def file_carries_secret(text: str) -> bool:
    """For a file that goes to an outside service. A line like `password: correcthorse` is a sentence in a message and
    a password in a settings file, so here a lone or quoted value after the name is enough."""
    return bool(_FILE_VALUE_RE.search(text)) or carries_secret(text)


def redact_answer(text: str) -> str:
    """For text the owner reads and copies, like an answer with code in it: every line without a secret stays exactly
    as it is, so the broad rule for `Authorization:` headers (made for logs) does not run here."""
    return redact_values(_known(text))
