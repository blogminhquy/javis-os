"""Plugin bundled: tool `javis_workflow` - đọc lịch sử chạy quy trình, từ MỌI engine.

Vì sao tồn tại: kho `workflow_runs` (server/workflow_runs.py) ghi mọi lần chạy quy trình, nhưng
bộ não chính không có đường nào tới nó. Người dùng hỏi "quy trình vừa chạy ra sao" là Javis
trả lời trống, đúng lỗi chủ dự án báo 2026-09-15. Tool này chỉ ĐỌC (min_mode readonly), nên
chạy được cả ở chế độ suggest. Muốn chạy quy trình thì giao việc Kanban (javis_task, route
wf:<slug>) hoặc vào trang Cộng sự.

Khoá brain: kho ghi `_brain_key` = đường dẫn tuyệt đối đã resolve của brain, nên ở đây cũng
resolve `ctx.vault_root` cùng cách. `vault_root` rỗng thì báo lỗi rõ, không rơi về brain khác.

Brain access (2026-12-21): the turn of an account that is not the owner (`account_background.turn_account`) reads only
runs whose brain it may open (`account_background.brain_open`, the same question its chat and its Kanban jobs ask).
A run of any other brain reads as not found, so an id cannot be probed; op=runs lists nothing for a brain it may not
open. The owner's turns (and turns that name no account) are unchanged. The tool only reads: no op changes a run.
Since 2026-12-22 the hub and `plugins_host._make_call` give the tool to an account's turn only while it may "use" the
workflows of the turn's brain (account_agents.workflow_tool_open), and every run read here asks "use" on the run's own
brain too (account_agents.allowed_in). This check is the second wall.
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path

import localefmt
from localefmt import reply_text as chu
import workflow_runs

_LIST_MAX = 20
_TRAN_OUT = 6000       # kết quả cuối (op=show) in ra tool: engine API cắt 8000, chừa chỗ phần còn lại
_TRAN_BUOC = 12        # số bước tối đa in ra ở op=show - quy trình dài hàng chục bước là có thật
_TRAN_TASK = 300       # việc của 1 bước, hiển thị trong danh sách chứ không phải xem đủ
_TRAN_LOI_BUOC = 400   # lỗi của 1 bước
_TRAN_LOI_DONG = 200   # lỗi hiển thị trong 1 dòng op=runs - liệt kê nhiều lần chạy, không phải xem đủ 1 lần
_TRAN_TOAN = 7500      # trần CẢ chuỗi trả về (runs lẫn show) - nhiều lần chạy lỗi dài cộng lại vẫn có thể
                       # vượt 8000 mà engine API cắt, nên phải tự cắt trước và báo rõ đã cắt


def _cat(s, n: int) -> str:
    return str(s or "")[:n]


def _cat_toan(s: str) -> str:
    """Cắt CẢ chuỗi trả về ở trần chung, không để một lần chạy lỗi dài nuốt hết phần còn lại."""
    if len(s) <= _TRAN_TOAN:
        return s
    return s[:_TRAN_TOAN] + chu("\n... (cắt bớt)", "\n... (truncated)")


def _khoa(ctx) -> str:
    return str(Path(ctx.vault_root).resolve())


def _account() -> str:
    """The account of the turn running now, "" for the owner's turns (account_background.turn_account)."""
    import account_background
    return account_background.turn_account()


def _brain_readable(who: str, brain) -> bool:
    """May the turn's actor read runs of this brain folder. The owner: always. An account: only a brain it may open.
    Never raises: in doubt, no."""
    if not who:
        return True
    try:
        import account_agents
        # 2026-12-22: the brain open to the account AND "use" on its workflows (the agent question, account_agents).
        return bool(brain) and account_agents.allowed_in(who, account_agents.WORKFLOW, account_agents.USE, str(brain))
    except Exception:  # noqa: BLE001
        return False


def _gio(ts: float) -> str:
    # Máy chủ Docker chạy giờ UTC, không phải giờ Việt Nam, nên PHẢI gắn múi giờ người dùng
    # đã chọn (localefmt) chứ không dùng datetime.fromtimestamp trần (mặc định giờ hệ thống) -
    # nếu không giờ in ra lệch đúng offset VN mỗi khi deploy trên VPS.
    try:
        return datetime.fromtimestamp(float(ts), tz=localefmt.now().tzinfo).strftime("%H:%M %d/%m")
    except Exception:
        return "?"


