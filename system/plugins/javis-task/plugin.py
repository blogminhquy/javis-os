"""Plugin bundled: tool `javis_task` - giao việc Kanban và xem tiến độ, từ MỌI engine.

Vì sao tool này tồn tại
=======================
`CLAUDE.md` và `docs/10-models-va-engine.md` đều hứa mọi bộ não được cấp cùng một bộ đồ nghề,
trong đó có "giao việc Kanban", và khác biệt duy nhất là chạy được lệnh máy hay không.

Lời hứa đó SAI cho tới bản này. Đường duy nhất để giao việc là `POST /kanban/task`, mà gọi được
nó thì phải có Bash và curl - tức là chỉ Claude Code với Codex. Năm engine API đứng ngoài. Tệ
hơn, chính `CLAUDE.md` còn dặn Javis "đừng bao giờ nói mình không làm task được, sai sự thật",
nên một engine API sẽ TỰ TIN nhận lời rồi im lặng không làm gì - kiểu hỏng tệ nhất, vì người
dùng đợi một việc không bao giờ chạy.

Hai cách sửa: hạ tài liệu xuống cho khớp mã, hoặc nâng mã lên cho khớp tài liệu. Chủ repo chọn
cách hai (2026-08-04), vì giao việc là thứ dùng thật và để nó chỉ chạy trên hai engine thì lời
hứa "đổi não thoải mái không mất chức năng" thủng đúng chỗ đáng tiếc nhất.

Gọi THẲNG, không đi vòng qua HTTP
=================================
`javis-schedule` POST tới `/reminders` được vì route đó CỐ Ý miễn đăng nhập cho localhost
(`main._AUTH_LOCAL_EXACT`). `/kanban/task` thì không, và cách duy nhất để nó gọi được qua HTTP
là thêm vào danh sách miễn auth đó - nghĩa là bất kỳ tiến trình nào trên cùng máy chủ cũng giao
được việc cho Javis mà không cần credential. Không đáng, khi plugin vốn đã chạy IN-PROCESS:
`tasks.current()` cho ngay hàng đợi thật, không hở thêm cửa nào.

Mức quyền
=========
- Mặc định `full`: việc tự thao tác THẬT ra ngoài (tạo đơn, thanh toán, chạy quảng cáo, gửi
  tin) như lúc người dùng đang ngồi chat. Chủ repo bỏ luật "không giao tự động tiền/đơn/đăng
  bài/nhắn khách" ngày 2026-09-10; trước đó tool này từ chối thẳng `mode="full"` và mặc định
  `suggest`. Muốn việc nhẹ hơn thì truyền `mode="auto"` (ghi nháp) hoặc `"suggest"` (chỉ đọc).

Hai luật còn giữ, vì chúng không liên quan tới mức quyền mà tới việc chạy ĐÚNG brain và về ĐÚNG
người:
- `vault_root` rỗng -> báo lỗi rõ, TUYỆT ĐỐI không âm thầm rơi về Brain Default. Giao việc nhầm
  brain là việc chạy trên dữ liệu của người khác.
- `chat_id` rỗng thì CẢNH BÁO trong kết quả trả về chứ không nuốt: kết quả việc sẽ đi về ID
  Telegram đầu tiên trong whitelist, mà máy chưa đấu Telegram thì MẤT HÚT. Model phải lấy mã
  phiên từ khối "KÊNH HỘI THOẠI HIỆN TẠI" và truyền vào.

Phạm vi: `add`, `list`, `answer` (0.235.0), `accept` và `fix` (2026-11-08), `cancel` (issue 1426). Chuyển cột, duyệt
việc chờ phê duyệt vẫn làm ở trang Nhiệm vụ - đó là những thao tác cần nhìn thấy bảng, và mô tả tool nói thẳng như vậy
thay vì để model đoán.

`cancel` (issue 1426): cancels a job through `TasksFeature.cancel`, the same path as the Tasks page button, so a
running job has its worker stopped and the job log gets the line the page writes, plus the owner's reason. Always by
`id`: cancelling is not undone, so a missing id is never guessed. `fix` also takes `note`, the owner's extra
instruction for the redo; it lands in the job's Q&A log as a follow-up the next run reads.

`answer` (0.235.0): việc nền dừng lại hỏi (`[[NEEDS_INPUT]]`) thì câu hỏi về khung chat của
người giao việc. Người đó trả lời NGAY trong chat (web, Telegram, Zalo), model chuyển nguyên văn
vào đây và việc chạy tiếp với câu trả lời. Thiếu `id` mà brain chỉ có đúng MỘT việc đang chờ thì
dùng việc đó; nhiều hơn thì trả danh sách để model hỏi lại, KHÔNG đoán.

`accept` / `fix` (2026-11-08): việc chạy xong mà máy tự kiểm vẫn chưa qua sau một lần tự sửa thì dừng ở
`acceptance_failed` và nhắn về chat. Không có câu hỏi nào để trả lời, chỉ có hai lựa chọn: chấp nhận kết quả, hoặc
trả về cho người làm sửa lại. Chủ chọn ngay trong chat thay vì phải mở trang Nhiệm vụ. Cùng luật chọn việc với
`answer`: thiếu `id` mà chỉ có một việc đang chờ chọn thì dùng việc đó, nhiều hơn thì trả danh sách để hỏi lại.

`route` (0.107.0): `auto` hoặc `wf:<slug>` của một quy trình CÓ THẬT. Trước bản này tool không
có tham số này, trong khi mô tả của `javis_workflow` lại bảo "dùng javis_task với route
wf:<slug>" - nên chat không có cách nào giao một lần chạy quy trình thật. Ngày 13/10 việc S07
được giao với route auto, tên quy trình chỉ nằm trong mô tả, và sáu agent của quy trình chưa
từng được gọi lần nào. Giờ route sai slug bị từ chối rõ, còn route auto mà tên việc nhắc đúng
một quy trình có thật thì kết quả trả về cảnh báo để model giao lại cho đúng.
"""
from __future__ import annotations

