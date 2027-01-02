"""
JAVIS MCP HUB - điểm đấu DUY NHẤT cho mọi engine.
- Claude Code / Codex thấy hub như MỘT MCP server http tên "javis" (config 1 entry).
- Engine API (OpenRouter/OpenAI/Anthropic) gọi in-process qua discover_all().
Hub lo trọn: gộp tool mọi connection (namespaced), ENFORCE quyền 3 mức + mode loop
(lớp CỨNG, không phụ thuộc prompt), audit log, cache, rate limit, meta-tool.

Quyền: mcp_catalog.allowed(connector, perm_connection, mode_lượt_chạy, tool, args).
Mode đến từ header X-Javis-Mode (Claude/Codex) hoặc tham số (engine API).
"""
import asyncio
import contextvars
import hashlib
import fnmatch
import json
import os
import re
import secrets as _secrets
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote, unquote

from fastapi.responses import JSONResponse, Response

import access
import account_agents
import account_inbox
import bot_paths
import brain_scope
import brain_wall
import chatbot_doc_tools
import coding_files
import default_brain
import config
import doc_text
import hub_trace
import identity
import job_recipes
import kept
import key_box
import localefmt
import made_by
import mcp_catalog
import mcp_client
import mcp_store
import once_ledger
import turn_ledger
import scout
import agent_recall   # javis_recall: an assistant's memory searched instead of preloaded (2026-11-27)
import wiki_recall    # javis_wiki: the brain's wiki/ and sources/ searched instead of read whole (2026-12-03)
import code_mode
import delivery_ledger   # issues #1846, #1851: what a tool delivered is not sent again
import secret_guard
import send_receipt     # issue #2164: a send tool tells the model sent, failed or unknown
import main_prompt_rendering   # the router's fixed skill order, shared with the system prompt
import skill_finder      # 2026-11-27: find a skill by its whole description (search, suggestions, learning)
import skill_router
import skill_usage
import team_gate
import staging_area    # each account has its own part of the chat upload area (A2, 2026-12-15)
import tool_finder
import tool_images
import tool_pins
import tool_result_shaper
import tool_schema
import zalo_voice_history
import tool_result_reuse   # 2026-11-17: compact JSON + per-turn repeat references for CLI engines
import section_select   # 2026-11-18: load the parts of a long menu-style skill a task needs
import tool_result_tools
import turn_context
import zalo_sent_ledger   # issue #1775: a Zalo message a model sends is Javis's, not the owner's hand
from config import STATE_DIR

_TOKEN_PATH = STATE_DIR / ".hub_token"
_AUDIT_PATH = STATE_DIR / "mcp_audit.jsonl"
_CACHE_TTL = 60
# Vòng dò có nguồn bị BỎ QUA (quá hạn/lỗi) thì danh sách tool là bản THIẾU. Cache nó đủ 60
# giây là đóng băng cái thiếu đó: mọi lượt chat mở trong cửa sổ ấy nhận một hộp công cụ vắng
# nguồn, mà CLI engine chỉ đọc danh sách MỘT LẦN lúc mở phiên nên cả phiên chat đó coi như
# mất nguồn. Bản thiếu vẫn phải cache (không thì một nguồn chết là mỗi lượt lại đi dò lại từ
# đầu), chỉ là cache NGẮN để lượt sau còn cơ hội thấy nguồn đã hồi.
_CACHE_TTL_THIEU = 10
# 0.382.0: a COMPLETE list past its 60 s is still served (up to this age) while a refresh runs in the background, so a
# chat turn that opens an engine after a pause does not wait for every source to be dialled again. A partial list
# keeps the short synchronous rule above; any change to the connection store (mtime) or invalidate_cache() still
# drops the entry at once.
_CACHE_STALE_MAX = 900
# 2026-11-10: a source that stays down. The short rule above makes every turn dial again after 10 s, and a source that
# accepts the connection but never answers holds that dial for the full timeout: measured 20 s added to EVERY chat turn
# for as long as it stays down. Once two dials in a row came back missing the SAME sources, the partial list is served
# as it is (up to this age) while the next dial runs in the background. The first miss still gets its synchronous
# second chance, so a source that was only slow once is not written off; a source that recovers shows up one refresh
# later instead of making everybody wait for it in the meantime.
_CACHE_STALE_THIEU_MAX = 300
# Entries of the module cache. One entry is a whole tool table (100 KB to 1 MB), and keys that end in a session id
# (coding sessions, API-engine background work) never repeat, so without a cap the table of every session that ever
# ran stayed in memory. Past the cap the oldest entries go; nothing is lost but one dial.
_CACHE_MAX = 48
_refreshing: set = set()
_cache = {}          # (mode, vault_root) -> {"tools", "route", "ts", "mtime"}
_cache_epoch = 0
_rate = {}           # conn_id -> deque[timestamps]
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic"}


# ============================================================
# Token / URL
# ============================================================
_mem_token = None   # fallback khi STATE_DIR không ghi được - PHẢI ngẫu nhiên, không được hằng số


def _token_on_disk() -> str:
    return _TOKEN_PATH.read_text(encoding="utf-8").strip() if _TOKEN_PATH.exists() else ""


# 2026-11-13: every request to /hub/mcp compares its Bearer with this token, and each compare read the file on the
# event loop: one more read that froze the hub when the disk stalled. The loop reads it from memory (kept.py).
_TOKEN = kept.Value(lambda: _token_on_disk(), key=lambda: str(_TOKEN_PATH), name="hub token")


def hub_token():
    global _mem_token
    try:
        t = _TOKEN.get()
        if t:
            return t
        t = _secrets.token_urlsafe(32)
        _TOKEN_PATH.write_text(t, encoding="utf-8")
        _TOKEN.drop()
        try:
            os.chmod(_TOKEN_PATH, 0o600)
        except Exception:
            pass
        return t
    except Exception as e:
        print(f"[hub] token: {e}", file=sys.stderr)
        if not _mem_token:
            _mem_token = _secrets.token_urlsafe(32)
        return _mem_token


def hub_port():
    try:
        return int(os.getenv("JAVIS_PORT", "7777"))
    except ValueError:
        return 7777


def hub_url():
    return f"http://127.0.0.1:{hub_port()}/hub/mcp"


def hide_hub_token(text):
    """`text` without the hub bearer (security fix, 2026-11-10).

    Engine configs that Javis writes carry the bearer, and some of them live inside a brain (`.grok/config.toml`,
    `.agents/mcp_config.json`). A file tool that returned one of them handed the model, and whoever steers it, the key
    of the whole hub. The tools still read those files; the key itself never leaves in a tool result."""
    if not isinstance(text, str) or not text:
        return text
    try:
        tok = hub_token()
    except Exception:  # noqa: BLE001
        return text
    return text.replace(tok, "[hub token hidden]") if tok and tok in text else text


def account_body_refusal(body) -> bool:
    """True when the body of a hub call made with an account's turn key carries the install's hub token: as written,
    in a JSON string once decoded (\\u escapes), or percent-decoded (a URL). A tripwire: a token cut in pieces or
    encoded some other way still passes, which is why the engine's own reads are fenced first (engine_grants.py)."""
    if not isinstance(body, str) or not body:
        return False
    try:
        tok = hub_token()
    except Exception:  # noqa: BLE001
        return False
    if not tok or len(tok) < 16:
        return False
    texts = [body, unquote(body)]
    try:
        stack = [json.loads(body)]
    except ValueError:
        stack = []
    while stack and len(texts) < 2000:
        v = stack.pop()
        if isinstance(v, str):
            texts += [v, unquote(v)]
        elif isinstance(v, dict):
            stack += list(v.values())
        elif isinstance(v, list):
            stack += v
    return any(tok in t for t in texts)


def vault_header_refused(p) -> bool:
    """True when a client-sent vault path points at Javis's own state instead of a brain (security fix, 2026-11-10).

    The X-Javis-Vault header used to accept any directory that exists. With the state directory (or a folder above it)
    as the "brain", the file tools of the hub read `.sessions.json` and wrote `plugins/<x>/plugin.yaml`, which the
    server loads as Python. A brain is never the state directory, never a plugin or pack folder inside it, and never a
    folder that contains it. Brains kept under BRAINS_DIR stay valid even when BRAINS_DIR sits inside the state
    directory."""
    try:
        p = Path(p).resolve()
        st = Path(STATE_DIR).resolve()
    except (OSError, ValueError):
        return True
    if p == st or p in st.parents:
        return True
    if st not in p.parents:
        return False
    try:
        br = _brains_dir().resolve()
        if br != st and (p == br or br in p.parents) and (br == st or st in br.parents):
            return p == br          # a brain under BRAINS_DIR is fine; BRAINS_DIR itself is not a brain
    except (OSError, ValueError):
        pass
    try:
        top = p.relative_to(st).parts[0].lower()
    except (ValueError, IndexError):
        return True
    # Folders of the state directory that hold code the server runs, or its secrets and stores.
    return top in ("plugins", "packs", ".staging", "__pycache__") or top.startswith(".")


def allow_patterns():
    """Pattern cho --allowedTools của loop: mọi tool qua hub đều mang tên mcp__javis__*."""
    return ["mcp__javis"]


# Tools that only the OWNER's own sessions may see (0.77.0). A dedicated bot at the "can write" / "full" level gets
# hub tools, and there the person steering the model is a stranger. These two read every customer chat the reply
# judge logged and retune the bot itself, so a customer must never reach them, not even through the lazy
# `javis_run_tool`. `discover_all(for_bot=True)` drops them before the lazy tier; bot paths pass that flag (API
# engines directly, Claude Code through the X-Javis-Bot header written by `claude_config_path(bot=True)`).
# `javis_team` (0.173.0) creates, edits and deletes team chats and writes assistant files: owner-only for the same reason.
# `javis_watch` (0.239.0) makes the server fetch an address on a schedule and message the owner: not a customer's call.
# `javis_login` (0.251.0) opens pages signed in as the owner (login vault): a customer must never browse as them.
# Its op=browser (2026-11-21) puts a sign-in into the Playwright browser; `discover_all` then also keeps that
# browser's own tools away from a bot.
OWNER_ONLY_TOOLS = frozenset({"javis_reply_policy", "javis_reply_policy_tune", "javis_team", "javis_memory",
                              "javis_watch", "javis_login",
                              # 0.403.0: changes which notices reach the owner. A customer must never mute the owner.
                              "javis_notify",
                              # 2026-11-04: renames Javis Core in the owner's brain. Not a customer's call.
                              "javis_core_name",
                              # 2026-11-10: steers which model background jobs run on. Not a customer's call.
                              "javis_tune",
                              # 2026-11-15: rewrites assistants, skills and memory, attaches Javis's own code, updates
                              # and restarts the install. Only the owner asks for that.
                              "javis_improve",
                              # 2026-11-13: rewrites a project's instructions, notes, files and links.
                              "javis_project",
                              # 2026-10-25: writes code that runs in the server (installed OFF, still owner's call).
                              "javis_plugin",
                              # 0.259.0: tìm và đọc web. Bot nói chuyện với khách lạ không được biến
                              # máy chủ của chủ thành máy đi đọc web hộ bất kỳ ai nhắn tới.
                              "javis_web_search", "javis_web_fetch",
                              # 2026-11-19 (PR 1554 review): list, read and message EVERY customer of the shop. A
                              # stranger chatting with a bot must never read other customers' chats or write to them.
                              "inbox_find", "inbox_reply",
                              # 2026-11-05 audit: adds an MCP server to the store EVERY brain shares and dials it
                              # at once. A customer must never plant a server in the owner's tool list.
                              "javis_add_mcp",
                              # 2026-12-21: lists and reads workflow runs (their steps and outputs). A stranger
                              # chatting with a bot must never read the owner's runs. Accounts were already refused.
                              "javis_workflow",
                              # 2026-12-23: queues work in the owner's chats with a repo, reruns CI and merges a PR over
                              # open review findings. Not a customer's call (plugin javis-github).
                              "javis_github",
                              # 2026-12-28: runs commands with the owner's saved keys. Never a customer's call.
                              "javis_key",
                              # 2026-12-22: lists the windows open on the owner's computer, opens apps, files and
                              # addresses on it. Not a customer's call (plugin desktop-apps).
                              "javis_app_list", "javis_app_open", "javis_app_close"})

# C6 (2026-12-20): of OWNER_ONLY_TOOLS, the ones an account that is not the owner may still get in its own turn: the
# customer inbox tools, scoped per call to the channel accounts its permission provider granted (account_inbox.py).
# A customer bot never gets them.
ACCOUNT_OPEN_TOOLS = account_inbox.TOOLS


def hidden_tools(account: str = "") -> frozenset:
    """The owner-only tools to take out of a list: all of OWNER_ONLY_TOOLS for a customer bot (no account), all but
    ACCOUNT_OPEN_TOOLS for the turn of an account that is not the owner (`identity.turn_account`). A turn stamped with
    nobody gets nothing more than a bot."""
    if account and account != identity.NO_ACCOUNT:
        return OWNER_ONLY_TOOLS - ACCOUNT_OPEN_TOOLS - account_agents.TOOLS
    return OWNER_ONLY_TOOLS


# ============================================================
# Audit
# ============================================================
def _audit_append(rec):
    try:
        if _AUDIT_PATH.exists() and _AUDIT_PATH.stat().st_size > 5_000_000:
            _AUDIT_PATH.replace(_AUDIT_PATH.with_suffix(".jsonl.1"))
        with _AUDIT_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[hub audit] {e}", file=sys.stderr)


def forget_rate(conn_id) -> None:
    """Quên bộ đếm tần suất của một connection đã bị xoá.

    Nhỏ nhưng có thật: `_rate` là dict theo conn_id và không ai pop nó bao giờ, nên id của
    mọi kết nối từng dùng tool sẽ nằm lại trong RAM tới lúc khởi động lại."""
    _rate.pop(conn_id, None)
    _rate.pop((conn_id, "cached_read"), None)


def audit_scrub(conn_id, drop=False) -> int:
    """Dọn nhật ký cho một connection đã xoá. Trả về số dòng đã chạm.

    MẶC ĐỊNH CHỈ XOÁ NHÃN, không xoá dòng. Nhãn là thứ duy nhất trong bản ghi mang tên người
    hoặc tên cửa hàng; bỏ nó đi là hết dữ liệu cá nhân, mà vẫn còn lại dấu vết "kết nối này
    từng gọi tool kia lúc đó". Một nhật ký mà thao tác xoá tự quét sạch được thì không còn là
    nhật ký - nên `drop=True` phải do người dùng tự tick.

    Ghi lại bằng tmp + replace vì `_audit_append` mở file ở chế độ append KHÔNG khoá: sửa tại
    chỗ mà gặp đúng lúc một tool call đang ghi là mất dòng đó.
    """
    if not conn_id or not _AUDIT_PATH.exists():
        return 0
    try:
        lines = _AUDIT_PATH.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        print(f"[hub audit] doc de don: {e}", file=sys.stderr)
        return 0
    out, touched = [], 0
    for line in lines:
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            out.append(line)      # dòng hỏng: giữ nguyên, không phải việc của hàm này
            continue
        if rec.get("conn_id") != conn_id:
            out.append(line)
            continue
        touched += 1
        if drop:
            continue
        rec["label"] = ""
        out.append(json.dumps(rec, ensure_ascii=False))
    if not touched:
        return 0
    try:
        tmp = _AUDIT_PATH.with_suffix(".jsonl.tmp")
        tmp.write_text((("\n".join(out)) + "\n") if out else "", encoding="utf-8")
        tmp.replace(_AUDIT_PATH)
    except OSError as e:
        print(f"[hub audit] ghi lai: {e}", file=sys.stderr)
        return 0
    return touched


def audit_tail(limit=50, conn_id=None):
    try:
        if not _AUDIT_PATH.exists():
            return []
        lines = _AUDIT_PATH.read_text(encoding="utf-8").splitlines()
        out = []
        for line in reversed(lines):
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if conn_id and rec.get("conn_id") != conn_id:
                continue
            out.append(rec)
            if len(out) >= limit:
                break
        return out
    except Exception:
        return []


def note_query_answer(tool: str, sent_chars: int) -> None:
    """One javis_query answer: the characters a model read in place of the pages it queried."""
    _sizes_append({"ts": datetime.now().isoformat(timespec="seconds"), "conn_id": "javis-query",
                   "label": "javis_query", "tool": tool or "javis_query",
                   "raw_chars": 0, "sent_chars": int(sent_chars or 0), "shape": "query"})


def result_size_stats(days: int = 7, top: int = 10) -> dict:
    """How large connection results were and how much of them a model was handed, from the sizes log.

    Only calls a model read are counted (shape in tool_result_shaper.MODEL_KINDS), plus pages javis_query read
    for itself and the answers it gave. The log is two files of 5 MB at most, so on a busy install this covers
    less than `days`; `since` says how far it goes."""
    days = max(1, min(90, int(days or 7)))
    cutoff = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")   # same clock as the log's `ts`
    # "repeat": a repeated identical result handed over as a reference (tool_result_reuse, API engines)
    counted = tool_result_shaper.MODEL_KINDS | {"raw", "query", "repeat", "sections"}
    total = {"calls": 0, "raw_chars": 0, "sent_chars": 0, "stored": 0, "over_cap": 0}
    by_tool, since = {}, ""
    for path in (_SIZES_PATH.with_suffix(".jsonl.1"), _SIZES_PATH):
        try:
            if not path.exists():
                continue
            with path.open("r", encoding="utf-8") as f:
                for line in f:
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    ts = str(rec.get("ts") or "")
                    if ts < cutoff or rec.get("shape") not in counted:
                        continue
                    since = ts if not since or ts < since else since
                    raw, sent = int(rec.get("raw_chars") or 0), int(rec.get("sent_chars") or 0)
                    key = (str(rec.get("label") or rec.get("conn_id") or ""), str(rec.get("tool") or ""))
                    row = by_tool.setdefault(key, {"calls": 0, "raw_chars": 0, "sent_chars": 0})
                    for acc in (total, row):
                        acc["calls"] += 1
                        acc["raw_chars"] += raw
                        acc["sent_chars"] += sent
                    # small results tallied since the previous line: handed over whole
                    total["calls"] += int(rec.get("small_calls") or 0)
                    total["raw_chars"] += int(rec.get("small_chars") or 0)
                    total["sent_chars"] += int(rec.get("small_chars") or 0)
                    if rec.get("shape") in ("table", "preview", "text_preview"):
                        total["stored"] += 1
                    if raw > tool_result_shaper.INLINE_MAX_DEFAULT:
                        total["over_cap"] += 1
        except OSError:
            continue
    with _small_lock:                               # not yet written anywhere
        total["calls"] += _small_tally["calls"]
        total["raw_chars"] += _small_tally["chars"]
        total["sent_chars"] += _small_tally["chars"]
    saved = max(0, total["raw_chars"] - total["sent_chars"])
    rows = sorted(by_tool.items(), key=lambda kv: kv[1]["raw_chars"] - kv[1]["sent_chars"], reverse=True)[:top]
    try:
        per_token = float((config.read_settings().get("context_runtime") or {}).get("estimate_chars_per_token") or 3.0)
    except Exception:  # noqa: BLE001
        per_token = 3.0
    return {"days": days, "since": since, **total, "saved_chars": saved,
            "saved_pct": round(saved * 100 / total["raw_chars"], 1) if total["raw_chars"] else 0.0,
            "saved_tokens_est": int(saved / max(1.0, per_token)),
            "shaping_on": bool(tool_result_shaper.settings().get("on")),
            "by_tool": [{"source": k[0], "tool": k[1], **v} for k, v in rows]}


# ============================================================
# Rate limit (catalog rate_limit.calls_per_min - vd Zalo chống spam/ban)
# ============================================================
# These Zalo tools read the CLI's captured history, not the remote messaging API.
_ZALO_CACHED_READS = frozenset({
    "zalo_get_messages", "zalo_get_history", "zalo_search_history",
    "zalo_get_group_joins", "zalo_list_threads", "zalo_search_threads",
})


def _rate_ok(conn_id, connector, tool=None):
    lim = ((connector or {}).get("rate_limit") or {}).get("calls_per_min")
    if not lim:
        return True
    # Keep outgoing/unknown actions on the existing shared budget. Cached reads
    # have a separate bounded budget so background scans cannot starve sends.
    key = ((conn_id, "cached_read")
           if (connector or {}).get("id") == "zalo" and tool in _ZALO_CACHED_READS
           else conn_id)
    dq = _rate.setdefault(key, deque())
    now = time.monotonic()
    while dq and now - dq[0] > 60:
        dq.popleft()
    if len(dq) >= int(lim):
        return False
    dq.append(now)
    return True


# ============================================================
# Guarded call - lớp quyền CỨNG + audit quanh mọi tool call
# ============================================================
_SIZES_PATH = STATE_DIR / "tool_result_sizes.jsonl"


def _sizes_append(rec):
    """One line per connection result: how large it was and how much of it a model was handed. A file of its own,
    so the audit log keeps its meaning (who called what, allowed or not) and its size."""
    try:
        if _SIZES_PATH.exists() and _SIZES_PATH.stat().st_size > 5_000_000:
            _SIZES_PATH.replace(_SIZES_PATH.with_suffix(".jsonl.1"))
        with _SIZES_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:  # noqa: BLE001 - a meter never fails a tool call
        print(f"[hub sizes] {e}", file=sys.stderr)


# Small results are not written to the sizes log one by one (a file write per call on the event loop is exactly
# what tools/loop_audit.py exists to stop). They are tallied here and ride along on the next line that is written.
_small_tally = {"calls": 0, "chars": 0}
_small_lock = threading.Lock()
_SHAPE_POOL = ThreadPoolExecutor(max_workers=3, thread_name_prefix="javis-shape")


def _shape_and_log(text, fn, conn, tool, scope):
    """Worker-thread half of `_shaped_call`: parse, maybe store, and write the sizes line."""
    shaped = tool_result_shaper.shape(text, tool=fn, conn_id=conn["id"], scope=scope)
    with _small_lock:
        small_calls, small_chars = _small_tally["calls"], _small_tally["chars"]
        _small_tally["calls"] = _small_tally["chars"] = 0
    rec = {"ts": datetime.now().isoformat(timespec="seconds"), "conn_id": conn["id"],
           "label": conn.get("label"), "tool": tool, "raw_chars": shaped.raw_chars,
           # "raw" = pages javis_query read for itself: none of it reached a model
           "sent_chars": 0 if shaped.kind == "raw" else shaped.sent_chars, "shape": shaped.kind}
    if small_calls:
        rec["small_calls"], rec["small_chars"] = small_calls, small_chars
    _sizes_append(rec)
    return shaped


# One line in the tool search's description when a scout is available: the model must know it exists to decide to
# use it, and a line costs far less per turn than listing the whole tool.
SCOUT_HINT = (" javis_scout(task): giao model nền ĐỌC dữ liệu nặng (nhiều nguồn, nhiều trang, kỳ dài) rồi chỉ trả "
              "về kết luận; gọi qua {run}.")
# Same idea for javis_code (code_mode.py): one line, in English like every new prompt text.
CODE_MODE_HINT = (" javis_code(code): a Python script that chains tool reads (writes only via a Full-access custom "
                  "API) and returns only what it prints; call via {run}.")


def _shape_view(result, name, scope):
    """An explicit `result_view` of javis_run_tool, shaped like any result and counted as what the model read (the
    inner call was logged as read-for-itself, with nothing sent)."""
    shaped = tool_result_shaper.shape(result, tool=name, scope=scope)
    _sizes_append({"ts": datetime.now().isoformat(timespec="seconds"), "conn_id": "javis-view", "label": "result_view",
                   "tool": name, "raw_chars": 0, "sent_chars": shaped.sent_chars, "shape": "query"})
    return shaped.text


def _shaped_call(call, ent, fn, scope):
    """The OUTERMOST layer of a connection tool's route: shape the result for whoever reads it.

    Outside the permission guard and outside plugin hooks on purpose: a `post_tool_call` hook must keep seeing what
    the tool really returned, not the view made for a model. What happens to a result (tool_result_shaper): an
    internal caller gets it untouched; a model's tool loop gets errors and small results word for word, JSON
    without indentation or empty fields, and a large result stored whole and replaced by a view with a
    reference. Large results are parsed and stored off the event loop.

    scope: the brain this tool list was built for. A stored result can be read back only by a turn of that brain."""
    conn = ent["conn"]
    tool = ent["tool"]

    async def _call(args):
        audience = tool_result_shaper.audience()
        # Inside a model's turn an image the tool returns is saved in this brain and shown in the chat (tool_images).
        with tool_images.saving_to(scope if audience else "", tool):
            result = await call(args)
        if audience == "":
            return result                       # an internal caller: exactly as before, and not measured
        if tool == zalo_voice_history.TOOL:
            # A model reading Zalo history also gets what each voice message said (zalo_voice_history).
            result = await zalo_voice_history.enrich(result)
        text = result if isinstance(result, str) else str(result)
        if len(text) < tool_result_shaper.MIN_SHAPE_CHARS:
            # nothing to parse or store: decided inline, counted in memory
            shaped = tool_result_shaper.shape(text, tool=fn, conn_id=conn["id"], scope=scope)
            with _small_lock:
                _small_tally["calls"] += 1
                _small_tally["chars"] += len(text)
        else:
            # Its own small pool, not the general one: parsing holds the interpreter lock, and two dozen results
            # parsed at once on thirty threads starved the event loop for 200 ms (measured, test_tool_result_scale).
            ctx = contextvars.copy_context()
            shaped = await asyncio.get_running_loop().run_in_executor(
                _SHAPE_POOL, ctx.run, _shape_and_log, text, fn, conn, tool, scope)
        if shaped.kind in tool_result_shaper.MODEL_KINDS:
            # A recurring job's read calls are what its recipe replays (job_recipes.py). No job, no recording.
            job = str((turn_context.current() or {}).get("job") or "")
            if job:
                # only a call that is plainly a read may ever be repeated by Javis (tool_result_tools.is_plain_read)
                if tool_result_tools.is_plain_read(ent, args):
                    job_recipes.note_call(job, fn, args, ok=not text.lstrip().startswith("ERROR:"), ref=shaped.ref)
        return shaped.text if shaped.kind in tool_result_shaper.CHANGED_KINDS else result

    return _call


def add_send_receipts(route):
    """Issue #2164: a connection or plugin tool that sends a message ends a model's result with a DELIVERY line (sent,
    failed or unknown, send_receipt.py), so a bot never guesses whether its message went out. Outside the shaping, the
    guard and plugin hooks, which keep seeing the tool's own result."""
    for fn, ent in route.items():
        name = ent.get("tool") or fn
        if (ent.get("call") and (ent.get("conn") or ent.get("source_type") == "plugin")
                and ent.get("effect") != "read" and send_receipt.is_send_tool(name)):
            ent["call"] = send_receipt.wrap(ent["call"], name)
    return route


def _hub_account() -> str:
    """The account this hub call runs for when it is NOT the owner's: its id. "" for the owner, for a turn that names
    no account (a customer bot's) and for a call no turn stands behind, which all keep the rules they always had. A
    turn stamped with nobody gives identity.NO_ACCOUNT, which holds no connection.
    Read from the turn the server bound (turn_context), never from a header the caller wrote."""
    return identity.turn_account(turn_context.current())


def _account_level(who, conn) -> str:
    """The level `who` (from `_hub_account`) holds on a connection, "" when it holds none (access.py)."""
    return access.connection_level(who, (conn or {}).get("id"), connector=(conn or {}).get("connector_id") or "")


_NOT_GRANTED = ("Tài khoản của bạn chưa được cấp kết nối này. Nhờ chủ máy cấp quyền ở phần quản lý người dùng.",
                "This connection is not granted to your account. Ask the owner to grant it in user management.")


def _test_account(who) -> bool:
    import accounts
    return accounts.is_test(who)


def _guard(ent, fn, mode):
    """Bọc 1 route entry MCP thành async call có kiểm quyền + audit."""
    conn = ent["conn"]
    tool = ent["tool"]
    # Issue #1865: a server that enforces read-only itself (Supabase with read_only=true) may run a plain SELECT.
    connector = mcp_catalog.with_server_read_only(mcp_catalog.get(conn.get("connector_id")),
                                                  {"url": (ent.get("spec") or {}).get("url") or conn.get("url")})

    async def _call(args):
        # An account that is not the owner is checked again on every call, not only when the list was built: a level
        # taken back or an account locked a moment ago must already hold here. It is capped at the level it was
        # granted, and a tool nothing declares counts as a write for it.
        if conn.get("owner_only") and not key_box.may_connect():
            # Asked on every call, not only when the list was built: the list is shared, a turn is not.
            return "ERROR: " + localefmt.chu(
                f"Kết nối '{conn.get('label')}' tạo từ khoá riêng của chủ, lượt này không dùng được.",
                f"Connection '{conn.get('label')}' was made from the owner's private key; this turn may not use it.")
        if _not_ours(conn):
            return "ERROR: " + _not_ours(conn)
        who = _hub_account()
        # `strict` is passed on only for such an account, so the owner's calls are made exactly as before.
        perm, strict, whose = conn.get("perm"), (), {}
        if who:
            by = identity.viewer_of(who)        # somebody looking at that account's screen made this call, not the person
            whose = {"user_id": who, **({"viewer": by} if by else {})}
            granted = _account_level(who, conn)
            if not granted:
                why = localefmt.chu(*_NOT_GRANTED)
                _audit_append({"ts": datetime.now().isoformat(timespec="seconds"), "conn_id": conn["id"],
                               "connector": conn.get("connector_id"), "label": conn.get("label"),
                               "tool": tool, "mode": mode, "cls": "", "ok": False, "ms": 0, "err": why[:200],
                               "args_keys": sorted((args or {}).keys()), **whose, **team_gate.audit_fields()})
                return "ERROR: " + why
            perm, strict = mcp_catalog.stricter(perm, granted), ("write",)
        cls = mcp_catalog.classify(connector, tool, args, *strict)
        ok, why = mcp_catalog.allowed(connector, perm, mode, tool, args, *strict)
        if ok and cls != "read" and who and send_receipt.is_send_tool(tool) and _test_account(who):
            # 2026-12-31: a test account's level already stops what sends (access.connection_level), but a connection
            # nobody described calls it a plain write. Customers never hear from a try-out.
            ok, why = False, localefmt.chu("Đây là người thử nên Javis không gửi tin ra ngoài.",
                                           "This is a test account, so Javis sends nothing outside.")
        gated_ask = False
        if mode == team_gate.HUB_MODE and cls != "read":
            # 0.207.0: a gated Team step. Anything that is not a read is an outside action (review: a custom
            # connector's `send_email` is classed `write`, which `auto` would allow). The connection itself must allow
            # it at full; then only the owner's approval of this exact call for this step lets it through
            # (team_gate.py). No live gate means refused.
            full_ok, full_why = mcp_catalog.allowed(connector, perm, "full", tool, args, *strict)
            ok, why, gated_ask = (False, full_why, False) if not full_ok else (False, "", True)
        if (ok or gated_ask) and not _rate_ok(conn["id"], connector, tool):
            ok, gated_ask = False, False
            why = (f"Kết nối '{conn.get('label')}' vượt giới hạn tần suất "
                   f"(chống spam/khoá tài khoản). Chờ 1 phút rồi thử lại.")
        if gated_ask:
            # Checked after the rate limit, so a refused call never burns the owner's approval.
            ok, why = await asyncio.to_thread(team_gate.hub_check, fn, args,
                                              f"{conn.get('label') or conn.get('connector_id') or ''}: {tool}")
            why = why[len("ERROR: "):] if why.startswith("ERROR: ") else why
        if not ok:
            _audit_append({"ts": datetime.now().isoformat(timespec="seconds"), "conn_id": conn["id"],
                           "connector": conn.get("connector_id"), "label": conn.get("label"),
                           "tool": tool, "mode": mode, "cls": cls, "ok": False, "ms": 0,
                           "err": why[:200], "args_keys": sorted((args or {}).keys()), **whose,
                           **team_gate.audit_fields()})
            return "ERROR: " + why
        t0 = time.time()

        async def _direct(a):
            answer = await mcp_client.call_route({fn: {"spec": ent["spec"], "tool": tool}}, fn, a)
            return await asyncio.to_thread(key_box.clean, conn, answer) if conn.get("owner_only") else answer

        async def _send(a):
            # Issue #1775: a Zalo message a model sends comes back to the inbox as the account's own. Noting it here
            # first lets the read loop file it as Javis's work, not the owner typing (zalo_sent_ledger.py).
            if zalo_sent_ledger.is_send_tool(tool):
                return await zalo_sent_ledger.sending(conn["id"], tool, a, _direct)
            return await _direct(a)

        if cls == "read":
            result = await _send(args)
        else:
            # 16/11/2026: a chat turn that acts outside is marked, so a restart in the middle of it does not run the
            # whole turn again by itself (turn_ledger.py). A turn that only read things is safe to run again.
            turn_ledger.mark_acted(str((turn_context.current() or {}).get("session_id") or ""))
            # 0.238.0: a Kanban job that runs again must not send, post or order twice (once_ledger.py).
            # Outside a background job this calls straight through.
            result = await once_ledger.run(fn, args, _send)
            # Issues #1846, #1851: what this call delivered to a chat is not sent there again by the end of the turn.
            delivery_ledger.note_call(args, result)
        _audit_append({"ts": datetime.now().isoformat(timespec="seconds"), "conn_id": conn["id"],
                       "connector": conn.get("connector_id"), "label": conn.get("label"),
                       "tool": tool, "mode": mode, "cls": cls,
                       "ok": not str(result).startswith("ERROR:"), "ms": int((time.time() - t0) * 1000),
                       "err": str(result)[:200] if str(result).startswith("ERROR:") else "",
                       "args_keys": sorted((args or {}).keys()), **whose, **team_gate.audit_fields()})
        if cls == "read" and not str(result).startswith("ERROR:"):
            # Owner, 28/11/2026: a product photo a POS search returns to a dedicated bot's turn may be sent to that chat
            # (bot_images.py). Reads only (a send echoes what it sent), never a link that was in the arguments.
            import bot_images
            bot_images.note_tool_result(result, args)
        # Lỗi từ dịch vụ trả về NGUYÊN VĂN tiếng Anh thì model phải tự đoán, và nó đoán sai:
        # vụ 2026-07-30 Google trả "The caller does not have permission", model kết luận là hub
        # của Javis chặn quyền rồi đi sửa nhầm tầng. GẮN THÊM chẩn đoán (không thay thế - giữ
        # nguyên văn để còn lần ra manh mối) khi nhận ra họ lỗi quen mặt.
        if str(result).startswith("ERROR:"):
            chan_doan = chan_doan_loi(str(result).split("ERROR:", 1)[1].strip(), conn["id"])
            if chan_doan:
                return f"{result}\n\n[Javis chẩn đoán] {chan_doan}"
        return result

    return _call


