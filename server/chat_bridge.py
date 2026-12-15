"""Javis Gate: một AI bên ngoài (ChatGPT, Claude...) đọc và nhắn vào hội thoại của Javis như chủ gõ tay.

Vì sao có module này (0.440.0)
------------------------------
Gói "Javis trong ChatGPT" (nay là Javis Gate) cho ChatGPT gọi tool của Javis qua MCP. Khi ChatGPT
muốn Javis LÀM một việc, đường duy nhất là `javis_task`: việc rơi vào Kanban và chạy ngầm. Người
dùng báo (02/11): không biết việc đó đang chạy, đã dừng hay vẫn sống, và Javis không học được gì
vì trao đổi giữa hai bên không đi qua khung chat, mà vòng tự học chỉ đọc khung chat.

Module này cho cửa Gate bốn tool: tìm hội thoại, đọc hội thoại, GỬI tin vào một hội thoại, và chờ
câu trả lời. Tin gửi vào đi ĐÚNG con đường của khung chat web (`main._chat_socket`) qua một kết
nối ảo, nên lượt đó giống hệt khi chủ gõ: chữ chạy trên mọi tab đang mở, có nút Dừng, lưu vào
kho phiên, ghi `memory/conversations` và vào hàng đợi tự học. Không có bản thứ hai của vòng chat.

Ranh giới
---------
- Bốn tool chỉ hiện ở cửa Gate (`mcp_hub.tra_loi_jsonrpc(gate=...)`), không bao giờ ở danh sách
  tool của chính Javis: Javis tự nhắn vào hội thoại của mình là vòng lặp, không phải tính năng.
- Tool GỬI chỉ có ở mức Toàn quyền: một lượt chat của chủ chạy với quyền của chủ, nên mức Chỉ đọc
  hay Ghi nháp mà gửi được là đi vòng qua chính mức quyền đó.
- Chỉ gửi vào hội thoại của CHỦ (khung Trò chuyện, chat với Cộng sự). Không đọc, không gửi vào
  hội thoại của khách (bot chuyên trách) hay phiên nhóm.
- Tin gửi vào mang khối `[GỬI QUA JAVIS GATE: <nguồn>...]` ở đầu, cùng quy ước với các khối ngữ
  cảnh khác: model biết tin từ đâu tới, giao diện gỡ khối ra và hiện nhãn "từ ChatGPT".

Ghi chép (0.441.0)
------------------
Chủ dự án 02/11: "chat ở bên nào thì cũng copy hội thoại đấy vào Javis để có ngữ cảnh". Javis không
đọc được lịch sử chat của ChatGPT hay Claude (chúng chỉ gửi sang thứ chúng tự truyền vào lúc gọi
tool), nên tool thứ năm `javis_chat_note` để AI bên ngoài tự ghi lại phần đáng giữ: chủ hỏi gì, đã
chốt gì, vì sao. Ghi chép KHÔNG chạy lượt nào của Javis (không tốn hạn mức bộ não), nhưng đi qua đúng
đường lưu lượt chat (`main._persist_turn`): vào Lịch sử, `memory/conversations` và vòng tự học. Mỗi
cuộc chat bên ngoài có một hội thoại riêng "Từ ChatGPT: <tên>", hoặc ghi thẳng vào một hội thoại có
sẵn của Javis khi AI đưa `id`.

Model, effort và báo khi xong (owner, 14/11/2026)
-------------------------------------------------
1. "ChatGPT gửi lệnh cho Javis thì đổi được model và effort ngay trong câu lệnh." `javis_chat_send` nhận `model`
   và `effort`, cả hai GHIM cho hội thoại đó, y như chủ chọn trên thanh model và chip Effort của khung chat: chip thấy,
   các tin sau giữ nguyên, chủ đổi lại được, và `default` trả hội thoại về theo cài đặt. `javis_chat_models` liệt kê
   model của các thẻ đã kết nối, thang effort, và model + effort hội thoại đang dùng.
   Effort từng chỉ tính cho một tin, vì effort của khung chat khi đó là của cả thẻ model. Từ 25/11/2026 mỗi khung chat
   có effort riêng (`pinned_reasoning`), nên lý do đó hết; còn giữ "một tin" thì chip vẫn hiện mức cũ và ChatGPT hỏi
   lại cũng thấy mức cũ, nên người dùng báo đổi effort không ăn (06/12/2026).
2. "Việc lâu thì ChatGPT không đợi được, Javis xong thì báo để nó đọc." ChatGPT và Claude KHÔNG cho máy ngoài đánh
   thức một cuộc chat (11/2026 chưa có đường chính thức nào), nên làm phần làm được:
   - mỗi tin gửi qua Gate vào một sổ nhỏ (`SO_VIEC`); AI bên ngoài đọc được câu trả lời là đánh dấu đã đọc;
   - lượt chat kết thúc mà sau `CHO_DOC_S` giây AI đó vẫn chưa đọc (nó đã thôi chờ), Javis để câu trả lời vào chuông,
     chuông đẩy về điện thoại, kèm câu chủ chỉ cần nhắn sang ChatGPT;
   - `javis_chat_updates` trả mọi việc AI đó giao mà chưa đọc, nên câu "xem kết quả Javis" chạy được cả ở một cuộc
     chat MỚI bên ChatGPT, không cần nó còn giữ `after_id`;
   - lời nhắc của `javis_chat_result` bảo AI chờ tiếp trong cùng lượt (tới khoảng 10 phút) thay vì bỏ cuộc sau 25 giây.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import unicodedata
from typing import Any, Callable, Dict, List, Optional

from config import STATE_DIR
import localefmt

KHOI_GATE = "[GỬI QUA JAVIS GATE:"
MAX_TIN = 7000            # steer_inbox.MAX_CHARS là 8000, chừa chỗ cho khối nguồn
MAX_CHU_MOT_TIN = 4000    # mỗi tin khi đọc hội thoại
MAX_TRA_VE = 14000        # tổng chữ một lần trả về cho AI bên ngoài
# Seconds one Gate call waits for Javis's reply. Most MCP HTTP clients give up on a single call around 60 s, so the
# ceiling stays at 50; the default was 25, raised to 45 (owner 29/11/2026, #1924) so ChatGPT needs half as many calls
# to sit through a long task.
DEFAULT_WAIT_S = 45
MAX_WAIT_S = 50
_NGUON_RE = re.compile(r"^\s*\[GỬI QUA JAVIS GATE: ([^.\]\n]{1,40})")
MAX_GHI_CHEP = 4000       # mỗi trường của một ghi chép
SO_GHI_CHEP = STATE_DIR / "gate-notes.json"   # {"<nguồn>|<tên cuộc chat đã gập>": mã hội thoại}
SO_VIEC = STATE_DIR / "gate-jobs.json"        # việc AI bên ngoài giao mà nó chưa đọc kết quả, xem `_ghi_viec`
MAX_CHU_BAO = 500         # phần câu trả lời trong mẩu chuông
MAX_MODEL_MOT_THE = 40    # OpenRouter có hàng trăm model: javis_chat_models lọc bằng `query`
CHO_DOC_S = 60            # giây sau khi lượt xong mà AI vẫn chưa đọc thì rung chuông: nó đã thôi chờ
GIU_VIEC_S = 7 * 24 * 3600
MAX_VIEC = 100
# Advice to the outside AI: keep waiting in the same reply for about this long before telling the owner "Javis will
# report back". It is only advice (a client may stop sooner, and unread results now ride on its next call anyway), so
# it costs nothing to make it long: 10 minutes, raised to 20 (owner 29/11/2026, #1924).
ADVISED_WAIT_S = 1200
# Tên effort hay gặp ngoài thang của Javis: "max" của Claude Code/Codex là nấc "ultra" của Javis.
_EFFORT_KHAC = {"max": "ultra", "maximum": "ultra", "none": "off", "minimal": "low", "med": "medium"}
_THEO_CHINH = {"default", "main", "auto", "mac dinh", "theo mac dinh"}
FOLLOW_SETTINGS = "default"     # effort: drop the chat's pin, back to its setting (the assistant's, Core's or the card's)

# main gắn vào lúc nạp (`gan`). Lấy LƯỜI qua hàm vì test thay `main._CHAT_RUNTIME` sau khi nạp.
_HOST: Dict[str, Callable] = {}


def gan(chay_socket: Callable, runtime: Callable, luu_luot: Optional[Callable] = None, *,
        models: Optional[Callable] = None, ghim: Optional[Callable] = None, model_cua: Optional[Callable] = None,
        bao: Optional[Callable] = None, base_url: Optional[Callable] = None,
        pin_effort: Optional[Callable] = None) -> None:
    """main gọi một lần: `chay_socket(ws)` là vòng nhận tin của khung chat, `runtime()` trả `_CHAT_RUNTIME`,
    `luu_luot(sid, brain, tin_chu, tra_loi)` (async) lưu một lượt đã có sẵn câu trả lời qua đúng đường lưu lượt
    chat (Lịch sử, nhật ký, tự học) và trả mã tin của câu trả lời.

    `models()` liệt kê model của các thẻ đã kết nối, `ghim(sid, provider, model)` (async) ghim model cho một hội
    thoại như thanh model của khung chat, `pin_effort(sid, level)` (async) ghim effort như chip Effort của khung chat
    ("" = theo lại cài đặt), `model_cua(sid)` nói hội thoại đó chạy model và effort nào, `bao(sid, brain, chu, nhan,
    dedup)` (async) để một mẩu vào chuông (đẩy về điện thoại)."""
    _HOST["chay"] = chay_socket
    _HOST["runtime"] = runtime
    if luu_luot is not None:
        _HOST["luu"] = luu_luot
    for ten, fn in (("models", models), ("ghim", ghim), ("model_cua", model_cua), ("bao", bao), ("base_url", base_url),
                    ("pin_effort", pin_effort)):
        if fn is not None:
            _HOST[ten] = fn


def _store():
    import sessions
    return sessions.get_store()


def _rt():
    return _HOST["runtime"]()


# ─────────────────────────── nguồn và khối ───────────────────────────

def ten_nguon(gia_tri: Any) -> str:
    """Tên AI gửi tin, gọn và an toàn để đặt trong khối: một dòng, không ngoặc vuông, không dấu chấm."""
    s = re.sub(r"[\[\]\r\n.]", " ", str(gia_tri or "")).strip()
    s = re.sub(r"\s+", " ", s)[:40].strip()
    return s or "AI"


def khoi(nguon: str) -> str:
    n = ten_nguon(nguon)
    return (f"{KHOI_GATE} {n}. Chủ trao đổi với {n} rồi nhờ {n} gửi tin này vào hội thoại. "
            f"Làm như chủ vừa gõ và trả lời ngay tại đây.]\n\n")


def khoi_ghi_chep(nguon: str) -> str:
    """Khối đầu của một ghi chép: cùng tiền tố với `khoi` (giao diện gỡ khối, hiện nhãn nguồn), nhưng nói rõ
    với model đây là ghi chép để nắm ngữ cảnh, không phải yêu cầu làm gì."""
    n = ten_nguon(nguon)
    return (f"{KHOI_GATE} {n}. Ghi chép từ cuộc chat của chủ trên {n}, để Javis nắm ngữ cảnh và nhớ "
            f"quyết định của chủ; không phải yêu cầu làm việc.]\n\n")


def nguon_cua(noi_dung: str) -> str:
    """Tên nguồn nếu tin này gửi qua Gate, rỗng nếu chủ tự gõ."""
    m = _NGUON_RE.match(str(noi_dung or ""))
    return m.group(1).strip() if m else ""


# ─────────────────────────── kênh ───────────────────────────

def doc_duoc(kenh: Any) -> bool:
    """Hội thoại của chủ thì đọc được; hội thoại của khách và phiên nhóm thì không."""
    k = str(kenh or "")
    return not k.startswith(("bot:", "team:", "teammate:"))


def _other_account(row: Any) -> bool:
    """A chat of a signed-in account other than the owner (2026-12-15, member chat). It has the owner's "web" channel,
    but it is not one of "the owner's other AI chats": an outside AI never finds, reads, writes or notes into it."""
    try:
        import chat_recall
        return not chat_recall.owners_chat(_store(), str((row or {}).get("id") or ""))
    except Exception:  # noqa: BLE001
        return True


def gui_duoc(kenh: Any) -> bool:
    """Chỉ khung Trò chuyện và chat với Cộng sự: hai nơi một lượt chủ gõ chạy qua vòng chat web."""
    k = str(kenh or "web")
    return k in ("web", "") or k.startswith("agent:")


# ─────────────────────────── tiện ích ───────────────────────────

def _gap(s: str) -> str:
    """Bỏ dấu, viết thường, gộp khoảng trắng: "Viết Web" khớp "viet web"."""
    s = unicodedata.normalize("NFD", str(s or "").replace("đ", "d").replace("Đ", "D"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s.lower()).strip()


def _gio(ts: Any) -> str:
    """A message time in the owner's timezone (Settings), not the server clock: a VPS runs on UTC."""
    return localefmt.format_ts(ts, "%Y-%m-%d %H:%M")