import contextvars
import re
import time
from pathlib import Path

import tasks as tasks_mod
from localefmt import reply_text as chu, ngon_ngu_tra_loi
import workflow_graph

try:
    from skill_router import read_frontmatter_only
except Exception:          # chạy lẻ ngoài máy chủ
    read_frontmatter_only = None

try:
    import luot_dang_chay
except Exception:          # chạy ngoài máy chủ (test lẻ): không có sổ thì thôi đoán
    luot_dang_chay = None

# Trần ký tự cho phần liệt kê việc. Kết quả tool đi thẳng vào ngữ cảnh của lượt chat, và engine
# API còn bị cắt ở 8000 ký tự (engine._clip_tool_result) - liệt kê 200 việc là đẩy văng phần
# quan trọng của câu hỏi ra ngoài.
_LIST_MAX = 40

# Cột đáng báo cáo, theo thứ tự người dùng quan tâm: đang chạy trước, xong rồi để cuối.
_COT = [
    ("running", "đang chạy"),
    ("review", "chờ duyệt"),
    ("blocked", "kẹt"),
    ("ready", "sẵn sàng"),
    ("todo", "chờ tới lượt"),
    ("triage", "mới nhận"),
    ("done", "xong"),
]

_MODE_CHO_PHEP = ("suggest", "auto", "full")
_MODE_MAC_DINH = "full"

# Chỉ mức điều phối "auto" mới có dispatcher lấy việc ra chạy (`tasks.TaskRunner._dispatch`).
# "off" (mặc định của MỌI brain mới) và "manual" đều để việc nằm im vô thời hạn.
_CANH_BAO_DIEU_PHOI = (
    "LƯU Ý QUAN TRỌNG: điều phối việc nền của brain này đang ở mức \"{muc}\" nên việc chỉ nằm "
    "xếp hàng, KHÔNG tự chạy và sẽ không có kết quả nào tự về. Phải nói thẳng điều này với "
    "người dùng và bảo họ bật \"AI tự vận hành\" ở trang Nhiệm vụ, đừng hứa là việc đang chạy."
)


def _paused(muc):
    return chu(_CANH_BAO_DIEU_PHOI.format(muc=muc), 'Orchestration is "{muc}". The job is queued and will not run automatically. '
               'Tell the user to enable AI self-driving on the Tasks page. Do not report this job as running.'.format(muc=muc))


def _dieu_phoi_chay(muc) -> bool:
    return str(muc or "").strip().lower() == "auto"


def _workflows(f, vault_root) -> dict:
    """{slug: (name, status)} of the brain's workflows. Empty when unreadable."""
    try:
        d = Path(f.deps.workflows_dir(vault_root))
    except Exception:
        return {}
    out = {}
    try:
        files = sorted(d.glob("*.md")) if d.is_dir() else []
    except OSError:
        files = []
    for fp in files:
        meta = {}
        if read_frontmatter_only is not None:
            try:
                meta = read_frontmatter_only(fp)[0] or {}
            except Exception:
                meta = {}
        out[fp.stem] = (str(meta.get("name") or fp.stem), workflow_graph.workflow_status(meta))
    return out


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").lower()).strip()


def _workflow_nhac_toi(wfs: dict, title: str, intent: str) -> list:
    """Slugs of workflows the job text names (by slug or by display name)."""
    text = _norm(title + " " + intent)
    hits = []
    for slug, (name, _status) in wfs.items():
        if ((len(slug) >= 6 and slug.lower() in text)
                or (len(_norm(name)) >= 6 and _norm(name) in text)):
            hits.append(slug)
    return hits


def _feature():
    view = _VIEW_CTX.get()
    if view is not None:
        return view, ""
    f = tasks_mod.current()
    if f is None:
        return None, chu("ERROR: hàng đợi việc chưa sẵn sàng (máy chủ đang khởi động?). "
                      "Thử lại sau vài giây, hoặc giao việc ở trang Nhiệm vụ trên dashboard.", "ERROR: The job queue is not ready. Try again shortly.")
    return f, ""