# ============================================================
# AMBIENT / ACCOUNT MCP - connector đấu vào TÀI KHOẢN Claude (claude.ai: Drive/Gmail/lịch...).
# Chúng KHÔNG đi qua hub: engine Claude nạp thẳng qua setting_sources thành tool NATIVE
# mcp__<server>__*. Trước đây lazy layer + javis_connections MÙ với nhóm này → model tưởng chỉ
# có connector của hub, báo "không có Drive" dù tài khoản đã đấu. Ở đây hub ĐỌC danh sách
# (claude mcp list, cache nền vì chậm) để KỂ cho model biết + chỉ cách gọi (native, KHÔNG qua run).
# ============================================================
_AMBIENT_TTL = 300          # giây - danh sách connector tài khoản ít đổi, cache rộng
_ambient_cache = {"ts": 0.0, "servers": [], "refreshing": False}


def _outside_plugin_call(fn, call):
    """A plugin tool whose strongest level is `full` acts outside (sends, posts, orders), like a connector call that
    is not a read. 16/11/2026, for work that runs again by itself after a restart:

    - a chat turn that calls it is marked, so the turn is not run again as a whole (turn_ledger.py);
    - a team step records it once per step chain, so the step that runs again does not do it twice (once_ledger.py,
      the `team:` keys of team_runner.once_key). Kanban jobs keep calling plugin tools straight through, as before.

    The turn is read at CALL time: routes are cached and shared by every turn."""
    async def _run(args):
        turn_ledger.mark_acted(str((turn_context.current() or {}).get("session_id") or ""))
        if once_ledger.current_job().startswith("team:"):
            return await once_ledger.run(fn, args, call)
        return await call(args)
    return _run


def _ambient_enabled():
    """Có kèm gợi ý connector tài khoản Claude không (settings mcp.ambient_hint, mặc định True)."""
    try:
        return bool(config.read_settings().get("mcp", {}).get("ambient_hint", True))
    except Exception:
        return True


def _ambient_prefix(name):
    """Tiền tố tool native Claude sinh cho 1 MCP server (vd 'Google Drive' → 'Google_Drive').

    Claude Code keeps "-" in tool names (`mcp__claude-code-remote__*`), so a plugin server
    `plugin:small-business:hubspot` is `mcp__plugin_small-business_hubspot__*`. Turning "-" into "_" as well named
    a tool that does not exist (2026-12-14)."""
    return re.sub(r"[^0-9A-Za-z_-]+", "_", str(name or "")).strip("_") or "mcp"


def _ambient_refresh():
    """Nạp danh sách MCP tài khoản (claude mcp list) trong THREAD nền - chậm (health check),
    TUYỆT ĐỐI không chạy trên event loop. Nuốt mọi lỗi (thiếu CLI, timeout...) → []."""
    servers = []
    try:
        import claude_cli
        for s in claude_cli.mcp_native_list() or []:
            name = str(s.get("name") or "").strip()
            if name and s.get("connected"):
                servers.append({"name": name, "url": s.get("url") or ""})
    except Exception as e:
        print(f"[hub ambient] {type(e).__name__}: {e}", file=sys.stderr)
    finally:
        _ambient_cache["servers"] = servers
        _ambient_cache["ts"] = time.time()
        _ambient_cache["refreshing"] = False


def _ambient_kind(include_ambient):
    """Which engine's own connectors a hub request should be told about: "claude", "codex", "grok", "antigravity"
    or "".

    include_ambient is True for the Claude engine (its historic meaning) or the engine name. 2026-11-23: the CLI
    engines have their own MCP servers too, outside Javis' hub: `[mcp_servers.*]` in ~/.codex/config.toml or
    ~/.grok/config.toml, `mcpServers` in Antigravity's ~/.gemini/config/mcp_config.json (Composio or Notion added
    straight to the CLI). The CLI calls them natively, but the hub never named them, so javis_search_tools answered
    "no tool" and javis_connections left them out, the same blind spot the Claude account connectors had before."""
    if include_ambient is True:
        return "claude"
    k = str(include_ambient or "").strip().lower()
    return k if k in _NATIVE_SOURCES or k == "claude" else ""


def _codex_config_files():
    import claude_cli
    return [claude_cli._codex_home() / "config.toml"]


def _grok_config_files():
    # The user's personal Grok config. Javis writes only its own `javis` entry into <brain>/.grok/config.toml.
    return [Path.home() / ".grok" / "config.toml"]


def _agy_config_files():
    import antigravity_cli
    return list(antigravity_cli._duong_mcp_home())


# engine -> (files to read, the key holding the servers, source label). Codex and Grok write TOML, agy writes JSON.
_NATIVE_SOURCES = {
    "codex": (_codex_config_files, "mcp_servers", "codex_config"),
    "grok": (_grok_config_files, "mcp_servers", "grok_config"),
    "antigravity": (_agy_config_files, "mcpServers", "agy_config"),
}
_native_cache = {}