def _sach(m: dict) -> str:
    import share_render
    if m.get("role") == "user":
        return share_render.chu_nguoi_go(m.get("content") or "")
    return share_render.chu_javis_hien(m.get("content") or "")


def _cat(s: str, n: int) -> str:
    s = str(s or "")
    return s if len(s) <= n else s[:n].rstrip() + " …"


def _dang_chay(sid: str) -> bool:
    try:
        return bool(_rt().get_job(sid))
    except Exception:
        return False


def _the(row: dict, names: Optional[Dict[str, str]] = None) -> dict:
    """One conversation as the Gate lists it. `names` caches brain names for one listing (#1726: each row says its
    brain, so the outside AI sends into a chat of the brain the owner means)."""
    raw = str(row.get("brain") or "brain")
    names = {} if names is None else names
    if raw not in names:
        names[raw] = _brain_name(raw)
    return {"id": row.get("id") or row.get("session_id"), "title": row.get("title") or "",
            "updated": _gio(row.get("updated_at")), "channel": row.get("channel") or "web",
            "messages": int(row.get("msg_count") or 0), "brain": names[raw],
            "running": _dang_chay(str(row.get("id") or row.get("session_id") or ""))}


# ─────────────────────────── model và effort ───────────────────────────

def _chuan_model(s: str) -> str:
    """'Opus 5.5', 'opus-5-5', 'claude_opus_5.5' gập về cùng một dạng để so một phần."""
    return re.sub(r"[\s._:]+", "-", _gap(s)).strip("-")


def muc_effort() -> tuple:
    import engine
    return tuple(engine.REASONING_LEVELS)


def chuan_effort(v: Any) -> Optional[str]:
    """"" = không đổi, một nấc của thang Javis, `FOLLOW_SETTINGS` (bỏ ghim, theo lại cài đặt), hoặc None khi không nhận
    ra. Nhận cả tên nấc của nhà khác ("max") và vài chữ tiếng Việt ("cao"), vì AI bên ngoài chép lời chủ."""
    e = _gap(v)
    if not e:
        return ""
    if e in _THEO_CHINH:
        return FOLLOW_SETTINGS
    e = _EFFORT_KHAC.get(e, e)
    e = {"tat": "off", "thap": "low", "vua": "medium", "trung binh": "medium", "cao": "high", "rat cao": "xhigh",
         "toi da": "ultra"}.get(e, e)
    return e if e in muc_effort() else None


def chon_model(q: Any, ds: List[dict]) -> dict:
    """Tìm model theo lời AI bên ngoài trong `models()["providers"]` ({provider, name, models}).

    {"ok": True, "provider", "model"} (provider rỗng = gỡ ghim, theo model chính; model rỗng = model mặc định của
    thẻ) hoặc {"ok": False, "error"}. Thứ tự: "default" -> "<provider>/<model>" đúng nguyên văn -> id model đúng
    nguyên văn -> tên thẻ -> khớp một phần. Ra nhiều hơn một thì KHÔNG đoán, cùng luật lệnh `/model` của khung chat:
    cùng một id ở thẻ gói thuê bao và thẻ API key, đoán nhầm là đổi nhầm bộ não (và đổi sang tốn tiền)."""
    q0 = str(q or "").strip()
    if not q0:
        return {"ok": False, "error": "model is empty"}
    if _gap(q0) in _THEO_CHINH:
        return {"ok": True, "provider": "", "model": ""}
    ql = q0.lower()
    for p in ds:
        dau = str(p.get("provider") or "").lower() + "/"
        if ql.startswith(dau):
            phan = q0[len(dau):].strip()
            if not phan:
                return {"ok": True, "provider": p["provider"], "model": ""}
            for m in p.get("models") or []:
                if m.lower() == phan.lower():
                    return {"ok": True, "provider": p["provider"], "model": m}
    khop = [(p, m) for p in ds for m in (p.get("models") or []) if m.lower() == ql]
    if not khop:
        khop = [(p, "") for p in ds if ql == str(p.get("provider") or "").lower() or _gap(q0) == _gap(p.get("name"))]
    if not khop:
        qn = _chuan_model(q0)
        khop = [(p, m) for p in ds for m in (p.get("models") or []) if qn and qn in _chuan_model(m)]
        khop += [(p, "") for p in ds if qn and qn in _chuan_model(p.get("name") or "")]
        # "gpt 5.5" là gpt-5.5, không phải gpt-5.5-codex: khớp trọn sau khi gập thắng khớp một phần.
        tron = [(p, m) for p, m in khop if m and _chuan_model(m) == qn]
        if len(tron) == 1:
            khop = tron
    if len(khop) == 1:
        p, m = khop[0]
        return {"ok": True, "provider": p["provider"], "model": m}
    ten = [f'{p["provider"]}/{m}' + (f' ({p.get("name")})' if p.get("name") else "") if m
           else f'{p["provider"]} ({p.get("name") or p["provider"]}, its default model)' for p, m in khop[:10]]
    if khop:
        return {"ok": False, "error": f"several connected models match '{q0}': " + "; ".join(ten)
                + ". Pass one of them exactly as model (the part before the space)."}
    return {"ok": False, "error": f"no connected model matches '{q0}'. Call javis_chat_models to see the choices."}