def _them(args, ctx) -> str:
    if not ctx.vault_root:
        return chu("ERROR: chưa biết đang làm việc trên brain nào nên không giao việc được. "
                "Giao ở trang Nhiệm vụ trên dashboard, ở đó brain đã xác định rõ.", "ERROR: No active brain. Use the Tasks page.")
    tieu_de = str((args or {}).get("title") or "").strip()
    if not tieu_de:
        return chu("ERROR: thiếu title - việc phải có tên thì người dùng mới theo dõi được.", "ERROR: A title is required.")

    mode = str((args or {}).get("mode") or _MODE_MAC_DINH).strip().lower()
    # Mode lạ (model gõ sai, hoặc bịa ra tên mức) kẹp về mặc định thay vì để enqueue tự xử.
    if mode not in _MODE_CHO_PHEP:
        mode = _MODE_MAC_DINH

    f, loi = _feature()
    if loi:
        return loi

    route = str((args or {}).get("route") or "auto").strip() or "auto"
    wfs = _workflows(f, ctx.vault_root)
    canh_bao_route = ""
    if route != "auto":
        slug = route[3:].strip() if route.startswith("wf:") else ""
        if not slug:
            if ngon_ngu_tra_loi() == "en":
                return "ERROR: Use auto or wf:<slug>. Available workflows: " + (", ".join(sorted(wfs)) or "(none)")
            return ("ERROR: route chỉ nhận 'auto' hoặc 'wf:<slug>' của một quy trình có thật. "
                    "Quy trình đang có: " + (", ".join(sorted(wfs)) or "(chưa có quy trình nào)") + ".")
        if slug not in wfs:
            if ngon_ngu_tra_loi() == "en":
                return f"ERROR: No workflow '{slug}'. Job not queued. Available: " + (", ".join(sorted(wfs)) or "(none)")
            return (f"ERROR: không có quy trình '{slug}' trong brain này nên chưa giao việc. "
                    "Quy trình đang có: " + (", ".join(sorted(wfs)) or "(chưa có quy trình nào)")
                    + ". Hỏi lại người dùng nếu không chắc quy trình nào.")
        route = f"wf:{slug}"
        if wfs[slug][1] != "active":
            canh_bao_route = (f"LƯU Ý: quy trình '{wfs[slug][0]}' đang TẮT, nên việc này sẽ dừng "
                              "chờ ngay khi tới lượt chạy. Bảo người dùng bật quy trình ở trang Cộng "
                              "sự, rồi chạy lại việc ở trang Nhiệm vụ.")
    else:
        nhac = _workflow_nhac_toi(wfs, tieu_de, str((args or {}).get("intent") or ""))
        if nhac:
            canh_bao_route = (
                "CẢNH BÁO: việc này nhắc tới quy trình " + ", ".join(f"wf:{s}" for s in nhac)
                + " nhưng được giao với route auto, nên MỘT worker chung sẽ làm hết thay vì chạy "
                "đúng các agent của quy trình. Nếu người dùng muốn chạy quy trình đó thì giao lại "
                "với route=wf:<slug> (đặt tên việc khác đi, vì tên trùng sẽ bị từ chối).")

    chat_id = str((args or {}).get("chat_id") or "").strip()
    # Model quên chat_id thì hỏi sổ lượt đang chạy (0.64.49): đúng một khung chat đang hỏi trên
    # brain này thì đó chính là người giao việc. Không chắc thì để trống như cũ và cảnh báo.
    tu_gan = False
    if not chat_id and luot_dang_chay is not None:
        try:
            chat_id = luot_dang_chay.doan_chat_id(ctx.vault_root)
            tu_gan = bool(chat_id)
        except Exception:
            chat_id = ""
    deps = [d.strip() for d in str((args or {}).get("deps") or "").split(",") if d.strip()]
    # 0.429.0: a dedicated chatbot's turn stamps the job with that bot ("bot:<id>"), so the Tasks page shows it under
    # the bot's assistant instead of Javis Core. The host sets the bot in turn_context, never the model.
    nguoi_tao = "chat"
    try:
        import turn_context
        _bot = str((turn_context.current() or {}).get("bot_id") or "").strip()
        if _bot:
            nguoi_tao = f"bot:{_bot}"
    except Exception:
        pass
    # Issue 1481: done-criteria handed in with the job (a list, or one line per criterion).
    raw = (args or {}).get("acceptance")
    if isinstance(raw, str):
        raw = raw.splitlines()
    acceptance = [str(x).strip()[:500] for x in (raw if isinstance(raw, list) else []) if str(x).strip()]
    acceptance = acceptance[:getattr(tasks_mod, "MAX_FIXED_ACCEPTANCE", 20)]
    replaced = [d.strip() for d in str((args or {}).get("supersedes") or "").split(",") if d.strip()]
    try:
        tid = f.enqueue(
            ctx.vault_root,
            tieu_de,
            str((args or {}).get("intent") or "").strip() or tieu_de,
            route,
            2,
            deps,
            False,
            nguoi_tao,
            chat_id,
            "auto",
            mode,
            "",
            **({"acceptance": acceptance} if acceptance else {}),
            **({"supersedes": replaced} if replaced else {}),
        )
    except tasks_mod.task_store.SupersedeError as e:
        return chu("ERROR: chưa giao việc. supersedes chỉ nhận việc đang KẸT của chính người giao, trong brain này. Không "
                   "hợp lệ: " + ", ".join(e.ids) + ". Gọi op=list để xem đúng mã việc.",
                   "ERROR: Nothing was queued. supersedes only takes the requester's own BLOCKED jobs in this brain. Not "
                   "valid: " + ", ".join(e.ids) + ". Use op=list to find the ID.")
    except Exception as e:
        return chu(f"ERROR: không giao được việc ({type(e).__name__}: {e}).", f"ERROR: Could not queue the job ({type(e).__name__}: {e}).")

    # Kho việc TRẢ VỀ việc cũ khi trùng tên với một việc còn sống (kể cả đang kẹt hay chờ
    # duyệt) chứ không tạo việc mới. Bản trước tool vẫn báo "Đã giao việc" với mã cũ, người
    # dùng đợi một việc không bao giờ chạy. Nói thẳng để họ đổi tên hoặc xử lý việc cũ.
    try:
        _cu = f.store.get_task(tid) or {}
    except Exception:
        _cu = {}
    if _cu and (time.time() - float(_cu.get("created_at") or time.time())) > 5:
        if ngon_ngu_tra_loi() == "en":
            return (f'No new job created. "{tieu_de}" already exists ({tid}, {_cu.get("status")}). '
                    'Use another title or resolve the existing job on the Tasks page.')
        return (f"CHƯA TẠO việc mới: đã có việc trùng tên \"{tieu_de}\" (mã {tid}) đang ở trạng thái "
                f"{_cu.get('status')}. Hãy nói rõ với người dùng, rồi hoặc đặt tên việc khác đi, "
                "hoặc xử lý việc cũ ở trang Nhiệm vụ (chạy lại / huỷ) trước khi giao lại.")

    ten_mode = {"suggest": "chỉ đọc và đề xuất", "auto": "được ghi file nháp trong brain",
                "full": "toàn quyền, tự thao tác ra ngoài"}[mode]
    mode_label = {"suggest":"read and suggest", "auto":"write drafts in the brain", "full":"full external access"}[mode]
    ra = [chu(f"Đã giao việc: {tieu_de}", f"Job queued: {tieu_de}"), chu(f"Mã việc: {tid}", f"Job ID: {tid}"),
          chu(f"Mức quyền: {mode} ({ten_mode})", f"Access: {mode} ({mode_label})")]
    if route != "auto":
        ra.append(chu(f"Chạy quy trình: {route} ({wfs.get(route[3:], (route[3:], ''))[0]}), "
                  "từng bước do đúng agent của quy trình làm.", f"Workflow: {route}"))
    if canh_bao_route:
        ra.append(chu(canh_bao_route, f"Workflow {route} is disabled. Enable it before retrying." if route != "auto"
                      else "The default worker will run. To select a workflow use " + ", ".join(f"wf:{x}" for x in nhac)))
    if deps:
        ra.append(chu("Chờ xong: ", "Waiting for: ") + ", ".join(deps))
    if acceptance:
        ra.append(f"Fixed done-criteria: {len(acceptance)} (the intent is kept as written).")
    if replaced:
        ra.append(chu("Việc kẹt được thay, đã lưu trữ: ", "Replaced blocked jobs, now archived: ") + ", ".join(replaced))
    if tu_gan:
        ra.append(chu(f"Người nhận kết quả: tự gắn khung chat đang hỏi ({chat_id}).", f"Recipient: {chat_id}"))
    if not chat_id:
        # Không nuốt: đây là lý do số một khiến người dùng "giao việc rồi không thấy gì".
        ra.append(chu("CẢNH BÁO: chưa gắn người nhận (chat_id), nên kết quả sẽ về ID Telegram đầu "
                  "tiên trong whitelist - máy chưa đấu Telegram thì mất hút. Lần sau hãy truyền "
                  "chat_id lấy từ khối KÊNH HỘI THOẠI HIỆN TẠI.", "No recipient selected. Include chat_id to route results to this chat."))

    # Lý do số hai, và là lý do LẶNG LẼ nhất: điều phối mặc định TẮT ở mọi brain mới, nên
    # "đã giao việc" và "việc đang chạy" là hai chuyện hoàn toàn khác nhau. Trước bản này tool
    # kết thúc bằng câu "Việc chạy nền. Kết quả tự về" trong MỌI trường hợp - một lời hứa sai
    # mà model không có cách nào biết là sai, rồi nó chuyển tiếp nguyên văn cho người dùng.
    muc = "off"
    try:
        muc = f.board_view(ctx.vault_root).get("orchestration") or "off"
    except Exception:
        pass
    if _dieu_phoi_chay(muc):
        ra.append("Việc chạy nền. Kết quả tự về, tiến độ xem ở trang Nhiệm vụ."
                  if ngon_ngu_tra_loi() == "vi" else
                  "Results return automatically. Track progress on the Tasks page.")
    else:
        ra.append(_paused(muc=muc))
    return "\n".join(ra)