def _liet_ke(args, ctx, who: str = "") -> str:
    if not ctx.vault_root:
        return chu("ERROR: chưa biết đang làm việc trên brain nào nên không xem được lịch sử.", "ERROR: No active brain for workflow history.")
    slug = str((args or {}).get("slug") or "").strip() or None
    try:
        limit = max(1, min(int((args or {}).get("limit") or 10), _LIST_MAX))
    except Exception:
        limit = 10
    khoa = _khoa(ctx)
    # A brain the account may not open lists nothing, worded like a brain with no runs.
    ds = workflow_runs.get_store().gan_nhat(khoa, slug=slug, limit=limit) if _brain_readable(who, khoa) else []
    ds = [r for r in ds if _brain_readable(who, r.get("brain"))] if who else ds
    if not ds:
        return chu("Chưa có lần chạy quy trình nào", "No workflow runs") + (chu(" của ", " for ") + f"'{slug}'" if slug else "") + "."
    dong = []
    for r in ds:
        dong.append(f"- {_gio(r['started_at'])} · {r['name']} ({r['slug']}) · {r['nhan']} · {chu('nguồn', 'source')} {r['source']}"
                    f" · id {r['id']}" + (f"\n  {r['output_tom_tat']}" if r.get("output_tom_tat") else "")
                    + (f"\n  {chu('lỗi', 'error')}: {_cat(r['error'], _TRAN_LOI_DONG)}" if r.get("error") else ""))
    dong.append(chu("Xem đủ một lần: op=show với id ở trên.", "For details use op=show with a run ID above."))
    return _cat_toan("\n".join(dong))


def _xem(args, ctx, who: str = "") -> str:
    rid = str((args or {}).get("id") or "").strip()
    if not rid:
        return chu("ERROR: op=show cần id của lần chạy (lấy từ op=runs).", "ERROR: op=show requires a run ID from op=runs.")
    r = workflow_runs.get_store().lay(rid)
    # A run of a brain the account may not open reads exactly like a missing id.
    if not r or not _brain_readable(who, r.get("brain")):
        return chu(f"ERROR: không có lần chạy id {rid}.", f"ERROR: No run with ID {rid}.")
    ra = [f"{r['name']} ({r['slug']}) · {r['nhan']} · {chu('bắt đầu', 'started')} {_gio(r['started_at'])}"
          + (f" · {chu('xong', 'finished')} {_gio(r['finished_at'])}" if r.get("finished_at") else ""),
          chu("Đầu vào: ", "Input: ") + (r["input"] or chu("(trống)", "(empty)"))]
    buoc = r.get("steps") or []
    # Quy trình dài hàng chục bước, mỗi bước lại có thể mang lỗi dài - liệt kê hết là tràn trần
    # chung, nên chỉ in _TRAN_BUOC bước đầu rồi báo còn bao nhiêu, giống cách op=runs báo "+N việc".
    for s in buoc[:_TRAN_BUOC]:
        kc = "" if s.get("verified") is None else (chu(" · kiểm chứng đạt", " · verified") if s.get("verified") else chu(" · kiểm chứng CHƯA đạt", " · check failed"))
        # An account reads what a step gave back, not what the owner told it to do (2026-12-31, account_agents.read_gate).
        viec = "" if who else f": {_cat(s.get('task'), _TRAN_TASK)}"
        ra.append(chu("Bước ", "Step ") + f"{int(s.get('i', 0)) + 1} · {s.get('agent') or '?'}{kc}{viec}")
        if s.get("output"):
            ra.append("  -> " + str(s["output"])[:800])
        if s.get("error"):
            ra.append(chu("  lỗi: ", "  error: ") + _cat(s["error"], _TRAN_LOI_BUOC))
    if len(buoc) > _TRAN_BUOC:
        ra.append(f"... (+{len(buoc) - _TRAN_BUOC} {chu('bước nữa', 'more steps')})")
    if r.get("error"):
        ra.append(chu("Lỗi: ", "Error: ") + str(r["error"]))
    ra.append(chu("Kết quả cuối:\n", "Final result:\n") + (str(r.get("output") or "")[:_TRAN_OUT] or chu("(không có)", "(none)")))
    return _cat_toan("\n".join(ra))


async def _chay(args, ctx) -> str:
    op = str((args or {}).get("op") or "").strip().lower()
    who = _account()
    if op == "runs":
        return await asyncio.to_thread(_liet_ke, args, ctx, who)
    if op == "show":
        return await asyncio.to_thread(_xem, args, ctx, who)
    return chu("ERROR: op phải là 'runs' (liệt kê lần chạy) hoặc 'show' (xem một lần).", "ERROR: Choose runs or show.")


def register(ctx):
    ctx.register_tool(
        "javis_workflow",
        "Lịch sử chạy quy trình (workflow). op=runs: các lần chạy gần nhất, mới trước, lọc theo "
        "slug nếu có, limit mặc định 10. op=show: một lần chạy đầy đủ (đầu vào, từng bước, kết quả) "
        "theo id. Dùng khi người dùng hỏi quy trình vừa chạy ra sao, kết quả lần trước, hay quy "
        "trình nào đang chờ duyệt. Chỉ đọc; muốn chạy quy trình thì dùng javis_task với route "
        "wf:<slug> hoặc trang Cộng sự.",
        _chay,
        description_en=(
            "Read workflow history. op=runs lists newest first with optional slug and limit (default 10). "
            "op=show takes the run ID for inputs, steps, approvals and results. To start a workflow, use "
            "javis_task with route wf:<slug> or the Partners page."
        ),
        schema={
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["runs", "show"]},
                "slug": {"type": "string", "description": "Workflow filter (op=runs)"},
                "limit": {"type": "integer", "description": "Maximum runs (op=runs)"},
                "id": {"type": "string", "description": "Run ID (op=show)"},
            },
            "required": ["op"],
        },
        min_mode="readonly",
        emoji="🧾",
    )