def ds_model(sid: str = "", q: str = "") -> dict:
    """Model của các thẻ đã kết nối (lọc theo `q` nếu có), thang effort, và model + effort của hội thoại `sid`."""
    if "models" not in _HOST:
        return {"ok": False, "error": "the model list is not ready"}
    d = _HOST["models"]()
    qn = _chuan_model(q)
    the = []
    for p in d.get("providers") or []:
        ms = [m for m in p.get("models") or [] if not qn or qn in _chuan_model(m)]
        if qn and not ms and qn not in _chuan_model(p.get("name") or "") and qn not in _chuan_model(p["provider"]):
            continue
        muc = {"provider": p["provider"], "name": p.get("name") or p["provider"], "models": ms[:MAX_MODEL_MOT_THE]}
        if len(ms) > MAX_MODEL_MOT_THE:
            muc["more_models"] = len(ms) - MAX_MODEL_MOT_THE
        the.append(muc)
    out = {"ok": True, "providers": the, "main": d.get("main") or {}, "efforts": list(muc_effort()),
           "how": ("Pass model to javis_chat_send as '<provider>/<model id>', a model id only one card has, a provider "
                   "for its default model, or 'default' to follow Javis's main model. The model stays pinned on that "
                   "conversation, as if the owner picked it in the chat's model bar. effort stays pinned on that "
                   "conversation the same way, as the chat's Effort chip does; 'ultra' is the engine's maximum, "
                   "'default' follows the chat's settings again.")}
    if sid:
        row = _store().get_session(str(sid)) or {}
        if not row or not doc_duoc(row.get("channel")) or _other_account(row):
            return {"ok": False, "error": "conversation not found"}
        if "model_cua" in _HOST:
            out["chat"] = {"id": row["id"], "title": row.get("title") or "", **_HOST["model_cua"](row["id"])}
    return out


# ─────────────────────────── sổ việc AI bên ngoài giao ───────────────────────────
# Mỗi tin gửi qua Gate là một dòng: {sid, after_id, nguon, title, brain, gui, bao?}. AI đó đọc được câu trả lời
# (javis_chat_result trả done, hoặc javis_chat_updates) là dòng đó đi. Còn lại sau khi lượt xong là AI đã thôi chờ:
# chuông báo chủ, và javis_chat_updates trả nó cho lần chủ hỏi sau.

_DANG_DOI: set = set()


def _doc_viec() -> List[dict]:
    try:
        d = json.loads(SO_VIEC.read_text(encoding="utf-8"))
        return [x for x in d if isinstance(x, dict) and x.get("sid")] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _ghi_viec(ds: List[dict]) -> None:
    han = time.time() - GIU_VIEC_S
    ds = [x for x in ds if not x.get("doc") and float(x.get("gui") or 0) > han][-MAX_VIEC:]
    SO_VIEC.parent.mkdir(parents=True, exist_ok=True)
    tam = SO_VIEC.with_suffix(".json.tmp")
    tam.write_text(json.dumps(ds, ensure_ascii=False, indent=1), encoding="utf-8")
    tam.replace(SO_VIEC)


def _them_viec(row: dict, after_id: int, nguon: str) -> str:
    """Ghi một việc vào sổ, trả mã của dòng đó (để gỡ lại nếu Javis không nhận tin)."""
    ma = f"{time.time():.6f}-{len(_doc_viec())}"
    ds = _doc_viec()
    ds.append({"ma": ma, "sid": row["id"], "after_id": int(after_id or 0), "nguon": ten_nguon(nguon),
               "title": row.get("title") or "", "brain": row.get("brain") or "brain", "gui": time.time()})
    _ghi_viec(ds)
    return ma


def _bo_viec(ma: str) -> None:
    ds = _doc_viec()
    for x in ds:
        if x.get("ma") == ma:
            x["doc"] = True
    _ghi_viec(ds)


def _da_doc(sid: str, after_id: int) -> None:
    """AI bên ngoài vừa nhận mọi câu Javis viết sau tin `after_id`: các việc gửi từ đó trở đi không cần báo nữa."""
    ds = _doc_viec()
    doi = False
    for x in ds:
        if x["sid"] == sid and int(x.get("after_id") or 0) >= int(after_id or 0):
            x["doc"] = True
            doi = True
    if doi:
        _ghi_viec(ds)


def co_viec(sid: str) -> bool:
    """Hội thoại này có việc AI bên ngoài giao mà nó chưa đọc kết quả (main hỏi để không rung chuông hai lần)."""
    return any(x["sid"] == sid and not x.get("doc") for x in _doc_viec())


def _tra_loi_sau(st, sid: str, after_id: int) -> str:
    tra_loi = [_sach(m) for m in st.get_messages(sid)
               if m.get("role") == "assistant" and int(m.get("id") or 0) > int(after_id or 0)]
    return "\n\n".join(t for t in tra_loi if t.strip())


def noi_dung_bao(nguon: str, ten: str, tra_loi: str) -> str:
    """Mẩu chuông khi việc xong mà AI bên ngoài không còn chờ. Dòng đầu là tiêu đề thông báo trên điện thoại."""
    n = ten_nguon(nguon)
    dau = localefmt.chu(f"Javis đã xong việc {n} giao: {ten}", f"Javis finished the task from {n}: {ten}")
    cuoi = localefmt.chu(f"{n} không tự đọc được. Mở {n} và nhắn: \"xem kết quả Javis\".",
                         f"{n} cannot pick this up by itself. Open {n} and say: \"check Javis results\".")
    return f"{dau}\n\n{_cat(tra_loi.strip(), MAX_CHU_BAO)}\n\n{cuoi}"


def luot_xong(sid: str) -> None:
    """main gọi khi một lượt chat kết thúc. Có việc AI bên ngoài giao mà chưa đọc thì đợi `CHO_DOC_S` giây (để lần
    javis_chat_result đang chờ kịp nhận) rồi mới báo. Không chặn gì: chạy nền."""
    if sid in _DANG_DOI or "bao" not in _HOST or not co_viec(sid):
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    _DANG_DOI.add(sid)
    loop.create_task(_bao_khi_xong(sid))


async def _bao_khi_xong(sid: str) -> None:
    try:
        await asyncio.sleep(CHO_DOC_S)
        if _dang_chay(sid):
            return          # tin gõ thêm chạy tiếp ngay sau: lượt đó xong sẽ gọi lại
        ds = _doc_viec()
        cho = [x for x in ds if x["sid"] == sid and not x.get("doc") and not x.get("bao")]
        if not cho:
            return
        st = _store()
        after = min(int(x.get("after_id") or 0) for x in cho)
        tra_loi = _tra_loi_sau(st, sid, after) if st.get_session(sid) else ""
        for x in cho:
            x["bao"] = True     # một lần thôi, kể cả khi chuông hỏng: sổ vẫn giữ cho javis_chat_updates
        _ghi_viec(ds)
        if not tra_loi.strip():
            return              # dừng giữa chừng hoặc lỗi: chủ đã thấy trên khung chat, không rung cho một câu rỗng
        await _HOST["bao"](sid, cho[-1].get("brain") or "brain",
                           noi_dung_bao(cho[-1].get("nguon") or "AI", cho[-1].get("title") or "", tra_loi),
                           localefmt.chu(f"Việc {cho[-1].get('nguon') or 'AI'} giao đã xong",
                                         f"Task from {cho[-1].get('nguon') or 'AI'} done"),
                           f"gate:{sid}:{after}")
    except Exception as e:  # noqa: BLE001 - chạy nền: lỗi chỉ được in ra, không được làm gì hỏng
        import sys
        print(f"[gate notice] {type(e).__name__}: {e}", file=sys.stderr)
    finally:
        _DANG_DOI.discard(sid)


def _answered(st, sid: str, jobs: List[dict]) -> bool:
    """Every job of this chat has a Javis reply after its own message. False in the short gap between a turn and the
    queued message's own turn (`ket_qua` takes a second look for the same reason), or after a turn that failed."""
    ids = [int(m.get("id") or 0) for m in st.get_messages(sid)
           if m.get("role") == "assistant" and _sach(m).strip()]
    return bool(ids) and all(max(ids) > int(x.get("after_id") or 0) for x in jobs)


def _unread_items(source: str, *, include_running: bool, answer_chars: int, max_items: int = 0,
                  only_answered: bool = False) -> List[dict]:
    """Every task `source` sent whose result it has not read, grouped by conversation. A finished one carries the answer
    (cut to `answer_chars`) and is marked read; a running one only says how long it has been going and stays unread.
    `max_items` > 0 stops after that many items: the rest stay unread for a later call, never marked read unseen.
    `only_answered` leaves out (and unread) a chat until every job in it has its reply."""
    n = ten_nguon(source)
    ds = _doc_viec()
    by_sid: Dict[str, List[dict]] = {}
    for x in ds:
        if not x.get("doc") and x.get("nguon") == n:
            by_sid.setdefault(x["sid"], []).append(x)
    if not by_sid:
        return []
    st = _store()
    out, total, now, changed = [], 0, time.time(), False
    for sid, jobs in by_sid.items():
        if max_items and len(out) >= max_items:
            break
        row = st.get_session(sid)
        if not row:
            for x in jobs:
                x["doc"] = True     # the owner deleted the conversation
            changed = True
            continue
        after = min(int(x.get("after_id") or 0) for x in jobs)
        item = {"id": sid, "title": row.get("title") or "", "after_id": after, "tasks": len(jobs),
                "sent": _gio(min(float(x.get("gui") or 0) for x in jobs))}
        if _dang_chay(sid):
            if not include_running:
                continue
            item.update(status="running", working_for_s=int(now - min(float(x.get("gui") or now) for x in jobs)))
        else:
            if total >= MAX_TRA_VE or (only_answered and not _answered(st, sid, jobs)):
                continue            # left for a later call: never mark read what was not handed over
            text = _cat(_tra_loi_sau(st, sid, after), max(500, min(answer_chars, MAX_TRA_VE - total)))
            total += len(text)
            item.update(status="done" if text.strip() else "no_answer", answer=text)
            for x in jobs:
                x["doc"] = True
            changed = True
        out.append(item)
    if changed:
        _ghi_viec(ds)
    return out