def _liet_ke(args, ctx) -> str:
    if not ctx.vault_root:
        return chu("ERROR: chưa biết đang làm việc trên brain nào nên không xem được danh sách việc.", "ERROR: No active brain for listing jobs.")
    f, loi = _feature()
    if loi:
        return loi
    try:
        view = f.board_view(ctx.vault_root)
    except Exception as e:
        return chu(f"ERROR: không đọc được bảng việc ({type(e).__name__}: {e}).", f"ERROR: Cannot read the board ({type(e).__name__}: {e}).")

    cols = view.get("columns") or {}
    dong, con = [], 0
    for khoa, nhan in _COT:
        nhan = chu(nhan, khoa)
        ds = cols.get(khoa) or []
        if not ds:
            continue
        for t in ds:
            if len(dong) >= _LIST_MAX:
                con += 1
                continue
            hoi = _cau_hoi(t)
            pick = _acceptance_reason(t)
            dong.append(f"[{nhan}] {t.get('id', '')} · {t.get('title', '')}"
                        + (chu(" · CHỜ TRẢ LỜI: ", " · Awaiting answer: ") + hoi[:200] if hoi else "")
                        + (chu(" · MÁY TỰ KIỂM CHƯA QUA, CHỜ CHỌN (op=accept hoặc op=fix): ", " · Check failed (op=accept or op=fix): ") + pick[:200]
                           if pick is not None else ""))
    if not dong:
        return chu("Chưa có việc nào trong hàng đợi.", "The queue is empty.")
    if con:
        dong.append(chu(f"…(+{con} việc nữa, xem đủ ở trang Nhiệm vụ)", f"…(+{con} more on the Tasks page)"))

    # Điều phối TẮT thì việc nằm im mãi mãi mà không có một dòng lỗi nào. Nói ngay ở đây, vì đây
    # là chỗ model đang nhìn khi người dùng hỏi "việc chạy tới đâu rồi".
    #
    # `board_mode` trả CHUỖI "off"/"manual"/"auto", không phải bool - nên `not view.get(...)`
    # là sai: "off" là chuỗi rỗng-khác-rỗng nên luôn truthy, và cảnh báo này chưa từng in ra
    # một lần nào kể từ khi được viết. Đúng cổng phải là so với "auto": chỉ mức đó mới có
    # dispatcher lấy việc ra chạy (xem `tasks.TaskRunner._dispatch`).
    if not _dieu_phoi_chay(view.get("orchestration")):
        dong.append(_paused(muc=str(view.get("orchestration") or "off")))
    return "\n".join(dong)