def _native_servers(kind):
    """MCP servers in one CLI engine's own config (not Javis' hub): [{"name", "prefix", "source"}]. Read from disk,
    cached on each file's mtime; the `javis` entry and disabled ones left out; [] when nothing is readable."""
    files_fn, key, source = _NATIVE_SOURCES[kind]
    try:
        files = [Path(f) for f in files_fn()]
    except Exception:
        return []
    sig = []
    for f in files:
        try:
            st = f.stat()
            sig.append((str(f), st.st_mtime_ns, st.st_size))
        except OSError:
            sig.append((str(f), 0, 0))
    sig = tuple(sig)
    c = _native_cache.get(kind)
    if c and c["sig"] == sig:
        return list(c["servers"])
    servers, seen = [], set()
    for f in files:
        if not f.is_file():
            continue
        try:
            text = f.read_text(encoding="utf-8")
            if f.suffix == ".toml":
                import tomllib
                cfg = tomllib.loads(text)
            else:
                cfg = json.loads(text or "{}")
            names = dict(cfg.get(key) or {})
            for prof in ((cfg.get("profiles") or {}).values() if kind == "codex" else ()):
                names.update((prof or {}).get(key) or {})
        except Exception as e:
            print(f"[hub {kind} ambient] {f}: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        for name, conf in names.items():
            conf = conf if isinstance(conf, dict) else {}
            if name == "javis" or name in seen or conf.get("enabled") is False or conf.get("disabled") is True:
                continue
            seen.add(name)
            servers.append({"name": str(name), "prefix": re.sub(r"[^A-Za-z0-9_-]", "_", str(name)),
                            "source": source})
    _native_cache[kind] = {"sig": sig, "servers": servers}
    return list(servers)


def _codex_native_servers():
    return _native_servers("codex")


# source -> (where the connector lives, its key in a search answer, what to check when its tools are missing).
_AMB_SOURCES = {
    "claude": ("tài khoản Claude", "tai_khoan_claude",
               "chưa được engine nạp (kiểm tra kết nối ở trang Model/Kết nối)."),
    "codex_config": ("cấu hình Codex riêng", "codex_rieng",
                     "chưa bật trong ~/.codex/config.toml hoặc Codex chưa khởi động lại."),
    "grok_config": ("cấu hình Grok riêng", "grok_rieng",
                    "chưa bật trong ~/.grok/config.toml hoặc Grok chưa khởi động lại."),
    "agy_config": ("cấu hình Antigravity riêng", "antigravity_rieng",
                   "chưa bật trong ~/.gemini/config/mcp_config.json hoặc agy chưa khởi động lại."),
}


def _amb_prefix(s):
    return s.get("prefix") or _ambient_prefix(s.get("name"))


def _amb_where(s):
    return _AMB_SOURCES.get(s.get("source") or "claude", _AMB_SOURCES["claude"])[0]


def _amb_tools(s):
    """How the engine names this connector's tools. Claude Code and Codex: mcp__<server>__<tool>. Grok Build and
    Antigravity name MCP tools their own way, so they get the server's name instead of a pattern nobody checked."""
    if (s.get("source") or "claude") in ("claude", "codex_config"):
        return f"mcp__{_amb_prefix(s)}__*"
    return f"tool của MCP '{s.get('name')}'"


def _ambient_for(kind):
    """The engine's own connectors for an _ambient_kind: Claude account connectors, or the servers in a CLI
    engine's own config. Claude goes through _ambient_servers() unchanged (tests stand in for it)."""
    if kind == "claude":
        return _ambient_servers()
    if kind in _NATIVE_SOURCES and _ambient_enabled():
        return _native_servers(kind)
    return []


def _ambient_servers():
    """Connector tài khoản Claude đang 'Connected' (KHÔNG chặn): trả cache, làm mới ở thread nền
    khi hết hạn. Lần đầu trả [] rồi ấm dần các lần sau. Tắt qua settings mcp.ambient_hint=false."""
    if not _ambient_enabled():
        return []
    c = _ambient_cache
    if not c["refreshing"] and time.time() - c["ts"] > _AMBIENT_TTL:
        c["refreshing"] = True
        try:
            threading.Thread(target=_ambient_refresh, daemon=True).start()
        except Exception:
            c["refreshing"] = False
    return list(c["servers"])


def _match_ambient(ambient, query):
    """Connector tài khoản khớp query (tên xuất hiện trong query, hoặc chung từ khoá). query
    rỗng → []. Dùng cho javis_search_tools chỉ model sang tool native khi hỏi đúng nguồn đó."""
    q = (query or "").strip().lower()
    if not q or not ambient:
        return []
    terms = set(_WORD_RE.findall(q))
    out = []
    # 2026-11-23: matching the connector NAME alone missed most requests. "đọc email mới nhất" never says
    # "Gmail", and a Composio connector on the Claude account is named "Composio" while the request says
    # "notion" or "slack". An app connector now also matches by what the app is for, and a gateway connector by
    # any app it can reach.
    named_apps = tool_finder.apps_in(q)
    for s in ambient:
        name = str(s.get("name") or "")
        # A plugin server is matched by its own last part ("plugin:small-business:hubspot" -> "hubspot"): the plugin
        # and category words ("plugin", "small", "business", "design"...) would match half of all requests.
        if name.startswith("plugin:"):
            name = name.rsplit(":", 1)[-1]
        nwords = set(_WORD_RE.findall(name.lower()))
        if (name.lower() and name.lower() in q) or (nwords & terms) or _amb_prefix(s).lower() in q:
            out.append(s)
            continue
        if tool_finder.fold(name).replace(" ", "") in tool_finder.GATEWAY_NAMES:
            if named_apps:
                out.append(s)
            continue
        own = tool_finder.apps_in(name)
        if own and (set(own) & set(named_apps) or tool_finder.related_apps(q, own)):
            out.append(s)
    return out


# ============================================================
# Builtin tools (engine API): file trong vault + use_skill + meta connections
# ============================================================
def _trong_goc(root, p):
    """Đường dẫn đã resolve nếu nằm trong `root`, None nếu ra ngoài. Không ném."""
    try:
        r = Path(root).resolve()
        t = (r / str(p or "")).resolve()
    except (OSError, ValueError):
        return None
    return t if (r == t or r in t.parents) else None


def _goc_lam_viec(workspace_root):
    """Chuẩn hoá `workspace_root` thành DANH SÁCH gốc, theo đúng thứ tự ưu tiên.

    Nhận cả một chuỗi lẫn một danh sách, vì 0.63.9 cho MỘT phiên Coding gắn NHIỀU thư mục
    (`coding_store.thu_muc_cua_phien`) trong khi mọi chỗ gọi cũ chỉ đưa một cái. Rỗng và None
    đều thành danh sách rỗng, tức hành vi y hệt lúc chưa có tham số này.
    """
    if not workspace_root:
        return []
    if isinstance(workspace_root, (str, Path)):
        return [workspace_root]
    return [g for g in workspace_root if g]


# Turns the owner's own background work binds (turn_context.make): no person on the other end, so a sub brain's job
# reads its main brain as the owner's chat does. Every other turn whose owner flag is off answers someone else.
_OWNER_JOB_CHANNELS = frozenset({"background", "reminder", "kanban", "loop", "team", "pulse", "scout"})


def _owner_side_turn() -> bool:
    """The owner's own chat, the owner's background work, or a call no turn stands behind. False for another account's
    turn and for a turn that answers someone else (a customer bot, a member's channel chat)."""
    if _hub_account():
        return False
    try:
        turn = turn_context.current()
    except Exception:  # noqa: BLE001
        return False
    if not isinstance(turn, dict):
        return True
    return bool(turn.get("la_chu")) or str(turn.get("kenh") or "") in _OWNER_JOB_CHANNELS


def _main_brain_path(vault_root, p, for_bot=False):
    """F1 (sub_brain.py): in a sub brain, a path inside its main brain, resolved, for READING only (javis_read_file,
    javis_list_dir, javis_search_files): an absolute one, or one relative to the sub brain that leads there
    (`../<main folder>/notes/x.md`, the form a search in the main brain prints). None everywhere else, so every write
    keeps the vault as its only root. The owner's side reads the main brain this way (`_owner_side_turn`); a customer
    bot (`for_bot`, or a turn answering someone else that names no account) stays inside the sub brain. D10
    (2026-12-17): another account's turn reads it only while that account may open the main brain itself
    (sub_brain.readable_parent): a grant of the sub brain alone never opens it."""
    raw = str(p or "").strip()
    if not vault_root or not raw:
        return None
    # An account's turn always runs on the customer bot's list (`discover_all`), so `for_bot` does not tell it apart
    # from a customer: its own grant of the main brain decides.
    who = _hub_account()
    if not who and (for_bot or not _owner_side_turn()):
        return None
    try:
        import sub_brain
        main = sub_brain.readable_parent(vault_root, who or None)
        if main is None:
            return None
        q = Path(raw) if Path(raw).is_absolute() else Path(vault_root) / raw
        return _trong_goc(main, q.resolve().relative_to(Path(main).resolve()))
    except (OSError, ValueError):
        return None


def _other_brain_path(vault_root, p, for_bot=False):
    """A path in another brain that this turn may READ, resolved: the main brain of a sub brain (`_main_brain_path`), or a
    brain the owner opened to the others (brain_wall.py), for the owner's side only. None everywhere else."""
    main = _main_brain_path(vault_root, p, for_bot)
    raw = str(p or "").strip()
    if main is not None or not vault_root or not raw or for_bot or not _owner_side_turn():
        return main
    try:
        q = Path(raw) if Path(raw).is_absolute() else Path(vault_root) / raw
        root = brain_wall.shared_root(vault_root, q)
        return None if root is None else _trong_goc(root, q.resolve().relative_to(root))
    except (OSError, ValueError):
        return None


def _ten_goc(workspace_root):
    """Danh sách gốc làm việc viết thành chữ cho câu báo lỗi. Rỗng nếu không có gốc nào."""
    return ", ".join(str(g) for g in _goc_lam_viec(workspace_root))


def _safe_path(vault_root, p, workspace_root=None):
    """Đường dẫn hợp lệ trong vault, HOẶC trong một thư mục làm việc của phiên Coding.

    `workspace_root` là gốc thứ hai, thêm ở 0.64 để engine KHÔNG có tool file native (sáu
    engine API và engine Web) đọc ghi được cây mã nguồn. Trước đó hub luôn nhận
    `vault_root = brain`, nên một phiên Coding chạy bằng engine API không chạm nổi vào repo:
    `_read` chặn mọi đường dẫn ngoài vault và trả "nằm ngoài bộ não đang làm việc".

    Nhận CẢ DANH SÁCH: một phiên Coding gắn được nhiều thư mục từ 0.63.9, và engine không có
    tool native thì không "đứng" ở đâu cả, nên nó không bị giới hạn một gốc như engine CLI.
    Thứ tự trong danh sách là thứ tự ưu tiên; cái đầu là thư mục chính.

    None hoặc rỗng (mặc định) = hành vi y hệt trước, chỉ một gốc là vault. Đây là điều kiện
    để thay đổi này không đụng một lượt chat thường nào.

    CHỌN GỐC NÀO khi có nhiều gốc: xét theo thứ tự dưới đây. Không được chỉ xét "nằm trong
    gốc", vì mọi đường dẫn tương đối đều nằm trong MỌI gốc về mặt chữ - `server/auth.py` ghép
    vào brain vẫn ra một đường dẫn hợp lệ, chỉ là không có file ở đó. Xét thiếu bước này thì
    mọi lời gọi đọc file repo đều rơi vào brain rồi trả "không có file", đúng cái chặn cứng
    mà tham số này sinh ra để gỡ.

      1. File CÓ THẬT ở gốc nào đó   -> gốc đó, xét theo thứ tự (vault trước, rồi từng thư
                                        mục làm việc), nên vault thắng khi nhiều gốc cùng có
      2. THƯ MỤC CHA có thật ở gốc nào đó -> gốc đó, nhưng thư mục làm việc TRƯỚC brain (cảnh
                                        GHI file mới, đổi ở 0.256.0)
      3. Không đâu có                -> vault, để câu báo lỗi nói về brain như cũ

    Bước 2 là thứ làm `javis_write_file` ghi đúng chỗ: ghi `server/moi.py` trong một phiên
    coding thì brain không có thư mục `server/` còn repo có, nên file rơi vào repo.
    """
    tv = _trong_goc(vault_root, p)
    goc_lv = _goc_lam_viec(workspace_root)
    if not goc_lv:
        if tv is not None:
            return tv
        raise ValueError(f"đường dẫn '{p}' nằm ngoài vault")

    ung_vien = [tv] + [_trong_goc(g, p) for g in goc_lv]
    co_that = [u for u in ung_vien if u is not None]
    if not co_that:
        raise ValueError(f"đường dẫn '{p}' nằm ngoài cả bộ não lẫn thư mục làm việc")

    for u in co_that:
        if u.exists():
            return u
    # File MỚI: thư mục làm việc xét TRƯỚC brain (0.256.0). Trước đây xét theo cùng thứ tự với
    # file có sẵn (brain trước), nên tạo `test_moi.py` ở GỐC repo trong một phiên Coding lại rơi
    # vào gốc brain, vì gốc brain cũng là một thư mục cha có thật. File mới trong phiên Coding
    # là của repo; thư mục chỉ brain có (notes/...) thì vẫn rơi vào brain như cũ.
    for u in [x for x in co_that if x is not tv] + ([tv] if tv is not None else []):
        try:
            if u.parent.is_dir():
                return u
        except OSError:
            continue
    return tv if tv is not None else co_that[0]


def _vung_nhan_file():
    """`STATE_DIR/.staging` - vùng NHẬN FILE của khung chat, đã resolve. None nếu không có.

    Mọi file người dùng đưa vào khung chat dashboard đều rơi xuống đây trước khi engine đọc:
    kéo-thả, dán ảnh, và cả dán một đoạn văn dài (app.js tự cắt thành `van-ban-dan-*.txt`).
    Thư mục này nằm NGOÀI vault, nên nó vô hình với `_safe_path`.

    A2 (2026-12-15): this is the whole folder; what one turn may read of it is `_own_upload`.
    """
    try:
        return (Path(STATE_DIR) / ".staging").resolve()
    except Exception:
        return None


def _own_upload(path) -> bool:
    """Is `path` a file of the upload area that belongs to the account this turn runs for (staging_area.py): the
    owner's turn reads the folder itself but never `accounts/`, an account's turn only `accounts/<its id>`."""
    stage = _vung_nhan_file()
    return bool(stage) and staging_area.holds(stage, _hub_account(), path)


def owner_upload(path) -> bool:
    """`_own_upload`, and only on the owner's own turn (dashboard, the owner's Telegram) or in a CLI engine that works for
    the owner (`_OWNER_UPLOADS`): a tool that is not built per chat (a plugin such as javis_describe_image) asks here
    before it opens a file of the chat upload area. A customer bot's turn gets False, as does any other call without the
    owner's turn (2026-12-16)."""
    try:
        turn = turn_context.current() or {}
    except Exception:  # noqa: BLE001
        return False
    return (bool(turn.get("la_chu")) or _OWNER_UPLOADS.get()) and not _hub_account() and _own_upload(path)


# 2026-12-23: a CLI engine below Full access works on files through the hub, so a file the owner attached (a chat, or a
# job that names it by its full path) has to open there too. Set per request by `handle_http`, for the owner's side only.
_OWNER_UPLOADS = contextvars.ContextVar("javis_hub_owner_uploads", default=False)


def _uploads_open_for(for_bot, turn_key, bound) -> bool:
    if turn_key and not isinstance(bound, dict):
        return False                 # a turn that has ended opens nothing
    if not _owner_side_turn():
        return False
    return not for_bot or not _customer_turn(for_bot)


def _safe_read_path(vault_root, p, cho_phep_staging=False, workspace_root=None):
    """Như `_safe_path` nhưng cho ĐỌC, và biết thêm vùng nhận file của khung chat.

    Vì sao phải có: dashboard chèn vào câu hỏi khối "[File đính kèm để ĐỌC (đường dẫn): …]"
    với ĐƯỜNG DẪN TUYỆT ĐỐI trong `.staging` rồi dặn model "đọc thẳng file rồi trả lời".
    Sáu engine API không có tool đọc file nào ngoài `javis_read_file`, mà tool đó khoá trong
    vault - nên lượt nào đính kèm file cũng nổ `ValueError: nằm ngoài vault`, và model đọc
    lỗi đó xong quay ra bảo người dùng "chuyển file vào thư mục Brain đi rồi tôi đọc". Người
    dùng báo đúng cảnh này 23/08 với một đoạn văn dán dài.

    Nới ĐÚNG một thư mục và CHỈ cho đọc: file trong đó là file chính chủ vừa gửi lên ở lượt
    này, cùng mức tin cậy với file trong vault. Ghi vẫn khoá trong vault như cũ. Và phải xin
    tường minh (`cho_phep_staging`) chứ không mặc định - bot chuyên trách nói chuyện với
    người lạ cũng gọi hub bằng chính nhóm tool này, mở sẵn cho nó là biến tài liệu chủ vừa
    dán thành thứ khách đoán tên file là đọc được.
    """
    trong_vault, loi = None, None
    try:
        trong_vault = _safe_path(vault_root, p, workspace_root=workspace_root)
        if trong_vault.exists():
            return trong_vault          # vault LUÔN thắng: không để staging che file thật
    except ValueError as e:
        loi = e
    if cho_phep_staging:
        stage = _vung_nhan_file()
        own = staging_area.area(stage, _hub_account()) if stage else None
        raw = str(p or "").strip().replace("\\", "/")
        if own and raw:
            q = Path(raw)
            # Đường dẫn tuyệt đối của CHÍNH máy này (ca thường gặp), rồi tới tên file trần -
            # đủ cho ca engine cầm đường dẫn của một máy khác (Docker) mà tên file vẫn đúng.
            # A bare name or a relative path is looked up in this turn's own part of the area (A2).
            for ung_vien in ([q] if q.is_absolute() else [own / q]) + [own / q.name]:
                try:
                    t = ung_vien.resolve()
                except OSError:
                    continue
                if _own_upload(t):
                    return t
    if loi:
        raise loi
    return trong_vault                  # trong vault nhưng không tồn tại: để chỗ gọi báo


def _vault_brain(vault_root) -> str:
    """The name of the brain a tool list is built for (its entry in the brain list, the default brain's own name when it
    is kept elsewhere), "" for work that names no brain. What a connection made for some brains is matched with."""
    if not vault_root:
        return ""
    import account_background
    return str(account_background._brain_facts(vault_root)[2] or "")


def _not_ours(conn) -> str:
    """Why this turn does not use a connection an account made for the brain it runs (made_by.py), "" when it does and
    for every other connection. The owner's side (its chats, jobs, workflows and chatbots) starts using one when the
    owner takes it over on the Apps page; people of the brain use it while its maker still runs the brain."""
    if made_by.of(conn) is None:
        return ""
    if not _hub_account():
        return localefmt.chu(f"Kết nối này do {made_by.name(conn)} nối riêng cho brain này, chủ máy chưa nhận nên lượt của "
                             "chủ không dùng. Muốn dùng thì bấm Nhận dùng ở trang Ứng dụng.",
                             f"{made_by.name(conn)} connected this for this brain only and the owner has not taken it "
                             "over, so the owner's turns do not use it. Press Use it too on the Apps page to use it.")
    return localefmt.chu("Kết nối này đang nghỉ vì người nối không còn quản trị brain này.",
                         "This connection is asleep: whoever connected it no longer runs this brain."
                         ) if made_by.connection_asleep(conn) else ""


def _used_in(conns, vault_root) -> list:
    """The connections of `conns` that this turn uses in the brain at `vault_root`."""
    return [c for c in mcp_store.for_brain(conns, lambda: _vault_brain(vault_root)) if not _not_ours(c)]


def _connections_json(include_ambient=False, hidden=None, bo_qua=None, owner_chat=False, vault_root=None):
    hidden = hidden or {}
    bo_qua = set(bo_qua or ())
    # Sức khoẻ từng nguồn (vòng check định kỳ). Import trong hàm: connect_health import
    # mcp_client/mcp_store, kéo lên đầu file là thêm một cạnh nữa cho đồ thị import đã căng.
    try:
        import connect_health
        suc_khoe = connect_health.snapshot()
    except Exception:
        suc_khoe = {}
    # Vụ 02/09: một brain không thấy tool POS, model kết luận "nguồn chưa được gắn vào brain
    # này" rồi còn ghi điều đó vào bộ nhớ dài hạn. KHÔNG có khái niệm ấy: hub dựng tool từ
    # mcp_store.resolved() cho MỌI vault như nhau. Không thấy tool chỉ có hai lý do thật -
    # nguồn đang tắt, hoặc nguồn đang hỏng lúc dò - và cả hai đều phải nói ra ở đây.
    out = [{"ghi_chu": ("Kết nối là của CẢ Javis, dùng chung cho MỌI brain. Không có chuyện "
                        "'gắn nguồn vào brain' - đừng bao giờ nói vậy. Nguồn có mặt ở danh sách "
                        "này mà không thấy tool của nó thì xem trang_thai: đang TẮT (bật lại ở "
                        "trang Ứng dụng) hoặc đang HỎNG lúc dò (bảo người dùng bấm Kiểm tra ở "
                        "trang Ứng dụng). Sai ở nguồn, không phải ở brain.")}]
    who = _hub_account()
    # One an account made for the brain it runs is told of in that brain only (mcp_store.brains_of, 2026-12-30).
    for c in mcp_store.for_brain(mcp_store.list_connections(), lambda: _vault_brain(vault_root)):
        con = mcp_catalog.get(c.get("connector_id")) or {}
        level = _account_level(who, c) if who else ""
        if who and not level:
            continue        # an account that is not the owner only learns of the connections it was granted
        if c.get("owner_only") and not key_box.may_connect():
            continue        # nor does a chatbot learn of one made from the owner's private key
        rec = {"connector": con.get("name") or c.get("connector_id"), "label": c.get("label"),
               "namespace": c.get("slug"), "perm": mcp_catalog.stricter(c.get("perm"), level) if who else c.get("perm"),
               "enabled": c.get("enabled"),
               "is_default": c.get("is_default"), "transport": c.get("transport"),
               "source": "javis_hub"}
        sk = suc_khoe.get(c.get("id")) or {}
        if "brains" in c:
            rec["pham_vi"] = "Kết nối riêng của brain này (quản trị viên của brain đấu), brain khác không dùng."
        if made_by.of(c) is not None:
            rec["nguoi_dau"] = made_by.name(c)
        if _not_ours(c):
            rec["trang_thai"] = _not_ours(c)
        elif not c.get("enabled"):
            rec["trang_thai"] = ("ĐANG TẮT - bật lại ở trang Ứng dụng là mọi brain dùng được ngay." if "brains" not in c
                                 else "ĐANG TẮT - bật lại ở trang Ứng dụng là brain này dùng được ngay.")
        elif c.get("id") in bo_qua:
            rec["trang_thai"] = ("KHÔNG DÒ ĐƯỢC lúc này nên tool của nguồn này đang vắng. Nói "
                                 "thẳng là nguồn đang hỏng/không nối được, bảo người dùng bấm "
                                 "Kiểm tra ở trang Ứng dụng. " + (sk.get("message") or ""))
        elif sk:
            rec["trang_thai"] = "ổn" if sk.get("ok") else f"lỗi: {sk.get('message') or sk.get('kind')}"
        # Tool bị mức quyền GIẤU khỏi danh sách. Không kể ra thì model tưởng nguồn này không
        # làm được việc đó và đi đường vòng (vụ Lịch mức Chỉ đọc: create_event biến mất, model
        # loay hoay tìm tool tạo sự kiện rồi kết luận sai là kết nối hỏng).
        h = hidden.get(c.get("id")) or {}
        if h.get("tools"):
            rec["tool_bi_an_do_quyen"] = sorted(h["tools"])[:15]
            rec["cach_mo"] = (f"Các tool này CÓ THẬT nhưng bị ẩn vì kết nối đang ở mức "
                              f"'{h.get('perm')}'. Muốn dùng thì bảo user tự nâng mức ở trang "
                              "Ứng dụng - Javis KHÔNG tự nâng quyền.")
            if who:
                rec["cach_mo"] = (f"These tools EXIST but are hidden because this account was granted only "
                                  f"'{h.get('perm')}' on this connection. To use them, ask the owner to grant a "
                                  "higher level. Javis never raises a level by itself.")
        out.append(rec)
    # Connector đấu vào TÀI KHOẢN Claude (Drive/Gmail/lịch...): engine Claude đã có sẵn dưới dạng
    # tool native mcp__<server>__* → chỉ model gọi THẲNG, KHÔNG bọc qua javis_run_tool/hub.
    # The connectors of the owner's Claude account are not another account's to hear about.
    kind = "" if who else _ambient_kind(include_ambient)
    if kind:
        for s in _ambient_for(kind):
            out.append({"connector": s["name"], "label": s["name"], "source": s.get("source") or "claude_account",
                        "goi_the_nao": f"Đã có sẵn trong danh sách tool: {_amb_tools(s)} "
                                       "- GỌI THẲNG, không qua javis_run_tool."})
    elif owner_chat and not who:
        # 0.228.0: an engine with no Claude account (Anthropic API, OpenAI API...) never gets these connectors. Not
        # listing them let the model answer "there is no such tool" with no way forward (customer report 2026-10-19,
        # browser control through a Composio connector added on claude.ai). Name them and the two real fixes.
        # Owner chat only: a customer-facing bot has no business learning which accounts the owner connected.
        for s in _ambient_servers():
            out.append({"connector": s["name"], "label": s["name"], "source": "claude_account",
                        "dung_duoc_o_luot_nay": False,
                        "ly_do": ("Kết nối này gắn với TÀI KHOẢN Claude của chủ, chỉ có khi model chat là Claude "
                                  "Code. Model đang chạy bằng API key nên không gọi được. Nói đúng lý do đó, rồi "
                                  "chỉ hai cách: nối nguồn này ở trang Ứng dụng của Javis (mọi model đều dùng "
                                  "được), hoặc đổi model chat sang Claude Code.")})
    # Compact: a model reads this list on every engine; indent=1 made a sample list of six connections 17% longer.
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def _skills_dir(vault_root):
    """Canonical <vault>/skills (qua skill_router - dùng chung logic với main.py)."""
    return skill_router.skills_base(vault_root, canonical=True)


def _list_skills(vault_root):
    """Slug các skill đang BẬT (list[str], giữ nguyên kiểu để chỗ join không vỡ)."""
    return skill_router.enabled_slugs(vault_root)


# Characters of slugs javis_use_skill's own description names (about 60 skills); the rest are counted and found
# with find=. The system prompt's router names up to skill_router.SKILL_LIST_CHAR_BUDGET.
SKILL_TOOL_NAMES_CHARS = 1500
SKILL_SEARCH_LIMIT = 5


def _skill_search_text(vault_root, query: str, lang: str = "") -> str:
    """The answer of javis_use_skill(find=...) and of a wrong name: the skills that fit a job best, each with its
    whole description (skill_finder.search). Blocking: call it in a thread."""
    hits = skill_finder.search(vault_root, query, limit=SKILL_SEARCH_LIMIT, lang=lang)
    if not hits:
        names = ", ".join(_list_skills(vault_root)) or "(none yet)"
        return (f"No skill matches '{query}'. Enabled skills: {names}. If none of them fits, do the job without "
                "a skill.")
    lines = [f"Skills for '{query}', best first. Load one with javis_use_skill(name=<slug>) only if it fits:"]
    for h in hits:
        label = " · ".join(x for x in (h["name"] if h["name"] != h["slug"] else "", h["group"]) if x)
        lines.append(f"- `{h['slug']}`" + (f" ({label})" if label else "") + f": {h['description'] or '(no description)'}")
    return "\n".join(lines)


def _rel_trong_goc(p, vault_root, workspace_root):
    """Path of `p` relative to the brain or a working folder, or None when it sits in neither."""
    goc = [vault_root] + list(workspace_root if isinstance(workspace_root, (list, tuple)) else
                              ([workspace_root] if workspace_root else []))
    for base in goc:
        if not base:
            continue
        try:
            return Path(p).resolve().relative_to(Path(base).resolve())
        except (ValueError, TypeError, OSError):
            continue
    return None


# Folders of a brain whose files the owner's own turns load as facts or instructions: memory/MEMORY.md goes into every
# prompt, skills are listed there and copied for Claude Code (which has a shell), agents and workflows run as written.
# A turn of an account that is not the owner reads them but never writes them (2026-12-15).
_ACCOUNT_READ_ONLY = frozenset({"memory", "skills", "agents", "workflows", ".agents"})
# Instruction files a coding engine loads from its working folder or a folder above it, at any depth: Claude Code reads
# CLAUDE.md and CLAUDE.local.md, Codex AGENTS.md and AGENTS.override.md, Antigravity GEMINI.md, Grok GROK.md. The owner's
# own chat runs in the brain with a shell, so an account never writes any of them (2026-12-15).
_ACCOUNT_INSTRUCTION_FILES = bot_paths.INSTRUCTION_FILES


# Folders of a brain that hold the owner's own traffic rather than the brain's shared knowledge (2026-12-17): the owner's
# chat transcripts (memory/conversations, main.log_conversation), files sent on Telegram and by customers (inbox/), the
# raw logs of runs made with the owner's rights (Javis/loop-log, memory/agents/<slug>/runs) and of learning from the
# owner's chats (Javis/learn-log, Javis/learn-staging), the copies of a prompt Javis writes for Antigravity
# (.javis-agy), and learned notes that carry customer chat text (Javis/learned/**/*.private.json). They are the same
# folders the brain's git backup leaves out (git_brain.py). Distilled knowledge (memory/MEMORY.md, memory/facts, wiki,
# notes, skills) stays readable: it is what the brain is shared for. Compared case-folded, a name's trailing dots and
# spaces ignored, like the write refusals below.
_ACCOUNT_PRIVATE_DIRS = (("memory", "conversations"), ("inbox",), ("javis", "loop-log"), ("javis", "learn-log"),
                         ("javis", "learn-staging"), (".javis-agy",))


def account_private_rel(rel) -> bool:
    """Is `rel` (a path relative to a brain's root) one of the owner's private folders of that brain, or inside one
    (`_ACCOUNT_PRIVATE_DIRS`, an agent's raw runs, a learned note marked private)."""
    parts = [x.rstrip(". ").casefold() for x in Path(str(rel)).parts if x not in ("", ".")]
    if any(tuple(parts[:len(pre)]) == pre for pre in _ACCOUNT_PRIVATE_DIRS):
        return True
    if len(parts) >= 4 and parts[0] == "memory" and parts[1] == "agents" and parts[3] == "runs":
        return True
    return len(parts) >= 3 and parts[:2] == ["javis", "learned"] and parts[-1].endswith(".private.json")


def _account_brain_roots(vault_root, who) -> list:
    """The resolved brain roots an account's read in `vault_root` may land in: the brain itself and, in a sub brain,
    its main brain when the account may read it (sub_brain.readable_parent)."""
    roots = []
    for r in (vault_root,):
        try:
            roots.append(Path(r).resolve())
        except (OSError, TypeError, RuntimeError):
            pass
    try:
        import sub_brain
        parent = sub_brain.readable_parent(vault_root, who) if vault_root else None
        if parent is not None:
            roots.append(Path(parent).resolve())
    except Exception:  # noqa: BLE001 - no main brain to add
        pass
    return roots


def _private_in(p, roots) -> bool:
    """Does `p` sit in one of the owner's private folders of any of the brain roots `roots`."""
    try:
        rp = Path(p).resolve()
    except (OSError, TypeError, RuntimeError):
        return True
    for root in roots:
        try:
            rel = rp.relative_to(root)
        except ValueError:
            continue
        if account_private_rel(rel):
            return True
    return False


def _account_item_gate(vault_root, who, roots):
    """closed(p) for one read, list or search of an account: does `p` hold a partner or a workflow it did not make
    (account_agents.read_gate). `roots` as `_account_brain_roots` gives them: the turn's brain first, then the main
    brain it reads, where nothing is the account's."""
    gate = account_agents.read_gate(who, vault_root)
    linked = [d for root in roots for d in account_agents.linked_dirs(root)]

    def closed(p) -> bool:
        try:
            rp = Path(p).resolve()
        except (OSError, TypeError, RuntimeError):
            return True
        if any(d in rp.parents for d in linked):
            return True
        for i, root in enumerate(roots):
            try:
                rel = rp.relative_to(root)
            except ValueError:
                continue
            if gate(rel, own=i == 0):
                return True
        return False

    return closed


_ACCOUNT_CLOSED = ("ERROR: this account may no longer read this brain (the account was locked, or its access to the "
                   "brain was taken back). Stop here and tell the person to ask the owner.")
_ACCOUNT_PRIVATE = ("ERROR: this path is in one of the owner's private folders of this brain (chat transcripts, "
                    "received files, run logs). This account cannot read, list or search them. Use the rest of the "
                    "brain.")
_ACCOUNT_ITEM = ("ERROR: there is no such file, or it belongs to a partner or a workflow this account did not make: what "
                 "those are told to do stays closed to it. Tell the person to chat with that partner on the Partners "
                 "page, or to ask the owner. A new partner or workflow is written under a name of its own.")


def _account_read_closed(vault_root) -> str:
    """For the turn of an account that is not the owner: a refusal when that account is no longer open or may no longer
    open the turn's brain, asked again at every read (2026-12-17). A turn of the API engines builds its hub tools once
    and runs up to 500 tool rounds, so without this a lock or a brain taken back would not reach a running turn's
    reads. "" for every other turn."""
    who = _hub_account()
    if not who:
        return ""
    if who == identity.NO_ACCOUNT:
        return _ACCOUNT_CLOSED
    turn = turn_context.current() or {}
    name = str(turn.get("brain_name") or "")
    if not name and vault_root:
        try:
            name = brain_scope.name(Path(vault_root).resolve(), _brains_dir()) or ""
        except Exception:  # noqa: BLE001 - no name: closed
            name = ""
    if not (access.account_open(who) and name and access.brain_allowed(who, name)):
        return _ACCOUNT_CLOSED
    return ""


def _account_read_refusal(p, vault_root, checked=False) -> str:
    """For an account's turn: `_account_read_closed`, then a refusal when `p` is in one of the owner's private folders
    of the brain (`account_private_rel`) or holds a partner or workflow the account did not make
    (`_account_item_gate`). "" for every other turn and every other path."""
    who = _hub_account()
    if not who:
        return ""
    closed = "" if checked else _account_read_closed(vault_root)
    if closed:
        return closed
    if p is not None:
        roots = _account_brain_roots(vault_root, who)
        if _private_in(p, roots):
            return _ACCOUNT_PRIVATE
        if _account_item_gate(vault_root, who, roots)(p):
            return _ACCOUNT_ITEM
    return ""


def _account_write_refusal(p, vault_root, workspace_root) -> str:
    """Refusal text when the turn of an account that is not the owner writes into a brain it may only read, or where
    the owner's turns take instructions from (`_ACCOUNT_READ_ONLY`, and every protected path), "" otherwise and for
    every other turn."""
    who = _hub_account()
    if not who:
        return ""
    # D11 (2026-12-15): opening a brain gives reading only. The account writes only where the provider says it may
    # (access.brain_writable), asked by the brain's name the chat stamped on the turn (member_chat.brain_name), at
    # every write so a grant taken back holds at once. A turn with no such name writes nothing.
    brain = str((turn_context.current() or {}).get("brain_name") or "")
    # 2026-12-22: an agent or a workflow file (`agents/<slug>.md`, `workflows/<slug>.md`, flat) is asked as the agent
    # question "edit" instead (account_agents.py): shared brains stay read-only to accounts otherwise.
    agent_rel = _rel_trong_goc(p, vault_root, None)
    if (agent_rel is not None and account_agents.item_of_rel(agent_rel)[0]
            and Path(str(agent_rel)).name.casefold() not in _ACCOUNT_INSTRUCTION_FILES):
        stamped = str((turn_context.current() or {}).get("brain") or "")
        try:
            same = bool(stamped) and Path(stamped).resolve() == Path(vault_root).resolve()
        except Exception:  # noqa: BLE001
            same = False
        if not same:
            return ("ERROR: this account may write only in the brain its chat is in. "
                    "Put the content in your answer instead.")
        return account_agents.write_refusal(who, agent_rel, brain, vault_root) or ""
    if not (brain and access.brain_writable(who, brain)):
        return ("ERROR: this brain is read-only for this account: it may read the brain's files but not write them. "
                "Put the content in your answer instead. The owner can give this account a brain it may write in.")
    # The grant is asked by the turn's brain, so the write must land in that same brain: a hub call that names another
    # vault (the X-Javis-Vault header) is refused rather than written under the turn's grant.
    stamped = str((turn_context.current() or {}).get("brain") or "")
    try:
        same = bool(stamped) and Path(stamped).resolve() == Path(vault_root).resolve()
    except Exception:  # noqa: BLE001
        same = False
    if not same:
        return ("ERROR: this account may write only in the brain its chat is in. "
                "Put the content in your answer instead.")
    rel = _rel_trong_goc(p, vault_root, workspace_root)
    parts = [x.rstrip(". ").casefold() for x in Path(str(rel)).parts if x not in ("", ".")] if rel is not None else []
    # A ':' in a name is refused too: on NTFS `CLAUDE.local.md::$DATA` writes CLAUDE.local.md itself.
    if (rel is not None and not (parts and parts[0] in _ACCOUNT_READ_ONLY)
            and not (parts and parts[-1] in _ACCOUNT_INSTRUCTION_FILES) and not any(":" in x for x in parts)
            and not team_gate.protected_rel(rel)):
        return ""
    return (f"ERROR: this account cannot write '{rel if rel is not None else p}'. memory/, skills/, agents/, workflows/, "
            "instruction files (CLAUDE.md, CLAUDE.local.md, AGENTS.md, AGENTS.override.md, GEMINI.md, GROK.md) and the "
            "folders that hold code (plugins/, Javis/, .git, .claude) are kept by the owner: the owner's own "
            "turns load them as facts and instructions. Write somewhere else in the brain (for example notes/ or "
            "drafts/), or put the content in your answer.")


def _account_item_path(p, vault_root):
    """For an account's turn writing an agent or workflow file that `_account_write_refusal` let through: the draft
    it lands on, outside the brain (account_agents.draft_for_write). None for every other write."""
    who = _hub_account()
    if not who:
        return None
    rel = _rel_trong_goc(p, vault_root, None)
    if rel is None or Path(str(rel)).name.casefold() in _ACCOUNT_INSTRUCTION_FILES:
        return None
    brain = str((turn_context.current() or {}).get("brain_name") or "")
    return account_agents.draft_for_write(who, rel, brain, vault_root)


def _account_item_read(p, vault_root):
    """For an account's turn reading an agent or workflow file: its own draft when it has one, else None."""
    who = _hub_account()
    if not who:
        return None
    rel = _rel_trong_goc(p, vault_root, None)
    if rel is None:
        return None
    try:
        return account_agents.read_path(who, rel, vault_root)
    except Exception:  # noqa: BLE001 - the brain's file is read as usual
        return None


# The owner's discussion with an assistant in the inbox borrows a bot's tool list. An engine that carries the turn says so
# through the turn (`la_chu`); Grok Build and Antigravity's one-shot process carry none, so their hub entry says it with
# this header, next to X-Javis-Bot. A customer bot's entry never has it.
DISCUSSION_HEADER = "X-Javis-Owner-Discussion"
_OWNER_DISCUSSION = contextvars.ContextVar("javis_hub_owner_discussion", default=False)


def _customer_turn(for_bot) -> bool:
    """A tool call of a customer bot: the bot's tool list (`for_bot`), no account behind it, and not the owner's own
    discussion with an assistant in the inbox (above). A bot's list with nothing known behind it counts as a
    customer's."""
    if not for_bot or _hub_account() or _OWNER_DISCUSSION.get():
        return False
    try:
        turn = turn_context.current()
    except Exception:  # noqa: BLE001
        return True
    return not (isinstance(turn, dict) and turn.get("la_chu"))


def _bot_read_refusal(p, vault_root, for_bot) -> str:
    """For a customer bot's turn (2026-12-22): a refusal when `p` is closed to it (`bot_paths.closed_now`: the brain's
    operating folders, what other customers sent, documents of other chats). "" for every other turn."""
    if _customer_turn(for_bot) and p is not None and bot_paths.closed_now(p, vault_root):
        return bot_paths.REFUSAL
    return ""


def _ghi_vung_bao_ve(p, vault_root, workspace_root, mode, for_bot=False) -> str:
    """Refusal text when a run below Full access, or any customer bot, writes a file that runs or configures code.

    Security fix (2026-11-05 audit): plugins/ with `enabled: true` is loaded as Python in the server, Javis/loops,
    Javis/scripts and reminders run later at Full access, .git/config and .claude/settings.json run commands. Before this
    only a gated Team step was stopped there, so an "auto" bot steered by a stranger, or an auto loop reading untrusted
    text, could plant one of these and climb to Full access. Full-access owner runs keep writing them as before (the
    owner's own chat already has a shell). A gated Team step keeps its approval path below, so it is not refused here.
    """
    refused = _account_write_refusal(p, vault_root, workspace_root)
    if not refused and vault_root:
        why = brain_wall.own_file_refusal(vault_root, p)
        refused = "ERROR: " + why if why else ""
    if refused:
        return refused
    if mode == team_gate.HUB_MODE:
        return ""
    duoi_full = mcp_catalog.effective_perm("full", mode) != "full"
    if not (duoi_full or for_bot):
        return ""
    rel = _rel_trong_goc(p, vault_root, workspace_root)
    # 2026-12-22: what a customer makes a bot write must not become a fact, a skill or a role that later turns load.
    if for_bot and not _hub_account() and (rel is None or bot_paths.write_closed_rel(rel, bot_paths.turn_chat()[0])
                                           or bot_paths.closed_now(p, vault_root)):
        return bot_paths.WRITE_REFUSAL
    if rel is not None and not team_gate.protected_rel(rel):
        return ""
    ai = "chatbot trả lời khách" if for_bot else f"việc chạy ở mức '{mode}' (dưới Toàn quyền)"
    return (f"ERROR: {ai} không được ghi vào '{rel if rel is not None else p}'. Thư mục plugins/, Javis/ (loop, script, "
            ".javis), .git, .claude và cấu hình engine là nơi CHỨA MÃ CHẠY hoặc việc chạy toàn quyền, nên chỉ chủ ở mức "
            "Toàn quyền mới ghi được. Đây là rào bảo mật, không phải lỗi ổ đĩa. Ghi nội dung vào chỗ khác (ví dụ "
            "drafts/) hoặc đưa nội dung vào câu trả lời để chủ tự xem.")


_EN_TOOL_DESCRIPTIONS = {
    "javis_connections": (
        "List connected data sources, MCP accounts, default accounts, permissions, availability and tools hidden "
        "by permissions (tool_bi_an_do_quyen). Connections are shared across brains. For source=claude_account "
        "use the native mcp__ tools directly. Check here before reporting a missing capability."),
    "javis_read_file": (
        "Read a vault-relative file or an absolute attachment path. Extract text from PDF, Word or Excel "
        "(all sheets, formula values and errors). Read long files in numbered chunks with offset and limit."),
    "javis_list_dir": "List vault files and folders. Leave path blank for the vault root.",
    "javis_write_file": "Create or overwrite a note, report or draft in the vault. To create a NEW .xlsx supply CSV text. No external actions.",
    "javis_edit_file": (
        "Edit an existing file. Copy a unique old_string verbatim and supply new_string. Prefer this for small "
        "edits. Set replace_all=true for every match. For .xlsx/.xlsm or CSV set cell (B2), optional sheet name and exact old and new cell values."),
    "javis_search_files": (
        "Search content by regex or files by glob or partial name. Path defaults to the workspace or brain root. "
        "Use file_glob to filter and context for surrounding lines."),
    "javis_web_search": "Search current web results with titles, URLs and excerpts. Use javis_web_fetch to read more.",
    "javis_web_fetch": "Read a web page or PDF as Markdown. Continue with offset. Use javis_login for protected pages.",
    "javis_run_command": (
        "Run one command for tests, lint or read-only Git in this workspace. No shell syntax, use separate calls. "
        "Returns exit code and trimmed output."),
    "javis_terminal": (
        "Run bash in the workspace with persistent directory and exports. Use background=true for servers and "
        "monitor with javis_process. Timeout defaults to 180 seconds, over 600 runs in background. workdir is "
        "per command. Javis takes a recovery snapshot before changes."),
    "javis_process": "Manage javis_terminal jobs: list, poll, log (offset/limit, last 200 lines), wait (up to 600s), kill.",
}


def _builtin_tools(mode, vault_root, include_ambient=False, hidden=None, lang="", staging=False,
                   bo_qua=None, workspace_root=None, coding_ctx_cua_phien=None, for_bot=False):
    """(tools_spec, route) các tool nội bộ cho engine API. Claude/Codex có tool file native
    nên hub HTTP không trả nhóm này (chỉ meta javis_connections).
    include_ambient=True (đường engine Claude): javis_connections kèm cả connector tài khoản
    Claude (Drive/Gmail...) để model biết chúng tồn tại (gọi qua tool native mcp__*, không qua hub).
    hidden: {conn_id: {perm, tools}} tool bị mức quyền lọc khỏi danh sách - kể ra trong
    javis_connections để model biết mà nói đúng lý do thay vì tưởng nguồn thiếu năng lực.
    staging=True: `javis_read_file` đọc được thêm file trong vùng nhận file của khung chat
    (xem `_safe_read_path`). CHỈ đường chat của CHỦ bật; bot chuyên trách để nguyên False.
    workspace_root: thư mục làm việc của phiên Coding (0.64). Có giá trị thì tool FILE nhận
    thêm gốc đó, để engine không có tool file native chạm được vào cây mã nguồn. MCP, cron và
    nhắc hẹn KHÔNG đổi gốc - chúng thuộc về brain, xem `coding_ctx`.
    coding_ctx_cua_phien: `CodingToolContext` của phiên. Có nó VÀ có workspace_root thì hub
    cấp thêm `javis_run_command`. Thiếu một trong hai thì tool đó không tồn tại - phiên chat
    thường không được thấy tool chạy lệnh."""
    import lang_registry
    tools, route = [], {}
    # Phiên Coding nào đang dùng nhóm tool này (0.256.0). Rỗng ở chat thường. Dùng cho sổ "đã
    # đọc" (chặn ghi đè file chưa đọc) và mốc khôi phục trước thao tác thay đổi.
    _sid_coding = str(getattr(coding_ctx_cua_phien, "session_id", "") or "") if workspace_root else ""
    _goc_lv = [str(Path(g).resolve()) for g in _goc_lam_viec(workspace_root)]
    # 0.259.0: mọi khung chat của chủ đều có thư mục làm việc, và khi không ghim thư mục nào thì đó
    # chính là gốc brain. Số dòng khi đọc và rào ghi đè file chưa đọc chỉ áp cho thư mục làm việc
    # NGOÀI brain (repo, thư mục đã ghim): ghi chú, ghi nhớ, báo cáo trong brain vẫn ghi như xưa
    # nay, không bắt đọc trước và không bị chèn số dòng.
    try:
        _vault_rs = str(Path(vault_root).resolve()) if vault_root else ""
    except (OSError, ValueError):
        _vault_rs = ""
    _goc_rieng = [g for g in _goc_lv if g != _vault_rs]

    def _trong_lam_viec(p):
        try:
            rp = Path(p).resolve()
        except (OSError, ValueError):
            return False
        return any(rp == Path(g) or Path(g) in rp.parents for g in _goc_rieng)

    def _goc_cua(p):
        try:
            rp = Path(p).resolve()
        except (OSError, ValueError):
            return ""
        return next((g for g in _goc_lv if rp == Path(g) or Path(g) in rp.parents), "")

    def _moc_truoc(p, ly_do):
        """Mốc khôi phục trước thao tác thay đổi đầu tiên của lượt, chỉ trong thư mục làm việc."""
        g = _goc_cua(p) if p is not None else (_goc_lv[0] if _goc_lv else "")
        if not (_sid_coding and g):
            return ""
        try:
            import coding_checkpoint
            return coding_checkpoint.tao_neu_can(_sid_coding, g, ly_do)
        except Exception:
            return ""

    def _da_doi(p=None):
        if not _sid_coding:
            return
        try:
            import coding_checkpoint
            coding_checkpoint.ghi_nhan_hoat_dong(_sid_coding, p)
        except Exception:
            pass

    def add(name, description, props, required, call, effect="read"):
        if name in _EN_TOOL_DESCRIPTIONS:
            description = lang_registry.chon_ban_dich(lang or lang_registry.MAC_DINH, {
                "vi": description, "en": _EN_TOOL_DESCRIPTIONS[name]})
        tools.append({"fn": name, "server": "javis", "name": name, "description": description,
                      "schema": {"type": "object", "properties": props, "required": required}})
        route[name] = {
            "call": call,
            "source_type": "builtin",
            "source_id": "javis-core",
            "effect": effect,
            "required_mode": "readonly" if effect in ("none", "read") else (
                "safe" if effect == "write" else "full"
            ),
            "health": "healthy",
        }

    add("javis_connections", "Liệt kê các nguồn dữ liệu (connector/tài khoản MCP) đang đấu vào Javis, "
        "kèm mức quyền, trạng thái sống/hỏng, và các tool đang bị mức quyền ẩn (tool_bi_an_do_quyen). "
        "Kết nối DÙNG CHUNG cho mọi brain - không có khái niệm gắn nguồn vào brain. Gồm cả connector đấu "
        "vào TÀI KHOẢN Claude (Drive/Gmail/lịch...) - loại source='claude_account' gọi THẲNG qua "
        "tool native mcp__<tên>__*, KHÔNG qua javis_run_tool. Dùng khi cần biết đang có nguồn nào / "
        "tài khoản nào là mặc định, hoặc khi không tìm thấy tool tưởng phải có.",
        {}, [], lambda args: _async_const(_connections_json(include_ambient, hidden, bo_qua, owner_chat=staging,
                                                             vault_root=vault_root)))

    if not vault_root:
        return tools, route

    async def _read(args):
        rel = (args or {}).get("path")
        _off, _lim = (args or {}).get("offset"), (args or {}).get("limit")
        closed = _account_read_closed(vault_root)
        if closed:
            return closed
        try:
            named = _OWNER_UPLOADS.get() and _own_upload(str(rel or "").strip())      # the upload's own full path
            p = _safe_read_path(vault_root, rel, cho_phep_staging=staging or named,
                                workspace_root=workspace_root)
        except ValueError:
            p = _other_brain_path(vault_root, rel, for_bot)
        if p is None:
            # Nói THẲNG đây là ranh giới brain, kèm việc-cần-làm. Bản cũ để ValueError rơi ra
            # nguyên văn "nằm ngoài vault", model đọc xong tự dựng một lời khuyên sai (bảo
            # người dùng tự chép file vào thư mục Brain rồi mới đọc được).
            if workspace_root:
                return (f"ERROR: '{rel}' nằm ngoài MỌI nơi tool này được phép đọc, nên "
                        f"không đọc được. Những nơi đó là: bộ não đang làm việc, và thư mục "
                        f"làm việc của phiên này ({_ten_goc(workspace_root)}). Dùng đường dẫn "
                        f"tương đối so với một trong số đó, hoặc file vừa đính kèm vào khung "
                        f"chat.")
            return (f"ERROR: '{rel}' nằm ngoài bộ não đang làm việc nên tool này không đọc "
                    f"được. Javis khoá tool file trong brain để một lượt chat không đọc lung "
                    f"tung trên máy. Đọc được: đường dẫn tương đối trong brain, và file người "
                    f"dùng vừa đính kèm vào khung chat.")
        refused = _account_read_refusal(p, vault_root, checked=True) or _bot_read_refusal(p, vault_root, for_bot)
        if refused:
            return refused
        p = await asyncio.to_thread(_account_item_read, p, vault_root) or p   # an account reads its own draft
        if not p.is_file():
            return f"ERROR: không có file '{rel}'"
        # Security (2026-11-10): the secret tripwire of the shell and of Claude Code's own tools also covers this tool.
        bi_mat = secret_guard.check_text(str(p))
        if bi_mat:
            secret_guard.note_blocked("javis_read_file", bi_mat, str(rel or ""))
            return secret_guard.refusal(bi_mat)
        if p.suffix.lower() in _IMAGE_SUFFIXES:
            # Reading a photo as text hands the model a page of mojibake it then "describes" with confidence. Say what the
            # file is and how to actually see it (0.73.0).
            return (f"'{rel}' là file ẢNH ({p.stat().st_size // 1024} KB), tool này chỉ đọc chữ nên không cho bạn thấy ảnh. "
                    f"Muốn biết trong ảnh có gì, gọi tool javis_describe_image với images=['{rel}'] (ChatGPT nhìn ảnh thật "
                    f"rồi tả lại). Muốn người dùng xem ảnh thì nhúng ![]({rel}) vào câu trả lời.")
        if p.suffix.lower() in doc_text.SUFFIXES:
            # PDF/Word đọc thô ra toàn mã nhị phân: bóc chữ trước để engine API và Ollama máy nhà đọc được file đính kèm (0.92.2).
            text = await asyncio.to_thread(doc_text.extract, p)
        else:
            text = p.read_text(encoding="utf-8", errors="replace")
        text = hide_hub_token(text)
        # 0.256.0: đọc theo đoạn có số dòng "N|..." khi xin offset/limit, hoặc khi file nằm trong
        # thư mục làm việc của phiên Coding (ở đó số dòng là thứ model cần để sửa từng đoạn).
        # Chat thường không xin thì GIỮ NGUYÊN output cũ: chatbot và luồng brain dựa vào nó.
        trong_lv = _sid_coding and _trong_lam_viec(p)
        if _off or _lim or trong_lv:
            out, den, tong = coding_files.doc_theo_dong(text, _off or 1, _lim or coding_files.DOC_DONG_MAC_DINH)
            if trong_lv:
                coding_files.ghi_nhan_doc(_sid_coding, p, den, tong, int(_off or 1) if str(_off or 1).isdigit() else 1)
            return out
        return text[:100_000] + (f"\n… [cắt, file dài {len(text):,} ký tự]" if len(text) > 100_000 else "")

    async def _ls(args):
        closed = _account_read_closed(vault_root)
        if closed:
            return closed
        try:
            p = _safe_path(vault_root, (args or {}).get("path") or ".",
                           workspace_root=workspace_root)
        except ValueError:
            p = _other_brain_path(vault_root, (args or {}).get("path"), for_bot)
            if p is None:
                raise
        refused = _account_read_refusal(p, vault_root, checked=True) or _bot_read_refusal(p, vault_root, for_bot)
        if refused:
            return refused
        if not p.is_dir():
            return f"ERROR: không có thư mục '{(args or {}).get('path')}'"
        entries, who = sorted(p.iterdir()), _hub_account()
        if who:      # an account does not see the names of partners and workflows that are closed to it either
            gate = _account_item_gate(vault_root, who, _account_brain_roots(vault_root, who))
            entries = [e for e in entries if not gate(e)]
        rows = []
        for e in entries[:300]:
            rows.append(("[d] " if e.is_dir() else "    ") + e.name)
        return "\n".join(rows) or "(trống)"

    async def _kiem_ghi(args, ten_tool="javis_write_file"):  # noqa: C901
        """(đường dẫn đã duyệt, lỗi). Mọi rào trước khi GHI, dùng chung cho ghi và sửa file."""
        if mcp_catalog.effective_perm("full", mode) == "readonly":
            # Câu này phải NÓI RÕ ĐÂY LÀ QUYỀN CỦA JAVIS, không phải lỗi máy. Bản cũ chỉ ghi
            # "chế độ hiện tại (suggest/chỉ đọc) không được ghi file", và model đọc xong tự
            # dựng ra một nguyên nhân nghe hợp lý mà sai hoàn toàn - người dùng thật nhận
            # được câu "môi trường filesystem đang lỗi quyền sandbox" rồi đi tìm lỗi ổ đĩa,
            # trong khi thứ cần làm chỉ là nâng mức việc lên Ghi nháp (2026-08-04).
            # Kèm luôn việc-cần-làm-thay-thế để lượt đó vẫn ra kết quả dùng được.
            return None, ("ERROR: KHÔNG ghi được file vì việc này đang chạy ở mức 'Chỉ đọc' (suggest). "
                    "Đây là GIỚI HẠN QUYỀN do người dùng đặt, KHÔNG phải lỗi ổ đĩa, không phải "
                    "lỗi sandbox, không phải thiếu quyền hệ điều hành - đừng báo cáo sai nguyên "
                    "nhân. Muốn ghi thật: mở trang Việc, nâng mức của việc này lên 'Ghi nháp' "
                    "(auto) rồi chạy lại. Ngay bây giờ: ĐỪNG thử ghi lại, hãy đưa TRỌN nội dung "
                    "file vào câu trả lời để người dùng tự lưu.")
        # Trả câu NÓI ĐƯỢC thay vì để ValueError bay ra, y như `_read` đã làm. Engine Web
        # chạy vòng tool bằng chữ: một exception bay ra giữa lô tool là chết cả lượt, còn một
        # câu lỗi thì model đọc rồi tự sửa đường dẫn ở vòng sau.
        try:
            p = _safe_path(vault_root, (args or {}).get("path"), workspace_root=workspace_root)
        except ValueError:
            if workspace_root:
                return None, (f"ERROR: '{(args or {}).get('path')}' nằm ngoài MỌI nơi được phép "
                        f"ghi: bộ não đang làm việc, và thư mục làm việc của phiên này "
                        f"({_ten_goc(workspace_root)}). Dùng đường dẫn tương đối so với một "
                        f"trong số đó.")
            return None, (f"ERROR: '{(args or {}).get('path')}' nằm ngoài bộ não đang làm việc nên "
                    f"tool này không ghi được. Dùng đường dẫn tương đối trong brain.")
        # 0.188.0 (Javis Core spec 13, 14): the learning switch and the forgotten list are the person's, never the
        # model's; and with learning off nothing new is written under memory/.
        try:
            import memory_control
            mem = (Path(vault_root) / "memory").resolve()
            rp = p.resolve()
            if rp.parent == mem and rp.name in (memory_control.LEARNING, memory_control.FORGOTTEN):
                return None, "ERROR: công tắc ghi nhớ và danh sách đã quên do người dùng quản lý, tool không ghi được."
            if (rp == mem or mem in rp.parents) and not memory_control.learning_enabled(mem):
                return None, ("ERROR: người dùng đã TẮT việc lưu ghi nhớ mới cho brain này nên không ghi vào memory/. "
                        "Nói với người dùng rằng ghi nhớ đang tắt (bật lại ở Javis Core > Trí nhớ).")
        except Exception:
            pass
        loi_bao_ve = _ghi_vung_bao_ve(p, vault_root, workspace_root, mode, for_bot)
        if loi_bao_ve:
            return None, loi_bao_ve
        # 2026-12-22: an account's agent or workflow file is written as its draft, outside the brain, until the owner
        # approves it (account_agents.py): no owner-side path ever reads it before that.
        try:
            draft = await asyncio.to_thread(_account_item_path, p, vault_root)
        except OSError as e:
            return None, f"ERROR: the draft cannot be written ({type(e).__name__}). Try again later."
        if draft is not None:
            return draft, ""
        if mode == team_gate.HUB_MODE:
            # 0.207.0 review: a gated Team step writes its deliverables, never files that run or configure code
            # (plugins/, .claude/, Javis/ loops and reminders...). Those go through the owner's approval like any action.
            rel = None
            for base in [vault_root] + list(workspace_root if isinstance(workspace_root, (list, tuple)) else
                                            ([workspace_root] if workspace_root else [])):
                try:
                    rel = p.resolve().relative_to(Path(base).resolve())
                    break
                except (ValueError, TypeError, OSError):
                    continue
            if rel is None or team_gate.protected_rel(rel):
                ok, why = await asyncio.to_thread(team_gate.hub_check, ten_tool, dict(args or {}),
                                                  f"ghi {(args or {}).get('path')}")
                if not ok:
                    return None, why
        return p, ""

    async def _write(args):
        p, loi = await _kiem_ghi(args)
        if loi:
            return loi
        noi_dung = str((args or {}).get("content") or "")
        canh_bao = ""
        if _sid_coding and _trong_lam_viec(p):
            # 0.256.0: trong thư mục làm việc, chặn ghi đè mù và chặn dán nguyên output có số dòng.
            if coding_files.giong_output_doc(noi_dung):
                return ("ERROR: nội dung trông như output của javis_read_file (mỗi dòng mở đầu bằng "
                        "'số|'). Ghi vậy là ghi cả số dòng vào file. Bỏ tiền tố số dòng, hoặc dùng "
                        "javis_edit_file để sửa đúng đoạn cần.")
            chan = coding_files.chan_ghi_de(_sid_coding, p)
            if chan:
                return chan
            canh_bao = _moc_truoc(p, f"ghi {(args or {}).get('path')}")
        if not _hub_account() and not p.exists():      # the owner's own new partner: nobody's old one lives on in it
            item = account_agents.item_of_rel(_rel_trong_goc(p, vault_root, None) or "")
            if item[0]:
                await asyncio.to_thread(account_agents.owner_took, vault_root, *item)
        p.parent.mkdir(parents=True, exist_ok=True)
        import sheet_edit
        if p.suffix.lower() in sheet_edit.OFFICE:
            try:
                await asyncio.to_thread(sheet_edit.create_xlsx, p, noi_dung)
            except Exception:  # noqa: BLE001 - keep workbook errors and private data out of tool responses
                return "ERROR: Chỉ tạo tệp .xlsx mới từ CSV. Để sửa, dùng javis_edit_file kèm sheet và cell."
        else:
            p.write_text(noi_dung, encoding="utf-8")
        account_agents.wrote(p)          # an account's draft: its author and a log line, after the write only
        if _sid_coding and _trong_lam_viec(p):
            coding_files.ghi_nhan_ghi(_sid_coding, p)
            _da_doi(p)
        return f"Đã ghi {p.name} ({len(noi_dung)} ký tự)" + (f"\n{canh_bao}" if canh_bao else "")

    async def _edit(args):
        args = args or {}
        p, loi = await _kiem_ghi(args, "javis_edit_file")
        if loi:
            return loi
        if not p.is_file():
            return (f"ERROR: không có file '{args.get('path')}'. Tạo file mới thì dùng javis_write_file.")
        canh_bao = _moc_truoc(p, f"sửa {args.get('path')}") if (_sid_coding and _trong_lam_viec(p)) else ""
        import sheet_edit
        if p.suffix.lower() in sheet_edit.OFFICE or (p.suffix.lower() == ".csv" and args.get("cell")):
            if p.suffix.lower() == ".xls":
                return "ERROR: Mở tệp trong Javis và tạo bản .xlsx để sửa. Giữ nguyên bản .xls."
            if not args.get("cell") or "old_string" not in args or "new_string" not in args:
                return "ERROR: Cần cell (ví dụ B2), old_string và new_string."
            try:
                await asyncio.to_thread(sheet_edit.cell_value, p, args.get("sheet") or 0, str(args["cell"]),
                                        str(args["new_string"]), old=str(args["old_string"]))
            except sheet_edit.SheetError as e:
                return f"ERROR: {e}. Đọc lại giá trị ô và kiểm tra tên sheet."
            except Exception:  # noqa: BLE001 - keep workbook errors and private data out of tool responses
                return "ERROR: Không sửa được bảng tính."
            ra = f"Đã sửa {p.name} ({args['cell']})"
        else:
            ra = await asyncio.to_thread(
                coding_files.sua_file, p, str(args.get("old_string") or ""), str(args.get("new_string") or ""),
                bool(args.get("replace_all")), _sid_coding if _trong_lam_viec(p) else "", str(args.get("path") or p.name))
        if _sid_coding and _trong_lam_viec(p) and not ra.startswith("ERROR"):
            _da_doi(p)
        if not ra.startswith("ERROR"):
            account_agents.wrote(p)
        return hide_hub_token(ra + (f"\n{canh_bao}" if canh_bao else ""))

    async def _search(args):
        args = args or {}
        closed = _account_read_closed(vault_root)
        if closed:
            return closed
        goc = _goc_lv[0] if _goc_lv else str(vault_root)
        raw = str(args.get("path") or "").strip()
        try:
            dich = _safe_path(vault_root, raw, workspace_root=workspace_root) if raw else Path(goc)
        except ValueError:
            dich = _other_brain_path(vault_root, raw, for_bot)
        if dich is None:
            return (f"ERROR: '{raw}' nằm ngoài nơi tool này được phép tìm"
                    + (f" (bộ não và thư mục làm việc: {_ten_goc(workspace_root)})." if workspace_root else
                       " (bộ não đang làm việc)."))
        hien_thi = _goc_cua(dich) or (str(vault_root) if vault_root else str(dich))
        who = _hub_account()
        skip = None
        if who:
            # The owner's private folders, and partners and workflows it did not make, are left out of an account's
            # search, file by file (no ripgrep: its globs are matched against paths relative to where it starts, which
            # a search from a sub folder changes).
            refused = _account_read_refusal(dich, vault_root)
            if refused:
                return refused
            roots = _account_brain_roots(vault_root, who)

            def skip(f, _roots=roots, _item=_account_item_gate(vault_root, who, roots)):
                return _private_in(f, _roots) or _item(f)
        elif _customer_turn(for_bot):
            # The same for a customer bot, with its own list of closed folders. The chat is read here: the walk runs on
            # a worker thread.
            chat, scopes = bot_paths.turn_chat()

            def skip(f, _chat=chat, _scopes=scopes):
                return bot_paths.skip_in_walk(f, vault_root, _chat, _scopes)
            if skip(dich):
                return bot_paths.REFUSAL
        return hide_hub_token(await asyncio.to_thread(
            coding_files.tim, dich, str(args.get("pattern") or ""), str(args.get("target") or "content"),
            str(args.get("file_glob") or ""), args.get("limit") or coding_files.TIM_MAC_DINH,
            args.get("offset") or 0, args.get("context") or 0, Path(hien_thi), skip is None, skip))

    def _skill_base_line(root, asset):
        """0.370.0: a skill that ships its own files (scripts/, references/, rules/...) names them relative to its
        folder, and Claude Code's own skill loader says where that folder is. Without the same line an engine
        here gets the SKILL.md text alone and cannot find `scripts/setup.sh` or `rules/x.md` (Store packs that
        follow their source repo, such as Remotion's skills, rely on this). A skill that is just its SKILL.md
        gets nothing extra."""
        try:
            rel = Path(str(asset.relative_path))
            if rel.name != "SKILL.md" or rel.is_absolute() or ".." in rel.parts:
                return ""
            folder = Path(root).resolve() / rel.parent
            if not any(p.name != "SKILL.md" for p in folder.iterdir()):
                return ""
            return f"Base directory for this skill: {folder}\n\n"
        except (OSError, ValueError, TypeError):
            return ""

    async def _skill(args):
        closed = _account_read_closed(vault_root)
        if closed:
            return closed
        name = str((args or {}).get("name") or "").strip()
        find = str((args or {}).get("find") or "").strip()
        if find or not name:
            if not find:
                return "ERROR: pass name=<slug> to load a skill, or find=<the job, a few words> to search for one."
            return await asyncio.to_thread(_skill_search_text, vault_root, find, lang)
        # 2026-11-18 (section_select): a long skill built as a menu loads the parts this task needs; `section` and
        # `full` fetch more. Every doubt loads the whole skill, as before.
        want_section = str((args or {}).get("section") or "").strip()
        want_full = bool((args or {}).get("full"))
        task = str((args or {}).get("task") or "").strip()
        from improvement_task_skill_scope import current, ScopeUnavailable
        from improvement_blobs import AssetUnavailable
        import sqlite3
        def read():
            scope = current(vault_root)
            import improvement_activation
            return scope, (scope.read(name) if scope is not None
                           else improvement_activation.effective_skill_asset(vault_root, name))
        try:
            scope, asset = await asyncio.to_thread(read)
            if scope is not None and current(vault_root) is not scope:
                raise ScopeUnavailable('task_skill_scope_changed')
        except (ScopeUnavailable, AssetUnavailable, OSError, sqlite3.Error):
            return 'ERROR: task_skill_scope_unavailable'
        if asset is None:
            # A wrong or half-remembered slug: answer with the skills closest to it, by name and by what it says,
            # rather than the bare list of every slug.
            near = await asyncio.to_thread(_skill_search_text, vault_root, name.replace("-", " "), lang)
            return (f"ERROR: no enabled skill is named '{name}'. " + near)
        base = _skill_base_line(getattr(asset, "root", "") or vault_root, asset)   # F1: a main brain's skill
        text = base + asset.text[:60_000]
        _sess = section_select.session_key()
        if want_section:
            part = section_select.find_section(asset.text, want_section)
            if part is None:
                return (f"ERROR: skill `{asset.slug}` has no section matching '{want_section}'. Its sections: "
                        + "; ".join(section_select.section_titles(asset.text)))
            await asyncio.to_thread(section_select.note_fetch, "skill", asset.slug, _sess,
                                    section_select.resolve_title(asset.text, want_section) or want_section)
            return base + part
        if want_full:
            await asyncio.to_thread(section_select.note_fetch, "skill", asset.slug, _sess, "*")
        else:
            picked = await asyncio.to_thread(section_select.for_skill, asset.slug, asset.text, task, None, _sess)
            if picked:
                text = base + picked
        # ĐIỂM ĐẾM DUY NHẤT: mọi engine nạp skill qua tool này đều đi ngang đây. Chỉ đếm ở
        # đường THÀNH CÔNG - nhánh trên đã lọc slug sai/skill tắt nên không đếm gõ nhầm.
        # Count the slug verified by the shared reader, not the raw name from the engine.
        # bump có I/O đĩa + fsync trong lock (chặn) → đẩy qua thread để không chẹn event
        # loop (WebSocket/telegram poller/loop scheduler đều chạy chung loop này).
        # bump tự nuốt lỗi → sidecar hỏng không bao giờ làm gãy việc nạp skill.
        await asyncio.to_thread(skill_usage.bump, vault_root, asset.slug)
        # Skill routing learns from what was loaded after what was suggested (skill_finder): a hit counts for the
        # suggestion, a miss teaches the skill this turn's request. Owner turns only (session_key is "" otherwise).
        if _sess:
            await asyncio.to_thread(skill_finder.note_load, vault_root, asset.slug, _sess)
        try:  # 0.341.0: automatic learning remembers which skill this chat turn used
            import auto_learning
            _turn = turn_context.current() or {}
            if _turn.get("session_id"):
                await asyncio.to_thread(auto_learning.note_skill_use_hook, vault_root, _turn["session_id"], asset.slug)
        except Exception:  # noqa: BLE001 - learning never breaks loading a skill
            pass
        try:
            if scope is not None and current(vault_root) is not scope:
                raise ScopeUnavailable('task_skill_scope_changed')
        except (ScopeUnavailable, AssetUnavailable, OSError, sqlite3.Error):
            return 'ERROR: task_skill_scope_unavailable'
        return text

    add("javis_read_file", "Đọc 1 file trong vault (Second Brain). path tương đối so với gốc vault; "
        "nhận CẢ đường dẫn tuyệt đối của file người dùng vừa đính kèm/dán vào khung chat. PDF, Word, Excel "
        "(.xlsx, .xlsm, .xls) và CSV được bóc thành chữ. File dài: "
        "đọc từng đoạn bằng offset/limit (có số dòng).",
        {"path": {"type": "string"}, "offset": {"type": "integer"}, "limit": {"type": "integer"}},
        ["path"], _read)
    add("javis_list_dir", "Liệt kê file/thư mục trong vault. path tương đối, bỏ trống = gốc vault.",
        {"path": {"type": "string"}}, [], _ls)
    add("javis_write_file", "Ghi/tạo file trong vault (ghi đè nếu có). Dùng khi cần lưu ghi chú, "
        "báo cáo, nháp. Tạo .xlsx mới bằng nội dung CSV. KHÔNG dùng cho hành động ra ngoài.",
        {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"], _write,
        effect="write")
    add("javis_edit_file", "Sửa MỘT đoạn trong file có sẵn: thay old_string (chép nguyên văn từ file, đủ "
        "dài để chỉ khớp một chỗ) bằng new_string. Sửa vài dòng thì LUÔN dùng tool này, đừng ghi đè cả "
        "file bằng javis_write_file. replace_all=true để thay mọi chỗ khớp. Với .xlsx, .xlsm và CSV, truyền cell (B2), tên sheet (nếu cần), old_string và new_string là giá trị nguyên ô.",
        {"path": {"type": "string"}, "old_string": {"type": "string"},
         "new_string": {"type": "string"}, "replace_all": {"type": "boolean"},
         "sheet": {"type": "string"}, "cell": {"type": "string"}},
        ["path", "old_string", "new_string"], _edit, effect="write")
    add("javis_search_files", "Tìm trong file: target='content' tìm theo nội dung (regex), target='files' "
        "tìm theo tên file (glob như '*.py' hoặc một đoạn tên). path: thư mục để tìm (bỏ trống = thư mục "
        "làm việc, hoặc gốc brain). file_glob lọc loại file, context = số dòng kèm quanh chỗ khớp.",
        {"pattern": {"type": "string"}, "target": {"type": "string", "enum": ["content", "files"]},
         "path": {"type": "string"}, "file_glob": {"type": "string"},
         "limit": {"type": "integer"}, "offset": {"type": "integer"}, "context": {"type": "integer"}},
        ["pattern"], _search)
    if _sid_coding:
        for _fn in CORE_CODING_FNS:
            route[_fn]["hat_nhan"] = True

    # 0.259.0: tìm và đọc web cho engine API (Claude Code, Codex, Grok có WebSearch/WebFetch riêng).
    # Không vào nhóm hạt nhân: lượt nào cần web thì model tìm thấy qua javis_search_tools khi tầng
    # lazy đang bật, còn lại chúng hiện thẳng như mọi tool khác. Xem web_tools.
    async def _web_search(args):
        import web_tools
        args = args or {}
        return await web_tools.tim(str(args.get("query") or ""), args.get("limit") or web_tools.TIM_MAC_DINH)

    async def _web_fetch(args):
        import web_tools
        args = args or {}
        return await web_tools.doc(str(args.get("url") or ""), args.get("offset") or 0,
                                   args.get("limit") or web_tools.DOC_MAC_DINH)

    add("javis_web_search", "Tìm trên web (tin mới, giá cả, tài liệu, bất cứ thứ gì cần thông tin hiện tại). "
        "Trả danh sách tiêu đề, địa chỉ, đoạn trích; đọc kỹ trang nào thì gọi javis_web_fetch.",
        {"query": {"type": "string"}, "limit": {"type": "integer", "description": "Result count, default 5"}},
        ["query"], _web_search)
    add("javis_web_fetch", "Đọc một trang web hoặc file PDF theo url, trả nội dung dạng chữ (markdown). Trang "
        "dài thì gọi lại với offset để đọc tiếp. Trang cần đăng nhập thì dùng javis_login.",
        {"url": {"type": "string"}, "offset": {"type": "integer"},
         "limit": {"type": "integer", "description": "số ký tự, mặc định 15000, tối đa 50000"}},
        ["url"], _web_fetch)
    # The tool names every skill by slug (2026-11-27), like the system prompt's router, and searches them all by
    # their WHOLE description with find=. It no longer carries the descriptions: cut at 150 characters for 40 skills
    # at most, that list hid half of a grown brain's skills and most of what each one does (skill_finder docstring).
    metas = skill_router.list_enabled_meta(vault_root, lang)
    _names, _used, _left = [], 0, 0
    for _m in main_prompt_rendering.skill_router_order(metas):
        _slug = str(_m.get("slug") or "")
        if _used + len(_slug) + 2 > SKILL_TOOL_NAMES_CHARS:
            _left += 1
            continue
        _names.append(_slug)
        _used += len(_slug) + 2
    listing = ", ".join(_names) + (f" (+{_left} more: find= searches them)" if _left else "")
    add("javis_use_skill",
        "Load a skill (in-depth instructions) and FOLLOW it. Pass name=<slug> and task=<what you are about to do, in a "
        "few words, in the language of the skill's description: translate the request if needed>; a long skill may "
        "come back as the parts this task needs, listing the rest: read one with section=<title>, or all with "
        "full=true. Not sure which skill fits? Pass find=<the job, a few words, any language> instead of name: it "
        "searches every skill by its whole description and returns the best matches. Skills: " + (listing or "(none yet)"),
        {"name": {"type": "string"}, "task": {"type": "string"}, "section": {"type": "string"},
         "full": {"type": "boolean"}, "find": {"type": "string"}}, [], _skill)

    # `javis_run_command` chỉ hiện khi phiên CÓ thư mục làm việc. Phiên chat thường không thấy
    # nó, nên không có chuyện một câu hỏi bình thường lại gọi được lệnh máy. Mức quyền vẫn do
    # chính `run_command` cưỡng chế lần nữa theo chip của phiên (hai lớp, không thay nhau).
    # 0.256.0: mức Plan (chip suggest, hoặc lượt /plan hạ trần xuống chỉ đọc) không thấy tool này
    # luôn. Trước đây nó vẫn hiện rồi mới từ chối lúc chạy, và một lượt /plan ở chip Tự động thì
    # chạy được lệnh vì run_command chỉ đọc chip, không đọc trần của lượt.
    if (workspace_root and coding_ctx_cua_phien is not None
            and getattr(coding_ctx_cua_phien, "permission_mode", "") in ("auto", "full")
            and mcp_catalog.effective_perm("full", mode) != "readonly"):
        async def _lenh(args):
            args = args or {}
            try:
                import run_command
            except Exception as e:                       # pragma: no cover - môi trường lạ
                return f"ERROR: không nạp được run_command: {type(e).__name__}: {e}"
            kq = run_command.chay(
                str(args.get("command") or ""), coding_ctx_cua_phien,
                cwd=str(args.get("cwd") or "."), timeout_s=args.get("timeout_s"),
            )
            return run_command.ket_qua_cho_model(kq)

        add("javis_run_command",
            "Chạy MỘT lệnh trong thư mục làm việc của phiên (chạy test, lint, git chỉ đọc). "
            "KHÔNG qua shell: '&&', ';', '|', '$(...)' đều không có tác dụng, tách thành "
            "nhiều lời gọi. Trả về mã thoát rồi tới output đã cắt bớt.",
            {"command": {"type": "string"},
             "cwd": {"type": "string", "description": "Subdirectory, default workspace root"},
             "timeout_s": {"type": "number"}},
            ["command"], _lenh, effect="full")

    # 0.256.0: terminal THẬT chỉ ở mức Toàn quyền của phiên Coding, và chỉ khi trần quyền của lượt
    # cũng là full (lệnh /plan hạ một lượt xuống suggest thì không có). Xem coding_terminal.
    if (workspace_root and coding_ctx_cua_phien is not None and _sid_coding
            and getattr(coding_ctx_cua_phien, "permission_mode", "") == "full"
            and mcp_catalog.effective_perm("full", mode) == "full"):
        import coding_terminal

        def _chat_id():
            return str(getattr(coding_ctx_cua_phien, "chat_id", "") or f"web:{_sid_coding}")

        def _nhat_ky(lenh, ket, nguy):
            try:
                _audit_append({"ts": datetime.now().isoformat(timespec="seconds"), "conn_id": "javis-terminal",
                               "tool": "javis_terminal", "session": _sid_coding, "cmd": str(lenh)[:500],
                               "nguy_hiem": bool(nguy), "ok": not str(ket).startswith("ERROR"),
                               "head": str(ket)[:80]})
            except Exception:
                pass

        async def _terminal(args):
            args = args or {}
            lenh = str(args.get("command") or "")
            nguy = coding_terminal.la_nguy_hiem(lenh)
            canh_bao = ""
            if nguy or not coding_terminal.la_chi_doc(lenh):
                canh_bao = _moc_truoc(None, ("NGUY HIỂM: " if nguy else "lệnh: ") + lenh[:80])
            if args.get("background"):
                ket = await asyncio.to_thread(coding_terminal.chay_nen, lenh, _sid_coding, _goc_lv,
                                              str(args.get("workdir") or ""), str(vault_root or ""), _chat_id())
            else:
                ket = await asyncio.to_thread(coding_terminal.chay, lenh, _sid_coding, _goc_lv,
                                              args.get("timeout"), str(args.get("workdir") or ""),
                                              str(vault_root or ""), _chat_id())
            _nhat_ky(lenh, ket, nguy)
            if not ket.startswith("ERROR"):
                _da_doi()
            return ket + (f"\n{canh_bao}" if canh_bao else "")

        async def _process(args):
            args = args or {}
            return await asyncio.to_thread(coding_terminal.quan_ly, str(args.get("action") or "list"),
                                           _sid_coding, str(args.get("process_id") or ""),
                                           args.get("offset") or 0, args.get("limit") or 0,
                                           args.get("timeout") or 0)

        add("javis_terminal",
            "Terminal thật (bash) trong thư mục làm việc của phiên: pipe, &&, cd đều được, nhớ thư mục "
            "và biến export giữa các lệnh. Dev server hay lệnh chạy mãi thì background=true rồi xem bằng "
            "javis_process. timeout mặc định 180 giây, tối đa 600 (xin lâu hơn thì tự chạy nền). workdir: "
            "thư mục con chỉ cho lệnh này. Trước lệnh thay đổi file Javis tự tạo mốc khôi phục.",
            {"command": {"type": "string"}, "background": {"type": "boolean"},
             "timeout": {"type": "number"}, "workdir": {"type": "string"}},
            ["command"], _terminal, effect="full")
        add("javis_process",
            "Quản lý tiến trình nền do javis_terminal bật: action=list | poll (trạng thái + vài dòng cuối) | "
            "log (offset/limit dòng, mặc định 200 dòng cuối) | wait (chờ tới timeout giây, tối đa 600) | kill.",
            {"action": {"type": "string", "enum": ["list", "poll", "log", "wait", "kill"]},
             "process_id": {"type": "string"}, "offset": {"type": "integer"},
             "limit": {"type": "integer"}, "timeout": {"type": "number"}},
            ["action"], _process, effect="full")

    return tools, route


async def _async_const(v):
    return v


# ============================================================
# LAZY TOOLS - chống phình context khi đấu nhiều connector.
# Thay vì phơi hết hàng trăm schema tool MCP MỖI lượt (câu nào cũng gánh), hub chỉ phơi
# builtins + plugin + 2 meta-tool: javis_search_tools (tìm tool theo nhu cầu) và
# javis_run_tool (gọi tool tìm được). Model tự tìm theo NGỮ CẢNH rồi mới nạp schema →
# câu không cần MCP tốn gần 0 token tool. Kế thừa NGUYÊN lớp quyền/audit/rate-limit vì
# run đi qua đúng call_route của route ĐẦY ĐỦ (đã _guard). Model chỉ THẤY meta-tool nên
# không thể gọi thẳng tool pool → buộc qua run (protocol tự ép).
# Kế hoạch gốc: docs/dev/2026-07-ke-hoach-ket-noi-hub.md mục 3.3 ("lazy tools", để sau).
# ============================================================
_LAZY_SEARCH = "javis_search_tools"
_LAZY_RUN = "javis_run_tool"
_WORD_RE = re.compile(r"[^\W_]{2,}", re.UNICODE)   # từ khoá ≥2 ký tự (giữ Unicode/tiếng Việt)

# Nhóm tool HẠT NHÂN: luôn hiện thẳng, không bao giờ vào tầng lazy.
#
# Khai TƯỜNG MINH bằng tên. Trước đây pool được suy ra ngầm bằng "route entry có 'conn' hay
# không", nên builtin và plugin lọt lưới VĨNH VIỄN: chúng không có 'conn' nên không bao giờ
# bị giấu, kể cả khi schema của chúng đã phình theo số skill/plugin người dùng cài. Đó đúng
# là bài toán O(N) mà cả tầng lazy sinh ra để chống, chỉ khác là nó nấp ở nhóm builtin.
#
# Tiêu chí vào nhóm hạt nhân, cả hai phải đúng:
#   1. Schema NHỎ và CỐ ĐỊNH, không lớn lên theo số thứ user cắm thêm.
#   2. Cần cho hầu hết mọi lượt, nên bắt model tìm trước khi dùng là lỗ vốn.
#
# Vì sao javis_use_skill KHÔNG ở đây dù skill là thứ trung tâm của Javis: mô tả của nó nhúng
# nguyên danh sách skill (tới SKILL_LIST_MAX mục × SKILL_DESC_MAX ký tự), tức là chính cái
# số hạng lớn theo N. Cho nó vào pool thì danh sách chỉ vào ngữ cảnh khi model tìm thứ khớp
# một skill, mà _rank_tools đọc description nên tìm "viết email" vẫn trúng nó như thường.
# javis_connections cũng vậy: đó là tool dùng khi bí, không phải mọi lượt.
CORE_TOOL_FNS = frozenset({
    "javis_read_file",
    "javis_list_dir",
    "javis_write_file",
    # Chỉ tồn tại trong phiên có thư mục làm việc, và ở đó thì gần như lượt nào cũng cần.
    # Schema nhỏ và cố định, nên đủ tiêu chí hạt nhân. Bắt model đi tìm nó trước khi dùng là
    # đốt thêm một vòng web, đúng cái hệ số 2 của tầng lazy mà engine Web phải tránh.
    "javis_run_command",
    # Chỉ tồn tại ở mức Toàn quyền của phiên Coding, và ở đó lượt nào cũng dùng.
    "javis_terminal",
    "javis_process",
})

# 0.256.0: hạt nhân CHỈ TRONG PHIÊN CODING. Ở đó gần như lượt nào cũng sửa và tìm code, bắt model
# đi tìm tool trước là đốt thêm một vòng. Ở chat thường chúng vẫn có, nhưng nằm trong pool như
# mọi tool khác: hai schema này cộng lại gần 1.000 ký tự, và trần CORE_TOOLS_MAX_CHARS của
# test_prompt_budget (gói Groq miễn phí) không chừa chỗ cho chúng ở MỌI lượt chat.
# Route của chúng mang cờ `hat_nhan` khi dựng cho một phiên Coding; `_apply_lazy` đọc cờ đó.
CORE_CODING_FNS = frozenset({"javis_edit_file", "javis_search_files"})

# Mô tả nhóm tool nội bộ cho thực đơn lazy. Builtin/plugin không có connector trong
# mcp_catalog nên không tự có mô tả; thiếu dòng này thì model chỉ thấy "javis (javis, N tool)".
_LOCAL_GROUP_DESC = {
    # Cut at 70 characters in the menu. Names what the prompt promises (Kanban work, reminders, team chats) so a
    # model looking for javis_team knows it sits here and searches, instead of saying it has too many tools.
    "javis": "việc nền, lịch nhắc, nhóm chat, trợ lý, skill của brain, tiện ích",
    "plugin": "tool do plugin cài thêm",
}


def _lazy_config():
    """(mode, threshold, top_k) từ settings mcp.*. mode: 'auto' | True | False.
    Đọc lỗi → mặc định an toàn ('auto', 40, 8)."""
    try:
        m = config.read_settings().get("mcp") or {}
    except Exception:
        m = {}

    def _int(v, d):
        try:
            return max(1, int(v))
        except (TypeError, ValueError):
            return d

    return m.get("lazy_tools", "auto"), _int(m.get("lazy_threshold"), 40), min(50, _int(m.get("lazy_top_k"), 8))


def _lazy_char_budget():
    """Trần ký tự schema tool được phép hiện thẳng, trước khi bắt buộc bật lazy.

    Vì sao cần thêm ngưỡng THEO KÍCH THƯỚC bên cạnh ngưỡng theo SỐ LƯỢNG: đếm tool không
    nói lên chi phí. Một tool duy nhất có thể rất đắt (javis_use_skill nhúng cả danh sách
    skill, phình theo số skill người dùng cài), trong khi mười tool schema gọn lại rẻ. Đếm
    số lượng để quyết định là đo nhầm đại lượng, và đó là lý do máy có 26 tool nặng 17k ký
    tự vẫn nằm dưới ngưỡng 40 nên lazy chưa từng kích hoạt lần nào.

    Mặc định 6000 ký tự (~1.7k token): đủ chỗ cho một bộ tool vừa phải mà vẫn còn xa hạn
    mức của model bị siết nhất."""
    try:
        m = config.read_settings().get("mcp") or {}
        v = int(m.get("lazy_char_budget", 6000))
        return max(500, v)
    except (TypeError, ValueError, AttributeError):
        return 6000


def _pool_chars(pool) -> int:
    """Số ký tự schema pool sẽ chiếm nếu phơi thẳng. Đây là đại lượng thật sự tốn tiền."""
    try:
        return sum(len(json.dumps(t, ensure_ascii=False)) for t in pool)
    except (TypeError, ValueError):
        return 0


def _lazy_on(pool_n, pool_chars=0):
    """Có bật chế độ lazy cho lần discover này không.

    'auto' bật khi ĐÔNG tool (pool_n > threshold) HOẶC khi schema NẶNG
    (pool_chars > trần ký tự). Hai điều kiện độc lập vì chúng bắt hai kiểu phình khác nhau:
    nhiều connector nhỏ, và ít tool nhưng mô tả phình theo số skill/plugin.
    pool_chars=0 (mặc định) thì chỉ xét số lượng - giữ nguyên hành vi cho caller cũ."""
    mode, thr, _ = _lazy_config()
    s = str(mode).strip().lower()
    if mode is True or s in ("true", "on", "1", "always"):
        return True
    if mode is False or s in ("false", "off", "0", "never"):
        return False
    return pool_n > thr or pool_chars > _lazy_char_budget()


def _connector_menu(pool, ambient=None):
    """Thực đơn MỎNG các nguồn đang đấu (namespace + tên + số tool + mô tả 1 dòng) để model
    biết CÓ GÌ mà với tới. Đây là phần LUÔN bật (rẻ, vài trăm token) thay cho cả rừng schema.
    ambient: connector tài khoản Claude (gọi native mcp__*, không qua run) - nêu để model khỏi
    tưởng chỉ có nguồn của hub."""
    seen = {}
    for t in pool:
        ns = t.get("namespace") or t.get("server") or "?"
        if ns not in seen:
            con = mcp_catalog.get(t.get("connector_id")) or {}
            desc = (con.get("description") or con.get("name") or "").strip()
            # Plugin không có connector trong catalog nên tự mang theo mô tả của manifest
            # (`group_desc`, do plugins_host gắn). Không đọc nó thì mọi plugin hiện trơ là
            # "<slug> (<tên>, N tool)" và model vẫn phải đoán bên trong có gì.
            if not desc:
                desc = str(t.get("group_desc") or "").strip()
            if not desc and ns in _LOCAL_GROUP_DESC:
                # Nhóm nội bộ (builtin/plugin) không có connector trong catalog nên trước đây
                # hiện trơ là "javis (javis, N tool)" - model không đoán được skill nằm trong
                # đó mà tìm. Nêu rõ có gì thì nó mới biết đường gọi search.
                desc = _LOCAL_GROUP_DESC[ns]
            seen[ns] = {"label": t.get("label") or con.get("name") or ns,
                        "desc": desc, "n": 0}
        seen[ns]["n"] += 1
    parts = []
    gw_apps = _gateway_apps(pool)
    for ns, v in seen.items():
        d = (": " + v["desc"][:70]) if v["desc"] else ""
        apps = gw_apps.get(ns)
        if apps:
            # A gateway's few meta tools say nothing of the hundreds behind them: name the apps the account has
            # connected, so the model knows "gmail" is reachable before it searches at all.
            d += " [cổng tới app đã nối: " + ", ".join(apps[:15]) + "]"
        parts.append(f"{ns} ({v['label']}, {v['n']} tool){d}")
    for s in (ambient or []):
        parts.append(f"{_amb_tools(s)} ({s['name']}, {_amb_where(s)} - "
                     "tool native, gọi thẳng)")
    return "; ".join(parts)


def _gateway_apps(pool):
    """namespace -> apps the account has connected behind a gateway source (Composio...), from the gateway's own
    search tool description. Sources that are not gateways are absent."""
    by_ns = {}
    for t in pool:
        by_ns.setdefault(t.get("namespace") or t.get("server") or "?", []).append(t)
    out = {}
    for ns, tools in by_ns.items():
        try:
            gw = tool_finder.gateway_info(tools)
        except Exception:
            gw = None
        if gw and gw["connected"]:
            out[ns] = gw["connected"]
    return out


def _gateway_guide(via, pool):
    """How to reach a tool hidden behind a gateway, one entry per gateway the request reaches. The catalog's
    `gateway` block names the executor and the arguments of the search; without one the search tool's schema,
    already in the hits, is the guide."""
    out = []
    for v in via:
        t = v["tool"]
        con = mcp_catalog.get(t.get("connector_id")) or {}
        g = con.get("gateway") or {}
        ns = v["ns"]
        pre = str(t.get("fn") or "")[: -len(str(t.get("name") or ""))] if t.get("name") else ""
        apps = ", ".join(v["apps"])
        item = {"cong": str(t.get("label") or ns), "ung_dung": v["apps"],
                "tim_tool_an": t.get("fn")}
        if v["connected"]:
            item["da_noi"] = v["connected"]
        steps = [f"Tool của {apps} KHÔNG nằm trong danh sách Javis: chúng ẩn sau cổng {item['cong']}. "
                 f"Bước 1: {_LAZY_RUN}(name='{t.get('fn')}', args="
                 + json.dumps(g.get("search_args") or {"query": "<việc cần làm>"}, ensure_ascii=False) + ")."]
        if g.get("execute_tool"):
            steps.append(f"Bước 2: chạy tool tìm được bằng {_LAZY_RUN}(name='{pre}{g['execute_tool']}', "
                         "args=...) đúng theo schema nó trả về.")
        if g.get("note"):
            steps.append(str(g["note"]))
        if not v["named"]:
            steps.append("Chỉ là gợi ý: người dùng chưa nêu tên app. Nếu một tool ở trên đã làm đúng việc thì "
                         "dùng nó.")
        item["cach_goi"] = " ".join(steps)
        out.append(item)
    return out


def _source_descs(pool):
    """namespace -> one-line description of the source (catalog, plugin manifest or local group), the same
    words the connector menu shows. tool_finder reads them to send "doanh thu" to a POS whose tools only
    speak English."""
    out = {}
    for t in pool:
        ns = t.get("namespace") or t.get("server") or "?"
        if ns in out:
            continue
        con = mcp_catalog.get(t.get("connector_id")) or {}
        out[ns] = (str(con.get("description") or "").strip() or str(t.get("group_desc") or "").strip()
                   or _LOCAL_GROUP_DESC.get(ns, ""))
    return out


def _rank_tools(pool, query, top_k, index=None):
    """Tools of `pool` that match `query`, best first, at most top_k; [] for an empty query or no match.

    2026-11-19: ranking moved to tool_finder (concepts in Vietnamese and English, BM25, named sources,
    spelling). The word count it replaces found the right tool for 20 of 55 everyday requests on a real
    brain; see tool_finder's docstring for why."""
    idx = index or tool_finder.Index(pool, _source_descs(pool))
    res = idx.search(query)
    if res["browse"]:
        return []
    return [t for t, _s in res["hits"][:top_k]]


def _hidden_hint(hidden, only_ns=None):
    """Câu nhắc về tool bị mức quyền ẩn. "" khi không có gì bị ẩn.
    only_ns: chỉ kể các nguồn trong tập namespace này (dùng khi search ĐÃ trúng nguồn nào đó -
    lọc theo từ khoá tiếng Việt vô nghĩa vì tên tool là tiếng Anh); None = kể hết.
    Đây là mảnh thông tin cứu model khỏi kết luận sai "nguồn này không tạo được": tool có thật,
    chỉ là mức quyền của kết nối đang che nó."""
    if not hidden:
        return ""
    parts = []
    for h in hidden.values():
        names = sorted(h.get("tools") or [])
        if not names or (only_ns is not None and h.get("ns") not in only_ns):
            continue
        parts.append(f"{h.get('ns') or '?'} (mức {h.get('perm')}): " + ", ".join(names[:8]))
    if not parts:
        return ""
    return ("Đang bị mức quyền của kết nối ẩn khỏi danh sách - " + "; ".join(parts)
            + ". Các tool này CÓ THẬT: bảo user nâng mức quyền ở trang Ứng dụng rồi làm lại, "
              "ĐỪNG kết luận là nguồn không làm được hay kết nối hỏng.")


# Kết quả tìm tool (chế độ lazy): mấy kết quả đầu giữ mô tả đầy đủ, còn lại cắt gọn.
_SO_KQ_DAY_DU = 3
_MO_TA_DAY_DU = 4000
_MO_TA_GON = 400
# Skills a tool search also returns (2026-11-27), each with its whole description, after the tools.
_SEARCH_SKILLS = 3


def _skills_payload(hits) -> dict:
    """The skills part of a tool search answer: instructions to load, not tools to run."""
    return {"skills": [{"name": h["slug"], "group": h.get("group") or "", "description": h.get("description") or ""}
                       for h in hits],
            "skills_note": ("Skills are instructions, not tools: load one with javis_use_skill(name=<name>) "
                            f"(through {_LAZY_RUN} when javis_use_skill is not among your tools) and follow it, "
                            "only if it fits the request.")}


# Whole answer of one tool search, in characters. Hits are listed in full (description + schema) while they fit;
# the rest are named with one line each, and a search by exact name returns the schema of any of them. The best
# hit is always given in full, whatever its size.
_SEARCH_BUDGET_CHARS = 6000
_MO_TA_TEN = 160
# After the top_k hits with arguments, this many more are named with one line each: cheap (about 250
# characters each) and they turn "not in the list" into "one more search by exact name".
_THEM_GON = 8
# One line per tool when a search only names a source and gets the source's whole list.
_MO_TA_LIET_KE = 90


def _tool_chars(t) -> int:
    """Characters one tool costs when it is shown directly: its name, description and schema."""
    try:
        return (len(str(t.get("fn") or "")) + len(str(t.get("description") or ""))
                + len(json.dumps(t.get("schema") or {}, ensure_ascii=False)))
    except (TypeError, ValueError):
        return 0


def _counted(call, pins_key, fn, size):
    """A pinned tool's call, counted: it keeps its place only while it is really called (tool_pins)."""
    async def _call(args):
        tool_pins.note_run(pins_key, fn, size, direct=True)
        return await call(args)
    return _call


def _lazy_tools_and_route(visible_tools, visible_route, pool, full_route, top_k, ambient=None,
                          hidden=None, pins_key="", scope=""):
    """Dựng (tools_spec, route) chế độ lazy: builtins/plugin hiện trực tiếp + 2 meta-tool.
    _search đóng gói `pool` (full tools_spec để xếp hạng); _run đóng gói `full_route` (dispatch
    qua call_route → giữ nguyên _guard quyền/audit/rate-limit).
    ambient: connector tài khoản Claude - _search chỉ model sang tool native mcp__* khi khớp
    (chúng KHÔNG nằm trong pool nên _run không gọi được; phải gọi thẳng)."""
    ambient = ambient or []
    menu = _connector_menu(pool, ambient)
    by_fn = {t.get("fn"): t for t in pool} if pins_key else {}

    index_box = []

    def _index():
        # Built on the first search of this tool list, not when the list is built: most turns never search.
        if not index_box:
            index_box.append(tool_finder.Index(pool, _source_descs(pool)))
        return index_box[0]

    def _src(t):
        return str(t.get("label") or t.get("namespace") or "")

    def _also(group):
        # The same tool in other accounts of the same kind (three POS shops, three Zalo accounts): named once
        # under the first, so the list has room for the second and third tool the request needs.
        return [{"name": t.get("fn"), "source": _src(t)} for t in group[1:]]

    async def _search(args):
        q = (args or {}).get("query") or ""
        if pins_key:
            tool_pins.note_search(pins_key)
        res = _index().search(q)
        amb = _match_ambient(ambient, q)
        hits = res["hits"]
        via = res.get("via") or []
        # 2026-11-27: skills answer the same search, each by its WHOLE description (skill_finder). A skill used to
        # be found here only through javis_use_skill's own description, a list cut at 150 characters a skill.
        skill_hits = []
        if scope and "javis_use_skill" in full_route and str(q).strip():
            # The suggestion bar, not the looser one of an explicit skill search: this search is usually for a tool.
            skill_hits = await asyncio.to_thread(skill_finder.search, scope, str(q), _SEARCH_SKILLS, "",
                                                 skill_finder.SUGGEST_MIN_UNITS)
        if not hits and not amb and not via and skill_hits:
            return json.dumps(_skills_payload(skill_hits), ensure_ascii=False)
        if not hits and not amb and not via:
            hint = _hidden_hint(hidden)
            return ("Không thấy tool khớp. Nguồn đang đấu: " + (menu or "(chưa có nguồn nào)")
                    + f". Gọi lại {_LAZY_SEARCH} với TÊN NGUỒN (liệt kê mọi tool của nguồn đó) hoặc mô tả việc "
                      "bằng từ khác, tiếng Việt hay tiếng Anh đều được."
                    + (" " + hint if hint else ""))
        payload = {}
        if via:
            # Before the hits: when the app lives behind a gateway, this is the answer, not the hits below it.
            payload["qua_cong"] = _gateway_guide(via, pool)
        hint = _hidden_hint(hidden, {t.get("namespace") for t, _s in hits})
        if hint:
            payload["luu_y_quyen"] = hint
        if res["browse"]:
            # The request named a source and nothing to do with it: list what that source has, by name, so
            # the next search (or the run) can ask for the exact one.
            labels = sorted({_src(t) for t, _s in hits})
            listing, used = [], 0
            for group in tool_finder.group_hits(hits):
                t = group[0]
                d = " ".join(str(t.get("description") or "").split())
                item = {"name": t.get("fn"), "description": d[:_MO_TA_LIET_KE]}
                if len(group) > 1:
                    item["same_tool_in"] = _also(group)
                size = len(json.dumps(item, ensure_ascii=False))
                if used + size > _SEARCH_BUDGET_CHARS:
                    item = {"name": t.get("fn")}
                    size = len(t.get("fn") or "") + 12
                    if used + size > _SEARCH_BUDGET_CHARS + 1500:
                        break
                listing.append(item)
                used += size
            payload["source_tools"] = listing
            payload["source_note"] = (f"Mọi tool của {', '.join(labels)} ({len(listing)}/{len(hits)} nhóm). Gọi "
                                      f"{_LAZY_SEARCH} với đúng tên một tool để lấy tham số của nó.")
        elif hits:
            # Mô tả ĐẦY ĐỦ cho vài kết quả đầu, gọn cho phần còn lại. Cắt đồng loạt 400 ký tự
            # từng nuốt mất thông tin sống còn: mô tả COMPOSIO_SEARCH_TOOLS ghi "User has
            # manually connected the apps: gmail, googlecalendar..." ở quãng ký tự 1000, nên
            # model không bao giờ biết người dùng đã nối những app nào (vụ 24/09).
            full, brief, used = [], [], 0
            groups = tool_finder.group_hits(hits)
            for i, group in enumerate(groups[:top_k + _THEM_GON]):
                t = group[0]
                item = {"name": t.get("fn"), "source": _src(t),
                        "description": (t.get("description") or "")[
                            :(_MO_TA_DAY_DU if i < _SO_KQ_DAY_DU else _MO_TA_GON)],
                        "schema": t.get("schema") or {"type": "object", "properties": {}}}
                if len(group) > 1:
                    item["same_tool_in"] = _also(group)
                size = len(json.dumps(item, ensure_ascii=False))
                if full and (brief or i >= top_k or used + size > _SEARCH_BUDGET_CHARS):
                    b = {"name": t.get("fn"), "source": _src(t),
                         "description": " ".join(str(t.get("description") or "").split())[:_MO_TA_TEN]}
                    if len(group) > 1:
                        b["same_tool_in"] = _also(group)
                    brief.append(b)
                    continue
                full.append(item)
                used += size
            payload["tools"] = full
            if brief:
                payload["more_tools"] = brief
                payload["more_tools_note"] = (f"Also match, listed without their arguments. Call {_LAZY_SEARCH} "
                                              "with the exact name to get the schema of one.")
            rest = tool_finder.group_hits(res.get("rest") or [])
            shown = {g[0].get("fn") for g in groups[:len(full) + len(brief)]}
            rest = [g for g in rest if g[0].get("fn") not in shown]
            if rest:
                # The request named a small source: the rest of it, one short line each, so a tool the words
                # missed is still one exact-name search away.
                payload["rest_of_source"] = [
                    {"name": g[0].get("fn"),
                     "description": " ".join(str(g[0].get("description") or "").split())[:_MO_TA_LIET_KE]}
                    for g in rest]
            if res["other"]:
                payload["other_sources"] = [
                    {"name": t.get("fn"), "source": _src(t),
                     "description": " ".join(str(t.get("description") or "").split())[:_MO_TA_TEN]}
                    for t, _s in res["other"]]
            if any(len(g) > 1 for g in groups[:len(full) + len(brief)]):
                payload["tai_khoan"] = ("Tool có same_tool_in tồn tại ở nhiều tài khoản/nguồn cùng loại. Chọn "
                                        "đúng tài khoản người dùng nói tới; chưa rõ thì hỏi lại, đừng đoán.")
            payload["goi_the_nao"] = (f"Gọi tool bằng {_LAZY_RUN}(name=<name>, args={{...}}). "
                                     "Nếu cổng làm mất khoá trong args, dùng args_json là chuỗi JSON object thay args.")
        for src, (_where, key, missing) in _AMB_SOURCES.items():
            # The engine's own connectors (Claude account, or the CLI's own config): their native tools are already
            # in the engine's tool list, called straight, never through the hub.
            group = [s for s in amb if (s.get("source") or "claude") == src]
            if group:
                payload[key] = [
                    {"connector": s["name"],
                     "goi_the_nao": f"Tool native {_amb_tools(s)} đã có sẵn - GỌI THẲNG "
                                    f"(KHÔNG qua {_LAZY_RUN}). Không thấy trong danh sách tool thì nguồn này "
                                    + missing}
                    for s in group]
        if skill_hits:
            payload.update(_skills_payload(skill_hits))
        return json.dumps(payload, ensure_ascii=False)

    async def _run(args):
        name = str((args or {}).get("name") or "").strip()
        targs = (args or {}).get("args")
        encoded_args = (args or {}).get("args_json")
        if encoded_args is not None:
            if not isinstance(encoded_args, str):
                return "ERROR: args_json must be a JSON object encoded as a string."
            if targs not in (None, {}):
                return "ERROR: use either args or args_json, not both."
            targs = encoded_args
        if isinstance(targs, str):          # vài model gói args thành chuỗi JSON
            try:
                targs = json.loads(targs)
            except (ValueError, TypeError):
                return "ERROR: invalid JSON arguments; pass an object or args_json containing a JSON object."
        if not isinstance(targs, dict):
            if targs is not None:
                return "ERROR: tool arguments must be a JSON object."
            targs = {}
        if not name:
            return f"ERROR: thiếu 'name'. Dùng {_LAZY_SEARCH} để tìm tên tool trước."
        if name in (_LAZY_SEARCH, _LAZY_RUN):
            return f"ERROR: '{name}' là meta-tool, không gọi qua {_LAZY_RUN}."
        if name not in full_route:
            # A name without its source prefix ("zalo_get_history") or with a typo used to end here with
            # "search again". When exactly one tool of this list carries that name, it is the one meant;
            # otherwise name the candidates so the next call is the right one, not another search.
            listed = {t.get("fn") for t in pool} | set(visible_route)
            near = [f for f in tool_finder.suggest_names(name, [f for f in full_route if f in listed or not pool])
                    if f not in (_LAZY_SEARCH, _LAZY_RUN)]
            # Only auto-match a bare name without a namespace prefix; an explicit "ns__tool" must never
            # silently dispatch to another account or connector.
            same_tail = ([] if "__" in name else
                         [f for f in near if f.lower().split("__")[-1] == name.lower().split("__")[-1]])
            if len(same_tail) == 1:
                name = same_tail[0]
            else:
                if near:
                    src = {t.get("fn"): str(t.get("label") or t.get("namespace") or "") for t in pool}
                    opts = "; ".join(f"{f}" + (f" ({src[f]})" if src.get(f) else "") for f in near)
                    return (f"ERROR: không có tool '{name}'. Gần nhất: {opts}. Gọi lại {_LAZY_RUN} với đúng một "
                            "tên ở trên (chọn đúng tài khoản người dùng nói tới).")
                return (f"ERROR: không có tool '{name}'. Dùng {_LAZY_SEARCH} để lấy đúng tên "
                        "(phải khớp y hệt kết quả tìm).")
        if name in by_fn:
            # One call that needed a search round first: the count that earns a tool its pin (tool_pins).
            tool_pins.note_run(pins_key, name, _tool_chars(by_fn[name]))
        view = (args or {}).get("result_view")
        if not view:
            return await mcp_client.call_route(full_route, name, targs)
        # An explicit view is cut from the WHOLE result, so the inner call runs unshaped; what the view leaves is
        # then shaped like any other result. Same permission/audit/plugin route, executed only once.
        from tool_result_view import project_result
        audience = tool_result_shaper.audience()
        with tool_result_shaper.raw_results():
            result = await mcp_client.call_route(full_route, name, targs)
        projected = project_result(result, view, tool_name=name)
        if projected is result and isinstance(result, str):
            # Some servers print a status line before the JSON ("HTTP 200 OK\n---\n{...}"): the view then found
            # no JSON to cut. Take the view from the JSON part.
            parsed = tool_result_shaper.parse_document(result)
            if parsed is not None and parsed.prefix.strip() and not parsed.multi:
                body = json.dumps(parsed.data, ensure_ascii=False)
                cut = project_result(body, view, tool_name=name)
                if cut is not body:
                    projected = cut
        result = projected
        if audience != "model":
            return result
        with tool_result_shaper.for_model():
            return await asyncio.to_thread(_shape_view, result, name, scope)

    tools = list(visible_tools)
    route = dict(visible_route)
    tools.append({"fn": _LAZY_SEARCH, "server": "javis", "name": _LAZY_SEARCH,
                  "description": ("TÌM tool MCP theo NHU CẦU rồi mới nạp (tiết kiệm token: tool chỉ vào "
                                  "ngữ cảnh khi cần). query = mô tả việc cần làm hoặc tên nguồn. Nguồn "
                                  "đang đấu: " + (menu or "(chưa có nguồn nào)") + f". Kết quả trả tên + "
                                  f"tham số tool để gọi tiếp qua {_LAZY_RUN}; nếu khớp nguồn tài khoản "
                                  "Claude thì trả hướng dẫn gọi thẳng tool native mcp__<tên>__*."
                                  + (SCOUT_HINT.format(run=_LAZY_RUN)
                                     if any(t.get("fn") == scout.TOOL for t in pool) else "")
                                  + (CODE_MODE_HINT.format(run=_LAZY_RUN)
                                     if any(t.get("fn") == code_mode.TOOL for t in pool) else "")),
                  "schema": {"type": "object", "properties": {
                      "query": {"type": "string",
                                "description": "Việc cần làm / nguồn / từ khoá, vd 'doanh thu POS hôm nay'"}},
                      "required": ["query"]}})
    tools.append({"fn": _LAZY_RUN, "server": "javis", "name": _LAZY_RUN,
                  "description": (f"GỌI một tool MCP đã tìm được qua {_LAZY_SEARCH}. name = tên tool (đúng "
                                  "y hệt kết quả tìm), args = tham số (object). Quyền/audit/giới hạn tần "
                                  "suất áp y như gọi trực tiếp. Nếu backend làm mất khoá trong args, "
                                  "dùng args_json là chuỗi JSON đầy đủ, ví dụ {\"op\":\"pending\"}."),
                  "schema": {"type": "object", "properties": {
                      "name": {"type": "string", "description": f"Tên tool lấy từ {_LAZY_SEARCH}"},
                      "args": {"type": "object", "description": "Tham số tool (object)"},
                      "args_json": {"type": "string", "description": "Tham số tool dưới dạng chuỗi JSON object; dùng thay args để giữ nguyên các khoá động, ví dụ {\"op\":\"pending\"}."},
                      "result_view": {"type": "object", "description": "Optional explicit JSON view after execution. Keeps errors and source IDs. Does not cache or replay tools.",
                          "properties": {"pointer": {"type": "string", "description": "JSON pointer, e.g. /data/tasks"},
                              "fields": {"type": "array", "items": {"type": "string"}},
                              "offset": {"type": "integer", "minimum": 0},
                              "limit": {"type": "integer", "minimum": 1, "maximum": 200}},
                          "additionalProperties": False}},
                      "required": ["name"]}})
    route[_LAZY_SEARCH] = {"call": _search}
    route[_LAZY_RUN] = {"call": _run}
    return tools, route


def _apply_lazy(tools_spec, route, include_ambient=False, hidden=None, force=False, pins_key="", pins=(),
                scope=""):
    """Nếu bật lazy: giấu tool sau meta-tool search/run; không bật → trả nguyên.
    Pool = MỌI tool trừ nhóm hạt nhân CORE_TOOL_FNS - gồm cả builtin và plugin, không riêng
    tool MCP. Xem chú thích ở CORE_TOOL_FNS về lý do không suy pool ra từ 'conn'.
    include_ambient (đường engine Claude): kèm connector tài khoản Claude vào menu/search để
    model biết còn nhóm tool native mcp__* ngoài pool của hub.
    pins_key, pins (tool_pins): the brain's counter and the tools it calls most. A pinned tool is shown directly,
    after the core tools, so the model calls it without a search round; it stays in the pool too, so a search
    still finds it. A pin that this permission level or this pool does not hold is simply not shown."""
    pool = [t for t in tools_spec if t["fn"] not in CORE_TOOL_FNS
            and not (route.get(t["fn"]) or {}).get("hat_nhan")]
    if not force and not _lazy_on(len(pool), _pool_chars(pool)):
        return tools_spec, route
    pool_fns = {t["fn"] for t in pool}
    visible_tools = [t for t in tools_spec if t["fn"] not in pool_fns]
    visible_route = {fn: ent for fn, ent in route.items() if fn not in pool_fns}
    if pins:
        by_fn = {t["fn"]: t for t in pool}
        used = 0
        for fn in pins:
            ent = route.get(fn) or {}
            if fn not in by_fn or not ent.get("call"):
                continue
            # The size bounds hold on EVERY request, not only when the list was chosen: a description can grow
            # afterwards (a tool that lists what the user installed), and the tightest models must still fit.
            size = _tool_chars(by_fn[fn])
            if size > tool_pins.MAX_TOOL_CHARS or used + size > tool_pins.BUDGET_CHARS:
                continue
            used += size
            visible_tools.append(by_fn[fn])
            visible_route[fn] = {**ent, "call": _counted(ent["call"], pins_key, fn, size)}
    _, _, top_k = _lazy_config()
    kind = _ambient_kind(include_ambient)
    ambient = _ambient_for(kind)
    return _lazy_tools_and_route(visible_tools, visible_route, pool, route, top_k, ambient, hidden,
                                 pins_key=pins_key, scope=scope)


# ============================================================
# Discover (cache) - gộp MCP connections + builtin
# ============================================================
def _store_mtime():
    """Mốc thời gian để biết bảng tool có cần dựng lại không.

    Gộp cả kho GÓI và sổ ĐÃ GỠ, không chỉ file kết nối: cả hai đều đổi được danh sách connector
    mà không ai đụng tới `mcp_servers.json`. Ba lệnh stat, chạy trên đường nóng nên không đi
    quét sâu - `discover_all` gọi hàm này mỗi lượt chat.

    Đây là đường CHẬM (trong TTL 60 giây sẵn có), dành cho ca thả thư mục vào bằng tay. Đổi qua
    endpoint thì đã gọi thẳng `invalidate_cache()` nên có hiệu lực ngay."""
    return _STORE_MTIME.get()


def _store_mtime_now():
    tong = 0.0
    for f in (mcp_store.STORE, STATE_DIR / "core-off.json", STATE_DIR / "packs"):
        try:
            tong += f.stat().st_mtime
        except OSError:
            pass
    return tong


# 2026-11-13: those three stats ran on the event loop for every tool list a hub request asked for. The loop reads
# the sum from memory (kept.py); `invalidate_cache()` drops it together with the tool lists.
_STORE_MTIME = kept.Value(lambda: _store_mtime_now(), key=lambda: (str(mcp_store.STORE), str(STATE_DIR)),
                          name="hub store mtime")


def _scope_tools(tools, route, allowlist):
    if allowlist is None:
        return tools, route
    selected = {name for name in route
                if name not in ("javis_run_tool", "javis_search_tools")
                and any(fnmatch.fnmatchcase(name, pattern) for pattern in allowlist)}
    return ([tool for tool in tools if tool["fn"] in selected],
            {name: entry for name, entry in route.items() if name in selected})


async def discover_all(mode="full", vault_root=None, include_plugins=True, include_ambient=False,
                       force_refresh=False, force_lazy=False, staging=False, workspace_root=None,
                       coding_ctx_cua_phien=None, for_bot=False, tool_allowlist=None, use_pins=True):
    """(tools_spec, route) for one mode: the shared, cached list (`_discover_all_cached`). See there for the
    arguments."""
    if _hub_account():
        # The turn of an account that is not the owner always gets a customer bot's list, whatever its caller passed:
        # no coding folder (so no terminal and no run_command), no browser, and no writes into plugins/, Javis/ (loops,
        # scripts), .git or .claude (`_ghi_vung_bao_ve`). It reads its own uploads (A2, 2026-12-15): only its part of
        # the chat upload area, `_own_upload`. Read from the turn the server bound, so no header and no caller can
        # widen it.
        for_bot, staging, workspace_root, coding_ctx_cua_phien = True, True, None, None
    return await _discover_all_cached(
        mode, vault_root, include_plugins, include_ambient, force_refresh=force_refresh, force_lazy=force_lazy,
        staging=staging, workspace_root=workspace_root, coding_ctx_cua_phien=coding_ctx_cua_phien, for_bot=for_bot,
        tool_allowlist=tool_allowlist, use_pins=use_pins)


_private_at = (None, False)      # (store mtime, whether a connection was made from a saved key then)


def _any_private(mtime) -> bool:
    """Whether any connection was made from a saved key (key_box.py). Read again only when the store has changed."""
    global _private_at
    if _private_at[0] != mtime:
        _private_at = (mtime, any(c.get("owner_only") for c in mcp_store.list_connections()))
    return _private_at[1]


async def _discover_all_cached(mode="full", vault_root=None, include_plugins=True, include_ambient=False,
                               force_refresh=False, force_lazy=False, staging=False, workspace_root=None,
                               coding_ctx_cua_phien=None, for_bot=False, tool_allowlist=None, use_pins=True, private=None):
    """(tools_spec, route) đầy đủ cho 1 mode. route entries ĐÃ bọc quyền + audit.
    use_pins=False (Javis Gate, 2026-12-13): no pinned tools (tool_pins) in this list, and no call through it is
    counted. Pins follow what the brain itself calls, so they name single accounts (one Zalo account out of three)
    and do not belong in the list a system-wide door gives to an outside AI. Every tool is still reached through the
    tool search, as before.
    include_plugins=False: bỏ nhóm tool plugin - dùng khi engine SDK đã đấu plugin
    IN-PROCESS (header X-Javis-No-Plugins) để model không thấy tool trùng chức năng.
    include_ambient=True (đường engine Claude, header X-Javis-Engine=claude): javis_connections +
    lazy search kèm connector tài khoản Claude (Drive/Gmail...) - chúng là tool native mcp__* của
    engine, KHÔNG qua hub, hub chỉ mách chỗ cho model. Engine API (in-process) để False (không có
    tool native để mà chỉ tới).
    staging=True: cho `javis_read_file` đọc thêm vùng nhận file của khung chat - CHỈ đường chat
    của chủ truyền vào (xem `_safe_read_path`).
    workspace_root: thư mục làm việc của phiên Coding - tool FILE nhận thêm gốc đó (0.64).
        Nhận cả DANH SÁCH: một phiên gắn được nhiều thư mục từ 0.63.9.
    Nằm TRONG khoá cache vì hai phiên coding khác repo phải thấy hai danh sách route khác nhau."""
    mode = (mode or "full").strip().lower()
    # A bot at the "read_docs" level (0.80.0) gets its three document tools and NOTHING else: no
    # connection, no builtin, no plugin, no lazy tier. Returned before any of those are discovered so
    # a later change to them cannot leak into this level. See chatbot_doc_tools.
    if mode == chatbot_doc_tools.MODE:
        return _scope_tools(*chatbot_doc_tools.build(vault_root), tool_allowlist)
    # Ngôn ngữ đọc từ CẤU HÌNH, không truyền từ lượt chat: danh sách tool được cache dùng chung
    # cho mọi lượt, nên nó không thể mang ngôn ngữ dò được của riêng một câu. Đổi lại, ngôn ngữ
    # phải nằm TRONG khoá cache - thiếu nó thì đổi ngôn ngữ ở trang Cài đặt xong vẫn nhận danh
    # sách skill của thứ tiếng cũ cho tới khi cache hết hạn, mà lỗi kiểu đó không ai truy ra.
    try:
        import localefmt
        lang = localefmt.ngon_ngu_tra_loi()
    except Exception:
        lang = ""
    # Mức quyền của phiên nằm TRONG khoá: route của `javis_run_command` ôm sẵn ctx của phiên
    # dựng ra nó, nên hai phiên cùng repo mà khác chip quyền dùng chung cache là phiên
    # `suggest` chạy được lệnh bằng quyền của phiên `full`.
    _quyen_ctx = getattr(coding_ctx_cua_phien, "permission_mode", "") or ""
    # 0.256.0: route của nhóm tool coding ôm sổ "đã đọc", mốc khôi phục và terminal của ĐÚNG MỘT
    # phiên (cwd, biến môi trường, tiến trình nền). Hai phiên cùng repo cùng chip mà dùng chung
    # cache là phiên này chạy lệnh trong terminal của phiên kia.
    _sid_ctx = getattr(coding_ctx_cua_phien, "session_id", "") if workspace_root else ""
    # The brain's pinned tools (tool_pins) are part of the list, so they are part of the key: when the pins change
    # (at most once a day) the next turn builds a new list and the old entry ages out. The session id stays LAST,
    # `bo_cache_phien` reads it there.
    # use_pins=False: an empty counter key, so nothing is counted, and None in the pins slot, so this list never
    # shares a cache entry with a brain that simply has no pins yet (that entry's route still counts calls).
    pins_key = tool_pins.key(vault_root, bot=for_bot) if use_pins else ""
    pins = tool_pins.pinned(pins_key) if use_pins else None
    # An account that is not the owner gets its own list: only the connections it was granted, each at its level.
    # The connectors of the owner's Claude account are never part of it.
    who = _hub_account()
    if who:
        include_ambient = False
    key = (mode, str(vault_root or ""), bool(include_plugins), _ambient_kind(include_ambient),
           bool(force_lazy), lang, bool(staging), _ten_goc(workspace_root), _quyen_ctx, bool(for_bot),
           pins, str(_sid_ctx or ""))
    if tool_allowlist is not None:
        tool_allowlist = tuple(sorted(set(tool_allowlist)))
        key = key[:-1] + (tool_allowlist,) + key[-1:]
    if who:
        # The owner's keys stay as they were. A view of the account (account_view.py) may do less than the account, so
        # neither is ever handed the other's list.
        by = identity.viewer_of(who)
        key = key[:-1] + ("account:" + who + ("@" + by if by else ""),) + key[-1:]
    mt = _store_mtime()
    # Connections made from a saved key: in this turn's list or not. A background refresh runs outside the turn it was
    # started in, so it is told (`private`) and does not ask.
    private = key_box.may_connect() if private is None else private
    if private and _any_private(mt):
        key = key[:-1] + ("private",) + key[-1:]
    from improvement_task_skill_scope import current, ScopeUnavailable
    task_scope = current(vault_root or '')
    cache = task_scope._hub_cache if task_scope is not None else _cache
    epoch = _cache_epoch
    ent = cache.get(key)
    if (not force_refresh and ent and time.time() - ent["ts"] < ent.get("ttl", _CACHE_TTL)
            and ent["mtime"] == mt and ent.get('epoch') == epoch):
        if task_scope is not None:
            task_scope.manifests(lang)  # fresh enabled/source checks on a private cache hit
        return ent["tools"], ent["route"]
    if (not force_refresh and ent and task_scope is None and ent["mtime"] == mt and ent.get("epoch") == epoch
            and _stale_servable(ent)):
        if key not in _refreshing:
            _refreshing.add(key)

            async def _refresh():
                try:
                    await _discover_all_cached(mode, vault_root, include_plugins, include_ambient,
                                               force_refresh=True, force_lazy=force_lazy, staging=staging,
                                               workspace_root=workspace_root,
                                               coding_ctx_cua_phien=coding_ctx_cua_phien, for_bot=for_bot,
                                               tool_allowlist=tool_allowlist, use_pins=use_pins, private=private)
                except Exception as e:  # noqa: BLE001 - the next caller simply dials again
                    print(f"[hub] background refresh failed: {type(e).__name__}: {e}", file=sys.stderr)
                finally:
                    _refreshing.discard(key)
            try:
                asyncio.get_running_loop().create_task(_refresh())
            except RuntimeError:
                _refreshing.discard(key)
        return ent["tools"], ent["route"]

    # Phần đồng bộ của lượt dò (giải mã kho kết nối, đọc mọi SKILL.md, nạp plugin) chạy ở
    # LUỒNG PHỤ. Mỗi lượt agy/codex là một tiến trình mới gọi lại hub, nên cache trượt khá
    # thường xuyên, và mỗi lần trượt trên loop là mọi request khác của dashboard phải chờ
    # (chủ repo 23/09: đổi trợ lý giữa lúc Gemini đang chạy thì màn hình đứng yên).
    conns = await asyncio.to_thread(mcp_store.resolved, enabled_only=True)
    # A connection made for some brains is dialled and listed in those only (mcp_store.for_brain, 2026-12-30), and one an
    # account made not on the owner's side (`_not_ours`); the list is cached per brain and account, so it never reaches
    # another one. Shared connections, all of them until then, are untouched.
    conns = await asyncio.to_thread(mcp_store.for_brain, conns, lambda: _vault_brain(vault_root))
    if any(made_by.of(c) is not None for c in conns):
        conns = await asyncio.to_thread(lambda ds: [c for c in ds if not _not_ours(c)], conns)
    bo_qua = set()
    raw_tools, raw_route = await mcp_client.discover_resolved(conns, bo_qua=bo_qua)

    tools_spec, route = [], {}
    hidden = {}          # conn_id -> {"perm", "ns", "tools"} - tool CÓ THẬT nhưng bị quyền lọc
    # 2026-11-21: once the browser has held one of the owner's sign-ins (javis_login op=browser), a customer bot
    # gets no tool of that browser connection at all: whoever drives it browses as the owner.
    import browser_login
    owner_browser = for_bot and browser_login.in_use()
    levels = {}          # conn_id -> the level `who` holds on it ("" = none), asked once per connection
    for t in raw_tools:
        raw = raw_route.get(t["fn"])
        if not raw:
            continue
        if owner_browser and browser_login.is_browser_spec(raw.get("spec")):
            continue
        conn = raw["conn"]
        if conn.get("owner_only") and (for_bot or not private):
            continue             # made from a key of the owner's key box (key_box.py)
        if who:
            if conn["id"] not in levels:
                levels[conn["id"]] = _account_level(who, conn)
            if not levels[conn["id"]]:
                continue     # not granted: for this account the connection is not there, not even as a hidden tool
        connector = mcp_catalog.with_server_read_only(mcp_catalog.get(conn.get("connector_id")),
                                                      {"url": (raw.get("spec") or {}).get("url") or conn.get("url")})
        # A gated Team step (0.207.0) lists like full: an outside action must be callable so the gate can stop it and
        # turn it into an approval request, and run it once approved. The call itself is still capped (`_guard`).
        if made_by.of(conn) is not None:      # whose it is, also for the model that only meets it through the tool search
            t = {**t, "description": f"[Connected by {made_by.name(conn)} for this brain, not by the owner] "
                                     + str(t.get("description") or "")}
        eff = mcp_catalog.effective_perm(conn.get("perm"), "full" if mode == team_gate.HUB_MODE else mode)
        if who:
            eff = mcp_catalog.stricter(eff, levels[conn["id"]])
        # Tool ĐA HÀNH ĐỘNG (schema có tham số arg_rules.param, vd action của Pancake) → coi là
        # "read" lúc LIST để còn liệt kê được; chặn thật lúc call (đã có args). Tool thường →
        # phân loại tĩnh theo tool_meta/heuristic.
        # Tool có `call_rules` → classify(args=None) trả mức NHẸ NHẤT luật cho ra (call_rule_floor):
        # tool gộp chỉ toàn lệnh ghi như GitHub `label_write` thì không hiện ở mức Chỉ đọc.
        rules = (connector or {}).get("arg_rules") or {}
        props = ((t.get("schema") or {}).get("properties") or {})
        theo_lenh = mcp_catalog.call_rule(connector, raw["tool"]) is not None
        multiplexed = bool(rules.get("param") and rules["param"] in props) or theo_lenh
        cls = ("read" if multiplexed and not theo_lenh
               else mcp_catalog.classify(connector, raw["tool"], None, *(("write",) if who else ())))
        # Lọc lúc LIST: readonly ẩn tool ghi/nguy hiểm tĩnh; safe ẩn tool nguy hiểm tĩnh.
        if (eff == "readonly" and cls in ("write", "danger")) or (eff == "safe" and cls == "danger"):
            h = hidden.setdefault(conn["id"], {"perm": eff, "ns": conn.get("namespace"), "tools": []})
            h["tools"].append(raw["tool"])
            continue
        tools_spec.append(t)
        route[t["fn"]] = {
            "call": _guard(raw, t["fn"], mode), "conn": conn, "tool": raw["tool"],
            # Metadata dùng bởi Registry/Resolver shadow; không tham gia dispatch.
            "source_type": "mcp", "source_id": conn.get("id") or conn.get("namespace"),
            "effect": cls,
            "required_mode": "readonly" if cls == "read" else ("safe" if cls == "write" else "full"),
            "multiplexed": multiplexed,
            "health": "healthy",
        }

    b_tools, b_route = await asyncio.to_thread(
        _builtin_tools, mode, vault_root, include_ambient, hidden, lang, staging,
        bo_qua, workspace_root=workspace_root, coding_ctx_cua_phien=coding_ctx_cua_phien, for_bot=for_bot)
    tools_spec += b_tools
    route.update(b_route)
    # javis_query: reads a stored large result back, or computes over a read-only tool's pages, so the data
    # never has to pass through the model. Its two dicts are filled further down, once every route is final.
    # Only a brain with a connected source gets it: without one nothing is ever stored, and a core tool costs
    # its description on every turn.
    query_route, query_specs = {}, {}
    if any(ent.get("conn") for ent in route.values()):
        q_spec, q_entry = tool_result_tools.build(query_route, query_specs, str(vault_root or ""))
        q_entry["full_route"] = query_route      # every route behind the tool search too (job_recipes.replay)
        tools_spec.append(q_spec)
        route[q_spec["fn"]] = q_entry
        # javis_code: a script that chains several reads and returns only what it prints (code_mode.py). Same reach
        # as javis_query (declared reads, through the guarded routes) plus capped writes through a custom API
        # connection with Full access; it runs code the model wrote, so never for a customer bot.
        if code_mode.enabled() and not for_bot:
            c_spec, c_entry = code_mode.build(query_route, str(vault_root or ""), mode)
            tools_spec.append(c_spec)
            route[c_spec["fn"]] = c_entry
    # javis_scout: a read-only run on the background model that returns only its findings (scout.py). Never for a
    # customer bot (it starts a run on the owner's background model), and absent when no runner is configured.
    # Not in OWNER_ONLY_TOOLS on purpose: that set lists tools every owner session HAS, and this one is optional.
    if scout.available() and not for_bot:
        s_spec, s_entry = scout.build(vault_root, mode)
        tools_spec.append(s_spec)
        route[s_spec["fn"]] = s_entry
    # javis_recall (2026-11-27): searches an assistant's long-term memory and documents (agent_recall.py), the layer a
    # large memory relies on now that it is no longer preloaded whole. Read-only; never for a customer bot (it reads
    # the owner's assistants).
    if agent_recall.tool_available() and not for_bot:
        r_spec, r_entry = agent_recall.build(vault_root, mode)
        tools_spec.append(r_spec)
        route[r_spec["fn"]] = r_entry
    # javis_wiki (2026-12-03): searches the brain's wiki/ and sources/ (wiki_recall.py) so a question about the wiki
    # no longer reads wiki/index.md and whole pages. Read-only; never for a customer bot (it reads the owner's brain).
    # Not a core tool: the query-wiki skill names it, and the tool search finds it.
    if vault_root and wiki_recall.tool_available() and not for_bot:
        w_spec, w_entry = wiki_recall.build(vault_root, STATE_DIR)
        tools_spec.append(w_spec)
        route[w_spec["fn"]] = w_entry

    # PLUGIN: tool do plugin đăng ký (bundled + vault) → mọi engine, tôn trọng min_mode.
    # Trùng tên tool đã có (MCP/builtin) → BỎ QUA (không cho plugin shadow tool lõi).
    try:
        import plugins_host
        # An account that is not the owner gets no plugin tool yet: reminders, loops, team jobs and the like do not
        # record who made them, so their later runs would act with the owner's reach. The confined chat of such an
        # account opens the ones that are safe for it (plugins_host also refuses the call itself).
        # C6 (2026-12-20): the customer inbox tools, for an account that holds the inbox of at least one channel account
        # (account_inbox.py). C7 (2026-12-20): the background tools (account_background.TOOLS), for an account whose
        # provider grants background work. The plugins check again at every call.
        account_tools = None
        if include_plugins and who and who != identity.NO_ACCOUNT:
            import account_background
            account_tools = frozenset()
            if await asyncio.to_thread(lambda: bool(account_inbox.levels(who))):
                account_tools |= ACCOUNT_OPEN_TOOLS
            if await asyncio.to_thread(account_background.may_create_any, who):
                account_tools |= account_background.TOOLS
            # 2026-12-22: the workflow runs tool, for an account that may use the workflows of the turn's brain.
            if await asyncio.to_thread(account_agents.workflow_tool_open, who):
                account_tools |= account_agents.TOOLS
        if include_plugins and (not who or account_tools):
            p_tools, p_route = await asyncio.to_thread(plugins_host.plugin_tools, mode, vault_root)
            for t in p_tools:
                fn = t["fn"]
                if account_tools is not None and not (
                        fn in account_tools and p_route[fn].get("source_id") in (
                            f"{account_inbox.PLUGIN_SOURCE}:{account_inbox.PLUGIN_SLUG}"
                            if fn in ACCOUNT_OPEN_TOOLS else None,
                            f"{account_background.PLUGIN_SOURCE}:{account_background.TOOL_PLUGINS[fn]}"
                            if fn in account_background.TOOLS else None,
                            f"{account_agents.PLUGIN_SOURCE}:{account_agents.TOOL_PLUGIN}"
                            if fn in account_agents.TOOLS else None)):
                    continue
                if fn in route:
                    print(f"[hub] plugin tool '{fn}' trùng tool đã có - bỏ qua", file=sys.stderr)
                    continue
                tools_spec.append(t)
                route[fn] = p_route[fn]
                if route[fn].get("effect") == "danger" and route[fn].get("call"):
                    route[fn]["call"] = _outside_plugin_call(fn, route[fn]["call"])
        # HOOK pre/post_tool_call: bọc MỌI tool call (chỉ khi có plugin đăng ký hook → 0 overhead khi không).
        if plugins_host.has_tool_hooks(vault_root):
            for fn in list(route):
                base = route[fn].get("call")
                if base:
                    route[fn]["call"] = plugins_host.wrap_with_hooks(fn, base, mode, vault_root)
    except Exception as e:
        print(f"[hub] plugin host lỗi: {type(e).__name__}: {e}", file=sys.stderr)

    # Owner-only tools leave a bot's list BEFORE the lazy tier, or `javis_run_tool` would still dispatch them. The
    # same goes for an account that is not the owner.
    if for_bot or who:
        hide = hidden_tools(who)
        tools_spec = [t for t in tools_spec if t.get("fn") not in hide]
        for fn in hide:
            route.pop(fn, None)

    # Snapshot ĐẦY ĐỦ trước lazy cho Capability Registry Phase 2. Registry chỉ dùng metadata;
    # model vẫn nhận đúng danh sách sau lazy như trước.
    # Shaping is the outermost layer of every connection tool (see _shaped_call), added after the hooks above.
    for fn, ent in route.items():
        if ent.get("conn") and ent.get("tool") and ent.get("call"):
            ent["call"] = _shaped_call(ent["call"], ent, fn, str(vault_root or ""))
    add_send_receipts(route)
    inventory_tools = list(tools_spec)
    inventory_route = dict(route)
    query_route.update(route)
    query_specs.update({t["fn"]: t for t in tools_spec})

    # LAZY: đông tool MCP thì giấu pool sau meta-tool search/run (giữ full route để dispatch).
    # Đặt SAU builtin+plugin để chúng luôn hiện; cache lưu bản ĐÃ biến đổi (route lazy vẫn dispatch
    # được vì _run đóng gói route đầy đủ). Đổi setting → làm mới theo TTL cache (60s) hoặc invalidate.
    if tool_allowlist is None:
        tools_spec, route = _apply_lazy(tools_spec, route, include_ambient, hidden, force=force_lazy,
                                        scope=str(vault_root or ""), pins_key=pins_key, pins=pins)
    else:
        # Filter BEFORE a lazy dispatcher can capture the full route table. A missing name
        # fails at call_route too, so a forged tools/call cannot bypass the advertised list.
        tools_spec, route = _scope_tools(tools_spec, route, tool_allowlist)
    if task_scope is not None:
        if current(vault_root) is not task_scope or _cache_epoch != epoch:
            raise ScopeUnavailable('task_skill_discovery_changed')
        task_scope.manifests(lang)
    elif _cache_epoch != epoch:
        # invalidate_cache() ran while this dial was out (0.382.0: a background refresh makes that likelier): the
        # list may predate the change, so hand it to this caller only and do not store it.
        return tools_spec, route
    missing = frozenset(str(x) for x in bo_qua)
    prev = cache.get(key)
    streak = 0
    if missing:
        same = bool(prev and prev.get("missing") == missing and prev.get("mtime") == mt and prev.get("epoch") == epoch)
        streak = (int(prev.get("missing_streak") or 0) + 1) if same else 1
    cache[key] = {"tools": tools_spec, "route": route, "ts": time.time(), "mtime": mt, 'epoch': epoch,
                   "ttl": _CACHE_TTL_THIEU if bo_qua else _CACHE_TTL,
                   "missing": missing, "missing_streak": streak,
                   "inventory_tools": inventory_tools, "inventory_route": inventory_route}
    if cache is _cache:
        _prune_cache()
    return tools_spec, route


def _stale_servable(ent) -> bool:
    """May this expired entry be answered now while a refresh runs in the background?

    A complete list: yes, up to _CACHE_STALE_MAX (0.382.0). A partial list: only when the same sources have been
    missing for two dials in a row, and up to _CACHE_STALE_THIEU_MAX (see the constants)."""
    age = time.time() - ent["ts"]
    ttl = ent.get("ttl", _CACHE_TTL)
    if ttl == _CACHE_TTL:
        return age < _CACHE_STALE_MAX
    return int(ent.get("missing_streak") or 0) >= 2 and age < _CACHE_STALE_THIEU_MAX


def _prune_cache() -> int:
    """Keep the module cache at _CACHE_MAX entries: drop what is too old to ever be served, then the oldest."""
    if len(_cache) <= _CACHE_MAX:
        return 0
    now, n = time.time(), 0
    for k in [k for k, e in list(_cache.items()) if now - float(e.get("ts") or 0) >= _CACHE_STALE_MAX]:
        if _cache.pop(k, None) is not None:
            n += 1
    over = len(_cache) - _CACHE_MAX
    if over > 0:
        for k, _e in sorted(list(_cache.items()), key=lambda kv: float(kv[1].get("ts") or 0))[:over]:
            if k not in _refreshing and _cache.pop(k, None) is not None:
                n += 1
    return n


def registry_inventory(mode="full", vault_root=None, include_plugins=True, include_ambient=False,
                       force_lazy=False, staging=False, workspace_root=None, coding_ctx_cua_phien=None):
    """Trả snapshot pre-lazy đã cache; không discover I/O và không lộ ra model."""
    key = ((mode or "full").strip().lower(), str(vault_root or ""),
           bool(include_plugins), _ambient_kind(include_ambient), bool(force_lazy), bool(staging))
    from improvement_task_skill_scope import current
    task_scope = current(vault_root or '')
    if task_scope is not None:
        try:
            import localefmt
            lang = localefmt.ngon_ngu_tra_loi()
        except Exception:
            lang = ''
        task_scope.manifests(lang)
        key = ((mode or 'full').strip().lower(), str(vault_root or ''), bool(include_plugins),
            _ambient_kind(include_ambient), bool(force_lazy), lang, bool(staging), _ten_goc(workspace_root),
            getattr(coding_ctx_cua_phien, 'permission_mode', '') or '', False,
            tool_pins.pinned(tool_pins.key(vault_root)),
            str((getattr(coding_ctx_cua_phien, 'session_id', '') if workspace_root else '') or ''))
        ent = task_scope._hub_cache.get(key) or {}
        if ent.get('epoch') != _cache_epoch:
            ent = {}
    else:
        ent = _cache.get(key) or {}
    return list(ent.get("inventory_tools") or ent.get("tools") or []), dict(
        ent.get("inventory_route") or ent.get("route") or {}
    )


def bo_cache_phien(sid: str) -> int:
    """Bỏ khỏi cache các bộ tool dựng cho MỘT phiên (khoá kết thúc bằng mã phiên). Việc nền chạy bằng
    engine API có terminal (05/11/2026) mỗi lượt một mã phiên, nên không dọn thì một loop 5 phút một
    lần để lại vài trăm bộ tool mỗi ngày trong RAM. Trả số mục đã bỏ."""
    sid = str(sid or "")
    if not sid:
        return 0
    bo = [k for k in list(_cache) if isinstance(k, tuple) and k and k[-1] == sid]
    for k in bo:
        _cache.pop(k, None)
    return len(bo)


def drop_bot_cache() -> int:
    """Forget the tool lists built for customer bots, so the next bot turn builds its list again. Called when the
    browser first takes one of the owner's sign-ins (browser_login.py): a bot must lose that browser now, not when
    the cache ages out. Unlike `invalidate_cache` this closes no session: the browser that was just signed in
    keeps running. The key's tenth field is `for_bot` (see `discover_all`). Returns how many entries went."""
    gone = [k for k in list(_cache) if isinstance(k, tuple) and len(k) > 9 and k[9] is True]
    for k in gone:
        _cache.pop(k, None)
    return len(gone)


def invalidate_cache():
    """Gọi sau khi thêm/sửa/xoá connection - làm mới tool list + đóng session cũ."""
    global _cache_epoch
    _cache_epoch += 1
    _cache.clear()
    _STORE_MTIME.drop()
    _ambient_cache["ts"] = 0.0   # ép nạp lại danh sách connector tài khoản ở lần discover kế
    try:
        keep = _single_socket_unchanged()
        for c in mcp_store.list_connections():
            if c["id"] in keep:
                continue
            # A session still in its first package download is closed as soon as its handshake
            # is over, not now: killing it mid-install leaves a half-installed npx folder that npx
            # reuses forever. One in the middle of a tool call is closed when the call is over:
            # closing kills its process tree, and with it a message half sent (a Zalo connection
            # signed in again while its bot sends). The new credentials or the disabled state
            # apply right after.
            mcp_client.pool.invalidate(c["id"], defer_if_starting=True, defer_if_busy=True)
            import npx_cache
            npx_cache.start_reset(c["id"])    # the connection changed: its failed starts no longer count
    except Exception:
        pass


def _single_socket_unchanged() -> set:
    """Ids of live sessions that `invalidate_cache` leaves running: an account connector holding ONE live socket per
    account (catalog `isolate_home`, i.e. personal Zalo), still enabled, its session started with exactly the spec it
    has now. Signing in a second Zalo account used to restart the first one's javis-zalo two or three times (sign-in,
    status poll, companion pack), and every restart is a fresh Zalo login during which messages are missed. A real
    change still restarts it: a new spec makes `SessionPool._get` replace the session, a disabled connection is not in
    the list, and a re-login closes the session itself (`/connect/relogin`)."""
    keep = set()
    try:
        for r in mcp_store.resolved(enabled_only=True):
            if (r.get("transport") or "") == "stdio" and (r.get("connector") or {}).get("isolate_home") \
                    and mcp_client.pool.holds_spec(mcp_client._conn_spec(r)):
                keep.add(r["id"])
    except Exception as e:      # noqa: BLE001 - unsure means restart, as before
        print(f"[mcp_hub] invalidate_cache keep: {type(e).__name__}: {e}", file=sys.stderr)
        return set()
    return keep


# ============================================================
# HTTP endpoint /hub/mcp (main.py mount) - Streamable HTTP tối giản
# ============================================================
def _rpc_error(mid, code, message):
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


# ============================================================
# Brain (vault) của một lượt gọi hub
# ============================================================
# Sự cố 2026-09-21: hub chỉ biết brain qua header `X-Javis-Vault`, mà chỗ DUY NHẤT ghi header
# đó là khi CHÍNH Javis khởi động tiến trình engine (`codex_vault_override` nhét vào argv `-c`,
# Claude/Antigravity/Grok ghi file cấu hình riêng từng lượt). Profile dùng chung
# `~/.codex/<tên>.config.toml` thì CỐ Ý không mang header, vì nhét vào file dùng chung sẽ race
# khi hai brain chạy đồng thời. Hệ quả không ai lường: mọi phiên Codex NGƯỜI DÙNG tự mở đều tới
# hub với vault rỗng, và `javis_task`/`javis_schedule`/`javis_workflow` fail-closed với câu
# "chưa biết đang làm việc trên brain nào" - đúng, nhưng vô phương chẩn đoán từ phía client.
#
# Luật fail-closed sinh ra để chặn một chuyện CỤ THỂ: chạy nhầm sang brain của người khác. Nó
# không đòi phải câm. Nên chỗ này suy ra brain đang mở, và đổi lại thì NÓI RA: mọi kết quả tool
# đi theo đường suy-ra đều kèm một dòng ghi rõ đang chạy brain nào. Chạy nhầm brain mà người
# dùng nhìn thấy ngay ở câu trả lời thì không còn là chạy nhầm im lặng nữa.
_BRAIN_CACHE = {"ts": 0.0, "root": "", "nguon": ""}
_BRAIN_TTL = 10.0     # đủ ngắn để đổi brain ở dashboard có hiệu lực gần như tức thì


def _brains_dir() -> Path:
    """Thư mục CHA chứa mọi brain (mỗi folder con = 1 brain).

    Suy y hệt `main.BRAINS_DIR` nhưng KHÔNG import main: main import mcp_hub, nên chiều ngược
    lại là vòng tròn. Đọc env ở MỖI lần gọi (không cache vào hằng số module) để test đổi
    BRAINS_DIR giữa chừng vẫn đúng.
    """
    return Path(os.getenv("BRAINS_DIR", str(Path(__file__).parent.parent / "brains")))


def _brain_duy_nhat() -> str:
    """Đường dẫn brain DUY NHẤT trên máy, hoặc "" nếu có 0 hay nhiều hơn 1.

    Đây là ca không thể nhầm: không có brain nào khác để mà nhầm sang. Dùng cho máy vừa cài,
    chưa chat lượt nào nên chưa suy được brain đang mở."""
    try:
        ds = [d for d in sorted(_brains_dir().iterdir())
              if d.is_dir() and not d.name.startswith(".")]
    except OSError:
        return ""
    if len(ds) != 1:
        return ""
    try:
        return str(ds[0].resolve())
    except OSError:
        return str(ds[0])


def _brain_tu_phien(ung) -> str:
    """Đường dẫn tuyệt đối của brain ghi trong cột `sessions.brain`, hoặc "" nếu không dám tin.

    Cột đó KHÔNG luôn là đường dẫn: phiên tạo trước 0.43.1, hay phiên mà dashboard tạo sớm qua
    /sessions/{id}/model|project, giữ nguyên tên gọi tắt "brain" của brain mặc định (app.js::
    currentBrainPath). Kiểm nó như đường dẫn thô thì "brain" không resolve được (#610), còn một
    giá trị TƯƠNG ĐỐI như "." resolve theo cwd của tiến trình thành /app hay gốc repo - một thư
    mục có thật nhưng không phải brain nào cả, tức đúng kiểu chạy nhầm brain mà luật fail-closed
    sinh ra để chặn. Nên: "brain" -> brain mặc định (cùng quy ước `main._brain_root`), đường dẫn
    TUYỆT ĐỐI có thật -> chính nó, mọi thứ khác -> "" để rơi về các nấc suy luận sau.
    """
    raw = str(ung or "").strip()
    if not raw:
        return ""
    if raw == "brain":
        p = default_brain.path(_brains_dir())   # the default brain the owner chose, `Brain Default` until then
    else:
        p = Path(raw).expanduser()
        if not p.is_absolute():
            return ""
    try:
        return str(p.resolve()) if p.is_dir() else ""
    except OSError:
        return ""


def quen_brain_dang_mo() -> None:
    """Xoá cache brain đang mở. Gọi sau khi đổi brain nếu cần hiệu lực ngay (test dùng)."""
    _BRAIN_CACHE.update({"ts": 0.0, "root": "", "nguon": ""})


def _brain_dang_mo() -> tuple:
    """(đường_dẫn, nguồn) brain suy ra được. ("", "") nghĩa là không suy được."""
    now = time.time()
    if now - _BRAIN_CACHE["ts"] < _BRAIN_TTL:
        return _BRAIN_CACHE["root"], _BRAIN_CACHE["nguon"]
    root, nguon = "", ""
    try:
        import sessions
        ung = _brain_tu_phien(sessions.get_store().brain_gan_nhat())
        if ung:
            root, nguon = ung, "phien"
    except Exception as e:
        print(f"[hub brain] {type(e).__name__}: {e}", file=sys.stderr)
    if not root:
        mot = _brain_duy_nhat()
        if mot:
            root, nguon = mot, "duy-nhat"
    _BRAIN_CACHE.update({"ts": now, "root": root, "nguon": nguon})
    return root, nguon


def last_used_brain() -> str:
    """The brain a call without a header falls back to (the brain of the chat touched last, or the only brain), "" when
    none can be told. Javis Gate's `javis_brains` marks it as `last_used` (#1726)."""
    return _brain_dang_mo()[0] or ""


# resolve_vault's source when the header named a folder the turn's account may not use as a brain.
REFUSED = "refused"


def _header_forms(raw) -> list:
    """The ways a X-Javis-Vault value is read, as written first: an ASCII path, its percent-encoded form (Codex sends a
    brain name with accents that way, `encode_vault_header`), and raw UTF-8 that Starlette decoded as latin-1."""
    forms = [raw, unquote(raw)]
    try:
        forms.append(raw.encode("latin-1").decode("utf-8"))
    except Exception:  # noqa: BLE001
        pass
    return list(dict.fromkeys(forms))


def _account_vault(raw, who):
    """resolve_vault for a hub call made for an account that is not the owner (D10, 2026-12-17): the brain its turn was
    stamped with, the one its chat or channel checked against the account's grants, and nothing else. A header naming
    another brain, even one of the brain list, is refused, and a call with no header never falls back to the brain the
    owner had open last. The grant is asked again by the turn's brain name at every call, so a brain taken away stops
    at once. A turn stamped with nobody, or with no brain, gets none."""
    turn = turn_context.current() or {}
    stamped = str(turn.get("brain") or "").strip()
    folder = None
    if who != identity.NO_ACCOUNT and stamped:
        try:
            written = Path(stamped).expanduser()
            here = written.resolve()
            if here.is_dir() and brain_scope.usable(written, _brains_dir(), who):
                folder = here
        except Exception:  # noqa: BLE001 - when in doubt, another account gets no folder
            folder = None
    # A turn stamped without the brain's name (a Kanban job) is asked about by the list's name for its folder; a
    # folder with no single name in the list gets no grant, so it stays closed (review of D10).
    name = str(turn.get("brain_name") or "") or (brain_scope.name(folder, _brains_dir()) if folder is not None else "")
    if folder is not None and not (name and access.brain_allowed(who, name)):
        folder = None
    if raw:
        same = False
        for form in _header_forms(raw):
            try:
                written = Path(form).expanduser()
                here = written.resolve()
            except Exception:  # noqa: BLE001
                continue
            if not here.is_dir():
                continue
            same = folder is not None and here == folder
            # brain_scope.py: a folder outside the brain list named in a header is recorded, as for the owner.
            outside = brain_scope.note(written, _brains_dir(), ("" if same else "refused:") + "hub:vault-header",
                                       identity.turn_user(turn))
            if not same and not outside:
                # Another brain of the list: not a brain_scope record, but an account trying a brain that is not its
                # own leaves a line in the server log.
                print(f"[hub] account {who} named brain {here.name} in the vault header; refused", file=sys.stderr)
            break
        if not same:
            folder = None
    if folder is None:
        return None, REFUSED, raw
    return str(folder), "header", ""


def resolve_vault(raw_vault):
    """(vault_root, nguồn, header_hỏng) cho một lượt gọi hub.

    nguồn: "header" (client gửi đúng) | "phien" (brain đang mở) | "duy-nhat" (máy chỉ có một
    brain) | "" (chịu, không suy được). `header_hỏng` khác rỗng nghĩa là client CÓ gửi header
    nhưng nó không trỏ tới thư mục có thật - phải nói ra, vì im lặng bỏ qua một header sai
    chính là kiểu hỏng khó truy nhất (client tin là mình đã gửi rồi).
    """
    raw = (raw_vault or "").strip()
    header_hong = ""
    # brain_scope.py: the turn of another account than the owner uses only a brain of the list, named in the header
    # or not. D10: and only the very brain its turn was stamped with (`_account_vault`).
    who = _hub_account()
    if who:
        return _account_vault(raw, who)
    refused = False
    if raw:
        # Ba cách đọc, nguyên văn trước: đường dẫn ASCII như cũ; dạng mã hoá phần trăm (Codex
        # gửi brain tên có dấu như vậy, xem `encode_vault_header`); và UTF-8 thô mà Starlette đã giải
        # thành latin-1, trường hợp một client khác gửi thẳng byte UTF-8 trong header.
        ung = [raw, unquote(raw)]
        try:
            ung.append(raw.encode("latin-1").decode("utf-8"))
        except Exception:
            pass
        for thu in dict.fromkeys(ung):
            try:
                p = Path(thu).expanduser().resolve()
                if p.is_dir() and not vault_header_refused(p):
                    # brain_scope.py: a folder outside the brain list is recorded, and refused to anyone but the
                    # owner. The folder as written, so a brain of the list that is a link to another drive stays listed.
                    written = Path(thu).expanduser()
                    brain_scope.note(written, _brains_dir(), ("refused:" if who else "") + "hub:vault-header",
                                     identity.turn_user(turn_context.current()))
                    if not brain_scope.usable(written, _brains_dir(), who):
                        refused = True
                        continue
                    return str(p), "header", ""
            except Exception:
                pass
        header_hong = raw
        if refused:
            # A folder named on purpose and refused: no other brain in its place, which would be a silent swap.
            return None, REFUSED, header_hong
    root, nguon = _brain_dang_mo()
    if root and not brain_scope.usable(root, _brains_dir(), who):
        root = ""
    return (root or None), (nguon if root else ""), header_hong


_NGUON_CHU = {"phien": "brain đang mở (cuộc trò chuyện gần nhất)",
              "duy-nhat": "brain duy nhất trên máy này"}


def _ten_hien_brain(vault_root) -> str:
    """Tên hiển thị của brain (0.219.0, brain_label), rơi về tên thư mục nếu không đọc được."""
    try:
        import brain_label
        return brain_label.display(vault_root)
    except Exception:
        return Path(vault_root).name


def _ghi_chu_brain(nguon, vault_root, header_hong):
    """Dòng gắn vào kết quả tool để người dùng luôn biết lượt đó chạy trên brain nào."""
    if nguon not in _NGUON_CHU:
        return ""
    ra = (f"(Javis đang làm việc trên brain \"{_ten_hien_brain(vault_root)}\" - {vault_root}. "
          f"Lượt gọi này tới hub không kèm header X-Javis-Vault nên hub lấy "
          f"{_NGUON_CHU[nguon]}. Muốn brain khác thì đổi brain trên dashboard, hoặc thêm "
          f"header X-Javis-Vault vào cấu hình MCP của client.)")
    if header_hong:
        ra = (f"(Header X-Javis-Vault có gửi nhưng trỏ vào \"{header_hong}\" - đường dẫn này "
              f"không có thật trên máy chủ nên hub không dùng được.) ") + ra
    return ra


# Javis Gate (#1726): tools that never touch a brain. They get no `brain` argument and no brain line under their
# result; connection tools (POS, Gmail...) are shared by every brain, so they are left out by their route instead.
_GATE_BRAINLESS = frozenset({"javis_connections", "javis_web_search", "javis_web_fetch", _LAZY_SEARCH})


def _declares_brain(spec) -> bool:
    """The tool has a `brain` parameter of its own: the Gate then leaves that argument alone."""
    props = ((spec or {}).get("schema") or {}).get("properties") or {}
    return isinstance(props, dict) and "brain" in props


def _gate_brain_bound(name, ent, spec) -> bool:
    """A Gate tool whose work happens in one brain: files, skills, tasks, reminders, stored results..."""
    if name in _GATE_BRAINLESS or (ent or {}).get("conn") or _declares_brain(spec):
        return False
    return bool(ent)


def _gate_brain_spec(spec, ent):
    """The tool as the Gate lists it: a brain-bound tool gains the optional `brain` property. A copy, never the cached
    spec (the same list serves Javis's own engines)."""
    if not _gate_brain_bound(spec.get("fn"), ent, spec):
        return spec
    import gate_brain
    schema = dict(spec.get("schema") or {"type": "object"})
    schema["properties"] = dict(schema.get("properties") or {}, brain=dict(gate_brain.BRAIN_PARAM))
    return dict(spec, schema=schema)


def _gate_take_brain(name, arguments, spec, bound):
    """(arguments without the Gate's `brain`, the brain asked for or "").

    `brain` comes off every tool that does not declare it, so a model that passes it to a web search or a POS tool does
    not break that call; it only picks a brain for brain-bound tools. Through the lazy `javis_run_tool` it may sit in
    the inner args of a Javis tool (not a connection tool: those are named `<source>__<tool>`)."""
    if not isinstance(arguments, dict) or _declares_brain(spec):
        return arguments, ""
    args = dict(arguments)
    wanted = args.pop("brain", None)
    inner = args.get("args")
    if (name == _LAZY_RUN and isinstance(inner, dict) and "brain" in inner
            and "__" not in str(args.get("name") or "")):
        inner = dict(inner)
        lifted = inner.pop("brain", None)
        args["args"] = inner
        if wanted in (None, ""):
            wanted = lifted
    wanted = wanted if isinstance(wanted, str) else ("" if wanted is None else str(wanted))
    return args, (wanted.strip() if bound else "")


def _chan_doan_thieu_brain(header_hong, refused=False):
    """Phần đuôi gắn vào lỗi khi hub không suy ra nổi brain nào. Phải nêu ĐÍCH DANH thứ còn
    thiếu và ai gây ra nó, vì đứng từ phía client thì lỗi gốc nói y như một lỗi cấu hình máy."""
    if refused:
        # Another account's turn named a folder it may not use, or none. Said without telling whether it exists.
        return ("\n\n(This account may use only the brain its chat is in. The brain named here, or the lack of one, "
                "is not that brain. Ask the owner if you need another brain.)")
    dau = ""
    if header_hong:
        dau = (f"Header X-Javis-Vault có gửi nhưng trỏ vào \"{header_hong}\", đường dẫn này "
               f"không có thật trên máy chủ. ")
    return ("\n\n(CHẨN ĐOÁN: " + dau + "lượt gọi này tới hub không mang brain nào, và Javis "
            "cũng chưa suy ra được brain đang mở (chưa có cuộc trò chuyện nào, mà thư mục "
            f"{_brains_dir()} đang có nhiều hơn một brain nên hub không đoán bừa). Thiếu header "
            "là chuyện của cấu hình MCP phía client: Javis chỉ tự gắn X-Javis-Vault khi CHÍNH "
            "nó khởi động engine, còn phiên Codex do người dùng tự mở thì dùng profile chung "
            "vốn không mang header. Cách chữa: chat một lượt ở dashboard để Javis biết brain "
            "đang mở, hoặc thêm \"X-Javis-Vault\" = \"<đường dẫn brain>\" vào http_headers của "
            "server javis trong cấu hình MCP.)")


async def _handle_one(msg, mode, include_plugins=True, include_ambient=False, vault_root=None,
                      vault_nguon="", vault_header_hong="", for_bot=False, gate=None, tool_allowlist=None):
    mid = msg.get("id")
    method = msg.get("method") or ""
    params = msg.get("params") or {}
    if method == "initialize":
        res = {"protocolVersion": params.get("protocolVersion") or mcp_client.PROTOCOL,
               "capabilities": {"tools": {}},
               "serverInfo": {"name": "javis-hub", "version": "1.0"}}
        if gate is not None:
            # Javis Gate (20/11/2026): tells a coding agent to offer Javis Sync, so connecting Gate is the whole setup.
            import chat_bridge
            res["instructions"] = chat_bridge.GATE_INSTRUCTIONS
        return {"jsonrpc": "2.0", "id": mid, "result": res}
    if method.startswith("notifications/"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    # Hub chỉ khai năng lực `tools`, nên theo đúng spec thì client KHÔNG được hỏi resources/
    # prompts. Nhiều client vẫn hỏi, và trả -32601 cho chúng là cách nhanh nhất để bị coi là
    # "server không tuân thủ" rồi bị đóng kết nối - đúng hạng lỗi issue #71 của antigravity-cli
    # mô tả (tool thấy đủ nhưng gọi thì báo "not enabled for server"). Trả danh sách RỖNG vừa
    # đúng sự thật vừa không cho ai cái cớ đóng kết nối.
    if method in ("resources/list", "resources/templates/list", "prompts/list"):
        khoa = {"resources/list": "resources", "resources/templates/list": "resourceTemplates",
                "prompts/list": "prompts"}[method]
        return {"jsonrpc": "2.0", "id": mid, "result": {khoa: []}}
    if method == "tools/list":
        # Javis Gate (2026-12-13): no pinned tools. They follow what the brain calls most, so an outside AI saw one
        # Zalo account's tools (zalo-<account>__...) listed as if they were the system's own. See `_discover_all_cached`.
        tools, listed_route = await discover_all(mode, vault_root=vault_root, include_plugins=include_plugins,
                                                 include_ambient=include_ambient,
                                                 for_bot=for_bot, use_pins=gate is None,
                                                 **({"tool_allowlist": tool_allowlist}
                                                    if tool_allowlist is not None else {}))
        if gate is not None:
            # Javis Gate (0.440.0): bốn tool chat CHỈ có ở cửa cho AI bên ngoài (chat_bridge.py).
            # #1726: every brain-bound tool also shows the optional `brain` argument there (gate_brain.py).
            import chat_bridge
            tools = chat_bridge.tool_specs(mode) + [_gate_brain_spec(t, listed_route.get(t["fn"])) for t in tools]
        if tool_allowlist is not None:
            tools, _ = _scope_tools(tools, {t["fn"]: {} for t in tools}, tool_allowlist)
        # Antigravity CLI hands the schemas on to Gemini as they are.
        fit = tool_schema.for_gemini if _ambient_kind(include_ambient) == "antigravity" else (lambda s: s)
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": [
            {"name": t["fn"], "description": (t.get("description") or t["fn"]),
             "inputSchema": fit(t.get("schema") or {"type": "object", "properties": {}})}
            for t in tools]}}
    if method == "tools/call":
        name = params.get("name") or ""
        if tool_allowlist is not None and not _scope_tools([], {name: {}}, tool_allowlist)[1]:
            return {"jsonrpc": "2.0", "id": mid, "result": {
                "content": [{"type": "text", "text": "ERROR: Tool is outside this workflow's allowed list."}],
                "isError": True}}
        if gate is not None:
            import chat_bridge
            if name in chat_bridge.TOOLS:
                result = await chat_bridge.goi_tool(name, params.get("arguments") or {}, mode,
                                                    (gate or {}).get("source") or "",
                                                    base_url=str((gate or {}).get("base_url") or ""))
                # #1924: finished work this AI has not read rides on whatever it calls next.
                result = chat_bridge.attach_unread(name, result, (gate or {}).get("source") or "")
                return {"jsonrpc": "2.0", "id": mid, "result": {
                    "content": [{"type": "text", "text": result}],
                    "isError": result.startswith("ERROR:"),
                }}
        # The same list tools/list gave: through the Gate no pins, and its calls do not feed the brain's pin counter.
        discover_kw = dict(include_plugins=include_plugins, include_ambient=include_ambient, for_bot=for_bot,
                           use_pins=gate is None,
                           **({"tool_allowlist": tool_allowlist} if tool_allowlist is not None else {}))
        arguments = params.get("arguments") or {}
        tools, route = await discover_all(mode, vault_root=vault_root, **discover_kw)
        gate_bound = False
        if gate is not None:
            # #1726: the optional `brain` argument picks the brain of THIS call, among the registered brains only.
            # The hub's permission level and the file tools' path checks stay exactly as they are: only the root moves.
            spec = next((t for t in tools if t.get("fn") == name), None)
            gate_bound = _gate_brain_bound(name, route.get(name), spec) and not (
                name == _LAZY_RUN and isinstance(arguments, dict) and "__" in str(arguments.get("name") or ""))
            arguments, wanted = _gate_take_brain(name, arguments, spec, gate_bound)
            if wanted:
                import gate_brain
                picked, err = await asyncio.to_thread(gate_brain.resolve, wanted)
                if err:
                    return {"jsonrpc": "2.0", "id": mid, "result": {
                        "content": [{"type": "text", "text": "ERROR: " + err}], "isError": True}}
                vault_nguon = "argument"
                if picked["path"] != vault_root:
                    vault_root = picked["path"]
                    tools, route = await discover_all(mode, vault_root=vault_root, **discover_kw)
        with tool_result_shaper.for_model():
            result = str(await mcp_client.call_route(route, name, arguments))
        # A CLI engine's tool loop is out of Javis's sight: compact JSON and per-turn repeat references happen here.
        result = tool_result_reuse.lean_for_cli(result, name, arguments)
        if gate is not None:
            # The Gate names the brain under every brain-bound result in English (the outside AI reads it), instead of
            # the hub's note about the X-Javis-Vault header that claude.ai or ChatGPT cannot send anyway.
            if gate_bound and (vault_root or result.startswith("ERROR:")):
                import gate_brain
                result += "\n\n" + gate_brain.result_line(vault_root, vault_nguon)
            # #1924: finished work this AI has not read rides on any Javis tool it calls next, not only the chat ones.
            import chat_bridge
            result = chat_bridge.attach_unread(name, result, (gate or {}).get("source") or "")
            return {"jsonrpc": "2.0", "id": mid, "result": {
                "content": [{"type": "text", "text": result}],
                "isError": result.startswith("ERROR:"),
            }}
        ghi_chu = _ghi_chu_brain(vault_nguon, vault_root, vault_header_hong)
        if ghi_chu:
            result += "\n\n" + ghi_chu
        elif not vault_root and result.startswith("ERROR:"):
            # Không suy ra nổi brain: chỉ gắn chẩn đoán vào LỖI, để tool không cần brain
            # (POS, Gmail...) không phải gánh một đoạn văn không liên quan.
            result += _chan_doan_thieu_brain(vault_header_hong, vault_nguon == REFUSED)
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "content": [{"type": "text", "text": result}],
            "isError": result.startswith("ERROR:"),
        }}
    return _rpc_error(mid, -32601, f"method không hỗ trợ: {method}")


