"""Chọn ĐƯỜNG GỌI cho nút mic (docs/dev/2026-10-voice-call-spec.md mục 3.1, 0.65.18).

Bấm mic là gọi Javis. Cuộc gọi chạy bằng một trong ba đường, máy tự chọn theo thứ tự:
  chatgpt - ChatGPT Live qua gói ChatGPT (Codex app-server, không cần key);
  api     - Live qua API key (Gemini Live, OpenAI Realtime, GPT-Live);
  basic   - Cơ bản: Web Speech + tai nghe lại + Làn nhanh hay bộ não chính + giọng Edge.

Khoá `voice.call_engine` = auto | chatgpt | api | basic, thiếu là auto. Chọn tay mà đường đó không
chạy được thì rơi xuống đường kế tiếp và báo lý do, giống voice_ear.select_ear. Khoá cũ
`voice.mode = live` với một nhà cung cấp API là người dùng đã CHỌN Live API: giữ nguyên lựa chọn
đó, auto không được âm thầm đổi giọng và nhà cung cấp họ đã quen.
"""
from __future__ import annotations

import codex_realtime
import model_routing
import voice_brain

ENGINES = ("auto", "chatgpt", "api", "basic")
API_PROVIDERS = ("gemini", "openai", "gpt-live")
_API_KEY = {"gemini": "gemini_api_key", "openai": "openai_api_key", "gpt-live": "openai_api_key"}


def setting(cfg: dict) -> str:
    v = (cfg or {}).get("voice") or {}
    eng = v.get("call_engine")
    if eng in ENGINES:
        return eng
    if v.get("mode") == "live":
        prov = str(v.get("live_provider") or "")
        if prov == "chatgpt":
            return "chatgpt"
        if prov in API_PROVIDERS:
            return "api"
    return "auto"


def _api_provider(cfg: dict) -> str:
    """Nhà cung cấp Live qua API dùng được: cái người dùng đã chọn nếu có key, không thì cái đầu tiên có key."""
    v = (cfg or {}).get("voice") or {}
    m = (cfg or {}).get("model") or {}
    pref = str(v.get("live_provider") or "")
    order = ([pref] if pref in API_PROVIDERS else []) + [p for p in API_PROVIDERS if p != pref]
    for p in order:
        if str(m.get(_API_KEY[p]) or "").strip():
            return p
    return ""


def _basic_mode(cfg: dict) -> str:
    """fast khi đường Cơ bản có bộ não giọng: đã chọn từ bản cũ, hoặc máy tự chọn bộ não đầu tiên
    sẵn trên gói (voice_brain.auto_brain, 0.65.19). Không có thì standard: tin đi bộ não chính."""
    v = (cfg or {}).get("voice") or {}
    if v.get("mode") == "standard":
        return "standard"
    return "fast" if voice_brain.config_from_settings(cfg).get("provider") else "standard"


PLAN = "openai-oauth"


def chatgpt_account(cfg: dict):
    """The ChatGPT account a ChatGPT Live call runs on now ({'id', ...}), or None when every account of the ChatGPT
    card is out of quota (resting), switched off or signed out.

    Owner's report 06/11/2026: once ChatGPT ran out, every call still opened ChatGPT Live, failed with "You've hit your
    usage limit" and stayed there, instead of moving to the plan's next account or to the next path. An account that
    runs out in a call or in chat rests (model_routing.mark_rest) until its reset time, so it is skipped here."""
    m = (cfg or {}).get("model") or {}
    try:
        import plan_accounts
        return plan_accounts.pick(m, PLAN)
    except Exception:   # noqa: BLE001 - choosing an account must never stop a call
        return {"id": "main", "label": "", "enabled": True}


def call_refused(cfg: dict) -> bool:
    """Whether OpenAI just refused a call to every ChatGPT account that could take one (codex_realtime.mark_refused).
    Only calls skip them: chat on the same account keeps working, so this never rests the account itself."""
    try:
        return codex_realtime.live_account((cfg or {}).get("model") or {}) is None
    except Exception:   # noqa: BLE001 - choosing an account must never stop a call
        return False