def _cau_hoi(t: dict) -> str:
    """Câu hỏi việc đang chờ chủ trả lời, "" khi không có. Cùng luật với tasks._cau_hoi_dang_cho."""
    return tasks_mod.TasksFeature._cau_hoi_dang_cho(t)


def _dang_cho(f, vault_root) -> list:
    """Các việc của brain này đang dừng chờ chủ trả lời."""
    try:
        cols = (f.board_view(vault_root).get("columns") or {})
    except Exception:
        return []
    return [t for t in (cols.get("blocked") or []) if _cau_hoi(t)]


def _acceptance_reason(t: dict):
    """The checker's reason for a job waiting for the owner's accept/fix pick, None for any other job."""
    if str(t.get("status") or "") != "blocked" or str(t.get("block_kind") or "") != "acceptance_failed":
        return None
    return str(t.get("block_reason") or "").strip()


def _acceptance_waiting(f, vault_root) -> list:
    """This brain's jobs whose result failed the acceptance check and wait for accept or fix."""
    try:
        cols = (f.board_view(vault_root).get("columns") or {})
    except Exception:
        return []
    return [t for t in (cols.get("blocked") or []) if _acceptance_reason(t) is not None]


async def _resolve_acceptance(args, ctx, decision: str) -> str:
    """op=accept / op=fix: the owner's pick, said in chat, on a job the acceptance check failed."""
    if not ctx.vault_root:
        return chu("ERROR: chưa biết đang làm việc trên brain nào nên không chọn được cho việc.", "ERROR: No active brain for this decision.")
    f, loi = _feature()
    if loi:
        return loi
    waiting = _acceptance_waiting(f, ctx.vault_root)
    tid = str((args or {}).get("id") or "").strip()
    if not tid:
        if len(waiting) == 1:
            tid = str(waiting[0].get("id") or "")
        elif not waiting:
            return chu("Không có việc nào của brain này đang chờ chọn chấp nhận hay sửa lại.", "No jobs await acceptance or revision in this brain.")
        else:
            if ngon_ngu_tra_loi() == "en":
                return "Several jobs await a decision. Ask which job, then pass its ID.\n" + "\n".join(
                    f"- {t.get('id')} · {t.get('title')}" for t in waiting)
            return ("ERROR: có " + str(len(waiting)) + " việc đang chờ chọn, chưa biết người dùng nói việc "
                    "nào. Hỏi lại người dùng rồi gọi lại với id:\n"
                    + "\n".join(f"- {t.get('id')} · {t.get('title')}: {_acceptance_reason(t)[:160]}"
                                for t in waiting))
    if tid not in {str(t.get("id") or "") for t in waiting}:
        if ngon_ngu_tra_loi() == "en":
            return f"ERROR: Job {tid} is not awaiting a decision in this brain. Use op=list."
        return (f"ERROR: việc {tid} không thuộc brain này hoặc không còn chờ chọn. "
                "Gọi op=list để xem việc nào MÁY TỰ KIỂM CHƯA QUA.")
    note = str((args or {}).get("note") or "").strip() if decision == "fix" else ""
    kq = await f.resolve_acceptance(tid, decision, note=note)
    if not kq.get("ok"):
        return f"ERROR: {kq.get('error') or chu('không ghi được lựa chọn', 'could not save decision')}."
    if ngon_ngu_tra_loi() == "en":
        if decision == "accept":
            return f"Accepted job {tid}. Status: {kq.get('status')}."
        msg = f"Job {tid} returned for revision."
        return msg if _dieu_phoi_chay(kq.get("orchestration")) else msg + " " + _paused(kq.get("orchestration") or "off")
    if decision == "accept":
        return (f"Đã chấp nhận kết quả của việc {tid}: việc được đánh dấu "
                + ("đã xong." if kq.get("status") == "done" else "xong, đang chờ duyệt như cũ."))
    ra = [f"Đã trả việc {tid} về cho người làm sửa đúng chỗ máy chấm chưa đạt"
          + (", kèm lời dặn thêm của người dùng" if note else "") + "; kết quả tự về khung chat này."]
    if not _dieu_phoi_chay(kq.get("orchestration")):
        ra.append(_paused(muc=str(kq.get("orchestration") or "off")))
    return "\n".join(ra)


