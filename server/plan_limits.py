"""Plan usage limits (0.329.0): how much of the subscription's 5-hour and weekly allowance is used.

The composer ring shows these two meters for the brains that run on a plan the user already pays
for: Claude Code signed in to Pro/Max, and ChatGPT through Codex. Javis never reads either login
token, so the numbers come from what the two CLIs report on their own:

- Claude Code sends a `rate_limit_event` in its stream after each request (hooked by `cai_vao_claude_sdk`). `rate_limit_info.raw`
  carries `unifiedWindows.five_hour` and `.seven_day` (utilization 0-1, resetsAt in epoch seconds).
  Older CLIs send only the window that bound (`rateLimitType` plus `utilization`), merged here.
- Codex app-server sends `account/rateLimits/updated` (camelCase), and every `token_count` line of a
  Codex rollout file carries `rate_limits` (snake_case). Both are `primary` and `secondary` windows,
  told apart by their length in minutes (300 is the 5-hour one, 10080 the weekly one).

The last snapshot of each brain is kept in STATE_DIR/plan_limits.json, so the ring survives a
restart. A window whose reset time has passed reads as 0%: the plan has started a fresh window.

Grok Build and Antigravity report no meter at all (only token counts). For them, and for the two
above, `ghi_het` records the moment the CLI refused a turn for running out of plan quota (the chat
turn's limit detector calls it), so the ring can at least turn red then. It stays red until the
reset time the CLI gave, or for an hour when it gave none.

A refusal remembers the model it happened on (owner's report 20/11/2026: Claude Code on a Team plan, the ring red at
66% and 58% after a refusal on one model, and still red after switching to another). It goes when the owner picks a
model on purpose (`clear_het`, through main._clear_pin_limit) or when a later turn of the same brain succeeds
(`lift_het`). A success on ANOTHER model proves the refusal was that model's own limit: the refusal is then `scoped`,
the ring follows the meters, and only the model that was refused stays marked.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Optional

import config as cfgmod

NAM_GIO = "five_hour"
TUAN = "seven_day"
CANH_BAO = 50     # % from which the ring turns amber
SAT = 80          # % from which it turns red: close to the 5-hour or the weekly limit

MAX_ACCOUNTS = 40       # accounts of one plan whose last meter is kept (the Models page's rings)
HET_MAC_DINH_S = 3600   # how long "ran out" stays red when the CLI gave no reset time
# Claude Code limit windows that bind ONE model family (or its usage credits), not the whole plan: a rejection on one
# of them leaves every other model usable, so it never paints the plan red.
MODEL_WINDOWS = ("seven_day_opus", "seven_day_sonnet", "seven_day_overage_included", "overage")
# Engine names of the chat turn's limit detector (limit_learner) -> brain keys here.
BRAIN_THEO_ENGINE = {"claude-code": "claude", "codex": "codex", "grok-cli": "grok", "antigravity-cli": "agy"}
BRAINS = ("claude", "codex", "grok", "agy")
# Plain words a Grok or Antigravity error uses when the plan pushed back. Only checked for those two
# engines, after the shared detector found nothing: they print no fixed sentence for it.
_HET_RE = re.compile(r"usage\s+limit|rate[\s_-]?limit|too\s+many\s+requests|\b429\b|quota|resource[\s_]+exhausted"
                     r"|out\s+of\s+credits|limit\s+(?:reached|exceeded)", re.I)

_lock = threading.Lock()
_codex_cache: dict = {}   # path -> (mtime, snapshot) of the rollout last read


def _file() -> Path:
    return Path(cfgmod.STATE_DIR) / "plan_limits.json"


def _doc_file() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:   # noqa: BLE001 - missing or damaged: start over
        return {}


def _ghi_file(d: dict):
    p = _file()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def _so(x) -> Optional[float]:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _cua_so(pct, resets_at) -> Optional[dict]:
    p = _so(pct)
    if p is None:
        return None
    r = _so(resets_at)
    return {"pct": max(0.0, min(100.0, p)), "resets_at": int(r) if r else 0}


def tu_claude(info: dict) -> dict:
    """`rate_limit_info` of a Claude Code rate_limit_event (the raw dict) -> {five_hour, seven_day, status}."""
    info = info if isinstance(info, dict) else {}
    out = {"status": str(info.get("status") or ""), "limit_type": str(info.get("rateLimitType") or "")}
    uw = info.get("unifiedWindows")
    if isinstance(uw, dict):
        for k in (NAM_GIO, TUAN):
            w = uw.get(k)
            if isinstance(w, dict) and _so(w.get("utilization")) is not None:
                out[k] = _cua_so(_so(w.get("utilization")) * 100, w.get("resetsAt"))
    else:
        k = info.get("rateLimitType")
        u = _so(info.get("utilization"))
        if k in (NAM_GIO, TUAN) and u is not None:
            out[k] = _cua_so(u * 100, info.get("resetsAt"))
    return out


def tu_codex(snap: dict) -> dict:
    """Codex RateLimitSnapshot, camelCase (app-server) or snake_case (rollout) -> {five_hour, seven_day}."""
    snap = snap if isinstance(snap, dict) else {}
    snap = snap.get("rateLimits") if isinstance(snap.get("rateLimits"), dict) else snap
    out = {"status": "", "goi": str(snap.get("planType") or snap.get("plan_type") or "")}
    for ten, mac_dinh in (("primary", NAM_GIO), ("secondary", TUAN)):
        w = snap.get(ten)
        if not isinstance(w, dict):
            continue
        pct = w.get("usedPercent", w.get("used_percent"))
        phut = _so(w.get("windowDurationMins", w.get("window_minutes")))
        reset = w.get("resetsAt", w.get("resets_at"))
        if reset is None and _so(w.get("resets_in_seconds")) is not None:
            reset = time.time() + _so(w.get("resets_in_seconds"))
        k = mac_dinh if not phut else (NAM_GIO if phut <= 12 * 60 else TUAN)
        cs = _cua_so(pct, reset)
        if cs:
            out[k] = cs
    return out


def _usable_again(snap: dict, merged: dict, now: float) -> bool:
    """Does this report say the plan takes requests again? Claude Code states it in `status`.

    Codex sends no status, so its numbers decide: every window still running must read below the red mark (SAT).
    Usage inside a window only grows, so a low number after a refusal means the plan was reset. Merely "below
    100%" is not enough: the last report before the refusal reads just under it, and a rollout file can carry
    that report with a later timestamp."""
    status = str(snap.get("status") or "")
    if status:
        return status in ("allowed", "allowed_warning") or (
            status == "rejected" and str(snap.get("limit_type") or "") in MODEL_WINDOWS)
    live = [w for w in (merged.get(k) for k in (NAM_GIO, TUAN))
            if isinstance(w, dict) and not (w.get("resets_at") and w["resets_at"] <= now)]
    return bool(live) and all(float(w.get("pct") or 0) < SAT for w in live)


def claude_account_now() -> str:
    """The Claude account that should run now (plan_accounts.current), "" when it cannot be told. The Claude meter is
    kept for this account only: switching to another one must not show the old account's percentages and plan
    (customer report 2026-12-02: a Max account in first place still showed the Pro account's 71%)."""
    try:
        import plan_accounts
        if not plan_accounts.in_use("anthropic-cli"):
            return ""
        return str(plan_accounts.current(cfgmod.read_settings().get("model") or {}, "anthropic-cli") or "")
    except Exception:  # noqa: BLE001 - unknown: the meter behaves as before
        return ""


def ghi(brain: str, snap: dict, now: float = None, acc: str = ""):
    """Store one brain's snapshot. A window the report leaves out keeps its last value.

    A report measured AFTER a refusal that shows the plan usable again lifts that refusal (`het`): the owner
    reset the plan on the provider's site, or the window reopened early. Otherwise the ring stayed red and
    Javis's own work stayed paused until the reset time the old refusal named. A report measured before the
    refusal, or in the same second, never lifts it."""
    if not any(k in snap for k in (NAM_GIO, TUAN)):
        return
    now = time.time() if now is None else now
    with _lock:
        d = _doc_file()
        cu = d.get(brain) if isinstance(d.get(brain), dict) else {}
        if acc and cu.get("acc") and cu.get("acc") != acc:
            cu = {}        # another account's windows: start over, never mix two accounts' meters
        moi = dict(cu)
        moi.update({k: v for k, v in snap.items() if v not in (None, "")})
        if acc:
            moi["acc"] = acc
        if "status" in snap:
            moi["limit_type"] = str(snap.get("limit_type") or "")   # a later report naming no window clears the old one
        moi["at"] = int(now)
        h = moi.get("het")
        if isinstance(h, dict) and int(now) > int(h.get("at") or 0) and _usable_again(snap, moi, now):
            moi.pop("het", None)
        d[brain] = moi
        if acc:
            _keep_account(d, brain, acc, moi)
        _ghi_file(d)


def _forgotten_at(d: dict, brain: str, acc: str) -> int:
    """When this account's sign-in last changed (`forget_account`), 0 when it never did."""
    f = d.get("forgotten") if isinstance(d.get("forgotten"), dict) else {}
    f = f.get(brain) if isinstance(f.get(brain), dict) else {}
    try:
        return int(f.get(acc) or 0)
    except (TypeError, ValueError):
        return 0


def forget_account(provider: str, acc: str, now: float = None) -> None:
    """An account of a plan card was signed out, signed in again or removed: another login may stand behind the same id
    ("main"), so its old meter goes. The moment is kept too, because Codex's old session files stay on disk
    (`by_account` leaves out what was written before it). Never raises."""
    brain, acc = BRAIN_THEO_PROVIDER.get(str(provider or ""), ""), str(acc or "")
    if brain not in ("claude", "codex") or not acc:
        return
    try:
        with _lock:
            d = _doc_file()
            kept = d.get("accounts") if isinstance(d.get("accounts"), dict) else {}
            if isinstance(kept.get(brain), dict):
                kept[brain].pop(acc, None)
            b = d.get(brain)
            if isinstance(b, dict) and b.get("acc") == acc:
                d.pop(brain)
            f = d.get("forgotten") if isinstance(d.get("forgotten"), dict) else {}
            f = {k: v for k, v in f.items() if isinstance(v, dict)}
            rows = dict(f.get(brain) or {}, **{acc: int(time.time() if now is None else now)})
            f[brain] = dict(sorted(rows.items(), key=lambda kv: kv[1], reverse=True)[:MAX_ACCOUNTS])
            d["forgotten"] = f
            _ghi_file(d)
    except Exception as e:  # noqa: BLE001 - a meter must never stop a sign-in or a sign-out
        print(f"[plan limits] forget {provider}|{acc}: {type(e).__name__}: {e}", file=sys.stderr)


def _keep_account(d: dict, brain: str, acc: str, snap: dict) -> None:
    """2026-12-27: the last meter of EACH account, for the ring on every account row of the Models page. The brain's own
    entry (`d[brain]`) stays the running account's, as the composer ring needs. A window this report leaves out keeps the
    account's own last value, also after another account ran in between. The newest MAX_ACCOUNTS are kept."""
    if not isinstance(d.get("accounts"), dict):
        d["accounts"] = {}
    kept = d["accounts"].get(brain)
    kept = {k: v for k, v in kept.items() if isinstance(v, dict)} if isinstance(kept, dict) else {}
    kept[acc] = dict(kept.get(acc) or {}, **{k: snap[k] for k in (NAM_GIO, TUAN, "at", "goi") if k in snap})
    if len(kept) > MAX_ACCOUNTS:
        kept = dict(sorted(kept.items(), key=lambda kv: kv[1].get("at") or 0, reverse=True)[:MAX_ACCOUNTS])
    d["accounts"][brain] = kept


def la_het_han_muc(loi: str) -> bool:
    return bool(_HET_RE.search(str(loi or "")))


def ghi_het(engine: str, reset_epoch: float = 0.0, now: float = None, model: str = ""):
    """The CLI just refused a turn for plan quota: the ring turns red until the reset (or an hour).
    `model`: the model the refused turn ran on, "" when unknown."""
    brain = BRAIN_THEO_ENGINE.get(str(engine or ""), "")
    if not brain:
        return
    now = time.time() if now is None else now
    reset = float(reset_epoch or 0)
    reset = reset if reset > now else 0.0
    acc = claude_account_now() if brain == "claude" else ""
    with _lock:
        d = _doc_file()
        b = dict(d.get(brain) if isinstance(d.get(brain), dict) else {})
        if acc and b.get("acc") and b.get("acc") != acc:
            b = {}
        if acc:
            b["acc"] = acc
        b["het"] = {"at": int(now), "reset": int(reset), "until": int(reset or now + HET_MAC_DINH_S),
                    "model": str(model or "").strip()}
        d[brain] = b
        _ghi_file(d)


def model_key(model: str) -> str:
    """A model id reduced to what tells two picks apart: "claude-opus-5-5[1m]" and "opus-5-5" are one model."""
    m = str(model or "").strip().lower().split("/")[-1]
    m = re.sub(r"\[[^\]]*\]$", "", m)
    m = re.sub(r"[-@]\d{8}$", "", m)
    return m[len("claude-"):] if m.startswith("claude-") else m


def same_model(a: str, b: str) -> bool:
    """Could `a` and `b` be the same model? An alias ("opus", "fable") matches every version of its family, since
    the CLI resolves it on its own. Unknown ("") matches anything: no proof they differ."""
    ka, kb = model_key(a), model_key(b)
    if not ka or not kb or ka == kb:
        return True
    short, long_ = (ka, kb) if len(ka) < len(kb) else (kb, ka)
    return "-" not in short and long_.startswith(short + "-")


def _brain_of(name: str) -> str:
    n = str(name or "")
    return n if n in BRAINS else (BRAIN_THEO_PROVIDER.get(n) or BRAIN_THEO_ENGINE.get(n) or "")


def clear_het(name: str) -> bool:
    """The owner picked a model of this plan on purpose (main._clear_pin_limit): the refusal mark goes, as the routing
    mark does. A plan that is really still out refuses the next turn at once and the mark comes back. True when one
    was lifted. `name`: a brain key, provider id or engine name."""
    brain = _brain_of(name)
    if not brain:
        return False
    with _lock:
        d = _doc_file()
        b = d.get(brain)
        if not (isinstance(b, dict) and "het" in b):
            return False
        b = dict(b)
        b.pop("het", None)
        d[brain] = b
        _ghi_file(d)
    return True


def lift_het(name: str, model: str = "", since: float = 0.0) -> str:
    """A turn of this brain that STARTED at `since` just answered on `model`: the plan takes requests.

    A refusal on the same model (or one whose model is unknown) goes. A refusal on another model stays, marked
    `scoped`: that model hit a limit of its own, the plan does not need to look out of quota for it. A refusal
    recorded after the turn started is left alone (it may be this very turn's first route). Returns "lifted",
    "scoped" or ""."""
    brain = _brain_of(name)
    if not brain:
        return ""
    with _lock:
        d = _doc_file()
        b = d.get(brain)
        h = b.get("het") if isinstance(b, dict) else None
        if not isinstance(h, dict) or (since and int(h.get("at") or 0) >= int(since)):
            return ""
        b = dict(b)
        if same_model(h.get("model") or "", model):
            b.pop("het", None)
            out = "lifted"
        elif h.get("scoped"):
            return "scoped"
        else:
            b["het"] = dict(h, scoped=True)
            out = "scoped"
        d[brain] = b
        _ghi_file(d)
    return out


def claude_account_of(session_id: str) -> str:
    """The Claude account a turn RAN on, told by which account's folder keeps its thread (plan_accounts), "" when no
    folder has it. The account that should run now may be another one: the order changed or the account began to rest
    while the turn was still answering."""
    try:
        import plan_accounts
        if not plan_accounts.in_use("anthropic-cli"):
            return ""
        f = plan_accounts.claude_thread_owner(session_id)
        if not f:
            return ""
        return plan_accounts.MAIN if f == plan_accounts.default_home("anthropic-cli") else f.parent.name
    except Exception:  # noqa: BLE001 - unknown: the caller goes by the account that should run now
        return ""


def ghi_claude(info: dict, now: float = None, session_id: str = ""):
    """A meter Claude Code reported during the turn of `session_id`. One from an account that is no longer the running
    one is kept for that account's own ring and leaves the running account's meter alone."""
    snap, cur = tu_claude(info), claude_account_now()
    ran = claude_account_of(session_id) if session_id and cur else ""
    if not ran or ran == cur:
        ghi("claude", snap, now, acc=cur)
        return
    if not any(k in snap for k in (NAM_GIO, TUAN)):
        return
    with _lock:
        d = _doc_file()
        _keep_account(d, "claude", ran, dict({k: v for k, v in snap.items() if v not in (None, "")},
                                             at=int(time.time() if now is None else now)))
        _ghi_file(d)


def cai_vao_claude_sdk() -> bool:
    """Record Claude Code's rate_limit_event without editing claude_sdk_engine.py.

    That file is pinned by the native qualification evidence (improvement_claude.PROFILE_SOURCES,
    docs/superpowers/evidence/*-cli310.json), so any edit breaks its source hash. Its run loop calls
    the module-level `map_message` by name, so wrapping that name is enough: the wrapper stores the
    meter and returns exactly what the original returns. Idempotent; False when the SDK is absent."""
    try:
        import claude_sdk_engine as eng
    except Exception:  # noqa: BLE001 - no SDK: Claude Code runs another way, nothing to hook
        return False
    goc = eng.map_message
    if getattr(goc, "_plan_limits", False):
        return True

    def map_message(msg):
        if type(msg).__name__ == "RateLimitEvent":
            try:
                ghi_claude(getattr(msg.rate_limit_info, "raw", None) or {}, session_id=str(getattr(msg, "session_id", "") or ""))
            except Exception:  # noqa: BLE001 - a meter must never break a turn
                pass
        return goc(msg)
    map_message._plan_limits = True
    map_message.__wrapped__ = goc
    eng.map_message = map_message
    return True


def ghi_codex(snap: dict, now: float = None):
    ghi("codex", tu_codex(snap), now)


def _codex_dir() -> str:
    return os.getenv("JAVIS_CODEX_SESSIONS_DIR") or os.path.expanduser("~/.codex/sessions")


def _ngay_moi_nhat(goc: str, n: int) -> list:
    """The newest `n` day folders under sessions/YYYY/MM/DD, without listing every file of every day."""
    out = []

    def con(p):
        try:
            return sorted((x for x in os.listdir(p) if x.isdigit()), reverse=True)
        except OSError:
            return []
    for y in con(goc):
        for m in con(os.path.join(goc, y)):
            for d in con(os.path.join(goc, y, m)):
                out.append(os.path.join(goc, y, m, d))
                if len(out) >= n:
                    return out
    return out


def _doc_rollout(path: str) -> Optional[dict]:
    """The last `rate_limits` of one rollout file, read from its tail only."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            n = fh.tell()
            fh.seek(max(0, n - 262144))
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if '"rate_limits"' not in line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        p = obj.get("payload") if isinstance(obj, dict) else None
        if isinstance(p, dict) and p.get("type") == "token_count" and isinstance(p.get("rate_limits"), dict):
            s = tu_codex(p["rate_limits"])
            if NAM_GIO in s or TUAN in s:
                return s
    return None


def quet_codex(now: float = None) -> Optional[dict]:
    """Newest Codex rollout files (Codex used inside or outside Javis) -> the latest snapshot, if newer
    than what is stored. Only the 3 newest files are opened, and an unchanged file is not reread."""
    hit = _newest_rollout(_codex_dir())
    if not hit:
        return None
    mt, snap = hit
    if mt > ((_doc_file().get("codex") or {}).get("at") or 0):
        ghi("codex", snap, mt)
    return snap


def _newest_rollout(goc: str) -> Optional[tuple]:
    """(written at, snapshot) of the newest rollout file under `goc` that carries a meter. Only the 3 newest files are
    opened, and an unchanged file is not reread."""
    if not goc:
        return None
    try:
        files = []
        for ngay in _ngay_moi_nhat(goc, 2):   # YYYY/MM/DD folders: only the newest two days
            files += glob.glob(os.path.join(ngay, "rollout-*.jsonl"))
        files = sorted(files, key=os.path.getmtime, reverse=True)[:3]
    except OSError:
        return None
    for f in files:
        try:
            mt = os.path.getmtime(f)
        except OSError:
            continue
        hit = _codex_cache.get(f)
        snap = hit[1] if hit and hit[0] == mt else _doc_rollout(f)
        _codex_cache[f] = (mt, snap)
        if snap:
            return mt, snap
    return None


def muc(pct: float) -> str:
    return "bad" if pct >= SAT else ("warn" if pct >= CANH_BAO else "ok")


# Provider ids of the Models page -> brain keys here.
BRAIN_THEO_PROVIDER = {"anthropic-cli": "claude", "openai-oauth": "codex", "grok-cli": "grok",
                       "antigravity-cli": "agy"}


def side_pause(provider: str, now: float = None, model: str = "") -> dict:
    """Should the work Javis starts on its own (self-learning, suggestions, judges) wait on this plan?

    {"paused": bool, "pct": int, "resets_at": epoch or 0}. Paused while the 5-hour window is at SAT percent or
    more, or while the plan has refused a turn; it lifts by itself when the window resets. That work is the
    first thing to give up when the allowance runs low: the owner's own chat needs what is left (10/11/2026).
    A provider with no meter (an API key, a plan that reports none) is never paused here. A refusal proven to be one
    model's own limit (`scoped`) pauses only work on that model.
    """
    brain = BRAIN_THEO_PROVIDER.get(str(provider or ""))
    r = (doc(now).get(brain) if brain else None) or {}
    w = r.get(NAM_GIO) or {}
    pct = int(w.get("pct") or 0)
    h = r.get("het") or {}
    if h and not (h.get("scoped") and not (model and same_model(h.get("model") or "", model))):
        return {"paused": True, "pct": 100, "resets_at": int((r["het"] or {}).get("reset") or 0)}
    return {"paused": pct >= SAT, "pct": pct, "resets_at": int(w.get("resets_at") or 0)}


def _windows(b: dict, now: float) -> dict:
    """The 5-hour and weekly windows of one stored meter, a window past its reset read as empty again."""
    out = {}
    for k in (NAM_GIO, TUAN):
        w = b.get(k)
        if isinstance(w, dict):
            moi = bool(w.get("resets_at")) and w["resets_at"] <= now
            out[k] = {"pct": 0 if moi else round(float(w.get("pct") or 0)),
                      "resets_at": 0 if moi else int(w.get("resets_at") or 0), "moi": moi}
    return out


def doc(now: float = None) -> dict:
    """What the ring draws, per brain: each window's % (0 once its reset has passed), the worst level,
    and `het` while a refusal for plan quota is still in force. None when nothing is known yet."""
    now = time.time() if now is None else now
    d = _doc_file()
    out = {}
    cl = d.get("claude")
    acc_now = claude_account_now() if isinstance(cl, dict) and cl.get("acc") else ""
    for brain in BRAINS:
        b = d.get(brain)
        if not isinstance(b, dict):
            out[brain] = None
            continue
        if brain == "claude" and acc_now and b.get("acc") != acc_now:
            out[brain] = None      # measured on another Claude account than the one that runs now
            continue
        r = {"at": int(b.get("at") or 0), "status": str(b.get("status") or ""), "goi": str(b.get("goi") or "")}
        r.update(_windows(b, now))
        h = b.get("het")
        if isinstance(h, dict) and int(h.get("until") or 0) > now:
            r["het"] = {"at": int(h.get("at") or 0), "reset": int(h.get("reset") or 0),
                        "model": str(h.get("model") or ""), "scoped": bool(h.get("scoped"))}
        ds = [r[k]["pct"] for k in (NAM_GIO, TUAN) if k in r]
        if not ds and "het" not in r:
            out[brain] = None
            continue
        r["max"] = max(ds) if ds else 0
        r["muc"] = muc(r["max"])
        con_han = not ds or not all(r[k]["moi"] for k in (NAM_GIO, TUAN) if k in r)
        rejected = r["status"] == "rejected"
        if rejected and str(b.get("limit_type") or "") in MODEL_WINDOWS:
            rejected = False       # one model's own window (Opus, Sonnet, Fable credits): the plan still runs
            if con_han and r["muc"] == "ok":
                r["muc"] = "warn"
        if con_han and rejected:
            r["muc"] = "bad"       # the plan already refused a request in this window
        elif con_han and r["status"] == "allowed_warning" and r["muc"] == "ok":
            r["muc"] = "warn"
        # What the meters alone say: the composer falls back to these when the refusal was on another model.
        r["meter_muc"], r["meter_max"] = r["muc"], r["max"]
        if "het" in r and not r["het"]["scoped"]:
            r["muc"], r["max"] = "bad", 100   # the plan refused a turn: red and full, whatever the last meter said
        out[brain] = r
    return out


def by_account(accounts: dict, now: float = None) -> dict:
    """{account id: {five_hour, seven_day, max, muc, at, goi}} per brain, for the rings of the Models page (2026-12-27).

    `accounts` = {"claude": {id: None, ...}, "codex": {id: sessions folder, ...}}. Claude Code reports a meter while a
    turn runs, so its numbers are the ones `ghi` kept for that account. Codex writes them into the rollout files of the
    account that ran, so each account's own sessions folder is read. An account with nothing yet is left out: a row
    then shows an empty ring, never another account's numbers."""
    now = time.time() if now is None else now
    d = _doc_file()
    kept = d.get("accounts") if isinstance(d.get("accounts"), dict) else {}
    out = {}
    for brain, ids in (accounts or {}).items():
        mine = kept.get(brain) if isinstance(kept.get(brain), dict) else {}
        run = d.get(brain) if isinstance(d.get(brain), dict) else {}
        rows = {}
        for aid, folder in (ids or {}).items():
            b = _codex_account(folder) if brain == "codex" else mine.get(aid)
            if brain == "codex" and b and b["at"] <= _forgotten_at(d, brain, aid):
                b = None       # written by the login this account had before
            if not b and brain != "codex" and run.get("acc") == aid:
                b = run        # kept before this list existed
            if not isinstance(b, dict):
                continue
            w = _windows(b, now)
            if not w:
                continue
            top = max(x["pct"] for x in w.values())
            rows[aid] = dict(w, max=top, muc=muc(top), at=int(b.get("at") or 0), goi=ten_goi(b.get("goi") or "", brain))
        out[brain] = rows
    return out


def _codex_account(folder) -> Optional[dict]:
    """The newest meter in one Codex account's sessions folder, with when it was written."""
    hit = _newest_rollout(str(folder or ""))
    return dict(hit[1], at=int(hit[0])) if hit else None


def ten_goi(raw: str, nha: str = "") -> str:
    """Name a plan CODE the provider sent ("max" -> "Max", "chatgpt_plus" -> "Plus", "SuperGrok" stays).

    No name table in Javis's code (owner, 2026-11-04): vendors rename plans (Anthropic's Max 20x became
    Ultra on 2026-10-30 under the same code "max"; OpenAI sells the code "prolite" as Pro), so a table
    here goes stale the day they do. Order: the vendor's own name (callers try `ten_goi_claude` first),
    then javis-store's catalog for provider `nha` (`plan_names`, refreshed without a release), then the
    code itself, tidied. Empty stays empty: never a guess."""
    v = str(raw or "").strip()
    if not v:
        return ""
    if any(c.isupper() for c in v):
        return v
    for tien_to in ("chatgpt_", "claude_"):
        if v.lower().startswith(tien_to) and len(v) > len(tien_to):
            v = v[len(tien_to):]
    if nha:
        try:
            import plan_names
            tu_danh_ba = plan_names.ten(nha, v)
            if tu_danh_ba:
                return tu_danh_ba
        except Exception:  # noqa: BLE001
            pass
    return v.replace("_", " ").title()


def _ten_hop_le(v) -> bool:
    """Same rule the Claude CLI applies before it trusts `plan_display_name`: 1-40 characters, letters,
    digits, spaces and `.+-`, starting and ending on a letter or digit (`+` may end it)."""
    if not isinstance(v, str) or not 1 <= len(v) <= 40 or not v[0].isalnum():
        return False
    if len(v) > 1 and not (v[-1].isalnum() or v[-1] == "+"):
        return False
    return all(c.isalnum() or c in " .+-" for c in v)


def _file_claude_json(config_dir=None) -> list:
    """Where the Claude CLI keeps its global config: `$CLAUDE_CONFIG_DIR/.claude.json` when a config folder
    is set, else `~/.claude.json`. An extra account folder is checked first, then the file next to it."""
    d = str(config_dir or os.environ.get("CLAUDE_CONFIG_DIR") or "").strip()
    if d:
        base = Path(d).expanduser()
        return [base / ".claude.json", base.parent / ".claude.json"] if config_dir else [base / ".claude.json"]
    return [Path.home() / ".claude.json"]


def ten_goi_claude(config_dir=None, email: str = "") -> str:
    """The plan's name AS ANTHROPIC NAMES IT NOW ("Ultra", "Max", "Pro"), or "" when unknown.

    Claude Code fetches the account profile itself and stores `organization.plan_display_name` as
    `oauthAccount.planDisplayName` in its config file `.claude.json`. That file holds no token (the
    login lives in `.credentials.json` or the OS keyring), so Javis reads only that one field and never
    touches a credential. `email`: the account `claude auth status` reports; a config written by a
    different account is ignored instead of naming someone else's plan."""
    for f in _file_claude_json(config_dir):
        try:
            if not f.is_file():
                continue
            acc = (json.loads(f.read_text(encoding="utf-8")) or {}).get("oauthAccount") or {}
        except (OSError, ValueError, AttributeError):
            continue
        if not isinstance(acc, dict):
            continue
        cua = str(acc.get("emailAddress") or "").strip().lower()
        if email and cua and cua != str(email).strip().lower():
            continue
        ten = acc.get("planDisplayName")
        if _ten_hop_le(ten):
            return ten.strip()
        return ""
    return ""