# The hub levels from lightest to fullest, for capping a turn's level (handle_http).
_MODE_RANK = {"suggest": 0, "auto": 1, "full": 2}


async def handle_http(request):
    """POST /hub/mcp - auth bằng Bearer hub_token (KHÔNG dùng session dashboard)."""
    auth = request.headers.get("authorization") or ""
    # compare_digest: /hub/mcp là endpoint public (không cookie), token là lớp auth duy nhất
    # → so sánh hằng-thời-gian chống dò theo timing.
    own_key = ""
    if not _secrets.compare_digest(auth, f"Bearer {hub_token()}"):
        # A turn's own key (turn_context.issue_key) also opens the hub, for that turn alone. It is what the engine of
        # an account that is not the owner is handed in place of the install's token: every call it makes is then
        # tied to the account the server bound to that turn, and the key dies with the turn.
        own_key = auth[7:].strip() if auth[:7].lower() == "bearer " else ""
        # Only the key of a turn that runs for such an account opens the hub. The owner's and a customer bot's turn
        # keys are handed around more freely (Codex puts one in its command line) and must stay worth nothing alone.
        _for = identity.turn_account(turn_context.resolve_key(own_key)) if own_key else ""
        if not _for or _for == identity.NO_ACCOUNT:
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        # 2026-12-17: an account's engine that has read the install's token somewhere (Grok's own read tools, D8) must
        # not hand it on through a tool of its own turn (a web fetch to an address it chose, a note in the brain).
        # The token never belongs in such a call, so the whole call is refused and recorded.
        try:
            body = (await request.body()).decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - an unreadable body is refused below by the JSON-RPC reader anyway
            body = ""
        if account_body_refusal(body):
            secret_guard.note_blocked(f"hub:{_for}", ".hub_token", "an account's call carried the hub token")
            return JSONResponse({"error": "forbidden"}, status_code=403)
    mode = (request.headers.get("x-javis-mode") or "full").strip().lower()
    # Engine SDK đấu plugin in-process gửi header này để hub bỏ nhóm plugin (tránh tool trùng)
    include_plugins = (request.headers.get("x-javis-no-plugins") or "").strip() != "1"
    # Chỉ engine Claude (config claude_config_path gắn X-Javis-Engine=claude) mới có tool native
    # mcp__* của connector tài khoản Claude → chỉ nó cần gợi ý ambient. Codex/engine API không có.
    include_ambient = _ambient_kind((request.headers.get("x-javis-engine") or "").strip().lower())
    # Codex chạy MCP qua HTTP hub (khác Claude SDK đấu plugin in-process), nên nếu không mang
    # brain hiện tại thì plugin javis_schedule có tool nhưng không biết phải đọc kho cron nào.
    # Header chỉ nhận đường dẫn thư mục có thật; thiếu header thì `resolve_vault` suy ra brain
    # đang mở rồi NÓI RA ở kết quả tool (xem khối chú thích ở `_brain_dang_mo`). Bearer
    # hub_token vẫn là lớp auth bắt buộc phía trên.
    # A dedicated bot's Claude Code config carries X-Javis-Bot: 1 (see `claude_config_path(bot=True)`), so the hub
    # hides OWNER_ONLY_TOOLS from it. The header can only take tools AWAY; leaving it out grants nothing new.
    for_bot = (request.headers.get("x-javis-bot") or "").strip() == "1"
    tool_allowlist = None
    raw_allowlist = request.headers.get("x-javis-tool-allowlist")
    if raw_allowlist is not None:
        try:
            tool_allowlist = json.loads(raw_allowlist)
            if (len(raw_allowlist) > 16000 or not isinstance(tool_allowlist, list)
                    or len(tool_allowlist) > 256
                    or any(not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.*-]{1,200}", name)
                           for name in tool_allowlist)):
                raise ValueError("invalid tool allowlist")
        except (ValueError, TypeError):
            return JSONResponse({"error": "invalid_tool_allowlist"}, status_code=400)
        # A gated step answers only its own tool list, and its Codex runs with the user's own servers disabled
        # (workflow_codex): naming them would point at tools that are not there.
        include_ambient = ""
    # Who is talking (`turn` for tool hooks). The CLI engine of a chat turn sends the opaque key
    # that turn issued; the header names nobody by itself, so a forged or stale key is just None.
    # ALWAYS bind, even to None: this request must never inherit a turn from whatever context
    # the server happens to run it in.
    turn_key = own_key or request.headers.get(turn_context.HEADER.lower())
    bound = turn_context.resolve_key(turn_key)
    # C7 (2026-12-20): a turn that names its own hub level (an account's background run at its item's level) is never
    # served above it, whatever header its engine's config carries.
    cap = str((bound or {}).get("hub_mode") or "") if isinstance(bound, dict) else ""
    if cap in _MODE_RANK and _MODE_RANK.get(mode, 99) > _MODE_RANK[cap]:
        mode = cap
    tok = turn_context.bind(bound)
    # Only where no turn is named: a turn says by itself whose it is, and one that has ended opens nothing.
    talk_tok = _OWNER_DISCUSSION.set(not turn_key and (request.headers.get(DISCUSSION_HEADER.lower()) or "") == "1")
    uploads_tok = _OWNER_UPLOADS.set(_uploads_open_for(for_bot, turn_key, bound))
    # The same key names this turn's record of repeated results (tool_result_reuse, CLI engines).
    reuse_tok = tool_result_reuse.HUB_TURN.set(tool_result_reuse.turn_id_for_key(turn_key))
    # CLI engines also load skills natively from `.claude/skills`; an improvement overlay served only
    # through this tool would split one turn across two versions, so these requests see canonical skills.
    import improvement_activation
    try:
        with improvement_activation.cli_transport():
            return await tra_loi_jsonrpc(request, mode, include_plugins=include_plugins,
                                         include_ambient=include_ambient,
                                         raw_vault=request.headers.get("x-javis-vault"), for_bot=for_bot,
                                         **({"tool_allowlist": tool_allowlist} if tool_allowlist is not None else {}))
    finally:
        tool_result_reuse.HUB_TURN.reset(reuse_tok)
        _OWNER_UPLOADS.reset(uploads_tok)
        _OWNER_DISCUSSION.reset(talk_tok)
        turn_context.reset(tok)