async def _cancel(args, ctx) -> str:
    """op=cancel: cancel one job of this brain the way the Tasks page does."""
    if not ctx.vault_root:
        return chu("ERROR: chưa biết đang làm việc trên brain nào nên không huỷ được việc.", "ERROR: No active brain for cancellation.")
    tid = str((args or {}).get("id") or "").strip()
    if not tid:
        if ngon_ngu_tra_loi() == "en":
            return "ERROR: Cancellation is irreversible. Use op=list for the ID and ask if unsure."
        return ("ERROR: thiếu id. Huỷ không hoàn tác được nên không đoán: gọi op=list để lấy mã việc, "
                "chưa chắc việc nào thì hỏi lại người dùng.")
    f, loi = _feature()
    if loi:
        return loi
    kq = await f.cancel(tid, brain=ctx.vault_root, reason=str((args or {}).get("reason") or ""), by="chat")
    if not kq.get("ok"):
        if kq.get("code") == "not_found":
            return chu(f"ERROR: không có việc {tid} trong brain này. Gọi op=list để xem đúng mã việc.", f"ERROR: No job {tid} here. Use op=list to find the ID.")
        if kq.get("code") == "finished":
            return chu(f"ERROR: việc {tid} đã kết thúc (trạng thái {kq.get('status')}), không còn gì để huỷ.", f"ERROR: Job {tid} already finished ({kq.get('status')}).")
        return f"ERROR: {kq.get('error') or chu('không huỷ được việc', 'could not cancel job')}."
    if kq.get("stopped"):
        return chu(f"Đã dừng và huỷ việc {tid} đang chạy. Phần việc đã làm dở không được làm tiếp.", f"Stopped and cancelled job {tid}.")
    return chu(f"Đã huỷ việc {tid}: việc rời hàng đợi và sẽ không chạy.", f"Cancelled job {tid}. It will not run.")


async def _tra_loi(args, ctx) -> str:
    if not ctx.vault_root:
        return chu("ERROR: chưa biết đang làm việc trên brain nào nên không chuyển câu trả lời được.", "ERROR: No active brain for this answer.")
    tra_loi = str((args or {}).get("answer") or "").strip()
    if not tra_loi:
        return chu("ERROR: thiếu answer - chép nguyên văn câu trả lời của người dùng vào đây.", "ERROR: Provide the original answer.")
    f, loi = _feature()
    if loi:
        return loi
    cho = _dang_cho(f, ctx.vault_root)
    tid = str((args or {}).get("id") or "").strip()
    if not tid:
        if len(cho) == 1:
            tid = str(cho[0].get("id") or "")
        elif not cho:
            return chu("Không có việc nào của brain này đang chờ câu trả lời.", "No jobs in this brain await an answer.")
        else:
            if ngon_ngu_tra_loi() == "en":
                return "Several jobs await an answer. Ask which job, then pass its ID.\n" + "\n".join(
                    f"- {t.get('id')} · {t.get('title')}" for t in cho)
            return ("ERROR: có " + str(len(cho)) + " việc đang chờ trả lời, chưa biết câu này cho việc "
                    "nào. Hỏi lại người dùng rồi gọi lại với id:\n"
                    + "\n".join(f"- {t.get('id')} · {t.get('title')}: {_cau_hoi(t)[:160]}" for t in cho))
    if tid not in {str(t.get("id") or "") for t in cho}:
        if ngon_ngu_tra_loi() == "en":
            return f"ERROR: Job {tid} is not awaiting an answer in this brain. Use op=list."
        return (f"ERROR: việc {tid} không thuộc brain này hoặc không còn chờ câu trả lời. "
                "Gọi op=list để xem việc nào đang CHỜ TRẢ LỜI.")
    kq = await f.answer(tid, tra_loi, by="chat")
    if not kq.get("ok"):
        return f"ERROR: {kq.get('error') or chu('không chuyển được câu trả lời', 'could not submit answer')}."
    ra = [chu(f"Đã chuyển câu trả lời cho việc {tid}. Việc quay lại hàng đợi và chạy tiếp với câu trả lời đó; "
          "kết quả tự về khung chat này.", f"Answer recorded. Job {tid} is queued again.")]
    if not _dieu_phoi_chay(kq.get("orchestration")):
        ra.append(_paused(muc=str(kq.get("orchestration") or "off")))
    return "\n".join(ra)


