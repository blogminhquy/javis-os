"""Background work of an account that is not the owner (Javis Business v4, part "background work", C7).

What an account may create is its permission provider's answer to `access.background_level(who)`:
- "reminder": reminders (a text at a set time, or a job run at that time) and one-off Kanban jobs;
- "loop": the above, plus loops, in its own Sub Brain only;
- "": nothing. A provider that did not declare the "background" kind answers "" for everyone, so an older
  user-management plugin changes nothing: accounts create no background work, as before.

The rules every piece follows:
- The account is recorded on what it creates: a Kanban job's `user_id` column (identity.creator, as for every job), a
  reminder's `user_id` with `user_since` (accounts.since: the account record it belongs to, so an id removed and given
  out again inherits nothing), a loop file's `account: {id, since}` key. Accounts never write `Javis/` themselves
  (mcp_hub._account_write_refusal), so only these tools and the owner put that key there.
- A run of that work is stamped with the account and runs in the account's confined lane, never on the owner's
  background engine: `AccountEngine` hands the prompt to the runner main.py installs (`set_runner`), which is the
  account's own chat path (main._member_stream: hub tools only, no shell, connections capped at the account's levels
  by the hub, writes only where `access.brain_writable` says). The run's mode (suggest, auto, full) is the hub level of
  the list it gets and the most the hub serves its turn key; the account's connection levels cap it further. Its model
  is the account's own pick, else the owner's background model, on the owner's key or plan
  (main._member_background_cfg). Caps: MAX_REMINDERS, MAX_LOOPS, MAX_QUEUED_JOBS, MIN_REPEAT_MIN, one job running.
- Before every run the work is checked again (`hold_reason`): the account open, the same account record, the level
  still granted, the brain still open (a reminder), writable (a Kanban job) or its own Sub Brain (a loop). Held work
  is paused with the reason; it is never handed to the owner.
- Results go to the account only: the chat it was created from (`web:<session>` or its linked Telegram/Zalo chat),
  and its bell (main._notify_owner with the account's user_id, main._account_report_route). Any other recipient (an
  owner-edited chat_id, someone else's chat) falls back to the account's bell with a note (decision 2026-12-20).
- Its Kanban jobs on its own Sub Brain start without that board's orchestration switch while it holds a level: the
  grant is the owner's consent (tasks._own_board_account, decision 2026-12-20).
- An account lists, cancels and switches only its own items.

Never raises where it answers a question: anything unexpected is "no" (or a hold)."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, Optional

import access
import identity
import localefmt

REMINDER, LOOP = access.BACKGROUND_LEVELS          # "reminder", "loop"
_RANK = {"": 0, REMINDER: 1, LOOP: 2}
# What each kind of item needs. A one-off Kanban job is a "reminder"-level item.
NEED = {"reminder": REMINDER, "task": REMINDER, "loop": LOOP}

# Caps on what one account keeps live (C7 review, 2026-12-20): reminders pending or paused, loops, and Kanban jobs queued
# (triage, todo, ready); and the shortest repeat an account may set, in minutes (a cron, a reminder's repeat, a loop).
# One job of an account runs at a time (tasks.ACCOUNT_RUNNING_MAX).
MAX_REMINDERS = 20
MAX_LOOPS = 5
MAX_QUEUED_JOBS = 20
MIN_REPEAT_MIN = 15

# The plugin tools an account's chat turn may call for this, all from the bundled plugins below. Everything else a
# plugin registers stays out of an account's turn (mcp_hub, plugins_host). `javis_workflow` stays out, and since
# 2026-12-21 the plugin also refuses an account any run of a brain it may not open (`brain_open`), as not found.
TOOL_PLUGINS = {"javis_task": "javis-task", "javis_schedule": "javis-schedule"}
TOOLS = frozenset(TOOL_PLUGINS)
PLUGIN_SOURCE = "bundled"

# The engine runner main.py installs: async generator runner(user_id, brain_root, prompt, *, mode, tag, role,
# engine) yielding the engine contract's events ({"type": "text" | "tool_call" | "final" | "error", ...}).
_RUNNER: Optional[Callable] = None
# The features main.py hands over for listing and cancelling an account's items.
_FEATURES: dict = {}


def set_runner(fn: Optional[Callable]) -> None:
    global _RUNNER
    _RUNNER = fn


def bind(**features) -> None:
    """main.py: reminders=, loops=, tasks= (the running features), brains=() -> brains a scheduler visits."""
    _FEATURES.update({k: v for k, v in features.items() if v is not None})


def is_tool_of_plugin(name, slug, source) -> bool:
    """Is `name` one of the background tools, registered by its bundled plugin (not a look-alike from another plugin)."""
    name = str(name or "")
    return name in TOOLS and str(slug or "") == TOOL_PLUGINS[name] and str(source or "") == PLUGIN_SOURCE


def turn_account() -> str:
    """The account of the turn running now: its id, "" for the owner's turns and a customer bot's, identity.NO_ACCOUNT
    for a turn stamped with nobody."""
    import turn_context
    return identity.turn_account(turn_context.current())


def level(who) -> str:
    """access.background_level, "" for anything that is not an account id."""
    if not identity.clean_user_id(who):
        return ""
    return access.background_level(who)


def reaches(have, need) -> bool:
    return _RANK.get(str(have or ""), 0) >= _RANK.get(str(need or ""), 99) > 0


def may_create_any(who) -> bool:
    """May this account create any background work now (level "reminder" or more)."""
    return reaches(level(who), REMINDER)


def since(who) -> float:
    try:
        import accounts
        return accounts.since(who)
    except Exception:  # noqa: BLE001
        return 0.0


def _brain_facts(root) -> tuple:
    """(brains_dir, is_default, list name) of a brain folder, asked as an account's chat asks (main._member_brain)."""
    import default_brain
    import member_chat
    brains_dir = default_brain.brains_dir_from_env()
    try:
        is_default = Path(str(root)).resolve() == default_brain.path(brains_dir).resolve()
    except OSError:
        is_default = False
    return brains_dir, is_default, member_chat.brain_name(root, brains_dir, default=is_default)


