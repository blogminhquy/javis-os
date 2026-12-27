"""Vòng tròn hạn mức gói (0.329.0): số 5 giờ và số tuần lấy đúng từ chính CLI, không đọc token.

    python tests/run.py plan_limits

Chủ repo 25/10 gửi ảnh "Plan usage limits" của Claude (phiên 9%, tuần 24%) và hỏi Javis có lấy
được không. Claude Code tự phát `rate_limit_event` trong luồng, Codex phát
`account/rateLimits/updated` và ghi `rate_limits` vào file rollout. Test này giữ ba đường đó.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="javis-pl-")
os.environ["JAVIS_STATE_DIR"] = _TMP
os.environ["JAVIS_CODEX_SESSIONS_DIR"] = os.path.join(_TMP, "codex")

import plan_limits as pl  # noqa: E402

fails = []


def check(ten, ok, them=None):
    print(("PASS: " if ok else "FAIL: ") + ten + ("" if ok or them is None else f"  [{them}]"))
    if not ok:
        fails.append(ten)


NOW = 1792960000
# Đúng payload thật bắt được từ luồng Claude Code của phiên làm tính năng này.
RAW = {"isUsingOverage": False, "overageStatus": "rejected", "rateLimitType": "five_hour",
       "resetsAt": NOW + 11000, "status": "allowed",
       "unifiedWindows": {"five_hour": {"resetsAt": NOW + 11000, "status": "allowed", "utilization": 0.09},
                          "seven_day": {"resetsAt": NOW + 531200, "status": "allowed", "utilization": 0.23}}}

# 1. Claude Code qua map_message của engine thật (RateLimitEvent của SDK). claude_sdk_engine.py bị khoá
#    bằng bằng chứng kiểm định native (PROFILE_SOURCES), nên móc từ ngoài chứ không sửa file đó.
from claude_agent_sdk.types import RateLimitEvent, RateLimitInfo  # noqa: E402
import claude_sdk_engine as eng  # noqa: E402

ev = RateLimitEvent(rate_limit_info=RateLimitInfo(status="allowed", resets_at=RAW["resetsAt"],
                                                  rate_limit_type="five_hour", utilization=0.09, raw=RAW),
                    uuid="u", session_id="s")
check("cài móc vào engine được", pl.cai_vao_claude_sdk() and pl.cai_vao_claude_sdk())
check("móc hai lần không bọc hai lớp", not getattr(eng.map_message.__wrapped__, "_plan_limits", False))
events, sid = eng.map_message(ev)
check("rate_limit_event không đẻ sự kiện chat nào", events == [] and sid is None, (events, sid))
d = pl.doc(now=NOW)
c = d["claude"] or {}
check("Claude: phiên 5 giờ 9%", (c.get("five_hour") or {}).get("pct") == 9, c)
check("Claude: tuần 23%", (c.get("seven_day") or {}).get("pct") == 23, c)
check("Claude: giờ làm mới giữ nguyên", c["five_hour"]["resets_at"] == NOW + 11000)
check("Claude: mức xanh khi cả hai còn thấp", c.get("muc") == "ok", c.get("muc"))

# 2. Gần hết tuần (5 giờ còn thấp) vẫn đỏ: đỏ theo cái nào sát hơn.
raw2 = json.loads(json.dumps(RAW))
raw2["unifiedWindows"]["seven_day"]["utilization"] = 0.86
pl.ghi_claude(raw2, now=NOW)
c = pl.doc(now=NOW)["claude"]
check("tuần 86% thì đỏ dù 5 giờ mới 9%", c["muc"] == "bad" and c["max"] == 86, c)
raw2["unifiedWindows"]["seven_day"]["utilization"] = 0.6
pl.ghi_claude(raw2, now=NOW)
check("60% thì vàng", pl.doc(now=NOW)["claude"]["muc"] == "warn")

# 3. CLI cũ chỉ gửi cửa sổ đang ràng buộc: gộp vào, cửa sổ kia giữ số cũ.
pl.ghi_claude({"status": "allowed_warning", "rateLimitType": "five_hour", "utilization": 0.82,
               "resetsAt": NOW + 9000}, now=NOW + 60)
c = pl.doc(now=NOW + 60)["claude"]
check("CLI cũ: 5 giờ cập nhật 82%", c["five_hour"]["pct"] == 82, c)
check("CLI cũ: tuần giữ 60%", c["seven_day"]["pct"] == 60, c)
check("CLI cũ: đỏ", c["muc"] == "bad")

# 4. Qua giờ làm mới: cửa sổ đó về 0, cờ moi bật.
c = pl.doc(now=NOW + 9001)["claude"]
check("qua giờ làm mới thì 5 giờ về 0", c["five_hour"]["pct"] == 0 and c["five_hour"]["moi"], c["five_hour"])
check("tuần chưa làm mới thì giữ", c["seven_day"]["pct"] == 60)

# 5. Codex app-server: camelCase, phân biệt bằng độ dài cửa sổ.
pl.ghi_codex({"rateLimits": {"primary": {"usedPercent": 41, "windowDurationMins": 300, "resetsAt": NOW + 3600},
                             "secondary": {"usedPercent": 12, "windowDurationMins": 10080, "resetsAt": NOW + 86400}}},
             now=NOW)
x = pl.doc(now=NOW)["codex"]
check("Codex: 5 giờ 41%", x["five_hour"]["pct"] == 41, x)
check("Codex: tuần 12%", x["seven_day"]["pct"] == 12, x)

# 6. Codex rollout: snake_case, dòng token_count cuối cùng thắng; dùng Codex ngoài Javis cũng thấy.
day = os.path.join(_TMP, "codex", "2026", "10", "25")
os.makedirs(day)
f = os.path.join(day, "rollout-2026-10-25T10-00-00-abc.jsonl")
dong = lambda pct: json.dumps({"timestamp": "2026-10-25T10:00:00Z", "type": "event_msg", "payload": {  # noqa: E731
    "type": "token_count", "info": None, "rate_limits": {
        "primary": {"used_percent": pct, "window_minutes": 300, "resets_at": NOW + 7200},
        "secondary": {"used_percent": 33.0, "window_minutes": 10080, "resets_at": NOW + 99999}}}})
with open(f, "w", encoding="utf-8") as fh:
    fh.write(dong(20.0) + "\n" + json.dumps({"type": "event_msg", "payload": {"type": "agent_message"}}) + "\n")
    fh.write(dong(91.0) + "\n")
os.utime(f, (NOW + 500, NOW + 500))
snap = pl.quet_codex(now=NOW + 600)
check("rollout: đọc dòng token_count cuối", snap and snap["five_hour"]["pct"] == 91.0, snap)
x = pl.doc(now=NOW + 600)["codex"]
check("rollout mới hơn bản lưu thì ghi đè", x["five_hour"]["pct"] == 91 and x["muc"] == "bad", x)
os.utime(f, (NOW - 999, NOW - 999))
pl._codex_cache.clear()
pl.ghi_codex({"rateLimits": {"primary": {"usedPercent": 5, "windowDurationMins": 300, "resetsAt": NOW + 3600}}},
             now=NOW + 700)
pl.quet_codex(now=NOW + 800)
check("rollout CŨ hơn bản lưu thì không đè", pl.doc(now=NOW + 800)["codex"]["five_hour"]["pct"] == 5)

# 7. Kho trống / file hỏng: không vỡ.
TRONG = {"claude": None, "codex": None, "grok": None, "agy": None}
os.remove(os.path.join(_TMP, "plan_limits.json"))
check("chưa có gì: cả bốn None", pl.doc(now=NOW) == TRONG)
with open(os.path.join(_TMP, "plan_limits.json"), "w") as fh:
    fh.write("{hong")
check("file hỏng: không vỡ", pl.doc(now=NOW) == TRONG)

# 8. Grok và Antigravity không báo số: chỉ đỏ khi CLI từ chối vì hết hạn mức (chủ repo 25/10).
check("lỗi quota của Antigravity được nhận", pl.la_het_han_muc("Error: RESOURCE_EXHAUSTED: quota exceeded for model"))
check("lỗi 429 của Grok được nhận", pl.la_het_han_muc("xAI API error 429 Too Many Requests"))
check("lỗi thường thì không", not pl.la_het_han_muc("connection reset by peer") and not pl.la_het_han_muc(""))
pl.ghi_het("grok-cli", 0, now=NOW)
g = pl.doc(now=NOW)["grok"]
check("Grok bị từ chối: đỏ, đầy vòng", g and g["muc"] == "bad" and g["max"] == 100 and g["het"]["at"] == NOW, g)
check("không có giờ làm mới thì đỏ 1 giờ", pl.doc(now=NOW + 3599)["grok"] is not None and pl.doc(now=NOW + 3601)["grok"] is None)
pl.ghi_het("antigravity-cli", NOW + 600, now=NOW)
check("có giờ làm mới thì đỏ tới đúng giờ đó", pl.doc(now=NOW + 599)["agy"]["het"]["reset"] == NOW + 600
      and pl.doc(now=NOW + 601)["agy"] is None)
pl.ghi_claude(RAW, now=NOW)
pl.ghi_het("claude-code", NOW + 900, now=NOW)
c = pl.doc(now=NOW)["claude"]
check("Claude bị từ chối: đỏ dù số cũ còn thấp, vẫn giữ hai thanh", c["muc"] == "bad" and c["five_hour"]["pct"] == 9, c)
check("hết hạn từ chối thì về màu theo số", pl.doc(now=NOW + 901)["claude"]["muc"] == "ok")
pl.ghi_het("gemini-cli", 0, now=NOW)
check("engine lạ không ghi gì", "gemini-cli" not in json.load(open(os.path.join(_TMP, "plan_limits.json"))))

# 8b. Issue 1334: a report measured AFTER the refusal that shows the plan usable again lifts the refusal. Before,
#     nothing ever cleared `het`: the owner reset the plan on the provider's site, later reports said "allowed"
#     with a low number, and the ring still stayed red at 100% (and Javis's own work paused) until the old reset.
pl.ghi_het("claude-code", NOW + 9000, now=NOW + 100)
pl.ghi_claude(RAW, now=NOW + 50)
check("a report measured before the refusal keeps the ring red", "het" in pl.doc(now=NOW + 200)["claude"])
pl.ghi_claude(RAW, now=NOW + 100)
check("a report in the same second as the refusal keeps it red too", "het" in pl.doc(now=NOW + 200)["claude"])
pl.ghi_claude(dict(RAW, status="rejected"), now=NOW + 150)
c = pl.doc(now=NOW + 200)["claude"]
check("a later report that still says rejected keeps it red", "het" in c and c["muc"] == "bad" and c["max"] == 100, c)
check("Javis's own work waits while the plan refuses", pl.side_pause("anthropic-cli", now=NOW + 200)["paused"] is True)
pl.ghi_claude(RAW, now=NOW + 300)
c = pl.doc(now=NOW + 400)["claude"]
check("a later allowed report lifts the refusal: the ring follows the meter again",
      "het" not in c and c["muc"] == "ok" and c["max"] == 23, c)
check("and Javis's own work runs again",
      pl.side_pause("anthropic-cli", now=NOW + 400) == {"paused": False, "pct": 9, "resets_at": NOW + 11000},
      pl.side_pause("anthropic-cli", now=NOW + 400))
pl.ghi_het("claude-code", NOW + 9000, now=NOW + 500)
pl.ghi_claude(dict(RAW, status="allowed_warning"), now=NOW + 600)
check("allowed_warning is still allowed: it lifts the refusal as well", "het" not in pl.doc(now=NOW + 700)["claude"])


def _codex_report(primary, secondary=None):
    w = {"primary": {"usedPercent": primary, "windowDurationMins": 300, "resetsAt": NOW + 9000}}
    if secondary is not None:
        w["secondary"] = {"usedPercent": secondary, "windowDurationMins": 10080, "resetsAt": NOW + 86400}
    return {"rateLimits": w}


# Codex sends no status, so its numbers decide. Usage inside a window only grows, so only a clearly low number after
# the refusal means a reset; the last report before the refusal reads just under 100% and must not lift it.
pl.ghi_het("codex", NOW + 9000, now=NOW + 100)
pl.ghi_codex(_codex_report(100, 40), now=NOW + 150)
check("Codex: a full window after the refusal keeps the ring red", "het" in pl.doc(now=NOW + 200)["codex"])
pl.ghi_codex(_codex_report(97, 40), now=NOW + 160)
check("Codex: a window still near its limit keeps it red", "het" in pl.doc(now=NOW + 200)["codex"])
pl.ghi_codex(_codex_report(12, 40), now=NOW + 90)
check("Codex: a low report measured before the refusal keeps it red", "het" in pl.doc(now=NOW + 200)["codex"])
pl.ghi_codex(_codex_report(12, 40), now=NOW + 300)
x = pl.doc(now=NOW + 400)["codex"]
check("Codex: every running window low again after the refusal lifts it",
      "het" not in x and x["five_hour"]["pct"] == 12 and x["muc"] == "ok", x)
pl.ghi_codex(_codex_report(3, 100), now=NOW + 450)
pl.ghi_het("codex", NOW + 86400, now=NOW + 500)
pl.ghi_codex(_codex_report(5), now=NOW + 600)
check("Codex: a report that leaves out the window still full does not lift it", "het" in pl.doc(now=NOW + 700)["codex"])

# 8c. Owner's report 20/11/2026: Claude Code on a Team plan, the ring red at 66% and 58% after a refusal on one model,
#     and still red after switching to another. The refusal now remembers its model; picking a model lifts it; a
#     later turn that answers lifts it (same model) or narrows it to that model (another model).
T = NOW + 20000
pl.ghi_claude({"status": "allowed", "unifiedWindows": {
    "five_hour": {"utilization": 0.66, "resetsAt": T + 4500}, "seven_day": {"utilization": 0.58, "resetsAt": T + 300000}}},
    now=T)
pl.ghi_het("claude-code", 0, now=T + 60, model="fable-5-1")
c = pl.doc(now=T + 70)["claude"]
check("the refusal keeps the model it happened on", c["het"]["model"] == "fable-5-1" and not c["het"]["scoped"], c)
check("the meters alone stay readable for the other models", c["meter_max"] == 66 and c["meter_muc"] == "warn"
      and c["muc"] == "bad" and c["max"] == 100, c)
check("a turn that started before the refusal lifts nothing", pl.lift_het("anthropic-cli", "opus", since=T + 60) == ""
      and "het" in pl.doc(now=T + 70)["claude"])
check("a later answer on another model narrows it to that model",
      pl.lift_het("anthropic-cli", "claude-opus-5-5", since=T + 100) == "scoped")
c = pl.doc(now=T + 200)["claude"]
check("narrowed: the ring follows the meters again", c["het"]["scoped"] and c["muc"] == "warn" and c["max"] == 66, c)
check("narrowed: background work on another model runs", not pl.side_pause("anthropic-cli", now=T + 200, model="opus")["paused"])
check("narrowed: background work on the refused model still waits",
      pl.side_pause("anthropic-cli", now=T + 200, model="fable-5-1")["paused"])
check("a later answer on the refused model lifts it", pl.lift_het("claude-code", "fable-5-1", since=T + 300) == "lifted"
      and "het" not in pl.doc(now=T + 400)["claude"])
pl.ghi_het("claude-code", 0, now=T + 500)
check("a refusal with no model goes on any later answer", pl.lift_het("claude", "sonnet", since=T + 600) == "lifted")
pl.ghi_het("claude-code", 0, now=T + 700, model="fable")
check("picking a model on purpose lifts the mark", pl.clear_het("anthropic-cli") and "het" not in pl.doc(now=T + 800)["claude"])
check("nothing to lift: False", not pl.clear_het("anthropic-cli") and not pl.clear_het("not-a-plan"))
check("an alias matches every version of its family", pl.same_model("opus", "claude-opus-5-5")
      and pl.same_model("fable", "fable-5-1") and pl.same_model("claude-opus-5-5[1m]", "opus-5-5"))
check("two versions are two models", not pl.same_model("fable-5-1", "fable-5-2") and not pl.same_model("fable-5", "fable-5-1")
      and not pl.same_model("sonnet", "opus"))
# A rejection on one model's own window (Opus, Sonnet, Fable credits) never paints the whole plan red.
pl.ghi_claude({"status": "rejected", "rateLimitType": "seven_day_opus", "unifiedWindows": {
    "five_hour": {"utilization": 0.4, "resetsAt": T + 4500}, "seven_day": {"utilization": 0.3, "resetsAt": T + 300000}}},
    now=T + 900)
c = pl.doc(now=T + 950)["claude"]
check("a model window's rejection reads amber, not red", c["muc"] == "warn" and c["max"] == 40, c)
pl.ghi_het("claude-code", 0, now=T + 1000, model="opus")
pl.ghi_claude({"status": "rejected", "rateLimitType": "seven_day_overage_included"}, now=T + 1100)
check("a model window's rejection does not keep a refusal", "het" in pl.doc(now=T + 1150)["claude"])
pl.ghi_claude({"status": "rejected", "rateLimitType": "seven_day_overage_included", "unifiedWindows": {
    "five_hour": {"utilization": 0.41, "resetsAt": T + 4500}}}, now=T + 1200)
check("...and lifts it like an allowed report", "het" not in pl.doc(now=T + 1250)["claude"])
pl.ghi_claude({"status": "rejected", "rateLimitType": "five_hour", "unifiedWindows": {
    "five_hour": {"utilization": 1.0, "resetsAt": T + 4500}}}, now=T + 1300)
c = pl.doc(now=T + 1350)["claude"]
check("the 5-hour window's own rejection is still red", c["muc"] == "bad", c)

# 9. Tên gói: chuẩn hoá, rỗng thì rỗng (không đoán).
check("max -> Max, pro -> Pro", pl.ten_goi("max") == "Max" and pl.ten_goi("pro") == "Pro")
check("ChatGPT plus -> Plus", pl.ten_goi("plus") == "Plus" and pl.ten_goi("chatgpt_plus") == "Plus")
check("tên có chữ hoa giữ nguyên", pl.ten_goi("SuperGrok") == "SuperGrok")
check("rỗng thì rỗng", pl.ten_goi("") == "" and pl.ten_goi(None) == "")
# 9b. Tên gói THẬT do nhà cung cấp đặt (2026-11-04): Anthropic đổi Max 20x thành Ultra ngày 30/10/2026
#     mà `claude auth status` vẫn trả mã "max" cho cả hai hạng. Claude Code tự lưu
#     `planDisplayName` của profile vào `.claude.json` (file cấu hình, không chứa token): đọc trường đó.
_cd = os.path.join(_TMP, "claude-a2")
os.makedirs(_cd)
_cj = os.path.join(_cd, ".claude.json")


def _ghi_cj(acc):
    with open(_cj, "w", encoding="utf-8") as f:
        json.dump({"oauthAccount": acc, "mcpServers": {}}, f)


_ghi_cj({"emailAddress": "a@x.vn", "planDisplayName": "Ultra"})
check("đọc đúng tên gói Anthropic đặt (Ultra, dù mã vẫn là max)", pl.ten_goi_claude(_cd, "a@x.vn") == "Ultra")
check("không truyền email vẫn đọc được", pl.ten_goi_claude(_cd) == "Ultra")
check("file của tài khoản khác thì bỏ qua, không gán nhầm gói", pl.ten_goi_claude(_cd, "b@x.vn") == "")
check("so email không phân biệt hoa thường", pl.ten_goi_claude(_cd, "A@X.vn") == "Ultra")
_ghi_cj({"emailAddress": "a@x.vn", "planDisplayName": "Max 5x"})
check("tên có số giữ nguyên", pl.ten_goi_claude(_cd) == "Max 5x")
_ghi_cj({"emailAddress": "a@x.vn", "planDisplayName": "<script>" + "x" * 60})
check("tên sai mẫu (ký tự lạ, quá 40 chữ) thì bỏ, như CLI", pl.ten_goi_claude(_cd) == "")
_ghi_cj({"emailAddress": "a@x.vn"})
check("CLI cũ chưa lưu tên thì rỗng, để rơi về mã gói", pl.ten_goi_claude(_cd) == "")
check("thư mục không có file thì rỗng", pl.ten_goi_claude(os.path.join(_TMP, "khong-co")) == "")
with open(_cj, "w", encoding="utf-8") as f:
    f.write("{hỏng")
check("file hỏng thì rỗng, không nổ", pl.ten_goi_claude(_cd) == "")
_ghi_cj({"emailAddress": "a@x.vn", "planDisplayName": "Ultra"})
os.environ["CLAUDE_CONFIG_DIR"] = _cd
check("không truyền thư mục thì theo CLAUDE_CONFIG_DIR như CLI", pl.ten_goi_claude() == "Ultra")
del os.environ["CLAUDE_CONFIG_DIR"]

import claude_cli  # noqa: E402
check("thẻ Models: có tên thật thì dùng tên thật", claude_cli._ten_goi_dong("max", "a@x.vn", folder=_cd) == "Ultra")
check("thẻ Models: thiếu tên thật thì chỉ làm gọn mã (max -> Max)",
      claude_cli._ten_goi_dong("max", "b@x.vn", folder=_cd) == "Max")
check("goi_ten chỉ nhận tên thật, không đoán",
      claude_cli._ten_goi_dong("max", "b@x.vn", folder=_cd, chi_ten_that=True) == "")
check("không có mã gói (API key) thì không có tên", claude_cli._ten_goi_dong("", "a@x.vn", folder=_cd) == "")

x = pl.tu_codex({"rateLimits": {"planType": "pro", "primary": {"usedPercent": 1, "windowDurationMins": 300}}})
check("Codex báo planType thì giữ lại", x["goi"] == "pro", x)

import hashlib  # noqa: E402
ev_pin = json.loads((ROOT / "docs/superpowers/evidence/2026-10-25-m5-native-qualification-cli310.json").read_text())
check("CANARY: claude_sdk_engine.py giữ nguyên đúng bản đã kiểm định native",
      hashlib.sha256((ROOT / "server/claude_sdk_engine.py").read_bytes()).hexdigest()
      == ev_pin["source_hashes"]["claude_sdk_engine.py"])
_cli = (ROOT / "server" / "claude_cli.py").read_text(encoding="utf-8")
_eng = _cli[_cli.find("def claude_engine("):]
check("móc gắn lúc tạo engine Claude (không phải lúc nạp main: khởi động phải nhẹ)",
      "plan_limits.cai_vao_claude_sdk()" in _eng[:_eng.find("return ClaudeSDK(")]
      and "cai_vao_claude_sdk" not in (ROOT / "server" / "main.py").read_text(encoding="utf-8"))

# 8. Route: Claude chạy API key thì không có gói, không hiện vòng.
src = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
i = src.rfind('@app.get("/plan-limits")')
check("route /plan-limits đăng ký sau star_nudge", i > src.rfind("star_nudge_routes.register"))
# 2026-11-22: a long-lived token (claude_auth.TOKEN) is the plan too, so the test is "no API key", not "no env at all".
import claude_auth  # noqa: E402
check("Claude chỉ tính là gói khi không chạy bằng API key", '"anthropic-cli": claude_auth.on_plan()' in src[i:]
      and claude_auth.on_plan({"model": {"claude_auth": "token", "claude_oauth_token": "sk-ant-oat01-" + "a" * 40}})
      and claude_auth.on_plan({"model": {"claude_auth": "subscription"}})
      and not claude_auth.on_plan({"model": {"claude_auth": "api_key", "anthropic_api_key": "sk-ant-api03-x"}}))
than = src[i:i + 2500]
check("Grok chạy API key xAI thì không có gói", '"grok-cli": grok_k.get("method") != "xai-api-key"' in than)
# 2026-12-02: the Claude name comes from the account that runs now (_claude_plan_name_now), account 1 via its sign-in.
_ten_cl = src[src.find("def _claude_plan_name_now("):src.find("def _claude_plan_name_now(") + 1600]
check("tên gói chỉ hỏi khi mở bảng (goi=1)", "if goi:" in than and "_claude_plan_name_now" in than
      and "claude_auth_status()" in _ten_cl)
cli = (ROOT / "server" / "claude_cli.py").read_text(encoding="utf-8")
check("tên gói Claude lấy riêng subscriptionType, không lẫn authMethod",
      'goi = d.get("subscriptionType", "") or ""' in cli and '"goi": goi,' in cli)
check("thẻ Models và vòng tròn dùng tên Anthropic đặt (goi_ten), không phải bảng tên tự điền",
      '"goi_ten": _ten_goi_dong(' in cli and 'cl.get("goi_ten") or plan_limits.ten_goi(' in _ten_cl)
check("không còn bảng tên gói điền tay", "_TEN_GOI" not in (ROOT / "server" / "plan_limits.py").read_text(encoding="utf-8"))
lf = src[src.find("def _limit_frame("):src.find("def _limit_frame(") + 2600]
check("lượt bị từ chối vì hết hạn mức thì vòng tròn đỏ", "plan_limits.ghi_het(engine_hint" in lf
      and 'engine_hint in ("grok-cli", "antigravity-cli") and plan_limits.la_het_han_muc(raw)' in lf)
check("the refusal carries the model of the refused turn", "model=model" in lf)
_cp = src[src.find("def _clear_pin_limit("):src.find("def _clear_pin_limit(") + 1600]
check("picking a model on purpose lifts the ring's mark too", "plan_limits.clear_het(prov)" in _cp)
check("a turn that answers lifts an older mark", "plan_limits.lift_het, prov," in src and "_turn_t0 = time.time()" in src)
_aux = (ROOT / "server" / "aux_engine.py").read_text(encoding="utf-8")
check("background refusals carry their model too", "plan_limits.ghi_het(hint, float(hit.reset_epoch or 0), model=model)" in _aux)

# --- the ring of EACH account on the Models page (2026-12-27) ---
def _fresh():
    if os.path.exists(os.path.join(_TMP, "plan_limits.json")):
        os.remove(os.path.join(_TMP, "plan_limits.json"))
def _snap(h5, w7, at):
    return {"five_hour": {"pct": h5, "resets_at": at + 9000}, "seven_day": {"pct": w7, "resets_at": at + 90000}, "goi": "max"}

U = NOW + 50000
_fresh()
pl.ghi("claude", _snap(40, 24, U), U, acc="main")
pl.ghi("claude", _snap(96, 10, U), U + 10, acc="acc_two")
pl.ghi("claude", _snap(97, 11, U), U + 20)                 # a report with no account id is kept for nobody
by = pl.by_account({"claude": {"main": None, "acc_two": None, "acc_three": None}}, now=U + 30)["claude"]
check("each account keeps its own meter", by["main"]["max"] == 40 and by["acc_two"]["max"] == 96, by)
check("the level follows the ring's thresholds", by["main"]["muc"] == "ok" and by["acc_two"]["muc"] == "bad", by)
check("an account that never ran is left out, not given another's numbers", "acc_three" not in by, by)
check("the plan's name is spelled like everywhere else", by["main"]["goi"] == "Max", by)
check("past its reset an account reads empty again", pl.by_account({"claude": {"acc_two": None}}, now=U + 9001)["claude"]["acc_two"]["five_hour"]["pct"] == 0)
check("the composer's own entry stays the account that ran last",
      json.load(open(os.path.join(_TMP, "plan_limits.json")))["claude"]["five_hour"]["pct"] == 97)
_half = _snap(55, 0, U); del _half["seven_day"]
pl.ghi("claude", _half, U + 25, acc="main")
by = pl.by_account({"claude": {"main": None}}, now=U + 30)["claude"]["main"]
check("a report with one window keeps the account's other one, though another account ran in between",
      by["five_hour"]["pct"] == 55 and by["seven_day"]["pct"] == 24, by)
check("only accounts asked for come back", set(pl.by_account({"claude": {"main": None}}, now=U + 30)["claude"]) == {"main"})
for _i in range(pl.MAX_ACCOUNTS + 5):
    pl.ghi("claude", _snap(1, 1, U), U + 100 + _i, acc="acc_%03d" % _i)
kept = json.load(open(os.path.join(_TMP, "plan_limits.json")))["accounts"]["claude"]
check("the oldest accounts drop off the kept list", len(kept) == pl.MAX_ACCOUNTS and "main" not in kept and "acc_044" in kept, len(kept))
_fresh()
json.dump({"claude": dict(_snap(33, 44, U), at=U, acc="main")}, open(os.path.join(_TMP, "plan_limits.json"), "w"))
by = pl.by_account({"claude": {"main": None, "acc_two": None}}, now=U + 5)["claude"]
check("a file from before this list serves the account it was measured on, no other", by["main"]["max"] == 44 and "acc_two" not in by, by)
json.dump({"accounts": ["broken"], "claude": "x"}, open(os.path.join(_TMP, "plan_limits.json"), "w"))
check("a broken file breaks nothing", pl.by_account({"claude": {"main": None}}, now=U)["claude"] == {})
pl.ghi("claude", _snap(5, 6, U), U, acc="main")
check("...and heals on the next report", pl.by_account({"claude": {"main": None}}, now=U + 1)["claude"]["main"]["max"] == 6)

def _roll(goc, pct, mt):
    d = os.path.join(goc, "2026", "12", "27"); os.makedirs(d, exist_ok=True)
    f = os.path.join(d, "rollout-x.jsonl")
    with open(f, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"type": "event_msg", "payload": {"type": "token_count", "rate_limits": {
            "primary": {"used_percent": pct, "window_minutes": 300, "resets_at": U + 9000},
            "secondary": {"used_percent": 3, "window_minutes": 10080, "resets_at": U + 90000}, "plan_type": "plus"}}}) + "\n")
    os.utime(f, (mt, mt))
_a, _b = os.path.join(_TMP, "cx-a"), os.path.join(_TMP, "cx-b")
_roll(_a, 20.0, U); _roll(_b, 85.0, U + 5)
cx = pl.by_account({"codex": {"main": _a, "acc_two": _b, "acc_none": os.path.join(_TMP, "nowhere"), "acc_blank": ""}}, now=U + 30)["codex"]
check("each ChatGPT account reads its own Codex folder", cx["main"]["max"] == 20 and cx["acc_two"]["max"] == 85, cx)
check("a ChatGPT account with no session yet is left out", set(cx) == {"main", "acc_two"}, cx)
check("reading the accounts never overwrites the composer's ring", "codex" not in json.load(open(os.path.join(_TMP, "plan_limits.json"))))
# A report is the account's that ran the turn, not of the one next in line when it lands.
_fresh()
_claude = lambda pct: {"status": "allowed", "rateLimitType": "five_hour", "utilization": pct / 100, "resetsAt": U + 9000}
_now_acc, _ran = pl.claude_account_now, pl.claude_account_of
pl.claude_account_now, pl.claude_account_of = (lambda: "main"), (lambda sid: {"s-main": "main", "s-two": "acc_two"}.get(sid, ""))
pl.ghi_claude(_claude(40), U, session_id="s-main")
pl.claude_account_now = lambda: "acc_two"
pl.ghi_claude(_claude(97), U + 5, session_id="s-main")
by = pl.by_account({"claude": {"main": None, "acc_two": None}}, now=U + 6)["claude"]
check("a late report stays with the account its turn ran on", by["main"]["max"] == 97 and "acc_two" not in by, by)
check("... and the running account's own meter is not touched by it",
      json.load(open(os.path.join(_TMP, "plan_limits.json")))["claude"]["five_hour"]["pct"] == 40)
pl.ghi_claude(_claude(12), U + 9, session_id="s-two")
pl.ghi_claude(_claude(13), U + 10, session_id="unknown")
by = pl.by_account({"claude": {"main": None, "acc_two": None}}, now=U + 11)["claude"]
check("a turn whose thread no folder has goes by the account that runs now", by["acc_two"]["max"] == 13 and by["main"]["max"] == 97, by)
pl.claude_account_now, pl.claude_account_of = _now_acc, _ran
from pathlib import Path
import plan_accounts as _pa
_home, _root, _use = _pa.default_home, _pa.root, _pa.in_use
_pa.default_home, _pa.root = (lambda p: Path(_TMP) / "home-claude"), (lambda: Path(_TMP) / "accs")
_pa.in_use = lambda p: True
for _f, _sid in ((Path(_TMP) / "home-claude", "aaaa-1"), (Path(_TMP) / "accs" / "acc_two" / "claude", "bbbb-2")):
    (_f / "projects" / "x").mkdir(parents=True, exist_ok=True)
    (_f / "projects" / "x" / f"{_sid}.jsonl").write_text("{}")
check("the account is told by the folder that keeps the thread", [pl.claude_account_of(x) for x in ("aaaa-1", "bbbb-2", "cccc-3", "")]
      == ["main", "acc_two", "", ""], [pl.claude_account_of(x) for x in ("aaaa-1", "bbbb-2", "cccc-3", "")])
_pa.default_home, _pa.root, _pa.in_use = _home, _root, _use

# Signed out, or signed in again as someone else: the ring starts empty.
pl.forget_account("anthropic-cli", "acc_two", U + 20)
by = pl.by_account({"claude": {"main": None, "acc_two": None}}, now=U + 21)["claude"]
check("a new sign-in of an account shows none of the old login's numbers", "acc_two" not in by and by["main"]["max"] == 97, by)
check("... nor does the composer's ring", "claude" not in json.load(open(os.path.join(_TMP, "plan_limits.json"))))
pl.forget_account("openai-oauth", "main", U + 20)
cx = pl.by_account({"codex": {"main": _a, "acc_two": _b}}, now=U + 30)["codex"]
check("Codex: what was written before the new sign-in is left out", set(cx) == {"acc_two"}, cx)
_roll(_a, 7.0, U + 40)
check("... and the next turn's numbers show", pl.by_account({"codex": {"main": _a}}, now=U + 41)["codex"]["main"]["max"] == 7)
pl.forget_account("openrouter", "main"); pl.forget_account("anthropic-cli", "")
_fin = src[src.find("def _plan_main_signed_in("):src.find("def _plan_main_signed_in(") + 1200]
check("every sign-in and sign-out of a plan account forgets its meter", "plan_limits.forget_account(provider, plan_accounts.MAIN)" in _fin
      and "plan_limits.forget_account(provider, account_id)" in src
      and "plan_limits.forget_account(provider, MAIN)" in (ROOT / "server" / "ai_accounts.py").read_text(encoding="utf-8"))
_rt = src[src.find('@app.get("/plan-limits/accounts")'):src.find("def _codex_sessions_of(")]
check("an account a person on the team signed in gives the owner no numbers", "ai_accounts.holder(m, pid, a[\"id\"]) == ai_accounts.OWNER" in _rt)

if fails:
    raise SystemExit(f"{len(fails)} FAIL")
print("OK")