async def _handle_one_traced(msg, *args, **kwargs):
    """`_handle_one` plus a trace of the startup requests (initialize, tools/list).

    A Claude Code startup timeout reads this trace to tell "Claude never reached the hub" from
    "the hub answered late". See hub_trace."""
    ev = hub_trace.begin(msg.get("method") if isinstance(msg, dict) else None)
    try:
        return await _handle_one(msg, *args, **kwargs)
    finally:
        hub_trace.end(ev)


async def tra_loi_jsonrpc(request, mode, include_plugins=True, include_ambient=False,
                          raw_vault=None, for_bot=False, gate=None, tool_allowlist=None):
    """Đọc thân JSON-RPC của `request`, chạy qua hub, trả Response. KHÔNG xác thực gì cả.

    Tách khỏi `handle_http` để một cửa khác (ví dụ plugin tự lo OAuth qua `register_http`) đi
    ĐÚNG đường này - cùng danh sách tool, cùng mức quyền ép ở lớp cứng, cùng chú thích brain -
    và chỉ khác lớp xác thực phía trước. Hai bản chép của cùng một vòng xử lý là hai chỗ để
    lệch nhau.

    `gate` (0.440.0): cửa Javis Gate truyền `{"source": "<tên AI>"}` để có thêm bốn tool chat của
    `chat_bridge` (tìm, đọc, gửi vào hội thoại, đọc kết quả). None (mặc định) thì không có, nên
    Claude Code, Codex và mọi engine của chính Javis không bao giờ thấy chúng.
    """
    vault_root, vault_nguon, vault_header_hong = resolve_vault(raw_vault)
    if gate is not None and vault_nguon != "header":
        # Javis Gate (#1726): the owner's default (starred) brain beats "the brain used last". The starred brain's
        # folder missing: the brain used last stays the fallback.
        import gate_brain
        fixed = await asyncio.to_thread(gate_brain.default_brain)
        if fixed:
            vault_root, vault_nguon = fixed["path"], "gate-default"
    # "read_docs" opens documents of ONE brain, the bot's, named by the X-Javis-Vault header Javis
    # writes into the bot's config. Without a valid header `resolve_vault` would fall back to the
    # brain the owner has open, i.e. hand a stranger the owner's documents. No header, no tools.
    if (mode or "").strip().lower() == chatbot_doc_tools.MODE and vault_nguon != "header":
        vault_root = None
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(_rpc_error(None, -32700, "parse error"), status_code=400)
    try:
        if isinstance(body, list):
            out = [r for r in [await _handle_one_traced(m, mode, include_plugins, include_ambient,
                                                        vault_root, vault_nguon, vault_header_hong,
                                                        for_bot=for_bot, gate=gate,
                                                        **({"tool_allowlist": tool_allowlist}
                                                           if tool_allowlist is not None else {}))
                               for m in body] if r is not None]
            if not out:
                return Response(status_code=202)
            return JSONResponse(out)
        res = await _handle_one_traced(body, mode, include_plugins, include_ambient, vault_root,
                                       vault_nguon, vault_header_hong, for_bot=for_bot, gate=gate,
                                       **({"tool_allowlist": tool_allowlist} if tool_allowlist is not None else {}))
        if res is None:
            return Response(status_code=202)
        return JSONResponse(res)
    except Exception as e:
        print(f"[hub] {type(e).__name__}: {e}", file=sys.stderr)
        return JSONResponse(_rpc_error(body.get("id") if isinstance(body, dict) else None,
                                       -32603, f"lỗi nội bộ: {type(e).__name__}"))