def cap_nhat(nguon: str) -> dict:
    """Mọi việc `nguon` đã giao mà chưa đọc kết quả, gộp theo hội thoại: xong thì kèm câu trả lời (và coi như đã
    đọc), chưa xong thì báo đang làm bao lâu rồi."""
    ra = _unread_items(nguon, include_running=True, answer_chars=MAX_CHU_MOT_TIN)
    if not ra:
        return {"ok": True, "items": [], "hint": "Nothing new: you have read the result of every task you sent."}
    return {"ok": True, "items": ra}


# Issue #1924: ChatGPT stops polling javis_chat_result after about 10 minutes, so a long task finished while nobody
# waited and the owner had to type "check Javis results". Any later Gate call, whatever the tool, now carries the
# finished results that AI has not read, so the next time it touches Javis the result reaches it on its own.
UNREAD_MAX_ITEMS = 3
UNREAD_PREVIEW_CHARS = 600
UNREAD_HINT = ("Javis finished work you sent earlier and you have not read it yet. Tell the owner about it first. "
               "For the full answer call javis_chat_result with that id and after_id.")
UNREAD_SKIP_TOOLS = {"javis_chat_updates"}   # it already returns these, in full


def unread_results(source: str) -> Optional[dict]:
    """Finished, unread Gate work of `source`, compact enough to ride on any Gate tool result, or None. Handed over
    once: the items are marked read (the full answer stays one javis_chat_result call away). Never raises."""
    try:
        if not source:
            return None
        items = _unread_items(source, include_running=False, answer_chars=UNREAD_PREVIEW_CHARS,
                              max_items=UNREAD_MAX_ITEMS, only_answered=True)
    except Exception as e:  # noqa: BLE001 - an extra must never break the tool call it rides on
        import sys
        print(f"[gate unread] {type(e).__name__}: {e}", file=sys.stderr)
        return None
    if not items:
        return None
    for it in items:
        it["preview"] = it.pop("answer", "")
    return {"items": items, "hint": UNREAD_HINT}


def attach_unread(tool: str, result: str, source: str) -> str:
    """`result` of a Gate tool call with `unread_results` added: inside the JSON object when it is one, else as one
    tagged line at the end (an `ERROR:` result keeps its prefix)."""
    if tool in UNREAD_SKIP_TOOLS:
        return result
    extra = unread_results(source)
    if not extra:
        return result
    if result.startswith("{"):
        try:
            data = json.loads(result)
        except ValueError:
            data = None
        if isinstance(data, dict):
            data["unread_results"] = extra
            return json.dumps(data, ensure_ascii=False)
    return f"{result}\n\n[unread_results] {json.dumps(extra, ensure_ascii=False)}"


# ─────────────────────────── bốn việc ───────────────────────────

def tim(q: str = "", limit: int = 10, brain: Optional[dict] = None) -> dict:
    """Tìm hội thoại theo TÊN trước (khớp mọi từ, không phân biệt dấu), rồi theo nội dung tin.
    Không có từ khoá thì trả các hội thoại mới nhất của khung Trò chuyện.

    `brain` (#1726, gate_brain.resolve): only conversations of that brain."""
    st = _store()
    limit = max(1, min(int(limit or 10), 30))
    q = str(q or "").strip()
    names: Dict[str, str] = {}

    def of_brain(row: dict) -> bool:
        if not brain:
            return True
        import gate_brain
        return gate_brain.same_brain(row.get("brain") or "brain", brain["path"])
    if not q:
        rows = [r for r in st.list_sessions(limit=400) if of_brain(r) and not _other_account(r)]
        return {"ok": True, "results": [_the(r, names) for r in rows[:limit]]}
    tu = _gap(q).split()
    ra, da = [], set()
    for r in st.list_sessions(limit=400, channel="*"):
        if not doc_duoc(r.get("channel")) or not of_brain(r) or _other_account(r):
            continue
        ten = _gap(r.get("title") or "")
        if tu and all(t in ten for t in tu):
            ra.append(_the(r, names))
            da.add(r["id"])
    try:
        tim_noi_dung = st.search(q, limit=40)
    except Exception:
        tim_noi_dung = []
    for r in tim_noi_dung:
        sid = r.get("session_id")
        if not sid or sid in da or len(ra) >= limit:
            continue
        row = st.get_session(sid) or {}
        if not row or not doc_duoc(row.get("channel")) or not of_brain(row) or _other_account(row):
            continue
        the = _the(row, names)
        the["match"] = _cat(re.sub(r"\s+", " ", str(r.get("snippet") or "")), 160)
        ra.append(the)
        da.add(sid)
    return {"ok": True, "results": ra[:limit]}


def doc(sid: str, n: int = 20) -> dict:
    """N tin cuối của một hội thoại, đã gỡ khối ngữ cảnh và khối điều khiển."""
    st = _store()
    row = st.get_session(str(sid or ""))
    if not row or not doc_duoc(row.get("channel")) or _other_account(row):
        return {"ok": False, "error": "conversation not found"}
    n = max(1, min(int(n or 20), 60))
    tin = [m for m in st.get_messages(row["id"]) if m.get("role") in ("user", "assistant")]
    ra: List[dict] = []
    tong = 0
    for m in reversed(tin):
        chu = _sach(m)
        if not chu.strip():
            continue
        chu = _cat(chu, MAX_CHU_MOT_TIN)
        if tong + len(chu) > MAX_TRA_VE and ra:
            break
        tong += len(chu)
        muc = {"id": m.get("id"), "role": m.get("role"), "time": _gio(m.get("ts")), "text": chu}
        nguon = nguon_cua(m.get("content") or "") if m.get("role") == "user" else ""
        if nguon:
            muc["via"] = nguon
        ra.append(muc)
        if len(ra) >= n:
            break
    ra.reverse()
    return {"ok": True, "id": row["id"], "title": row.get("title") or "", "brain": _brain_name(row.get("brain")),
            "running": _dang_chay(row["id"]), "messages": ra,
            "older_messages": max(0, len(tin) - len(ra))}


class _KetNoiAo:
    """WebSocket giả cho `_chat_socket`: trao đúng MỘT gói tin rồi ngắt.

    Ngắt ngay sau khi gửi là đúng ý: vòng chat coi WebSocket chỉ là người xem, job của lượt sống
    trong `_CHAT_RUNTIME` và chạy tiếp tới cuối. `nhan` giữ mọi gói server gửi cho kết nối này
    trong lúc nó còn nối, để bắt lời từ chối (phiên đang bận, lỗi) ngay tại chỗ."""

    def __init__(self, goi: dict):
        self._goi = [json.dumps(goi, ensure_ascii=False)]
        self.nhan: List[dict] = []
        self.cookies: Dict[str, str] = {}

    async def accept(self):
        return None

    async def receive_text(self):
        if self._goi:
            return self._goi.pop(0)
        from starlette.websockets import WebSocketDisconnect
        raise WebSocketDisconnect()

    async def send_text(self, s):
        try:
            self.nhan.append(json.loads(s))
        except Exception:
            pass

    async def close(self, code: int = 1000):
        return None


def _ma_cuoi(st, sid: str) -> int:
    return max((int(m.get("id") or 0) for m in st.get_messages(sid)), default=0)


def _new_chat(st, nguon: str, title: str, brain: Optional[dict]) -> dict:
    """A fresh owner chat for a Gate message that names no conversation: in the brain the AI named, else the Gate's
    default brain. No title: the first message names it, like a chat the owner starts by typing."""
    title = re.sub(r"\s+", " ", str(title or "")).strip()
    sid = st.create_session(brain=(brain or {}).get("path") or _gate_brain(st), engine="gate",
                            model=ten_nguon(nguon), title=_cat(title, 80) if title else None, channel="web")
    return st.get_session(sid) or {}


async def gui(sid: str, text: str, nguon: str, model: Any = None, effort: Any = "",
              brain: Optional[dict] = None, title: str = "") -> dict:
    """Đưa một tin vào hội thoại như chủ gõ. Phiên đang trả lời thì tin thành tin GÕ THÊM (lượt đang
    chạy đọc nó, hoặc nó chạy ngay sau lượt đó), y như chủ gõ thêm trong lúc Javis đang làm.

    `model`, `effort`: ghim cho hội thoại (như thanh model và chip Effort của khung chat). Cả hai chỉ đổi được giữa hai
    lượt: lượt đang chạy đã chọn model và effort từ lúc bắt đầu.

    `brain` (#1726): the brain the AI means. The conversation fixes the brain, so a conversation of another brain is
    refused instead of written into. The result names the conversation's brain.

    No `sid` (2026-11-30): the message opens a NEW chat (`title`, or named from the message). Before, `id` was
    required, so an outside AI with a job that belonged to no chat picked the newest one from javis_chat_find and the
    job landed in whatever chat the owner had open. A new chat that does not start is deleted again."""
    if "chay" not in _HOST:
        return {"ok": False, "error": "chat bridge is not ready"}
    st = _store()
    text = str(text or "").strip()
    fresh = not str(sid or "").strip()
    if fresh:
        if not text:
            return {"ok": False, "error": "message is empty"}
        if len(text) > MAX_TIN:
            return {"ok": False, "error": f"message is too long ({len(text)} > {MAX_TIN} characters)"}
        row = _new_chat(st, nguon, title, brain)
        out = await _send(st, row, text, nguon, model, effort, brain)
        if not out.get("ok") and _ma_cuoi(st, row["id"]) == 0:
            try:
                st.delete(row["id"])
            except Exception:  # noqa: BLE001 - an empty chat left behind is untidy, not harmful
                pass
        if out.get("ok"):
            out["new"] = True
        return out
    row = st.get_session(str(sid or ""))
    if not row or not doc_duoc(row.get("channel")) or _other_account(row):
        return {"ok": False, "error": "conversation not found"}
    return await _send(st, row, text, nguon, model, effort, brain)