def register(ctx):
    ctx.register_tool(
        "javis_task",
        "Giao việc nền vào hàng đợi Kanban, hoặc xem việc đang chạy tới đâu. "
        "CHỈ op=add khi NGƯỜI DÙNG bảo làm một việc cụ thể mà lượt này không làm xong được. "
        "KHÔNG giao việc cho kế hoạch hay 'bước tiếp theo' do chính bạn vừa nghĩ ra và user chưa "
        "gật (vd 'áp dụng kế hoạch vừa trình bày', 'cập nhật timeline', 'theo dõi rồi nhắc lại'): "
        "mỗi việc đều bắn thông báo về chuông và về khung chat khi nó xong hoặc kẹt. "
        "op=add: cần title; nên kèm chat_id (lấy từ khối KÊNH HỘI THOẠI HIỆN TẠI) để kết quả về "
        "đúng người, và intent nếu cần mô tả kỹ hơn tiêu đề. mode=full (mặc định: toàn quyền, "
        "tự thao tác ra ngoài như lúc chat), auto (chỉ ghi file nháp trong brain) hoặc suggest "
        "(chỉ đọc và đề xuất); chỉ hạ mức khi người dùng muốn vậy. deps='id1,id2' để việc này "
        "chờ việc khác xong. "
        "supersedes='id' (op=add): the BLOCKED job this new one replaces; it is archived when the new one is created. "
        "Pass it whenever you queue a job again because the old one got stuck, so the old card stops asking the user. "
        "route: 'auto' (mặc định, một worker chung làm) hoặc 'wf:<slug>' để chạy ĐÚNG một quy trình "
        "có thật, từng bước do agent của quy trình làm; muốn chạy quy trình thì PHẢI đặt route, "
        "chép tên quy trình vào intent không làm nó chạy. "
        "op=list: liệt kê việc theo cột, việc đang dừng hỏi có ghi CHỜ TRẢ LỜI. "
        "op=answer: người dùng trả lời câu hỏi của một việc nền đang chờ -> truyền id và answer "
        "(chép nguyên văn); việc chạy tiếp với câu trả lời đó. "
        "op=accept / op=fix: việc MÁY TỰ KIỂM CHƯA QUA đang chờ người dùng chọn -> họ bảo dùng kết quả "
        "như vậy thì accept, bảo làm lại cho đạt thì fix; truyền id, và note nếu họ dặn thêm cách sửa. "
        "op=cancel: CHỈ khi người dùng bảo huỷ một việc cụ thể -> truyền id (lấy từ op=list), reason nếu họ "
        "nói lý do; việc đang chạy bị dừng ngay, không hoàn tác được. "
        "Chuyển cột và duyệt việc chờ phê duyệt thì làm ở trang Nhiệm vụ, tool này không có. "
        "acceptance (op=add): fixed done-criteria, one per item; the intent is then kept word for word "
        "and checked against exactly these. A job whose answer opens or ends with [SILENT] finishes quietly.",
        _chay,
        description_en=(
            "Manage background jobs on the Tasks board. Only add a specific job the user requested that cannot "
            "finish this turn. Never add your own plans or suggested next steps. Completion and problems notify "
            "the recipient. op=add takes title, intent and chat_id from the current channel. Use the response "
            "language for titles and reports. Respect the requested language of deliverables. "
            "mode=full (default, includes external actions), auto (drafts in the brain), suggest (read only). "
            "Lower permissions when requested. Use deps='id1,id2' for dependencies. "
            "supersedes='id' (op=add): the BLOCKED job this new one replaces; it is archived when the new one is created. "
            "Pass it whenever you queue a job again because the old one got stuck, so the old card stops asking the "
            "user. route=auto uses a general "
            "worker. To run a real workflow set route='wf:<slug>'. Mentioning its name in intent is insufficient. "
            "op=list shows jobs by status. op=answer takes id and the user's exact answer. For a failed check use "
            "op=accept or op=fix with id and optional note as directed by the user. Only cancel a specific job on "
            "explicit request with op=cancel, id from op=list and optional reason. Cancellation stops a running job "
            "immediately and cannot be undone. Use the Tasks page to move or approve jobs. "
            "acceptance (op=add): fixed done-criteria, one per item; the intent is then kept word for word "
            "and checked against exactly these. A job whose answer opens or ends with [SILENT] finishes quietly."
        ),
        schema={
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["add", "list", "answer", "accept", "fix", "cancel"]},
                "id": {"type": "string", "description": "Job ID (op=answer, accept, fix, cancel)"},
                "note": {"type": "string", "description": "Additional revision instructions (op=fix)"},
                "reason": {"type": "string", "description": "Cancellation reason, if provided (op=cancel)"},
                "answer": {"type": "string", "description": "Verbatim answer (op=answer)"},
                "title": {"type": "string", "description": "Short job title (op=add)"},
                "intent": {"type": "string", "description": "Full goal and context"},
                "mode": {"type": "string", "enum": ["suggest", "auto", "full"]},
                "chat_id": {"type": "string", "description": "Recipient, e.g. web:<session ID>"},
                "deps": {"type": "string", "description": "Comma-separated prerequisite job IDs"},
                "supersedes": {"type": "string",
                               "description": "Comma-separated IDs of BLOCKED jobs this one replaces (op=add)"},
                "route": {"type": "string",
                          "description": "auto or wf:<slug> for a workflow"},
                "acceptance": {"type": "array", "items": {"type": "string"},
                               "description": "Fixed done-criteria (op=add), for jobs handed out the same way each time"},
            },
            "required": ["op"],
        },
        min_mode="safe",
        emoji="🗂",
    )


class _OwnJobs:
    """The job queue as an account that is not the owner sees it through this tool (C7): only its own jobs (the
    `user_id` every job records) on the board, every other attribute the real queue's."""

    def __init__(self, f, who: str):
        self._f, self._who = f, who

    def __getattr__(self, name):
        return getattr(self._f, name)

    def board_view(self, root, *a, **kw):
        view = dict(self._f.board_view(root, *a, **kw))
        view["columns"] = {k: [t for t in (ts or []) if str(t.get("user_id") or "") == self._who]
                           for k, ts in (view.get("columns") or {}).items()}
        return view


async def _account_op(op: str, args: dict, ctx, who: str) -> str:
    """C7 (Javis Business v4, 2026-12-20): javis_task in the turn of an account that is not the owner. It adds one-off
    jobs at background level "reminder" or more (account_background.create_refusal), in a brain it may write, always
    reported to the chat it asked from (the model cannot pick another recipient) and always on the auto route (a
    workflow runs on the owner's assistants). It lists, answers, accepts, fixes and cancels only its own jobs. Each
    job records the account (`user_id`, stamped from the turn) and runs in the account's confined lane."""
    import account_background
    import identity
    if who == identity.NO_ACCOUNT:
        return "ERROR: this turn belongs to no account."
    f, loi = _feature()
    if loi:
        return loi
    import asyncio
    if op == "add":
        async with account_background.create_lock(who):   # the cap check and the write, one at a time per account
            return await _account_add(args, ctx, who, f)
    return await _account_other(op, args, ctx, who, f)