def brain_open(who, root) -> bool:
    """May the account open this brain folder (its chat's question, the default brain included)."""
    try:
        import member_chat
        root = str(root or "")
        if not root:
            return False
        brains_dir, is_default, _name = _brain_facts(root)
        return not member_chat.brain_refusal(who, root, root, brains_dir, default=is_default)
    except Exception as e:  # noqa: BLE001
        print(f"[account_background] cannot tell whether a brain is open: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def brain_writable(who, root) -> bool:
    """May the account write into this brain folder (open, and access.brain_writable on its list name)."""
    try:
        if not brain_open(who, root):
            return False
        _d, _def, name = _brain_facts(str(root))
        return bool(name) and access.brain_writable(who, name)
    except Exception as e:  # noqa: BLE001
        print(f"[account_background] cannot tell whether a brain is writable: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def own_brain(who, root) -> bool:
    """Is this brain folder the account's own Sub Brain, and may it still write there."""
    try:
        import own_sub_brain
        return own_sub_brain.is_own_root(who, str(root or "")) and brain_writable(who, root)
    except Exception as e:  # noqa: BLE001
        print(f"[account_background] cannot tell whose Sub Brain this is: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def _brain_ok(who, kind, root) -> bool:
    if kind == "loop":
        return own_brain(who, root)
    if kind == "task":
        return brain_writable(who, root)
    return brain_open(who, root)


def create_refusal(who, kind, root) -> str:
    """Why the account may not create an item of `kind` ("reminder", "task", "loop") in brain folder `root` now, ""
    when it may. Asked by the tools before anything is written."""
    try:
        uid = identity.clean_user_id(who)
        if not uid or uid == identity.OWNER_ID:
            return localefmt.chu("Lượt này không thuộc tài khoản nào nên không tạo được việc nền.",
                                 "This turn belongs to no account, so it cannot create background work.")
        if not access.account_open(uid):
            return localefmt.chu("Tài khoản của bạn đang tạm dừng.", "Your account is on hold.")
        have = level(uid)
        if not have:
            return localefmt.chu("Tài khoản của bạn chưa được tạo việc nền. Nhờ chủ máy cấp quyền nếu cần.",
                                 "Your account may not create background work. Ask the owner if you need it.")
        if not reaches(have, NEED[kind]):
            return localefmt.chu("Tài khoản của bạn chỉ được đặt nhắc hẹn và việc một lần, chưa được tạo việc lặp.",
                                 "Your account may set reminders and one-off jobs, not repeating loops.")
        full = _cap_refusal(uid, kind)
        if full:
            return full
        if not _brain_ok(uid, kind, root):
            if kind == "loop":
                return localefmt.chu("Việc lặp chỉ tạo được trong bộ não riêng của bạn. Chuyển sang bộ não riêng rồi "
                                     "thử lại.", "A loop can only be made in your own sub brain. Switch to it and "
                                     "try again.")
            if kind == "task":
                return localefmt.chu("Bạn không được ghi vào bộ não này nên không giao việc ở đây được.",
                                     "You may not write in this brain, so you cannot queue a job here.")
            return localefmt.chu("Bạn không mở được bộ não này.", "You cannot open this brain.")
        return ""
    except Exception as e:  # noqa: BLE001
        print(f"[account_background] create check failed, refusing: {type(e).__name__}: {e}", file=sys.stderr)
        return localefmt.chu("Chưa kiểm tra được quyền, chưa tạo gì.", "Could not check access, nothing was created.")


_CREATE_LOCKS: dict = {}


def create_lock(uid):
    """One asyncio lock per account (and event loop): the tools hold it around their cap check and the write, so two
    creates of one account at once cannot both pass the check and go one over a cap."""
    import asyncio
    key = (id(asyncio.get_running_loop()), identity.clean_user_id(uid))
    lock = _CREATE_LOCKS.get(key)
    if lock is None:
        if len(_CREATE_LOCKS) > 500:
            _CREATE_LOCKS.clear()
        lock = _CREATE_LOCKS[key] = asyncio.Lock()
    return lock


def counts(uid) -> dict:
    """{"reminder": live reminders, "loop": loops, "task": queued jobs} of this account, every brain."""
    items = own_items(uid)
    tf = _FEATURES.get("tasks")
    queued = tf.store.user_counts(uid)["queued"] if tf is not None else 0
    return {"reminder": len(items["reminders"]), "loop": len(items["loops"]), "task": queued}


def _cap_refusal(uid, kind) -> str:
    """Why this account may not add one more item of `kind`: it already keeps the most allowed. "" when it may."""
    limit = {"reminder": MAX_REMINDERS, "loop": MAX_LOOPS, "task": MAX_QUEUED_JOBS}[kind]
    if counts(uid)[kind] < limit:
        return ""
    if kind == "loop":
        return localefmt.chu(f"Bạn đã có {limit} việc lặp, mức tối đa. Huỷ bớt một việc rồi tạo lại.",
                             f"You already have {limit} loops, the most allowed. Cancel one, then try again.")
    if kind == "task":
        return localefmt.chu(f"Bạn đã có {limit} việc đang chờ chạy, mức tối đa. Chờ bớt hoặc huỷ bớt rồi giao lại.",
                             f"You already have {limit} jobs waiting to run, the most allowed. Wait or cancel one, "
                             "then try again.")
    return localefmt.chu(f"Bạn đã có {limit} nhắc hẹn, mức tối đa. Huỷ bớt một nhắc hẹn rồi đặt lại.",
                         f"You already have {limit} reminders, the most allowed. Cancel one, then try again.")


def repeat_refusal(*, cron="", repeat_min=0, interval_min=0) -> str:
    """Why a repeat is too frequent for an account (under MIN_REPEAT_MIN minutes), "" when it is fine. A cron is judged
    by the shortest gap between its next runs."""
    short = localefmt.chu(f"Việc của tài khoản lặp lại thưa nhất {MIN_REPEAT_MIN} phút một lần. Chọn lịch thưa hơn.",
                          f"An account's work repeats at most every {MIN_REPEAT_MIN} minutes. Choose a slower schedule.")
    try:
        for n in (repeat_min, interval_min):
            if n and float(n) < MIN_REPEAT_MIN:
                return short
        if cron:
            import time as _time
            import cron_util
            import reminders
            tz = reminders.VN_TZ()
            t, prev = _time.time(), None
            for _ in range(48):
                t = cron_util.cron_next(str(cron), t, tz)
                if prev is not None and t - prev < MIN_REPEAT_MIN * 60:
                    return short
                prev = t
    except Exception:  # noqa: BLE001 - a cron the store cannot read is refused by the store itself
        return ""
    return ""


def hold_reason(user_id, kind, root, user_since=None) -> str:
    """Why an account's item of `kind` may not run now, "" when it may. `user_since`: the account record stored on the
    item (None skips that check, a Kanban job moves to a removed id instead). Asked at every run."""
    try:
        uid = identity.clean_user_id(user_id)
        if not uid or uid == identity.OWNER_ID:
            return localefmt.chu("Tạm dừng: việc này không thuộc tài khoản nào.", "Paused: this job belongs to no account.")
        if not access.account_open(uid):
            return localefmt.chu("Tạm dừng: tài khoản này bị khoá, đã xoá hoặc chưa bật quản lý người dùng.",
                                 "Paused: this account is locked, removed, or user management is off.")
        if user_since is not None and float(user_since or 0) != since(uid):
            return localefmt.chu("Tạm dừng: tài khoản tạo việc này không còn nữa.",
                                 "Paused: the account that made this job no longer exists.")
        if not reaches(level(uid), NEED[kind]):
            return localefmt.chu("Tạm dừng: tài khoản này không còn được chạy loại việc nền này.",
                                 "Paused: this account may no longer run this kind of background work.")
        if not _brain_ok(uid, kind, root):
            return localefmt.chu("Tạm dừng: tài khoản này không còn được dùng bộ não của việc này.",
                                 "Paused: this account may no longer use this job's brain.")
        return ""
    except Exception as e:  # noqa: BLE001 - in doubt the work waits
        print(f"[account_background] hold check failed, holding: {type(e).__name__}: {e}", file=sys.stderr)
        return localefmt.chu("Tạm dừng: chưa kiểm tra được quyền.", "Paused: access could not be checked.")


def origin_chat() -> tuple:
    """(chat, session) the result of work created in this turn goes to, read from what the host set on the turn:
    a dashboard turn's own chat ("web:<session>"), an account's channel turn's linked chat (its Telegram id or
    "zalo:<id>"), a background run's job chat. The model never chooses it."""
    import turn_context
    t = turn_context.current() or {}
    sid = str(t.get("session_id") or "").strip()
    channel = str(t.get("kenh") or "")
    if channel == "dashboard" and sid:
        return "web:" + sid, sid
    if channel in ("telegram", "zalo") and sid:
        return str(t.get("chat_id") or "").strip() or ("web:" + sid), sid
    job_chat = str(t.get("job_chat") or t.get("chat_id") or "").strip()
    return (job_chat if job_chat.startswith("web:") else ""), ""


class AccountEngine:
    """An engine with the background engine contract (`query(prompt)` yielding events, `is_available()`), running
    every prompt in the account's confined lane through the installed runner. Built in place of the owner's
    background engine wherever an account's work runs (tasks, reminders, loops), so specifier, worker and checker
    alike never get the owner's shell, plan or connections. Other code may set attributes on it (effort, tag,
    disallowed_tools...); they change nothing."""

    provider = ""
    model = ""

    def __init__(self, user_id, brain_root, mode="full", tag="account", role=""):
        self.user_id = identity.clean_user_id(user_id)
        self.brain_root = str(brain_root or "")
        self.javis_vault = self.brain_root
        self.javis_mode = mode if mode in ("suggest", "auto", "full") else "suggest"
        self.tag = tag
        self.role = str(role or "")
        self.session_id = None
        # The background time cap (JAVIS_BG_MAX_WALL_S, aux_engine.bg_max_wall_s); 0 = none. Callers may set it again.
        try:
            import aux_engine
            self.max_wall_s = float(aux_engine.bg_max_wall_s() or 0)
        except Exception:  # noqa: BLE001
            self.max_wall_s = 0
        self.disallowed_tools = None

    def is_available(self) -> bool:
        return _RUNNER is not None and bool(self.user_id)

    def reset_session(self):
        self.session_id = None

    async def query(self, prompt):
        if _RUNNER is None or not self.user_id:
            yield {"type": "error", "content": localefmt.chu("Chưa chạy được việc của tài khoản này.",
                                                              "Work of this account cannot run yet.")}
            return
        import asyncio
        cap = float(self.max_wall_s or 0)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + cap
        agen = _RUNNER(self.user_id, self.brain_root, str(prompt or ""), mode=self.javis_mode,
                       tag=self.tag, role=self.role, engine=self)
        # The runner binds its turn in its first step and resets it in its `finally`, so the whole generator must run
        # in ONE context: a pump task reads it start to end and feeds a queue. Waiting with a timeout on each step
        # instead (asyncio.wait_for on __anext__) runs every step in a fresh task with a copied context on Python
        # 3.10/3.11: the binding is lost after the first step and the reset raises. On the cap the pump is cancelled,
        # so the runner's cleanup runs in its own context too.
        queue: asyncio.Queue = asyncio.Queue()
        done = object()

        async def pump():
            try:
                async for ev in agen:
                    queue.put_nowait(ev)
                queue.put_nowait(done)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - handed to the reader, which reports a failed run
                queue.put_nowait(e)

        task = asyncio.create_task(pump())
        try:
            while True:
                if cap > 0:
                    left = deadline - loop.time()
                    if left <= 0:
                        raise asyncio.TimeoutError
                    item = await asyncio.wait_for(queue.get(), left)
                else:
                    item = await queue.get()
                if item is done:
                    return
                if isinstance(item, BaseException):
                    raise item
                yield item
        except asyncio.TimeoutError:
            secs = max(1, round(cap))
            yield {"type": "error", "content": localefmt.chu(f"Việc chạy quá {secs} giây nên đã dừng.",
                                                              f"The run went past {secs} seconds and was stopped.")}
        except Exception as e:  # noqa: BLE001 - an engine error is a failed run, never a crash of the worker
            print(f"[account_background] run of {self.user_id} failed: {type(e).__name__}: {e}", file=sys.stderr)
            yield {"type": "error", "content": localefmt.chu("Việc chạy lỗi.", "The run failed.")}
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def engine_for_turn(brain_root, mode, tag, role="") -> Optional[AccountEngine]:
    """An AccountEngine when the turn bound now runs for an account (a runner stamped it), else None: the caller then
    builds the owner's engine as before."""
    who = turn_account()
    if not who:
        return None
    return AccountEngine(who if who != identity.NO_ACCOUNT else "", brain_root, mode, tag, role)


# ---------------------------------------------------------------- an account's own items, for its page and its tools

def _brains() -> list:
    fn = _FEATURES.get("brains")
    try:
        return list(fn() or []) if fn else []
    except Exception:  # noqa: BLE001
        return []


def _brain_label(root) -> str:
    try:
        _d, _def, name = _brain_facts(root)
        return name or Path(str(root)).name
    except Exception:  # noqa: BLE001
        return Path(str(root)).name


def mine(rem_or_loop: dict, uid: str) -> bool:
    """Does this stored reminder (`user_id`, `user_since`) or loop (`account`, `account_since`) belong to `uid`."""
    uid = identity.clean_user_id(uid)
    if not uid or uid == identity.OWNER_ID or not isinstance(rem_or_loop, dict):
        return False
    owner = rem_or_loop.get("user_id") if "user_id" in rem_or_loop else rem_or_loop.get("account")
    stamp = rem_or_loop.get("user_since") if "user_id" in rem_or_loop else rem_or_loop.get("account_since")
    return identity.clean_user_id(owner) == uid and float(stamp or 0) == since(uid)


def own_items(uid) -> dict:
    """{"reminders": [...], "loops": [...], "tasks": [...]} of this account, every brain. Blocking: run in a thread."""
    uid = identity.clean_user_id(uid)
    out = {"reminders": [], "loops": [], "tasks": []}
    if not uid or uid == identity.OWNER_ID:
        return out
    rf, lf, tf = _FEATURES.get("reminders"), _FEATURES.get("loops"), _FEATURES.get("tasks")
    seen = set()
    held = bool(identity.held_viewer(uid))      # an administrator looking (account_view.py): only the brains both may open
    for brain in _brains():
        try:
            root = str(Path(rf.deps.brain_root(brain) if rf else lf.deps.brain_root(brain)).resolve())
        except Exception:  # noqa: BLE001
            continue
        if root in seen or held and not brain_open(uid, root):
            continue
        seen.add(root)
        label = _brain_label(root)
        if rf is not None:
            try:
                for r in rf._load(root).get("reminders", []):
                    if r.get("status") in ("pending", "paused") and mine(r, uid):
                        v = rf._view(r)
                        out["reminders"].append({
                            "id": v.get("id"), "brain": root, "brain_name": label,
                            "title": str(v.get("label") or v.get("text") or "")[:160], "status": v.get("status"),
                            "due_human": v.get("due_human") or "", "cron_human": v.get("cron_human") or "",
                            "paused_reason": str(r.get("paused_reason") or "")})
            except Exception as e:  # noqa: BLE001
                print(f"[account_background] reminders of {root}: {type(e).__name__}: {e}", file=sys.stderr)
        if lf is not None:
            try:
                st_all = lf.read_state(root)
                for lp in lf.list_loops(root):
                    if mine(lp, uid):
                        st = st_all.get(lp["slug"], {})
                        out["loops"].append({
                            "id": lp["slug"], "brain": root, "brain_name": label, "title": lp["name"][:160],
                            "enabled": bool(lp["enabled"]), "interval_min": lp["interval_min"], "mode": lp["mode"],
                            "paused_reason": str(st.get("auto_paused_reason") or "")})
            except Exception as e:  # noqa: BLE001
                print(f"[account_background] loops of {root}: {type(e).__name__}: {e}", file=sys.stderr)
    if tf is not None:
        try:
            for t in tf.store.user_tasks(uid):
                if held and not brain_open(uid, t["brain_root"]):
                    continue
                out["tasks"].append({"id": t["id"], "brain": t["brain_root"], "brain_name": _brain_label(t["brain_root"]),
                                     "title": str(t.get("title") or "")[:160], "status": t.get("status") or "",
                                     # handed over from someone who left (handover.py): it waits to be read
                                     "handover": t.get("status") == "blocked" and t.get("block_kind") == "handover"})
        except Exception as e:  # noqa: BLE001
            print(f"[account_background] jobs of {uid}: {type(e).__name__}: {e}", file=sys.stderr)
    return out


def _holds(root, uid, kind, item_id) -> bool:
    """Does brain folder `root` keep this account's own `kind` item ("reminder" or "loop") with id `item_id`."""
    try:
        if kind == "reminder":
            rf = _FEATURES.get("reminders")
            r = next((x for x in rf._load(root).get("reminders", []) if x.get("id") == item_id), None) if rf else None
            return bool(r) and mine(r, uid)
        if kind == "loop":
            lf = _FEATURES.get("loops")
            lp = lf.get_loop(root, item_id) if lf else None
            return bool(lp) and mine(lp, uid)
    except Exception:  # noqa: BLE001
        return False
    return False


def _find_root(brain, uid="", kind="", item_id="") -> str:
    """A brain folder the scheduler knows, matched by its resolved path (the tools) or by its name in the brain list
    (the account's page, which never sees a path); "" when it is none of them. Two brains may share a list name: then
    the one that keeps this account's item (`uid`, `kind`, `item_id`) is the one, and "" when none or both do."""
    want = str(brain or "")
    if not want:
        return ""
    rf, lf = _FEATURES.get("reminders"), _FEATURES.get("loops")
    try:
        want_r = str(Path(want).resolve()) if Path(want).is_absolute() else ""
    except OSError:
        want_r = ""
    named = []
    for b in _brains():
        try:
            root = str(Path(rf.deps.brain_root(b) if rf else lf.deps.brain_root(b)).resolve())
        except Exception:  # noqa: BLE001
            continue
        if want_r and root == want_r:
            return root
        if not want_r and _brain_label(root) == want and root not in named:
            named.append(root)
    if len(named) > 1 and uid and kind and item_id:
        named = [r for r in named if _holds(r, uid, kind, item_id)]
    return named[0] if len(named) == 1 else ""


async def cancel(uid, kind, brain, item_id) -> dict:
    """Cancel one of this account's own items: a reminder, a loop (its file is removed) or a Kanban job. Anything that
    is not its own reads as not found."""
    import asyncio
    uid = identity.clean_user_id(uid)
    item_id = str(item_id or "")
    missing = {"ok": False, "code": "not_found", "error": localefmt.chu("Không thấy việc này.", "No such item.")}
    if not uid or uid == identity.OWNER_ID or not item_id:
        return missing
    if kind == "task":
        tf = _FEATURES.get("tasks")
        task = await asyncio.to_thread(tf.store.get_task, item_id) if tf else None
        if not task or identity.clean_user_id(task.get("user_id")) != uid:
            return missing
        res = await tf.cancel(item_id, reason="", by="account")
        return {"ok": bool(res.get("ok")), "error": res.get("error") or ""}
    root = await asyncio.to_thread(_find_root, brain, uid, kind, item_id)
    if not root:
        return missing
    if kind == "reminder":
        rf = _FEATURES.get("reminders")
        if rf is None:
            return missing

        def go():
            r = next((x for x in rf._load(root).get("reminders", []) if x.get("id") == item_id), None)
            return bool(r) and mine(r, uid)
        if not await asyncio.to_thread(go):
            return missing
        async with rf._io:
            ok = rf.cancel(root, item_id)
        return {"ok": bool(ok)}
    if kind == "loop":
        lf = _FEATURES.get("loops")
        if lf is None:
            return missing

        def go_loop():
            lp = lf.get_loop(root, item_id)
            return bool(lp) and mine(lp, uid) and lf.delete_loop(root, item_id)
        return {"ok": True} if await asyncio.to_thread(go_loop) else missing
    return missing


async def switch_loop(uid, brain, slug, on: bool) -> dict:
    """Switch one of this account's own loops on or off. Switching on clears a pause and asks the hold check first,
    so a loop whose level or brain was taken back does not come back on."""
    import asyncio
    uid = identity.clean_user_id(uid)
    lf = _FEATURES.get("loops")
    missing = {"ok": False, "code": "not_found", "error": localefmt.chu("Không thấy việc này.", "No such item.")}
    if not uid or uid == identity.OWNER_ID or lf is None:
        return missing
    root = await asyncio.to_thread(_find_root, brain, uid, "loop", str(slug or ""))
    if not root:
        return missing

    def go():
        lp = lf.get_loop(root, str(slug or ""))
        if not lp or not mine(lp, uid):
            return missing
        if on:
            why = hold_reason(uid, "loop", root, lp.get("account_since"))
            if why:
                return {"ok": False, "code": "held", "error": why}
        if bool(lp["enabled"]) != bool(on):
            lf.toggle(root, lp["slug"])
        if on:
            lf._update_state(root, lp["slug"], auto_paused_reason="", fail_streak=0)
        return {"ok": True, "enabled": bool(on)}
    return await asyncio.to_thread(go)


async def release_task(uid, brain, tid) -> dict:
    """A job handed to this account from someone who left (handover.py) was read: it goes back to what it was before,
    once the hold check allows it. Only a handed-over job of this account."""
    import asyncio
    uid = identity.clean_user_id(uid)
    tf = _FEATURES.get("tasks")
    missing = {"ok": False, "code": "not_found", "error": localefmt.chu("Không thấy việc này.", "No such item.")}
    if not uid or uid == identity.OWNER_ID or tf is None:
        return missing
    task = await asyncio.to_thread(tf.store.get_task, str(tid or ""))
    if (not task or task.get("user_id") != uid or task.get("status") != "blocked"
            or task.get("block_kind") != "handover" or _brain_label(task.get("brain_root") or "") != str(brain or "")):
        return missing
    why = await asyncio.to_thread(hold_reason, uid, "task", task.get("brain_root") or "")
    if why:
        return {"ok": False, "code": "held", "error": why}
    status = await asyncio.to_thread(tf.store.release_handover, task["id"], uid)
    if status is None:
        return missing
    if hasattr(tf, "wake"):
        tf.wake()
    return {"ok": True, "status": status}


async def switch_reminder(uid, brain, rid, on: bool) -> dict:
    """Pause or resume one of this account's own reminders. Resuming asks the hold check first."""
    import asyncio
    uid = identity.clean_user_id(uid)
    rf = _FEATURES.get("reminders")
    missing = {"ok": False, "code": "not_found", "error": localefmt.chu("Không thấy việc này.", "No such item.")}
    if not uid or uid == identity.OWNER_ID or rf is None:
        return missing
    root = await asyncio.to_thread(_find_root, brain, uid, "reminder", str(rid or ""))
    if not root:
        return missing

    def find():
        return next((x for x in rf._load(root).get("reminders", []) if x.get("id") == str(rid or "")), None)
    r = await asyncio.to_thread(find)
    if not r or not mine(r, uid):
        return missing
    if on:
        why = await asyncio.to_thread(hold_reason, uid, "reminder", root, r.get("user_since"))
        if why:
            return {"ok": False, "code": "held", "error": why}
    async with rf._io:
        res = rf.pause(root, str(rid), not on)
    return {"ok": bool(res.get("ok")), "error": str(res.get("error") or "")}


async def create_reminder(uid, brain_root, text, *, label="", mode="task", chat_id="", job_level="", remember_last=False,
                          time_fields=None) -> dict:
    """A reminder made by this account in its turn (javis_schedule), in the reminder store of `brain_root`: stamped
    with the account and its record (`user_id`, `user_since`), reported to `chat_id` (the turn's own chat, chosen by
    the host). Allowed without the owner's Telegram: the result goes to the account's chat and bell. Returns the
    stored reminder's view, or {"error"}. The caller checked `create_refusal` first."""
    rf = _FEATURES.get("reminders")
    uid = identity.clean_user_id(uid)
    if rf is None or not uid or uid == identity.OWNER_ID:
        return {"error": localefmt.chu("Kho nhắc hẹn chưa sẵn sàng.", "The reminder store is not ready.")}
    kw = {k: v for k, v in (time_fields or {}).items() if k in ("delay_min", "at", "due_at", "cron", "repeat_min")}
    why = repeat_refusal(cron=kw.get("cron") or "", repeat_min=kw.get("repeat_min") or 0)
    if why:
        return {"error": why}
    try:
        rem = await rf.create(brain_root, str(text or ""), label=str(label or "")[:120],
                              mode=mode if mode in ("notify", "task") else "task", chat_id=str(chat_id or ""),
                              created_by="javis_schedule", allow_no_channel=True, muc_quyen=job_level or None,
                              remember_last=bool(remember_last) and mode == "task", origin_chat=str(chat_id or ""),
                              user_id=uid, user_since=since(uid), **kw)
    except ValueError as e:
        return {"error": str(e)}
    except Exception as e:  # noqa: BLE001
        print(f"[account_background] reminder of {uid} not made: {type(e).__name__}: {e}", file=sys.stderr)
        return {"error": localefmt.chu("Không tạo được nhắc hẹn.", "The reminder could not be made.")}
    return rf._view(rem)


def own_in_brain(uid, brain_root) -> dict:
    """{"reminders": [...], "loops": [...]} of this account in one brain, for javis_schedule op=list."""
    out = own_items(uid)
    try:
        want = str(Path(str(brain_root)).resolve())
    except OSError:
        return {"reminders": [], "loops": []}
    return {k: [x for x in out[k] if x.get("brain") == want] for k in ("reminders", "loops")}