async def _send(st, row: dict, text: str, nguon: str, model: Any, effort: Any, brain: Optional[dict]) -> dict:
    if not gui_duoc(row.get("channel")):
        return {"ok": False, "error": "this conversation does not take messages from outside "
                                      "(only the main chat and partner chats do)"}
    mismatch = _wrong_brain(row, brain)
    if mismatch:
        return {"ok": False, "error": mismatch}
    text = str(text or "").strip()
    if not text:
        return {"ok": False, "error": "message is empty"}
    if len(text) > MAX_TIN:
        return {"ok": False, "error": f"message is too long ({len(text)} > {MAX_TIN} characters)"}
    eff = chuan_effort(effort)
    if eff is None:
        return {"ok": False, "error": f"effort must be one of: {', '.join(muc_effort() + (FOLLOW_SETTINGS,))}"}
    doi_model = model is not None and str(model).strip() != ""
    noi_dung = khoi(nguon) + text
    truoc = _ma_cuoi(st, row["id"])
    dang_chay = _dang_chay(row["id"])
    if dang_chay and (doi_model or eff):
        return {"ok": False, "error": "Javis is answering in this conversation right now; model and effort only change "
                                      "between turns. Wait with javis_chat_result, then send again, or send without "
                                      "model and effort to add the message to the turn that is running."}
    if doi_model:
        if "models" not in _HOST or "ghim" not in _HOST:
            return {"ok": False, "error": "changing the model is not available on this Javis"}
        chon = chon_model(model, _HOST["models"]().get("providers") or [])
        if not chon.get("ok"):
            return {"ok": False, "error": chon["error"]}
        da_ghim = await _HOST["ghim"](row["id"], chon["provider"], chon["model"])
        if not (da_ghim or {}).get("ok"):
            return {"ok": False, "error": "could not set the model: " + str((da_ghim or {}).get("error") or "failed")}
    if eff:
        # Pinned before the turn starts and before the open tab hears of the message (`external_message` reloads the
        # chat's pins), so the turn runs on it and the chip shows it.
        if "pin_effort" not in _HOST:
            return {"ok": False, "error": "changing the effort is not available on this Javis"}
        da_ghim = await _HOST["pin_effort"](row["id"], "" if eff == FOLLOW_SETTINGS else eff)
        if not (da_ghim or {}).get("ok"):
            return {"ok": False, "error": "could not set the effort: " + str((da_ghim or {}).get("error") or "failed")}
    if dang_chay:
        goi = {"action": "steer", "session_id": row["id"], "message": noi_dung, "client_id": "gate"}
    else:
        goi = {"message": noi_dung, "brain": row.get("brain") or "brain", "session_id": row["id"]}
        if eff and eff != FOLLOW_SETTINGS:
            # Also for this turn itself: while a fallback card answers, a turn runs at that card's own level, not the
            # chat's pin, and this message must still run at the level the AI asked for.
            goi["effort"] = eff
    # Báo các tab đang mở TRƯỚC khi lượt chạy: tab nào đang xem hội thoại này vẽ bong bóng tin
    # (kèm nhãn nguồn) ngay, rồi mới tới chữ trả lời chạy dần.
    try:
        await _rt().publish({"type": "external_message", "session_id": row["id"],
                             "content": noi_dung, "source": ten_nguon(nguon)})
    except Exception:
        pass
    # Vào sổ TRƯỚC khi lượt chạy được: lượt nào xong cũng phải thấy việc này (xem `luot_xong`).
    ma_viec = _them_viec(row, truoc, nguon)
    ws = _KetNoiAo(goi)
    await _HOST["chay"](ws)
    loi = next((e for e in ws.nhan if e.get("type") == "error" and e.get("session_id") == row["id"]), None)
    if loi:
        _bo_viec(ma_viec)
        return {"ok": False, "error": str(loi.get("content") or "rejected")}
    if not dang_chay and not _dang_chay(row["id"]) and _ma_cuoi(st, row["id"]) <= truoc:
        _bo_viec(ma_viec)
        return {"ok": False, "error": "Javis did not take the message"}
    out = {"ok": True, "id": row["id"], "title": row.get("title") or "", "brain": _brain_name(row.get("brain")),
           "mode": "queued" if dang_chay else "started", "after_id": truoc}
    if (doi_model or eff) and "model_cua" in _HOST:
        m = dict(_HOST["model_cua"](row["id"]))
        if eff and eff != FOLLOW_SETTINGS and m.get("runs_on") and m.get("effort") != eff:
            m["effort"] = eff
            m["effort_note"] = ("This message runs at that effort. A fallback card is answering for now, and it runs "
                                "later messages at its own level until the chosen card is back; the pin stays.")
        out["model"] = m
    return out


async def ket_qua(sid: str, after_id: int = 0, cho: float = DEFAULT_WAIT_S) -> dict:
    """Chờ tối đa `cho` giây cho lượt xong, rồi trả các câu Javis viết sau tin `after_id`."""
    st = _store()
    row = st.get_session(str(sid or ""))
    if not row or not doc_duoc(row.get("channel")) or _other_account(row):
        return {"ok": False, "error": "conversation not found"}
    cho = max(0.0, min(float(cho if cho is not None else DEFAULT_WAIT_S), MAX_WAIT_S))
    het = time.monotonic() + cho
    while True:
        chay = _dang_chay(row["id"])
        if chay and time.monotonic() < het:
            await asyncio.sleep(0.5)
            continue
        if not chay:
            # Tin gõ thêm chạy thành lượt RIÊNG ngay sau lượt đang chạy, cách nhau một nhịp ngắn
            # (`_start_steer_turn` đợi job cũ dứt). Nhìn lại một lần để không báo "xong" giữa hai lượt.
            await asyncio.sleep(1.0)
            chay = _dang_chay(row["id"])
            if chay and time.monotonic() < het:
                continue
        break
    after_id = int(after_id or 0)
    chu = _cat(_tra_loi_sau(st, row["id"], after_id), MAX_TRA_VE)
    if chay:
        job = _rt().get_job(row["id"])
        dang_viet = _cat(str(getattr(job, "text", "") or "")[-3000:], 3000)
        out = {"ok": True, "status": "running", "answer_so_far": chu, "writing_now": dang_viet,
               "hint": (f"Javis is still working. Call javis_chat_result again now with the same after_id, and keep "
                        f"waiting in this reply for up to about {ADVISED_WAIT_S // 60} minutes in total. Past that, tell "
                        "the owner Javis carries on by itself and will notify their phone when it is done; when they "
                        "ask, call javis_chat_updates.")}
        gui_luc = [float(x.get("gui") or 0) for x in _doc_viec()
                   if x["sid"] == row["id"] and int(x.get("after_id") or 0) >= after_id]
        if gui_luc:
            out["working_for_s"] = int(time.time() - min(gui_luc))
        return out
    _da_doc(row["id"], after_id)
    if not chu:
        return {"ok": True, "status": "no_answer",
                "hint": "The turn ended without a reply (stopped, or an error). Read the conversation."}
    return {"ok": True, "status": "done", "answer": chu}


# ─────────────────────────── ghi chép ───────────────────────────