async def _account_add(args: dict, ctx, who: str, f) -> str:
    """op=add for an account (C7): see `_account_op`. Runs under the account's create lock."""
    import asyncio
    import account_background
    why = await asyncio.to_thread(account_background.create_refusal, who, "task", ctx.vault_root)
    if why:
        return "ERROR: " + why
    route = str((args or {}).get("route") or "auto").strip() or "auto"
    if route != "auto":
        return chu("ERROR: việc của tài khoản chỉ chạy kiểu auto, không chạy quy trình. Chưa giao việc.",
                   "ERROR: an account's job runs on the auto route only, not a workflow. Nothing was queued.")
    chat, _sid = account_background.origin_chat()
    if not chat:
        return chu("ERROR: không biết khung chat để báo kết quả nên chưa giao việc.",
                   "ERROR: no chat to report the result to, so nothing was queued.")
    view = await asyncio.to_thread(_OwnJobs(f, who).board_view, ctx.vault_root)
    own = {str(t.get("id") or "") for ts in (view.get("columns") or {}).values() for t in ts}
    deps = [d.strip() for d in str((args or {}).get("deps") or "").split(",") if d.strip()]
    if any(d not in own for d in deps):
        return chu("ERROR: deps chỉ nhận mã việc của chính bạn. Chưa giao việc.",
                   "ERROR: deps may only name your own jobs. Nothing was queued.")
    out = _them(dict(args or {}, chat_id=chat, route="auto"), ctx)
    if out.startswith("ERROR"):
        return out
    if await asyncio.to_thread(account_background.own_brain, who, ctx.vault_root):
        # C7: the account's jobs on its own Sub Brain start without the board's orchestration switch
        # (tasks._own_board_account), so the "will not run" warning does not apply there.
        try:
            muc = str((await asyncio.to_thread(f.board_view, ctx.vault_root)).get("orchestration") or "off")
        except Exception:
            muc = "off"
        out = out.replace(_paused(muc=muc), chu("Việc chạy nền trong bộ não riêng của bạn, kết quả tự về khung "
                                                "chat này.", "The job runs in your own sub brain; the result "
                                                "comes back to this chat."))
        note = chu("Việc của bạn nằm ở mục Việc nền của tôi trong trang Tài khoản.",
                   "Your jobs are under My background work on the Account page.")
    else:
        note = chu("Tài khoản này không mở trang Nhiệm vụ: việc của bạn nằm ở mục Việc nền của tôi trong trang Tài "
                   "khoản. Nếu điều phối của bộ não này đang tắt, nhờ chủ máy bật AI tự vận hành.",
                   "This account has no Tasks page: its jobs are under My background work on the Account page. If "
                   "orchestration of this brain is off, ask the owner to turn it on.")
    return out + "\n" + note


async def _account_other(op: str, args: dict, ctx, who: str, f) -> str:
    """op=list, cancel, answer, accept, fix for an account (C7): its own jobs only."""
    import asyncio
    if op == "list":
        return await asyncio.to_thread(_with_feature, _liet_ke, args, ctx, _OwnJobs(f, who))
    if op == "cancel":
        tid = str((args or {}).get("id") or "").strip()
        task = await asyncio.to_thread(f.store.get_task, tid) if tid else None
        if tid and (not task or str(task.get("user_id") or "") != who):
            return chu(f"ERROR: không có việc {tid} của bạn. Gọi op=list để xem đúng mã việc.",
                       f"ERROR: You have no job {tid}. Use op=list to find the ID.")
        return await _cancel(args, ctx)
    if op == "answer":
        return await _with_feature_async(_tra_loi, args, ctx, _OwnJobs(f, who))
    if op in ("accept", "fix"):
        return await _with_feature_async(lambda a, c: _resolve_acceptance(a, c, op), args, ctx, _OwnJobs(f, who))
    return "ERROR: Choose add, list, answer, accept, fix or cancel."


# The queue `_feature` hands out while an account's op runs (C7, `_OwnJobs`); None = the real one.
_VIEW_CTX = contextvars.ContextVar("javis_task_view", default=None)


def _with_feature(fn, args, ctx, view):
    tok = _VIEW_CTX.set(view)
    try:
        return fn(args, ctx)
    finally:
        _VIEW_CTX.reset(tok)


async def _with_feature_async(fn, args, ctx, view):
    tok = _VIEW_CTX.set(view)
    try:
        return await fn(args, ctx)
    finally:
        _VIEW_CTX.reset(tok)


async def _chay(args, ctx) -> str:
    op = str((args or {}).get("op") or "").strip().lower()
    import account_background
    who = account_background.turn_account()
    if who:
        return await _account_op(op, args or {}, ctx, who)
    if op == "add":
        return _them(args, ctx)
    if op == "list":
        return _liet_ke(args, ctx)
    if op == "answer":
        return await _tra_loi(args, ctx)
    if op in ("accept", "fix"):
        return await _resolve_acceptance(args, ctx, op)
    if op == "cancel":
        return await _cancel(args, ctx)
    if ngon_ngu_tra_loi() == "en":
        return "ERROR: Choose add, list, answer, accept, fix or cancel."
    return ("ERROR: op phải là 'add' (giao việc), 'list' (xem việc đang có), 'answer' "
            "(chuyển câu trả lời cho việc đang chờ), 'accept' hoặc 'fix' (chọn cho việc máy tự kiểm chưa qua), "
            "'cancel' (huỷ một việc).")