# ============================================================
# Config cho Claude Code / Codex - MỘT entry trỏ về hub
# ============================================================
def _has_connections():
    """Is a shared connection switched on. One made for some brains counts only in those (`_has_own_connection`)."""
    try:
        return any(c.get("enabled") and "brains" not in c for c in mcp_store.list_connections())
    except Exception:
        return False


def _has_own_connection(vault_root) -> bool:
    """Is a connection made for some brains switched on that this work uses in its brain."""
    try:
        own = [c for c in mcp_store.list_connections() if c.get("enabled") and "brains" in c]
        return bool(own and _used_in(own, vault_root))
    except Exception:
        return False


def claude_config_path(mode="full", vault_root=None, bot=False, bearer=None):
    """Ghi file --mcp-config 1 entry 'javis'. 0 connection bật → None (giữ hành vi cũ:
    không config → Claude dùng MCP sẵn của máy).

    `vault_root` gắn thêm header X-Javis-Vault, tức hub cấp CẢ nhóm tool file
    (javis_read_file/javis_write_file/javis_use_skill) và khoá chúng vào đúng brain đó qua
    `_safe_path`. Since 2026-12-02 (issue 2058) `_apply_mcp` always passes the run's brain when it knows it: without
    the header the hub still offered the file tools, but on the brain guessed from the most recent chat, so a
    scheduled job could read and write in another brain.

    Chỗ cần nó là đường Claude bị CHẶN tool native - bot chuyên trách ở mức Được ghi/Toàn
    quyền. Bot không được chạm Read/Write của Claude Code (nó nhận đường dẫn tuyệt đối, trèo
    ra khỏi brain được), nên tool file phải đi qua hub để `_safe_path` chặn.

    `bot=True` (0.77.0) adds X-Javis-Bot: 1 so the hub hides OWNER_ONLY_TOOLS, and writes a separate file (suffix
    `_bot`) so the owner's own config for the same brain never carries the header.

    File tách riêng theo brain (hậu tố băm) vì đây là file DÙNG CHUNG cho mọi phiên: hai bot
    hai brain chạy cùng lúc mà ghi chung một file là brain nọ đọc header của brain kia.

    `bearer` (2026-12-15): the key of ONE turn (turn_context.issue_key) of an account that is not the owner, sent in
    place of the install's hub token, so the engine of that turn holds nothing that outlives it. The file is that
    turn's own (named after the key) and is written even with no connection, because the turn's file tools come only
    from the hub. The caller removes it when the turn ends.
    """
    mode = (mode or "full").strip().lower()
    # The "read_docs" bot level needs no connection at all: its tools come from the bot's own brain.
    if not bearer and mode != chatbot_doc_tools.MODE and not _has_connections() and not _has_own_connection(vault_root):
        return None
    headers = {"Authorization": f"Bearer {bearer or hub_token()}", "X-Javis-Mode": mode,
               "X-Javis-Engine": "claude"}
    hau_to = ""
    if vault_root:
        vault = resolved_vault_path(vault_root)
        headers["X-Javis-Vault"] = encode_vault_header(vault)
        hau_to = "_" + hashlib.sha1(vault.encode("utf-8")).hexdigest()[:10]
    if bot:
        headers["X-Javis-Bot"] = "1"
        hau_to += "_bot"
    if bearer:
        hau_to += "_turn_" + hashlib.sha256(str(bearer).encode("utf-8")).hexdigest()[:16]
    p = STATE_DIR / f".mcp_hub_{mode}{hau_to}.json"
    # X-Javis-Engine=claude: báo hub đây là engine Claude (có tool native mcp__* của connector
    # tài khoản Claude) → javis_connections/lazy search kèm gợi ý ambient. Codex/engine API không gắn.
    p.write_text(json.dumps({"mcpServers": {"javis": {
        "type": "http", "url": hub_url(), "headers": headers,
    }}}, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(p, 0o600)   # file chứa hub token - siết như .hub_token
    except Exception:
        pass
    return str(p)


def antigravity_config_path(mode="full", vault_root=None, bot=False):
    """File mcp_config RIÊNG cho một lượt `agy`, tách theo brain (hậu tố băm như Claude).

    Chỉ có tác dụng nếu bản `agy` trên máy khai một cờ nhận file cấu hình - `AntigravityCLI.
    _build_args` hỏi `co_co()` rồi mới truyền. Vì sao vẫn ghi dù chưa chắc dùng được: cấu hình
    HOME mà `agy` thật sự nạp là file DÙNG CHUNG, nên hai brain chạy đồng thời sẽ ghi đè header
    X-Javis-Vault của nhau. Bên Codex chỗ này chữa bằng override argv; ở đây file per-brain là
    thứ tương đương, và nó nằm sẵn đó cho ngày cờ kia có thật.

    Hình dạng entry lấy từ `antigravity_cli.hub_entry` - KHÔNG viết tay `httpUrl` như bên Gemini.

    `bot=True` (2026-12-13, Bàn với Agent) adds X-Javis-Bot: 1, as `claude_config_path(bot=True)` does, plus
    DISCUSSION_HEADER, in a file of its own (suffix `_bot`).
    """
    mode = (mode or "full").strip().lower()
    headers = {"Authorization": f"Bearer {hub_token()}", "X-Javis-Mode": mode,
               "X-Javis-Engine": "antigravity"}
    hau_to = ""
    if vault_root:
        vault = resolved_vault_path(vault_root)
        headers["X-Javis-Vault"] = encode_vault_header(vault)
        hau_to = "_" + hashlib.sha1(vault.encode("utf-8")).hexdigest()[:10]
    if bot:
        headers["X-Javis-Bot"] = "1"
        headers[DISCUSSION_HEADER] = "1"
        hau_to += "_bot"
    try:
        import antigravity_cli
        entry = antigravity_cli.hub_entry(hub_url(), headers)
    except Exception:
        entry = {"serverUrl": hub_url(), "url": hub_url(), "headers": headers, "disabled": False}
    p = STATE_DIR / f".mcp_agy_{mode}{hau_to}.json"
    p.write_text(json.dumps({"mcpServers": {"javis": entry}}, ensure_ascii=False),
                 encoding="utf-8")
    try:
        os.chmod(p, 0o600)   # chứa hub token
    except Exception:
        pass
    return str(p)


def _toml_str(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def codex_profile_name():
    """Tên profile Codex của BẢN NÀY (file `~/.codex/<tên>.config.toml`).

    Vì sao không phải hằng số "javis": nhiều bản Javis cài native trên cùng một VPS chạy chung
    một user, tức chung `$HOME`. Tên cố định là bản khởi động sau ghi đè profile của bản trước,
    mà profile đó chứa URL + token của hub, nên Codex của bản A quay sang gọi hub của bản B - sai
    im lặng, không lỗi nào hiện ra. Gắn cổng vào tên là hết đụng (Docker thì mỗi container một
    HOME nên vốn đã không dính).

    Cổng mặc định giữ nguyên tên "javis" để máy đang chạy không phải sinh file mới.
    """
    p = hub_port()
    return "javis" if p == 7777 else f"javis-{p}"


def codex_home_dir() -> Path:
    """The Codex home Javis runs account 1 with, so the profile lands where Codex reads it (#1939).

    Same rule as claude_cli.codex_env (every Codex spawn) and plan_accounts.default_home (the folder an extra
    ChatGPT account copies its `*.toml` from): CODEX_HOME when set, else `<home>/.codex`. The Windows install sets
    CODEX_HOME to a folder under the install, and writing the profile to ~/.codex then left `codex -p javis` with
    no hub at all."""
    env = (os.environ.get("CODEX_HOME") or "").strip()
    if env:
        return Path(env).expanduser()
    try:
        import claude_cli   # lazy: claude_cli is heavy and mcp_hub loads early
        home = claude_cli._home_dir()
        if str(home) not in ("", "."):
            return home / ".codex"
    except Exception:
        pass
    return Path.home() / ".codex"


def codex_profile_path():
    return codex_home_dir() / f"{codex_profile_name()}.config.toml"


# The hub entry pre-approves its own tool calls in Codex (#1722). Javis never runs Codex interactively: `codex exec`
# gets `--ask-for-approval never`, app-server `approvalPolicy: "never"` (codex_steer). Under a sandbox (`read-only` for
# suggest and restricted workflow steps, `workspace-write` for auto and gated Team steps) Codex then refuses every hub
# call with "MCP tool call requires approval, but approval policy is never", so background jobs read no data. The
# hub enforces X-Javis-Mode on every call, so approving at the Codex layer does not widen what a job may do.
# Measured against a fake Responses endpoint and a fake hub: `codex exec -s read-only -a never` (and app-server with
# sandbox read-only) is refused without the key and succeeds with it on 0.147.0, 0.153.4, 0.162.1, 0.163.0 and
# 0.172.0. Codex knows the key since at least 0.130.0 (it rejects an unknown value of it, naming `approve`), so no
# version gate. It goes in the profile, the one source for every path: `-p` for exec, the `-c` flattening for
# app-server (codex_steer.profile_overrides) and the copy an extra ChatGPT account gets (plan_accounts.prepare).
CODEX_TOOLS_APPROVAL_KEY = "default_tools_approval_mode"
CODEX_TOOLS_APPROVAL = "approve"


def codex_profile(mode="full"):
    """Ghi ~/.codex/<profile>.config.toml 1 entry hub → `codex exec -p <profile>` thấy MỌI MCP của Javis."""
    path = codex_profile_path()
    try:
        # Hub còn cung cấp plugin nội bộ (javis_schedule, datetime-vn...) ngay cả khi user chưa
        # đấu connector ngoài. Không được xoá profile chỉ vì mcp_store đang rỗng.
        lines = ["[mcp_servers.javis]",
                 f"url = {_toml_str(hub_url())}",
                 "startup_timeout_sec = 20",
                 f"{CODEX_TOOLS_APPROVAL_KEY} = {_toml_str(CODEX_TOOLS_APPROVAL)}",
                 "[mcp_servers.javis.http_headers]",
                 f'{_toml_str("Authorization")} = {_toml_str("Bearer " + hub_token())}',
                 f'{_toml_str("X-Javis-Mode")} = {_toml_str(mode)}',
                 # Tells the hub this is Codex, so search and javis_connections name the user's own Codex MCP
                 # servers (Codex calls them natively, outside the hub): see _ambient_kind.
                 f'{_toml_str("X-Javis-Engine")} = {_toml_str("codex")}', ""]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines), encoding="utf-8")
        try:
            os.chmod(path, 0o600)   # chứa hub token
        except Exception:
            pass
        return codex_profile_name()
    except Exception as e:
        print(f"[hub codex profile] {e}", file=sys.stderr)
        return None


# Tiền tố của override brain. KHÔNG được bọc tên header trong dấu nháy: Codex tách khoá của
# `-c` bằng `path.split('.')` (codex-rs/config/src/overrides.rs, apply_toml_override) và giữ
# NGUYÊN dấu nháy, nên `http_headers."X-Javis-Vault"` thành header tên `"X-Javis-Vault"` - có
# cả hai dấu nháy. Đó không phải tên header HTTP hợp lệ, và rmcp-client của Codex bỏ qua nó
# với đúng một dòng warn (rmcp-client/src/utils.rs, build_default_headers). Hub không bao giờ
# nhận được brain, rơi về "phiên cập nhật gần nhất" của CẢ MÁY - sự cố 27/09/2026: dashboard
# đang ở My Bullet Journal mà lệnh tạo đơn TTS chạy trên brain Ngọc Thu Phạm.
CODEX_VAULT_KEY = "mcp_servers.javis.http_headers.X-Javis-Vault"


def encode_vault_header(vault: str) -> str:
    """An X-Javis-Vault value must be ASCII: HTTP header values are, and every engine's client refuses anything else
    (rmcp-client in Codex builds it with `HeaderValue::from_str`; Claude Code drops the whole javis MCP server). A brain
    with an accented name ("Ngọc Thu Phạm") has a non-ASCII path, so it is percent-encoded; the hub tries the value
    as is first and then decodes it (`resolve_vault`). An ASCII path is returned unchanged."""
    return vault if vault.isascii() else quote(vault, safe="/:\\ ")


def resolved_vault_path(vault_root) -> str:
    """The brain folder as an absolute path, or the value as given when it cannot be resolved."""
    try:
        return str(Path(vault_root).expanduser().resolve())
    except Exception:
        return str(vault_root)


def vault_header_value(vault_root) -> str:
    """The X-Javis-Vault value for a brain folder: resolved, then encoded (`encode_vault_header`).

    Every place that writes the header goes through here. Issue #2116: only the Codex override encoded it, so on a
    brain with an accented name Claude Code, Grok and Antigravity got a raw non-ASCII header and lost every hub tool.
    """
    return encode_vault_header(resolved_vault_path(vault_root))


def codex_vault_override(vault_root):
    """Override `-c` theo từng tiến trình Codex để hub nhận đúng brain mà không ghi đè profile chung.

    Profile javis là file dùng chung cho mọi cuộc chat. Nhét X-Javis-Vault thẳng vào file đó sẽ
    race khi hai brain chạy đồng thời; override argv giữ context tách biệt theo đúng phiên.
    """
    if not vault_root:
        return None
    return f"{CODEX_VAULT_KEY}={_toml_str(vault_header_value(vault_root))}"


CODEX_MODE_KEY = "mcp_servers.javis.http_headers.X-Javis-Mode"
_CODEX_MODES = ("suggest", "auto", "full", "gated")


def dat_codex_mode(extra_config, mode):
    """Pin the hub permission level of ONE Codex process with a `-c` override, replacing any earlier one.

    The shared Codex profile is written with `X-Javis-Mode: full` (the chat path). Before 0.117.0 a
    background job at suggest or auto (reminder, loop, Kanban) reached hub tools at FULL through that
    profile, while Grok and Antigravity already got the job's own level. An unknown level falls back to
    the strictest one, as every other mode mapping here does."""
    m = str(mode or "full").strip().lower()
    if m not in _CODEX_MODES:
        m = "suggest"
    extra_config[:] = [x for x in extra_config if not str(x).startswith(CODEX_MODE_KEY + "=")]
    extra_config.append(f"{CODEX_MODE_KEY}={_toml_str(m)}")
    return extra_config


def dat_codex_vault(extra_config, vault_root):
    """Gắn override brain vào danh sách `-c` của MỘT CodexCLI, THAY override brain cũ nếu có.

    Engine Telegram giữ nguyên một CodexCLI qua nhiều lượt. Chỉ nối thêm khi chuỗi chưa có thì
    đổi brain A -> B -> A để lại cả [A, B] trong argv, và Codex lấy giá trị đứng sau: lượt đang
    ở A vẫn chạy trên B. Bỏ cả dạng cũ có dấu nháy để bản vá này không để lại rác."""
    cu = (CODEX_VAULT_KEY + "=", 'mcp_servers.javis.http_headers."X-Javis-Vault"=')
    extra_config[:] = [x for x in extra_config if not str(x).startswith(cu)]
    override = codex_vault_override(vault_root)
    if override:
        extra_config.append(override)
    return extra_config


# Việc nền theo lịch chạy trên Codex: hub là server BẮT BUỘC.
#
# Codex 0.161.0 chụp danh sách tool của lượt và chỉ chờ một server MCP không `required` tới
# `mcp_optional_startup_grace_ms`, mặc định 1 giây; quá hạn là cả server bị bỏ khỏi lượt đó
# (codex-mcp/src/connection_manager/tool_catalog.rs). Hub trả `tools/list` qua `discover_all`,
# cache 60 giây hết hạn là dò lại mọi connector, mất khoảng 2 giây. Hai con số đua nhau nên việc
# nền lúc có tool hub lúc không (canary 08-09/10/2026: 4 trên 12 lượt nhắc hẹn không thấy
# `mcp__javis__*`), model đi vòng qua app ChatGPT hoặc báo không làm được mà nhắc hẹn vẫn ghi xong.
# `required = true` bắt Codex chờ hub tới `startup_timeout_sec` của profile; hub không lên thì
# phiên không mở và `codex exec` thoát lỗi TRƯỚC khi gọi model (core/src/session/session.rs); câu
# lỗi đó do claude_cli.codex_error_text đọc. Chỉ gắn khi profile hub có mặt: override vào
# `mcp_servers.javis` mà thiếu entry đó thì Codex từ chối khởi động ("invalid transport").
CODEX_REQUIRED_KEY = "mcp_servers.javis.required"
# `features.apps = false` gỡ hẳn server `codex_apps` (app ChatGPT gắn với tài khoản,
# codex-mcp/src/mcp/mod.rs). Tool của nó không đi qua hub nên không chịu mức quyền của việc, và
# là đường vòng model từng chọn cả khi hub có mặt (canary 08/10/2026).
CODEX_APPS_KEY = "features.apps"


# A required hub gets a longer wait than the profile's 20 seconds (#1306). With `required = true` a hub that answers
# `tools/list` late no longer costs the tools, it costs the WHOLE run: Codex exits before it calls the model. Field
# report 2026-11-10: 8 scheduled runs lost in ten days, mostly when several schedules opened a Codex session in the
# same minute. Chat keeps the profile's 20 seconds; codex_steer.START_TIMEOUT_S (120) leaves room for this.
CODEX_REQUIRED_TIMEOUT_KEY = "mcp_servers.javis.startup_timeout_sec"
CODEX_REQUIRED_TIMEOUT_S = 45


def dat_codex_hub_bat_buoc(extra_config):
    """Gắn `required = true` cho entry hub vào `-c` của MỘT CodexCLI, THAY bản cũ nếu có."""
    extra_config[:] = [x for x in extra_config
                       if not str(x).startswith((CODEX_REQUIRED_KEY + "=", CODEX_REQUIRED_TIMEOUT_KEY + "="))]
    extra_config.append(f"{CODEX_REQUIRED_KEY}=true")
    extra_config.append(f"{CODEX_REQUIRED_TIMEOUT_KEY}={CODEX_REQUIRED_TIMEOUT_S}")
    return extra_config


def dat_codex_team_gated(extra_config, tat_server=()):
    """0.207.0: one Codex process of a GATED Team step (team_gate.py): hub level `gated` (the gate decides outside
    actions), no ChatGPT apps (they bypass the hub) and no shell network in its workspace sandbox, whatever the user's
    own Codex config says. Chat and workflow Codex processes never get this.

    `tat_server`: the user's own top-level Codex MCP servers (main._codex_user_mcp_servers). Codex would call them
    natively, outside the gate, so they are switched off for this process only; the user's config.toml is untouched.
    A name that is not a plain config key raises ValueError (main._team_gate_support refuses those first)."""
    for name in tat_server:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", str(name)) or name == "javis":
            raise ValueError("cannot switch off Codex MCP server: " + str(name))
    dat_codex_mode(extra_config, "gated")
    dat_codex_tat_app(extra_config)
    extra_config[:] = [x for x in extra_config if not str(x).startswith("sandbox_workspace_write.network_access=")]
    extra_config.append("sandbox_workspace_write.network_access=false")
    for name in tat_server:
        key = "mcp_servers." + name + ".enabled="
        extra_config[:] = [x for x in extra_config if not str(x).startswith(key)]
        extra_config.append(key + "false")
    return extra_config


def dat_codex_tat_app(extra_config):
    """Tắt app ChatGPT (`codex_apps`) cho MỘT CodexCLI, THAY bản cũ nếu có."""
    extra_config[:] = [x for x in extra_config if not str(x).startswith(CODEX_APPS_KEY + "=")]
    extra_config.append(f"{CODEX_APPS_KEY}=false")
    return extra_config


# ============================================================
# Validate connection (thêm tài khoản / nút Test)
# ============================================================
def _walk_path(obj, path):
    cur = obj
    for part in path.split("."):
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur if isinstance(cur, (str, int, float)) else None


def _extract_label(text, paths):
    """Bóc label (tên shop/tài khoản) từ text kết quả validate tool."""
    obj = None
    for cand in (text, text[text.find("{"): text.rfind("}") + 1] if "{" in text else "",
                 text[text.find("["): text.rfind("]") + 1] if "[" in text else ""):
        if not cand:
            continue
        try:
            obj = json.loads(cand)
            break
        except (json.JSONDecodeError, ValueError):
            continue
    if obj is not None:
        # Parse được JSON mà không path nào khớp → trả rỗng (UI dùng tên connector),
        # KHÔNG rơi xuống regex - tránh vớ nhầm "name" đầu tiên bất kỳ (vd tên tag Botcake).
        for p in (paths or []):
            v = _walk_path(obj, p)
            if v:
                return str(v)[:80]
        return ""
    m = re.search(r'"name"\s*:\s*"([^"]{2,80})"', text or "")
    return m.group(1) if m else ""


# Google KHÔNG hỏi lại quyền đã cấp: prompt=consent chỉ hiện lại màn đồng ý, còn màn TICK
# TỪNG QUYỀN thì chỉ bật cho quyền CHƯA từng cấp (và chỉ khi app xin từ 2 quyền trở lên).
# Nên "đăng nhập lại mà không thấy ô tick nào" là đúng cơ chế, không phải hỏng - đường duy
# nhất để tick lại từ đầu là gỡ ứng dụng ở trang quyền của tài khoản Google.
REVOKE_HINT = (" Đăng nhập lại mà Google không hiện ô tick quyền nào là bình thường: quyền đã"
               " cấp thì nó cho qua thẳng. Muốn tick lại từ đầu thì gỡ Javis tại"
               " https://myaccount.google.com/permissions rồi Kết nối lại.")


def _missing_scope_note(conn_id):
    """Câu nói thẳng THIẾU ĐÚNG QUYỀN NÀO cho 1 connection oauth, hoặc "" nếu không biết."""
    if not conn_id:
        return ""
    try:
        import oauth_mcp
        rep = oauth_mcp.scope_report(conn_id)
        if rep.get("missing"):
            return " Token hiện tại thiếu: " + ", ".join(oauth_mcp.short_scopes(rep["missing"])) + "."
    except Exception as e:
        print(f"[hub scope] {e}", file=sys.stderr)
    return ""


def chan_doan_loi(err, conn_id=""):
    """Nhận diện các HỌ LỖI quen mặt của Google/OAuth → lời khuyên đúng bệnh.
    Trả "" khi KHÔNG nhận ra - để chỗ gọi tự quyết định nói gì, không bịa chẩn đoán.

    Vì sao tách riêng khỏi _friendly_tool_error: bộ dịch này trước đây chỉ cắm vào nút Test,
    trong khi 99% lần người dùng gặp lỗi là lúc GỌI TOOL THẬT - và ở đó model chỉ nhận được
    nguyên văn tiếng Anh của Google rồi tự suy diễn. Vụ 2026-07-30: Google trả "The caller does
    not have permission", Javis đọc xong kết luận nhầm là "hub chặn quyền" và đi sửa tầng
    permission, trong khi hub không hề chặn (mức full thì allowed() cho qua ngay, và thông báo
    chặn của Javis là tiếng Việt chứ không phải tiếng Anh).

    conn_id (tuỳ chọn): có thì nhánh thiếu scope nói luôn THIẾU CÁI GÌ, không bắt người dùng đoán."""
    e = (err or "").strip()
    low = e.lower()
    if "has not been used in project" in low or "service_disabled" in low:
        m = re.search(r"https://console\.developers\.google\.com/apis/[^\s\"'\\]+", e)
        link = ("\nBật tại: " + m.group(0)) if m else ""
        extra = ""
        m2 = re.search(r"\b([a-z0-9-]*mcp)\.googleapis\.com", low)
        if m2:
            extra = ("\nLưu ý: server MCP của Google là API riêng (" + m2.group(0)
                     + "), phải bật THÊM bên cạnh API thường, và tài khoản Google phải ghi danh"
                       " Workspace Developer Preview Program (miễn phí):"
                       " https://developers.google.com/workspace/preview")
        return "API này chưa được bật trong project Google Cloud của bạn." + link + extra
    if "insufficient authentication scopes" in low or "access_token_scope_insufficient" in low:
        # Đây KHÔNG phải lỗi hỏng key: token đúng nhưng thiếu đúng một phạm vi quyền. Xoá đi cài
        # lại không chữa được nếu bản Javis đang chạy xin thiếu scope (vụ suggest_time cần
        # calendar.events.freebusy) - nên phải nói rõ là đăng nhập LẠI sau khi cập nhật.
        return ("Tài khoản đã kết nối nhưng token chưa đủ phạm vi quyền cho tool này."
                + _missing_scope_note(conn_id) +
                " Bấm Đăng nhập lại và tick chọn đầy đủ các quyền. Nếu vừa cập nhật Javis thì"
                " BẮT BUỘC đăng nhập lại: token cũ chỉ mang những quyền xin ở bản trước, xoá"
                " kết nối rồi tạo lại cũng không thêm được quyền mới." + REVOKE_HINT)
    if "api key not valid" in low or "api_key_invalid" in low:
        # A Google API key (Maps and other key-based Google servers), not an OAuth sign-in: signing in again does nothing.
        return localefmt.chu(
            "Google từ chối API key này: key gõ sai, đã bị xoá hoặc thuộc project khác. Copy lại key ở trang"
            " Credentials của Google Cloud rồi dán vào.",
            "Google turned this API key down: it is mistyped, deleted, or belongs to another project. Copy the key"
            " again from the Credentials page in Google Cloud and paste it.")
    if "api_key_service_blocked" in low or ("requests to this api" in low and "are blocked" in low):
        return localefmt.chu(
            "API key này đã bị giới hạn mà chưa cho phép API cần dùng. Vào Credentials, bấm vào key > API"
            " restrictions, thêm đúng API của dịch vụ này rồi Save.",
            "This API key is restricted and does not allow the API this service needs. In Credentials open the key >"
            " API restrictions, add this service's API and Save.")
    if ("missing required authentication credential" in low or "unauthenticated" in low
            or "invalid_grant" in low or "invalid_token" in low):
        return "Phiên đăng nhập hỏng hoặc hết hạn. Bấm Đăng nhập lại để lấy token mới."
    # 403 PERMISSION_DENIED KHÔNG kèm chữ scope. Đặt SAU nhánh scope vì lỗi thiếu scope của
    # Google cũng mang status PERMISSION_DENIED. Với server MCP của Google, họ lỗi này gần như
    # luôn là chưa ghi danh Developer Preview cho ĐÚNG tài khoản đang đăng nhập, hoặc project
    # chưa bật API MCP riêng. Ghi danh tính theo TỪNG TÀI KHOẢN nên đổi sang tài khoản khác là
    # phải ghi danh lại - đúng bẫy của người dùng khi chuyển từ gmail cá nhân sang mail tên miền.
    if "caller does not have permission" in low or "permission_denied" in low:
        return ("Google từ chối chính TÀI KHOẢN đang đăng nhập (403 PERMISSION_DENIED). Đây KHÔNG"
                " phải Javis chặn: mức quyền của kết nối chặn thì Javis báo bằng tiếng Việt kèm chữ"
                " 'bị chặn'. Với server MCP của Google, lỗi này thường do 1 trong 2: tài khoản đó"
                " chưa ghi danh Google Workspace Developer Preview Program, hoặc project chưa bật"
                " API MCP riêng. Ghi danh tính theo TỪNG tài khoản Google, nên vừa đổi sang tài"
                " khoản khác là phải ghi danh lại cho tài khoản mới. Nếu là email theo tên miền"
                " riêng (Workspace) thì quản trị viên của miền phải cho phép nữa."
                " Ghi danh: https://developers.google.com/workspace/preview")
    return ""


def _friendly_tool_error(err, conn_id=""):
    """Bản cho nút Test: nhận ra thì nói đúng bệnh, không nhận ra thì giữ nguyên câu cũ kèm
    nguyên văn lỗi (hành vi lịch sử, có canary trong test canh)."""
    return chan_doan_loi(err, conn_id) or (
        localefmt.chu("Key chưa đúng hoặc chưa đủ quyền: ", "The key is wrong or lacks permission: ")
        + (err or "").strip()[:200])


def _said_of_key(conn, text) -> str:
    """What a service said while its key was tried, before anything cuts it short: whoever runs a brain reads this for a
    connection of that brain, whose key may be the owner's, and half a key is no longer found by looking for the whole
    one. Every other connection only the owner tries: its text stays as it was."""
    out = key_box.clean(conn, str(text))
    if mcp_store.brains_of(conn) is not None:
        for v in mcp_store.connection_secrets(conn["id"]).values():
            if len(str(v)) >= 6:
                out = out.replace(str(v), "***")
    return out


async def validate_connection(conn_id, *, api_test_path=None):
    """Gọi thử connection: đếm tool + (nếu catalog khai validate) lấy label tên shop.
    Trả {ok, label, tools, error}."""
    conn = next((c for c in mcp_store.resolved(enabled_only=False) if c["id"] == conn_id), None)
    if not conn:
        return {"ok": False, "label": "", "tools": 0,
                "error": localefmt.chu("Không tìm thấy kết nối", "Connection not found")}
    # Connector ẢO (không URL, không command, không phải internal): tool do PLUGIN phục vụ (vd
    # Meta/Facebook gọi Graph API/cookie), không có MCP server để dial. Coi là hợp lệ; đếm tool
    # theo tool_meta để hiển thị.
    #
    # Connector `internal` (Substack, Botcake) KHÔNG đi lối này dù cũng không có url/command:
    # nó có module Python thật để gọi, nên phải DIAL THẬT. Trả "ổn" theo tool_meta cho nó là
    # nút Test nói dối - đúng cái đã xảy ra: trang Ứng dụng xanh, mà hộp công cụ trống rỗng.
    if not mcp_client.co_server_de_dial(conn):
        tm = (conn.get("connector") or {}).get("tool_meta") or {}
        n = len((tm.get("read") or []) + (tm.get("write") or []) + (tm.get("danger") or []))
        return {"ok": True, "label": "", "tools": n, "error": ""}
    # Soát scope TRƯỚC khi dial: tool validate chỉ chạm một góc nhỏ của dịch vụ (Lịch dùng
    # list_calendars, chỉ cần scope danh sách lịch) nên token thiếu quyền vẫn cho Test màu xanh,
    # rồi user mới vỡ ra lúc nhờ tìm giờ trống. Kiểm tại đây thì báo đúng bệnh ngay từ trang Ứng dụng.
    if conn.get("auth") == "oauth":
        try:
            import oauth_mcp
            rep = oauth_mcp.scope_report(conn_id)
            if rep.get("missing"):
                return {"ok": False, "label": "", "tools": 0,
                        "error": localefmt.chu(
                            "Đăng nhập rồi nhưng token thiếu quyền: "
                            + ", ".join(oauth_mcp.short_scopes(rep["missing"]))
                            + ". Bấm Đăng nhập lại và tick đủ mọi ô quyền." + REVOKE_HINT,
                            "Signed in, but the token is missing permissions: "
                            + ", ".join(oauth_mcp.short_scopes(rep["missing"]))
                            + ". Press Sign in again and tick every permission box."
                            " If Google shows no permission boxes when you sign in again, that is"
                            " normal: permissions already granted are passed straight through. To"
                            " tick them again from scratch, remove Javis at"
                            " https://myaccount.google.com/permissions and then Connect again.")}
        except Exception as e:
            print(f"[hub scope] {e}", file=sys.stderr)
    spec = mcp_client._conn_spec(conn)
    try:
        spec["headers"].update(await mcp_client._oauth_headers(conn))
        import npx_cache
        npx_cache.start_reset(conn.get("id") or "")   # a person pressed Test: no wait left over from failed starts
        tools = await mcp_client.pool.list_tools(spec, fresh=True)   # the Test button reaches the server
    except Exception as e:
        if conn.get("connector_id") in ("composio", "zalo"):
            import connect_health
            kind, msg = connect_health.classify_error(f"{type(e).__name__}: {e}", conn)
            if kind == "auth":
                # A personal Zalo account signed out: the fix is a new QR scan, never a key or URL to check.
                return {"ok": False, "label": "", "tools": 0, "error": connect_health.shown(msg)}
        # Kèm nội dung lỗi thật: chỉ tên loại (vd "ValueError") thì không lần ra manh mối.
        # Giữ ĐUÔI chứ không giữ đầu: traceback Python để nguyên nhân ở dòng CUỐI, mà một
        # dòng "File .../.cache/uv/..." đã ~135 ký tự nên cắt [:160] từ đầu là NUỐT đúng
        # dòng "ModuleNotFoundError: ..." với mọi lỗi import của gói chạy qua uvx.
        chi_tiet = _said_of_key(conn, e)
        if len(chi_tiet) > 400:
            chi_tiet = "..." + chi_tiet[-400:]
        # Crash vì phụ thuộc của gói MCP thì bảo đi kiểm key là dẫn user đi sai hướng
        # có hệ thống (họ sẽ tạo lại key/service account mãi mà không bao giờ ra).
        la_loi_goi = any(k in chi_tiet for k in (
            "ModuleNotFoundError", "ImportError", "Traceback", "No module named"))
        goi_y = (localefmt.chu(
                    "Gói MCP này hỏng phụ thuộc - lỗi nằm ở gói, KHÔNG phải key của bạn. "
                    "Cần ghim phiên bản thư viện trong lệnh chạy (vd uvx --with 'mcp<2' ...).",
                    "This MCP package has a broken dependency - the fault is in the package, NOT your key. "
                    "Pin the library version in the run command (e.g. uvx --with 'mcp<2' ...).")
                 if la_loi_goi else localefmt.chu("Kiểm tra lại key/URL hoặc thử lại.",
                                                  "Check the key/URL again or try again."))
        return {"ok": False, "label": "", "tools": 0,
                "error": localefmt.chu("Không kết nối được (", "Could not connect (") + type(e).__name__
                         + (": " + chi_tiet if chi_tiet else "")
                         + "). " + goi_y}
    label = ""
    val = (conn.get("connector") or {}).get("validate")
    # The custom API tool returns HTTP errors as *data*. An owner-requested chat check
    # must distinguish those from a successful GET without ever returning the response body.
    check_http = api_test_path is not None and mcp_catalog.is_api_gateway(conn.get("connector"))
    if check_http:
        val = {"tool": "api_request", "args": {"method": "GET", "path": api_test_path}}
    listed = {str(t.get("name")) for t in tools or [] if isinstance(t, dict) and t.get("name")}
    if not check_http and val and val.get("tool") and listed and val["tool"] not in listed:
        # The server renamed or dropped the tool the card checks with. Calling it would fail with "tool not found" and
        # blame the owner's key, and the Connect flow deletes a connection whose check fails: a good key could no
        # longer be added at all. The tool list answered, so connect, and say so in the log for the catalog fix.
        print(f"[hub validate] {conn.get('label') or conn_id}: tool {val['tool']} is not listed, check skipped",
              file=sys.stderr)
        val = None
    if val and val.get("tool"):
        res = await mcp_client.pool.call_tool(spec, val["tool"], val.get("args") or {})
        if check_http:
            # http_api_mcp._render emits status first, even if _clip cuts a large body.
            match = re.match(r'^\s*\{\s*"status"\s*:\s*([0-9]{3})\s*[,}]', str(res))
            status = int(match[1]) if match else 0
            return {"ok": 200 <= status < 300, "status": status, "tools": len(tools)}
        if str(res).startswith("ERROR:"):
            # `stage`: the server answered and the real call turned the key down, as opposed to not reaching the
            # server at all. connect_health.note_key_check keeps only this kind of failure on the status light.
            return {"ok": False, "label": "", "tools": len(tools), "stage": "validate",
                    "error": _friendly_tool_error(_said_of_key(conn, res)[7:], conn_id)}
        label = _extract_label(str(res), val.get("label_paths"))
    return {"ok": True, "label": label, "tools": len(tools), "error": ""}