def chatgpt_in_use_order(cfg: dict) -> bool:
    """Whether ChatGPT is one of the brains the owner runs on: the MAIN card, or signed in on the Models page, which
    puts its card in the usage order (docs/dev/2026-10-model-routing-spec.md 2.1: the order holds exactly the
    signed-in cards, a new one joins at the end).

    GitHub issue 1315 (point 4): a Codex sign-in that lives only on this machine (`codex login`, a token file left
    behind) made the Automatic call path open ChatGPT Live, so small talk was answered by ChatGPT although the owner
    never put ChatGPT in the model order. Spec 3.1 asks for ChatGPT connected on the Models page. The stored `order`
    list alone is not the test: an OAuth sign-in does not write it, yet the Models page shows that card in the order."""
    m = (cfg or {}).get("model") or {}
    if model_routing.main_provider(m) == PLAN:
        return True
    o = m.get("openai_oauth") or {}
    if o.get("access_token") or o.get("refresh_token"):
        return True
    try:    # extra ChatGPT accounts added on the Models page count as connected there too
        import plan_accounts
        return bool(plan_accounts.has_extra(m, PLAN))
    except Exception:   # noqa: BLE001 - deciding the call path must never stop a call
        return False


def select_call_engine(cfg: dict) -> dict:
    """{"engine", "live_provider", "voice_mode", "basic_mode", "setting", "reason", "detail"}.

    voice_mode là thứ trình duyệt dùng: "live" cho chatgpt/api, "fast"/"standard" cho basic.
    reason: auto | auto_api | auto_basic | chosen | chosen_unavailable. detail: vì sao ChatGPT
    Live chưa dùng được (no_cli | no_login | old_cli | quota | refused | locked) khi điều đó làm đường gọi rơi xuống.
    """
    choice = setting(cfg)
    chat_ok, why = codex_realtime.realtime_available(cfg)
    if chat_ok and chatgpt_account(cfg) is None:
        chat_ok, why = False, "quota"   # every ChatGPT account is out of quota until its reset time
    if chat_ok and call_refused(cfg):
        chat_ok, why = False, "refused"   # OpenAI answered 404 on every known address, codex_realtime.CALL_ROUTES
    if chat_ok and choice == "auto" and not chatgpt_in_use_order(cfg):
        # Issue 1315: Automatic keeps the previous path unless ChatGPT is one of the owner's brains. For Javis this is
        # "not connected on the Models page", so the settings card keeps its "connect ChatGPT on the Models page" hint.
        # Choosing ChatGPT Live by hand still runs on any working Codex sign-in.
        chat_ok, why = False, "no_login"
    api = _api_provider(cfg)

    def out(engine, reason, provider=""):
        return {"engine": engine, "live_provider": provider,
                "voice_mode": "live" if engine in ("chatgpt", "api") else _basic_mode(cfg),
                # Đường Cơ bản dự phòng khi Live mở không được giữa chừng (trình duyệt tự chuyển).
                "basic_mode": _basic_mode(cfg),
                "setting": choice, "reason": reason, "detail": "" if chat_ok else why}

    if choice == "basic":
        return out("basic", "chosen")
    if choice == "chatgpt":
        if chat_ok:
            return out("chatgpt", "chosen", "chatgpt")
        return out("api", "chosen_unavailable", api) if api else out("basic", "chosen_unavailable")
    if choice == "api":
        return out("api", "chosen", api) if api else out("basic", "chosen_unavailable")
    if chat_ok:
        return out("chatgpt", "auto", "chatgpt")
    if api:
        return out("api", "auto_api", api)
    return out("basic", "auto_basic")


def live_settings(cfg: dict) -> dict:
    """Bản sao cài đặt cho /ws/voice-live, live_provider theo đường đã chọn (khoá cũ không quyết)."""
    sel = select_call_engine(cfg)
    if not sel["live_provider"]:
        return cfg
    out = dict(cfg or {})
    out["voice"] = dict((cfg or {}).get("voice") or {}, live_provider=sel["live_provider"])
    return out