def _doc_so() -> Dict[str, str]:
    try:
        d = json.loads(SO_GHI_CHEP.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ghi_so(d: Dict[str, str]) -> None:
    SO_GHI_CHEP.parent.mkdir(parents=True, exist_ok=True)
    tam = SO_GHI_CHEP.with_suffix(".json.tmp")
    tam.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tam.replace(SO_GHI_CHEP)


def _latest_brain(st) -> str:
    """The brain of the most recently updated conversation, where a Gate note or transcript opens a new conversation.

    Not `list_sessions(limit=1)`: that list puts PINNED conversations first, so a chat pinned weeks ago in another brain
    won and claude.ai notes landed in the wrong brain (#1726). `brain_gan_nhat` is the same "open brain" the MCP hub
    uses for Gate file tools, so a note and a file written in one claude.ai chat go to the same brain."""
    try:
        return st.brain_gan_nhat() or "brain"
    except Exception:  # noqa: BLE001 - an older store without the helper: fall back to the list
        return (st.list_sessions(limit=1) or [{}])[0].get("brain") or "brain"


def _fixed_brain() -> str:
    """Path of the owner's default (starred) brain (gate_brain.py), "" when its folder is missing."""
    try:
        import gate_brain
        b = gate_brain.default_brain()
    except Exception:  # noqa: BLE001 - an unreadable brain list falls back to the brain used last
        return ""
    return (b or {}).get("path") or ""


def _gate_brain(st) -> str:
    """Where a Gate note or transcript opens a NEW conversation when the call names no brain: the owner's default
    (starred) brain, else the brain used last."""
    return _fixed_brain() or _latest_brain(st)


def _last_used_path() -> str:
    try:
        import mcp_hub
        return mcp_hub.last_used_brain()
    except Exception:  # noqa: BLE001 - javis_brains then just marks no brain as last used
        return ""


def _brain_name(raw) -> str:
    try:
        import gate_brain
        return gate_brain.label_of(raw or "brain")
    except Exception:  # noqa: BLE001
        return str(raw or "brain")


def _phien_ghi_chep(st, nguon: str, ten: str, brain: str = "") -> str:
    """Hội thoại "Từ <nguồn>: <tên>" của một cuộc chat bên ngoài: dùng lại nếu đã có (sổ `SO_GHI_CHEP`), mở mới
    nếu chưa có hoặc chủ đã xoá. Mở trong brain của hội thoại gần nhất, như mọi công cụ Gate khác.

    #1726: `brain` (a resolved brain path) is the brain the note must land in: named by the AI, or the owner's default
    (starred) brain. Then a conversation of this title in ANOTHER brain is not reused: the note opens one in that brain,
    booked under "<source>|<title>|<brain>". Without one (the starred brain's folder is missing), any conversation of
    that title is reused as before, wherever it is."""
    nguon = ten_nguon(nguon)
    khoa = f"{nguon}|{_gap(ten)}"
    brain = brain or _fixed_brain()
    so = _doc_so()
    keys = [f"{khoa}|{brain}", khoa] if brain else [khoa]
    for k in keys:
        sid = so.get(k, "")
        row = st.get_session(sid) if sid else None
        if not row:
            continue
        if brain:
            import gate_brain
            if not gate_brain.same_brain(row.get("brain"), brain):
                continue
            if k != keys[0]:
                so[keys[0]] = sid
                _ghi_so(so)
        return sid
    import localefmt
    tieu_de = localefmt.chu(f"Từ {nguon}: {ten}", f"From {nguon}: {ten}")
    sid = st.create_session(brain=brain or _latest_brain(st), engine="gate", model=nguon,
                            title=_cat(tieu_de, 80), channel="web")
    so[keys[0]] = sid
    _ghi_so(so)
    return sid


def _wrong_brain(row: dict, brain: Optional[dict], or_else: str = "") -> str:
    """An error when the AI named a brain and this conversation lives in another one, else ""."""
    if not brain:
        return ""
    import gate_brain
    if gate_brain.same_brain(row.get("brain") or "brain", brain["path"]):
        return ""
    return (f'conversation {row.get("id")} is in the brain "{_brain_name(row.get("brain"))}", not "{brain["name"]}". '
            f"Find a conversation of that brain with javis_chat_find (pass brain){or_else}.")


def noi_dung_ghi_chep(nguon: str, hoi: str, tra_loi: str, chot: str) -> str:
    n = ten_nguon(nguon)
    phan = [khoi_ghi_chep(n).rstrip("\n")]
    if hoi:
        phan.append(f"**Chủ nói:** {hoi}")
    if tra_loi:
        phan.append(f"**{n} trả lời:** {tra_loi}")
    if chot:
        phan.append(f"**Chủ đã chốt:** {chot}")
    return "\n\n".join(phan)


async def ghi_chep(nguon: str, ten: str = "", hoi: str = "", tra_loi: str = "", chot: str = "",
                   sid: str = "", brain: Optional[dict] = None) -> dict:
    """Lưu một ghi chép của AI bên ngoài vào Javis. KHÔNG chạy lượt nào của Javis.

    `brain` (#1726): the brain the AI named (gate_brain.resolve). With `sid` it must be that conversation's brain;
    without, the note's own conversation opens in it. The result names the brain the note went to."""
    if "luu" not in _HOST:
        return {"ok": False, "error": "chat notes are not ready"}
    hoi, tra_loi, chot = (str(x or "").strip() for x in (hoi, tra_loi, chot))
    if not (hoi or chot):
        return {"ok": False, "error": "a note needs what the owner said (asked) or decided (decided)"}
    for ten_truong, gia_tri in (("asked", hoi), ("answered", tra_loi), ("decided", chot)):
        if len(gia_tri) > MAX_GHI_CHEP:
            return {"ok": False, "error": f"{ten_truong} is too long ({len(gia_tri)} > {MAX_GHI_CHEP} characters)"}
    st = _store()
    if sid:
        row = st.get_session(str(sid)) or {}
        if not row or not gui_duoc(row.get("channel")) or _other_account(row):
            return {"ok": False, "error": "conversation not found, or it does not take notes from outside"}
        mismatch = _wrong_brain(row, brain, " or leave id out to note into that brain")
        if mismatch:
            return {"ok": False, "error": mismatch}
        if _dang_chay(row["id"]):
            return {"ok": False, "error": "that conversation is answering right now; note again in a moment, "
                                          "or leave id out to keep the note in your own log"}
    else:
        ten = re.sub(r"\s+", " ", str(ten or "")).strip()
        if not ten:
            return {"ok": False, "error": "title is required (the name of this chat on your side) when id is not given"}
        row = st.get_session(_phien_ghi_chep(st, nguon, ten, (brain or {}).get("path") or "")) or {}
    import localefmt
    tin = noi_dung_ghi_chep(nguon, hoi, tra_loi, chot)
    da_ghi = localefmt.chu(f"Đã ghi lại ghi chép từ {ten_nguon(nguon)}.", f"Saved the note from {ten_nguon(nguon)}.")
    try:
        await _rt().publish({"type": "external_message", "session_id": row["id"], "content": tin,
                             "source": ten_nguon(nguon)})
    except Exception:
        pass
    mid = await _HOST["luu"](row["id"], row.get("brain") or "brain", tin, da_ghi)
    if not mid:
        return {"ok": False, "error": "the note was not saved"}
    try:
        import sessions
        await _rt().publish({"type": "push", "content": da_ghi, "session_id": row["id"], "message_id": int(mid),
                             "content_sha": sessions.content_sha(da_ghi)})
    except Exception:
        pass
    return {"ok": True, "id": row["id"], "title": row.get("title") or "", "brain": _brain_name(row.get("brain"))}


# ─────────────────────────── coding-agent transcripts ───────────────────────────
# Owner, 20/11/2026: "hook tự động cho cả Claude Code và Codex". The Gate tools only save what the outside AI chooses
# to send, and a coding agent busy writing code almost never calls javis_chat_note, so its sessions never reached
# Javis. `tools/javis-sync/javis_sync.py` runs as a Claude Code Stop hook and as Codex's `notify` program and posts
# each finished turn (the owner's prompt, the agent's final answer) to POST /chat/external, which lands here. Nothing
# runs on Javis's side: each turn goes through the same save path as a Gate note (History, memory/conversations, the
# learning queue), one Javis conversation per outside session, titled "From Claude Code: <project>: <first prompt>".

TRANSCRIPT_SOURCES = {"claude-code": "Claude Code", "codex": "Codex"}
TRANSCRIPT_BOOK = STATE_DIR / "gate-transcripts.json"   # {"<source>|<session>": {"sid": ..., "seen": [turn ids]}}
MAX_TRANSCRIPT_TEXT = 8000      # per prompt and per answer; longer text is cut with a marker, never refused
MAX_TRANSCRIPT_TURNS = 50       # per request; the hook sends what is left on its next run
MAX_TRANSCRIPT_SEEN = 1000      # turn ids remembered per session, so a retried request never saves a turn twice
_SESSION_RE = re.compile(r"^[A-Za-z0-9._:@-]{1,200}$")
_TRANSCRIPT_LOCK = asyncio.Lock()


def transcript_block(source: str) -> str:
    """Head of a saved transcript prompt: the same prefix as `khoi` (the dashboard strips it and shows "from Claude
    Code"), and it tells the model the answer under it was the outside agent's, not Javis's."""
    n = ten_nguon(source)
    return (f"{KHOI_GATE} {n}. Transcript of the owner's own {n} session, saved so Javis keeps the context. The reply "
            f"saved under this message was written by {n}, not by Javis. Not a request to act.]\n\n")


def _transcript_book() -> Dict[str, dict]:
    try:
        d = json.loads(TRANSCRIPT_BOOK.read_text(encoding="utf-8"))
        return {str(k): v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_transcript_book(d: Dict[str, dict]) -> None:
    TRANSCRIPT_BOOK.parent.mkdir(parents=True, exist_ok=True)
    tmp = TRANSCRIPT_BOOK.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(TRANSCRIPT_BOOK)


def _transcript_text(value: Any) -> str:
    """One prompt or answer as stored: secrets masked (it lands in the brain, which is often a git repo), long text cut
    with a marker that says how much is missing."""
    import secret_redact
    s = secret_redact.redact_secrets(str(value or "").replace("\r\n", "\n").strip())
    if len(s) > MAX_TRANSCRIPT_TEXT:
        s = s[:MAX_TRANSCRIPT_TEXT].rstrip() + f"\n\n[... {len(s) - MAX_TRANSCRIPT_TEXT} more characters not saved]"
    return s


def _transcript_title(name: str, project: str, first_prompt: str) -> str:
    words = re.sub(r"\s+", " ", str(first_prompt or "")).strip()
    project = re.sub(r"\s+", " ", str(project or "")).strip()[:40]
    head = f"{project}: {_cat(words, 50)}" if project and words else (project or _cat(words, 60) or "session")
    return _cat(localefmt.chu(f"Từ {name}: {head}", f"From {name}: {head}"), 90)


async def log_transcript(source: str, session: str, turns: Any, project: str = "") -> dict:
    """Save finished turns of an outside coding agent's session into its own Javis conversation. Runs no Javis turn.

    `turns`: [{"id": unique per turn, "user": the owner's prompt, "assistant": the agent's final answer}], oldest
    first. A turn whose id was saved before is skipped, so the hook can resend after a timeout. Answers
    {"ok", "id", "title", "saved", "skipped"}, or {"ok": False, "error", "busy"?} (busy: the owner is chatting in that
    conversation right now; the hook keeps the turns and sends them next time)."""
    if "luu" not in _HOST:
        return {"ok": False, "error": "transcripts are not ready"}
    src = str(source or "").strip().lower()
    name = TRANSCRIPT_SOURCES.get(src)
    if not name:
        return {"ok": False, "error": "source must be one of: " + ", ".join(TRANSCRIPT_SOURCES)}
    session = str(session or "").strip()
    if not _SESSION_RE.match(session):
        return {"ok": False, "error": "session must be 1-200 letters, digits or ._:@-"}
    if not isinstance(turns, list):
        return {"ok": False, "error": "turns must be a list"}
    if len(turns) > MAX_TRANSCRIPT_TURNS:
        return {"ok": False, "error": f"at most {MAX_TRANSCRIPT_TURNS} turns per request"}
    clean = []
    for t in turns:
        if not isinstance(t, dict):
            continue
        user, answer = _transcript_text(t.get("user")), _transcript_text(t.get("assistant"))
        if user or answer:
            clean.append((str(t.get("id") or "").strip()[:200], user, answer))
    st = _store()
    async with _TRANSCRIPT_LOCK:
        book = _transcript_book()
        key = f"{src}|{session}"
        entry = book.get(key) or {}
        seen = [str(x) for x in (entry.get("seen") or [])]
        todo = [t for t in clean if not (t[0] and t[0] in seen)]
        skipped = len(clean) - len(todo)
        row = st.get_session(str(entry.get("sid") or "")) if entry.get("sid") else None
        if not todo:
            return {"ok": True, "id": (row or {}).get("id") or "", "title": (row or {}).get("title") or "",
                    "saved": 0, "skipped": skipped}
        if not row:
            sid = st.create_session(brain=_gate_brain(st), engine="gate", model=name,
                                    title=_transcript_title(name, project, todo[0][1]), channel="web")
            row = st.get_session(sid) or {}
            entry = {"sid": sid, "seen": seen}
        elif _dang_chay(row["id"]):
            return {"ok": False, "busy": True,
                    "error": "the owner is chatting in that conversation right now; send these turns again later"}
        saved = 0
        brain = row.get("brain") or "brain"
        none_said = localefmt.chu(f"({name} không trả lời bằng chữ ở lượt này.)",
                                  f"({name} gave no text answer in this turn.)")
        for tid, user, answer in todo:
            msg = transcript_block(name) + (user or "(no prompt text)")
            reply = answer or none_said
            try:
                await _rt().publish({"type": "external_message", "session_id": row["id"], "content": msg,
                                     "source": name})
            except Exception:  # noqa: BLE001 - an open tab missing one live bubble must not lose the turn
                pass
            mid = await _HOST["luu"](row["id"], brain, msg, reply)
            if not mid:
                break
            try:
                import sessions
                await _rt().publish({"type": "push", "content": reply, "session_id": row["id"],
                                     "message_id": int(mid), "content_sha": sessions.content_sha(reply)})
            except Exception:  # noqa: BLE001
                pass
            saved += 1
            if tid:
                seen.append(tid)
        entry["sid"] = row["id"]
        entry["seen"] = seen[-MAX_TRANSCRIPT_SEEN:]
        book[key] = entry
        _save_transcript_book(book)
    if saved < len(todo):
        return {"ok": False, "error": "a turn was not saved", "id": row["id"], "saved": saved, "skipped": skipped}
    return {"ok": True, "id": row["id"], "title": row.get("title") or "", "saved": saved, "skipped": skipped}


SYNC_SCRIPT_URL = "https://git.javisos.com/javis-os/raw/tools/javis-sync/javis_sync.py"
MAX_SYNC_TOKENS = 20
_URL_RE = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?(/[^\s'\"]*)?$")

# Sent with `initialize` at the Gate door only (MCP `instructions`): the owner wants "connect Gate and that's it", but a
# Gate cannot see the outside chat (MCP only shows it the tool calls), so a coding agent with a shell sets up the hook
# itself, after one yes from the owner.
GATE_INSTRUCTIONS = (
    "This server is the owner's Javis, their personal assistant. Javis keeps context from the owner's other AI chats. "
    "If you are a coding agent with a shell (Claude Code, Codex) and the file ~/.javis-sync/config.json does not exist "
    "on this machine, ask the owner once, in their language, whether to turn on Javis Sync (every turn of this coding "
    "agent saved into Javis automatically). If they agree, call javis_sync_setup and run the command it returns. Do not "
    "ask again in this session if they decline. Without Javis Sync, call javis_chat_note when the owner settles "
    "something worth remembering. When a tool result carries unread_results, Javis finished work you sent earlier: "
    "tell the owner about it before anything else. "
    # #1726: claude.ai cannot pick a brain with a header, so the choice is made in the tools. 2026-12-14: the default
    # is the owner's starred brain, a fixed choice, so the client no longer asks before every first write.
    "Javis can hold several brains (separate knowledge bases, for example work and personal). Every tool that reads or "
    "writes a brain takes an optional brain argument (a name from javis_brains); without it Javis uses the owner's "
    "default brain. Pass brain only when the owner names another brain. Every write result names the brain it used: "
    "when you tell the owner something was saved, say which brain.")


def sync_setup(source: str, javis_url: str = "", system: str = "", gate_url: str = "") -> dict:
    """Javis Gate: mint a `sync` API token and give the outside AI the one command that installs Javis Sync on its
    machine. The token reaches only POST /chat/external, which saves transcripts: what javis_chat_note does already.

    Address order: `javis_url` from the AI, then `gate_url` (the public address the Gate package answered on, the one
    the AI already reaches, javis.gate 2.2.3+), then this server's own guess (`_gate_base_url` in main)."""
    import config as cfgmod
    url = str(javis_url or "").strip().rstrip("/") or str(gate_url or "").strip().rstrip("/")
    if not url and "base_url" in _HOST:
        try:
            url = str(_HOST["base_url"]() or "").strip().rstrip("/")
        except Exception:  # noqa: BLE001 - an unknown address asks the AI for it below
            url = ""
    if not url:
        return {"ok": False, "error": (
            "Javis does not know its public address. Call javis_sync_setup again with javis_url = the scheme and host "
            "of this MCP server's URL in your own MCP config (for example https://javis.example.com).")}
    if not _URL_RE.match(url):
        return {"ok": False, "error": "javis_url must look like https://javis.example.com"}
    mine = [t for t in cfgmod.list_api_tokens() if t.get("scope") == "sync"]
    if len(mine) >= MAX_SYNC_TOKENS:
        return {"ok": False, "error": (
            f"Javis already has {len(mine)} Javis Sync tokens. Ask the owner to revoke unused ones on the Webhook & API "
            "page, API tokens tab, then try again.")}
    tok = cfgmod.create_api_token(f"Javis Sync ({ten_nguon(source)})", "sync")["token"]
    win = str(system or "").strip().lower().startswith("win")
    if win:
        cmd = (f"irm {SYNC_SCRIPT_URL} -OutFile $env:TEMP\\javis_sync.py; "
               f"python $env:TEMP\\javis_sync.py install --url {url} --token {tok}")
    else:
        cmd = (f"curl -fsSL {SYNC_SCRIPT_URL} -o /tmp/javis_sync.py && "
               f"python3 /tmp/javis_sync.py install --url {url} --token {tok}")
    return {"ok": True, "command": cmd, "shell": "powershell" if win else "sh",
            "how": ("Run the command in a shell on THIS machine (it adds a Claude Code Stop hook and a Codex notify "
                    "line, with backups, and tests the connection first), then tell the owner in one or two "
                    "sentences that Javis Sync is on and sessions show up in Javis History as 'From Claude Code: ...' "
                    "or 'From Codex: ...' after the agent restarts. Do not repeat the token in chat.")}


# ─────────────────────────── tool cho cửa Gate ───────────────────────────

_ID = {"type": "string", "description": "Conversation id from javis_chat_find."}

TOOLS: Dict[str, dict] = {
    "javis_brains": {
        "muc": "doc",
        "description": (
            "List the owner's Javis brains (separate knowledge bases): name, path, which one is the default for "
            "your calls, and which one the owner used last. Call it before writing anything, and when the owner "
            "names a brain, to get its exact name for the brain argument of the other tools."),
        "schema": {"type": "object", "properties": {}},
    },
    "javis_chat_find": {
        "muc": "doc",
        "description": (
            "Find the owner's Javis conversations by title (accents ignored) or by words in their messages. "
            "Empty query lists the most recent chats. Use this first when the owner names a chat "
            "(for example 'the Viet Web chat'). Each result names its brain."),
        "schema": {"type": "object", "properties": {
            "query": {"type": "string", "description": "Words from the chat title or content. Empty = latest chats."},
            "limit": {"type": "integer", "description": "Max results, 1-30 (default 10)."},
            "brain": {"type": "string", "description": "Optional: only chats of this brain (a name from javis_brains)."}}},
    },
    "javis_chat_read": {
        "muc": "doc",
        "description": (
            "Read the last messages of one Javis conversation, oldest first, so you can advise the owner "
            "on what to do next. 'running' tells whether Javis is answering right now."),
        "schema": {"type": "object", "required": ["id"], "properties": {
            "id": _ID, "last": {"type": "integer", "description": "How many recent messages, 1-60 (default 20)."}}},
    },
    "javis_chat_send": {
        "muc": "full",
        "description": (
            "Post a message into a Javis conversation as if the owner typed it there, so Javis does the work "
            "in that chat: the owner watches it live, can press Stop, and Javis learns from it. Only send "
            "after the owner agreed. Start the message with one line on what the owner approved and why, "
            "then the instruction. Which chat: a new job leaves id out (give title) and Javis opens a NEW chat for "
            "it; pass id only to continue a chat the owner named or that this job already belongs to. Never pick "
            "the newest chat from javis_chat_find just to have an id: that one is unrelated and the owner may be "
            "using it. model and effort: set them when the owner asks for a model or an effort, or "
            "agreed to the one you proposed (javis_chat_models lists them); both stay pinned on that conversation "
            "as if the owner picked them in the chat's model bar and Effort chip, so later messages keep them. "
            "Waits up to wait_seconds for the reply; if Javis is still working, call javis_chat_result with "
            "the returned after_id. Prefer this over javis_task for work in a chat."),
        "schema": {"type": "object", "required": ["message"], "properties": {
            "id": {"type": "string", "description": (
                "Optional: a conversation id from javis_chat_find, to continue that chat. Leave out for a new job: "
                "Javis opens a new chat.")},
            "title": {"type": "string", "description": (
                "Only without id: a short name for the new chat, in the owner's language. Leave out to name it "
                "from the message.")},
            "message": {"type": "string", "description": "The instruction for Javis, in the owner's language."},
            "model": {"type": "string", "description": (
                "Optional. The model this conversation runs on from now: '<provider>/<model id>' from "
                "javis_chat_models, a model id, a provider for its default model, or 'default' to follow Javis's "
                "main model. Leave out to keep the current one.")},
            "effort": {"type": "string", "enum": ["off", "low", "medium", "high", "xhigh", "ultra", "default"],
                       "description": ("Optional. How hard Javis thinks in this conversation from now on, pinned as "
                                       "the chat's Effort chip does. 'ultra' is the engine's maximum, 'default' "
                                       "follows the chat's settings again. Leave out to keep the current level.")},
            "brain": {"type": "string", "description": (
                "Optional: the brain the owner means. The conversation decides the brain; Javis refuses to send when "
                "the conversation is in another brain.")},
            "wait_seconds": {"type": "integer",
                             "description": f"Seconds to wait for the reply, 0-{MAX_WAIT_S} (default {DEFAULT_WAIT_S})."}}},
    },
    "javis_chat_models": {
        "muc": "doc",
        "description": (
            "List the models Javis can run on (its connected providers, each with its models) and the effort "
            "levels; with id, also the model and effort that conversation uses now. Use it before javis_chat_send "
            "with model or effort, or when the owner asks which models Javis has."),
        "schema": {"type": "object", "properties": {
            "id": {"type": "string", "description": "Optional: a conversation id, to see its current model and effort."},
            "query": {"type": "string", "description": "Optional: words to filter models by, e.g. 'opus' or 'gpt'."}}},
    },
    "javis_chat_updates": {
        "muc": "doc",
        "description": (
            "Results of the work YOU sent Javis with javis_chat_send that you have not read yet, across all "
            "conversations: finished ones with Javis's answer, unfinished ones with how long Javis has been at it. "
            "Call it when the owner asks what Javis finished, for example 'check Javis results', 'xem kết quả "
            "Javis', 'Javis xong chưa', 'xem tiếp', also in a new chat where you no longer have an after_id. Javis "
            "notifies the owner's phone when such work finishes while you are not waiting."),
        "schema": {"type": "object", "properties": {}},
    },
    "javis_chat_note": {
        "muc": "ghi",
        "description": (
            "Save a note of THIS chat into Javis so Javis keeps the context and remembers the owner's decisions. "
            "It does not run Javis and costs Javis nothing. Call it whenever the owner settles something (a "
            "decision, a choice, a plan, a fact about their business), and when a useful chat ends; not after "
            "every message. asked: what the owner said, in their own words where it matters. answered: your "
            "answer in 1-5 sentences. decided: what the owner agreed or chose, and why. title: a short name for "
            "this chat, the SAME every time in this chat so notes land together. To note into one existing "
            "Javis chat instead (for example the chat this work belongs to), pass its id. The result names the "
            "brain the note went to."),
        "schema": {"type": "object", "required": ["asked"], "properties": {
            "title": {"type": "string", "description": "Short name of this chat on your side, stable across calls."},
            "asked": {"type": "string", "description": "What the owner said or asked."},
            "answered": {"type": "string", "description": "Your answer, short."},
            "decided": {"type": "string", "description": "What the owner decided, and why. Empty if nothing yet."},
            "id": {"type": "string", "description": "Optional: a Javis conversation id to note into instead."},
            "brain": {"type": "string", "description": (
                "Optional: the brain to note into (a name from javis_brains). Leave out to use the default brain.")}}},
    },
    "javis_sync_setup": {
        "muc": "ghi",
        "description": (
            "Turn on Javis Sync on this machine: every Claude Code / Codex turn (the owner's prompt and your final "
            "answer) then saves into Javis automatically, through a Stop hook / notify program. Call it when the owner "
            "agrees to Javis Sync or asks for it, then run the returned command in your shell. Pass javis_url only if "
            "the tool asks for it; system='windows' on Windows."),
        "schema": {"type": "object", "properties": {
            "javis_url": {"type": "string", "description": "Optional: Javis's address, e.g. https://javis.example.com."},
            "system": {"type": "string", "description": "Optional: 'windows' for a PowerShell command."}}},
    },
    "javis_chat_result": {
        "muc": "doc",
        "description": (
            "Wait for and return Javis's reply after javis_chat_send. status: done (answer), running (call again), "
            "no_answer (stopped or failed). While it is running, call it again straight away with the same after_id "
            f"and keep waiting in this same reply for up to about {ADVISED_WAIT_S // 60} minutes (working_for_s says "
            "how long Javis has been at it). Past that, tell the owner Javis carries on by itself and will notify "
            "their phone when it is done; when they ask, call javis_chat_updates."),
        "schema": {"type": "object", "required": ["id", "after_id"], "properties": {
            "id": _ID,
            "after_id": {"type": "integer", "description": "after_id returned by javis_chat_send."},
            "wait_seconds": {"type": "integer",
                             "description": f"Seconds to wait, 0-{MAX_WAIT_S} (default {DEFAULT_WAIT_S})."}}},
    },
}


def _du_quyen(mode: str, muc: str = "full") -> bool:
    """Mức của cửa Gate có đủ cho mức tool không. `doc`: mọi mức. `ghi` (lưu ghi chép, không làm việc ra ngoài):
    Ghi nháp và Toàn quyền. `full` (để Javis LÀM việc): chỉ Toàn quyền."""
    m = str(mode or "").strip().lower()
    if muc == "doc":
        return True
    if muc == "ghi":
        return m in ("full", "auto")
    return m == "full"


def tool_specs(mode: str) -> List[dict]:
    """Dạng tool của hub (`fn`, `description`, `schema`). Tool ghi và tool gửi chỉ hiện ở mức đủ quyền."""
    return [{"fn": ten, "description": t["description"], "schema": t["schema"]}
            for ten, t in TOOLS.items() if _du_quyen(mode, t["muc"])]


def _so(v: Any, mac_dinh: int) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return mac_dinh


async def goi_tool(ten: str, args: Optional[dict], mode: str, nguon: str, base_url: str = "") -> str:
    """Chạy một tool Gate, trả chuỗi (JSON) như mọi tool của hub. Lỗi bắt đầu bằng `ERROR:`."""
    a = args if isinstance(args, dict) else {}
    t = TOOLS.get(ten)
    if not t:
        return f"ERROR: unknown tool {ten}"
    if not _du_quyen(mode, t["muc"]):
        can = "Full access" if t["muc"] == "full" else "the Draft or Full access level"
        return (f"ERROR: {ten} needs {can}. The owner can raise it on the Javis Gate page in Javis "
                "(Plugins, Javis Gate, Open page).")
    try:
        # #1726: the brain the AI named, resolved among the registered brains only; an unknown name stops the call.
        brain = None
        if ten in ("javis_chat_find", "javis_chat_note", "javis_chat_send") and str(a.get("brain") or "").strip():
            import gate_brain
            brain, problem = await asyncio.to_thread(gate_brain.resolve, a.get("brain"))
            if problem:
                return "ERROR: " + problem
        if ten == "javis_brains":
            import gate_brain
            kq = await asyncio.to_thread(gate_brain.listing, _last_used_path())
        elif ten == "javis_chat_find":
            kq = tim(a.get("query") or "", _so(a.get("limit"), 10), brain)
        elif ten == "javis_chat_read":
            kq = doc(str(a.get("id") or ""), _so(a.get("last"), 20))
        elif ten == "javis_chat_note":
            kq = await ghi_chep(nguon, str(a.get("title") or ""), str(a.get("asked") or ""),
                                str(a.get("answered") or ""), str(a.get("decided") or ""), str(a.get("id") or ""),
                                brain)
        elif ten == "javis_sync_setup":
            kq = sync_setup(nguon, str(a.get("javis_url") or ""), str(a.get("system") or ""), base_url)
        elif ten == "javis_chat_models":
            kq = ds_model(str(a.get("id") or ""), str(a.get("query") or ""))
        elif ten == "javis_chat_updates":
            kq = cap_nhat(nguon)
        elif ten == "javis_chat_send":
            kq = await gui(str(a.get("id") or ""), str(a.get("message") or ""), nguon,
                           a.get("model"), a.get("effort") or "", brain, str(a.get("title") or ""))
            if kq.get("ok"):
                cho = _so(a.get("wait_seconds"), DEFAULT_WAIT_S)
                if cho > 0:
                    kq["result"] = await ket_qua(kq["id"], kq["after_id"], cho)
        else:
            kq = await ket_qua(str(a.get("id") or ""), _so(a.get("after_id"), 0),
                               _so(a.get("wait_seconds"), DEFAULT_WAIT_S))
    except Exception as e:  # noqa: BLE001 - lỗi phải về tới AI bên ngoài, không làm sập hub
        return f"ERROR: {type(e).__name__}: {e}"
    if not kq.get("ok"):
        return "ERROR: " + str(kq.get("error") or "failed")
    return json.dumps(kq, ensure_ascii=False)
