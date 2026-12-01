"""API của Hệ thống cộng hưởng cho dashboard (M4): thẻ "Javis đang hướng tới", phản hồi có nghĩa rõ, lệnh của người dùng.

Kế hoạch: docs/superpowers/plans/2026-10-06-resonance-00-mvp.md, Task M4. Dashboard có một tài khoản đăng nhập
duy nhất; middleware `_auth_guard` và `_csrf_guard` của main.py đã chặn trước khi tới đây, nên request tới được
route này là của người dùng (owner). Host tự dựng Principal từ đó và từ brain đã resolve; id hay đường dẫn trong
body không làm quyền.

Lỗi trả mã rõ: 404 không có mục tiêu trong brain này, 409 revision hoặc sản phẩm đã đổi (kèm trạng thái hiện tại
để thẻ vẽ lại), 400 payload sai luật, 403 trợ lý của mục tiêu chưa bật Cộng hưởng (chỉ cho phản hồi và lập mục tiêu
mới; xem thẻ và lệnh tạm dừng, huỷ, tiếp tục, bỏ chỉ dẫn luôn dùng được để người dùng can thiệp kể cả khi đã tắt).

A1 (Cộng hưởng theo từng agent): công tắc nằm ở sổ đăng ký agent trong kho, chỉ đổi qua các route `/resonance/agents*`
dưới đây. Công tắc brain cũ (`/resonance/settings`, `Javis/resonance.json`) còn đọc ghi được nhưng không cấp quyền gì.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import Request
from fastapi.responses import JSONResponse

import agent_presence
import localefmt
import resonance as R
import resonance_store as RS


@dataclass
class ResonanceApiDeps:
    store: Callable[[], Any]              # () -> GoalStore (mở lười)
    brain_key: Callable[[str], str]       # tên brain từ dashboard -> đường dẫn đã resolve
    engine_factory: Callable[..., tuple]  # engine chỉ chữ của Resonance (M1)
    session_store: Callable[[], Any]      # () -> SessionStore (đọc tin gốc cho /goal-requests)
    # A1. agents_meta(root) -> [{slug, name, provider}] của các file agent trong brain; agent_file(root, slug) -> Path
    # hay None (slug hợp lệ và file có thật).
    agents_meta: Callable[[str], list] = lambda root: []
    agent_file: Callable[[str, str], Any] = lambda root, slug: None
    # T0 nhóm chat team: phát một gói tới mọi tab đang mở (ChatRuntime.publish) để tải lại trạng thái Cộng hưởng.
    broadcast: Optional[Callable[[dict], Any]] = None


def _engine_probe(deps: "ResonanceApiDeps") -> str:
    """Can the background engine run one text-only Resonance turn right now? "" when yes, else the reason. Builds the
    engine only (no model call), the same way a work turn does, so Retry is refused while the owner has not fixed it."""
    try:
        engine, info = deps.engine_factory("probe", "resonance-probe")
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {e}"
    if engine is None:
        return str((info or {}).get("blocked") or "no engine")
    try:
        return "" if engine.is_available() else "engine not ready"
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {e}"


async def _announce_agents(deps: "ResonanceApiDeps") -> None:
    """Báo mọi tab rằng trạng thái Cộng hưởng của trợ lý vừa đổi. Gói phụ: lỗi thì bỏ qua, không làm hỏng lệnh của chủ."""
    if deps.broadcast is None:
        return
    try:
        await deps.broadcast({"type": "resonance_agents"})
    except Exception:  # noqa: BLE001
        pass


async def _body(request: Request) -> dict:
    ctype = request.headers.get("content-type", "")
    try:
        if "application/json" in ctype:
            data = await request.json()
            return data if isinstance(data, dict) else {}
        form = await request.form()
        return {k: form.get(k) for k in form.keys()}
    except Exception:  # noqa: BLE001
        return {}


def _err(code: int, vi: str, en: str, **extra) -> JSONResponse:
    return JSONResponse({"ok": False, "error": localefmt.chu(vi, en), **extra}, status_code=code)


def set_enabled(brain_root: str, on: bool) -> None:
    """Bật/tắt Resonance cho MỘT brain (`<brain>/Javis/resonance.json`). Ghi tạm rồi đổi tên, giữ khoá lạ khác."""
    f = Path(brain_root) / "Javis" / "resonance.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    try:
        data = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
        if not isinstance(data, dict):
            data = {}
    except Exception:  # noqa: BLE001
        data = {}
    data["enabled"] = bool(on)
    tmp = f.with_name(f".{f.name}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(f)


def _store_exists() -> bool:
    """Kho đã có chưa: các route đọc không được tạo kho chỉ để trả "chưa có gì"."""
    from config import STATE_DIR
    return (Path(STATE_DIR) / "resonance.sqlite3").is_file()


async def _view(store, principal, goal_id, root):
    """goal_view chạy SQLite và băm file đồng bộ: đưa ra luồng phụ để không giữ event loop (audit tốc độ 08/10/2026,
    20 GET đồng thời làm trễ cả timer 5 ms tới ~0,7 giây). Ngữ cảnh request (ngôn ngữ) được chép theo to_thread."""
    return await asyncio.to_thread(R.goal_view, store, principal, goal_id, root)


def register(app, deps: ResonanceApiDeps):
    def _ctx(brain: str):
        root = deps.brain_key(brain or "")
        if not root or not Path(root).is_dir():
            return None, None
        return root, RS.Principal("owner", "owner", root)

    def _off(why: str) -> JSONResponse:
        return _err(403, f"Trợ lý chưa bật Auto ({why})", f"The assistant has Auto turned off ({why})",
                    reason=why)

    @app.get("/resonance/settings")
    async def resonance_settings(brain: str = "brain"):
        """Công tắc brain CŨ: chỉ để hiện nhãn. `legacy: true` nói rõ nó không còn cấp quyền (A1)."""
        root, _ = _ctx(brain)
        if root is None:
            return _err(404, "Không tìm thấy brain", "Brain not found")
        return {"ok": True, "enabled": R.enabled_for(root), "legacy": True}

    @app.post("/resonance/settings")
    async def resonance_settings_set(request: Request, brain: str = "brain"):
        root, _ = _ctx(brain)
        if root is None:
            return _err(404, "Không tìm thấy brain", "Brain not found")
        body = await _body(request)
        on = str(body.get("enabled", "")).strip().lower() in ("1", "true", "on", "yes")
        set_enabled(root, on)
        return {"ok": True, "enabled": R.enabled_for(root)}

    @app.get("/resonance/goals")
    async def resonance_goals(brain: str = "brain", session_id: Optional[str] = None,
                              agent_key: Optional[str] = None, unassigned: int = 0):
        """Mục tiêu đang mở. `agent_key`: của một trợ lý (khung "Mục tiêu của trợ lý"); `unassigned=1`: mục "Chờ gán"."""
        root, owner, err = _manage(brain)
        if err:
            return err
        store = deps.store()

        def _views():
            goals = store.list_open(owner, session_id=session_id, agent_key=agent_key or None,
                                    unassigned=bool(unassigned))
            return [R.goal_view(store, owner, g.id, root) for g in goals[:20]]
        return {"ok": True, "goals": await asyncio.to_thread(_views)}

    def _manage(brain: str):
        """Xem và can thiệp (tạm dừng, huỷ, tiếp tục, bỏ chỉ dẫn) KHÔNG đòi công tắc bật (review M4, P2-1): tắt
        Resonance không được ngăn người dùng dừng hay huỷ mục tiêu đang có. Việc chạy tiếp vẫn bị công tắc chặn ở
        advance/_gate; phản hồi và lập mục tiêu mới vẫn đòi công tắc bật."""
        root, owner = _ctx(brain)
        if root is None:
            return None, None, _err(404, "Không tìm thấy brain", "Brain not found")
        return root, owner, None

    @app.get("/goals/{goal_id}")
    async def goal_get(goal_id: str, brain: str = "brain"):
        root, owner, err = _manage(brain)
        if err:
            return err
        view = await _view(deps.store(), owner, goal_id, root)
        if view is None:
            return _err(404, "Không có mục tiêu này trong brain", "No such goal in this brain")
        return {"ok": True, "goal": view}

    @app.post("/goals/{goal_id}/feedback")
    async def goal_feedback(goal_id: str, request: Request, brain: str = "brain"):
        root, owner, err = _manage(brain)
        if err:
            return err
        if not _store_exists():
            return _off("unassigned")
        body = await _body(request)
        store = deps.store()
        g0 = store.get(owner, goal_id)
        if g0 is None:
            return _err(404, "Không có mục tiêu này trong brain", "No such goal in this brain")
        # Phản hồi đi vào việc chạy tiếp của mục tiêu: đòi trợ lý sở hữu đang bật, như công tắc brain trước A1.
        why = R.agent_gate(store, root, g0.agent_key)[1]
        if why:
            return _off(why)
        try:
            res = await asyncio.to_thread(R.apply_feedback, store, owner, goal_id, str(body.get("kind") or ""), body,
                                          root)
        except RS.ScopeError:
            return _err(404, "Không có mục tiêu này trong brain", "No such goal in this brain")
        except RS.ConflictError as e:
            return _err(409, f"Mục tiêu đã đổi, xem lại thẻ: {e}", f"The goal changed, please review the card: {e}",
                        goal=await _view(store, owner, goal_id, root))
        except R.GoalRejected as e:
            return _err(400, f"Chưa ghi được: {e}", f"Not recorded: {e}")
        except PermissionError as e:
            return _err(403, str(e), str(e))
        return {"ok": True, **res, "goal": await _view(store, owner, goal_id, root)}

    @app.post("/goals/{goal_id}/commands")
    async def goal_command(goal_id: str, request: Request, brain: str = "brain"):
        root, owner, err = _manage(brain)
        if err:
            return err
        body = await _body(request)
        store = deps.store()
        try:
            res = await asyncio.to_thread(R.apply_command, store, owner, goal_id, str(body.get("command") or ""), body,
                                          root, lambda: _engine_probe(deps))
        except RS.ScopeError:
            return _err(404, "Không có mục tiêu này trong brain", "No such goal in this brain")
        except RS.ConflictError as e:
            return _err(409, f"Mục tiêu đã đổi, xem lại thẻ: {e}", f"The goal changed, please review the card: {e}",
                        goal=await _view(store, owner, goal_id, root))
        except R.GoalRejected as e:
            return _err(400, f"Chưa làm được: {e}", f"Not done: {e}")
        except PermissionError as e:
            return _err(403, str(e), str(e))
        return {**res, "goal": await _view(store, owner, goal_id, root)}

    @app.post("/goal-requests")
    async def goal_request(request: Request, brain: str = "brain"):
        """Người dùng chủ động bảo theo đuổi một tin nhắn đã gửi (message_ref "msg:<phiên>:<id>"). Tin phải là tin
        của NGƯỜI DÙNG trong phiên thuộc brain này. Một tin chỉ một mục tiêu; không có đề xuất của bộ não thì bộ lập
        mục tiêu gọi MỘT lượt chỉ chữ."""
        root, _owner, err = _manage(brain)
        if err:
            return err
        if not _store_exists():
            return _off("unassigned")
        body = await _body(request)
        mref = str(body.get("message_ref") or "")
        parts = mref.split(":")
        if len(parts) != 3 or parts[0] != "msg" or not parts[2].isdigit():
            return _err(400, "message_ref phải có dạng msg:<phiên>:<id>", "message_ref must be msg:<session>:<id>")
        sid, mid = parts[1], int(parts[2])
        ss = deps.session_store()
        sess = ss.get_session(sid) or {}
        if not sess or deps.brain_key(sess.get("brain") or "") != root:
            return _err(404, "Không có phiên này trong brain", "No such session in this brain")
        msg = next((m for m in ss.get_messages(sid) if int(m.get("id") or 0) == mid), None)
        if msg is None or msg.get("role") != "user":
            return _err(400, "Chỉ lập mục tiêu từ tin của người dùng", "A goal can only come from a user message")
        # A1: tin phải thuộc phiên của một trợ lý, và mã GHIM của phiên (cùng hàm với run_turn) đang bật. Không phân
        # giải tin cũ theo slug hiện tại: phiên của trợ lý đã xoá không nhận mã của trợ lý mới cùng tên.
        ch = str(sess.get("channel") or "")
        if not ch.startswith("agent:") or len(ch) <= len("agent:"):
            return _off("unassigned")
        store = deps.store()
        ag = store.session_agent(root, sid, ch[len("agent:"):], sess.get("created_at") or 0)
        if ag is None:
            return _off("needs_new_session")
        why = R.agent_gate(store, root, ag["agent_key"])[1]
        if why:
            return _off(why)
        import nghe_sua
        text = nghe_sua.split_ui_context(str(msg.get("content") or ""))[1]
        p = RS.Principal("agent", ag["agent_key"], root)
        gdeps = R.GoalDeps(engine_factory=deps.engine_factory, budget=R.CallBudget(1), store=store)
        try:
            g = await R.form_goal(mref, {"principal": p, "brain_root": root, "session_id": sid, "message_id": mid,
                                        "user_text": text, "constraints": [], "agent_key": ag["agent_key"],
                                        "agent_version": ag["config_version"]}, gdeps)
        except R.GoalRejected as e:
            return _err(400, f"Chưa lập được mục tiêu: {e}", f"Could not set the goal: {e}")
        except RS.AgentStateError as e:
            return _off(str(e))
        if g.agent_key != ag["agent_key"]:
            return _err(409, "Tin này đã gắn với mục tiêu của trợ lý khác", "This message already belongs to another goal")
        return {"ok": True, "goal": await _view(store, RS.Principal("owner", "owner", root), g.id, root)}


def register_agents(app, deps: ResonanceApiDeps):
    """Route A1 (trợ lý, công tắc theo trợ lý, gán mục tiêu). Đăng ký SAU route cuối của main.py để bảng route cũ
    giữ nguyên thứ tự (tests/python/route_table.json)."""
    def _ctx(brain: str):
        root = deps.brain_key(brain or "")
        if not root or not Path(root).is_dir():
            return None, None
        return root, RS.Principal("owner", "owner", root)

    def _manage(brain: str):
        root, owner = _ctx(brain)
        if root is None:
            return None, None, _err(404, "Không tìm thấy brain", "Brain not found")
        return root, owner, None

    # ───────────── A1: trợ lý và công tắc Cộng hưởng ─────────────

    def _agent_row(store, root: str, meta: dict) -> dict:
        reg = store.agent(root, meta["slug"])
        support = R.engine_support(meta.get("provider") or "")
        return {"slug": meta["slug"], "name": meta.get("name") or meta["slug"], "support": support,
                "registered": reg is not None, "agent_key": (reg or {}).get("agent_key"),
                "enabled": bool((reg or {}).get("enabled")), "status": (reg or {}).get("status") or "unregistered",
                "config_version": (reg or {}).get("config_version"),
                "goals_open": len(store.list_open(RS.Principal("owner", "owner", root), agent_key=reg["agent_key"]))
                if reg else 0,
                "reviewer": _reviewer_of(store, root, reg)}

    def _pack_of(packs: dict, slug: str) -> dict:
        """The Store pack that placed this assistant's file, untouched since (`pack` "" when it is the user's own).
        The Partners page groups the assistants that need confirmation by it, to confirm a whole pack at once."""
        pid = packs.get(slug) or ""
        return {"pack": pid, "pack_name": agent_presence.pack_name(pid) if pid else ""}

    def _reviewer_of(store, root: str, reg: Optional[dict]) -> Optional[dict]:
        """A5: người review đang chọn cho agent làm này (theo mã bền), hay None. Không suy từ tag hay slug."""
        if reg is None or not hasattr(store, "team_pair"):
            return None
        pr = store.team_pair(root, reg["agent_key"])
        if not pr or not pr.get("enabled"):
            return None
        rv = store.agent_by_key(root, pr["reviewer_agent_key"]) or {}
        return {"agent_key": pr["reviewer_agent_key"], "slug": rv.get("slug") or "", "status": rv.get("status") or "",
                "enabled": bool(rv.get("enabled")), "pair_version": pr.get("config_version")}


    # Plain `def` (2026-11-09): this read opens SQLite several times per assistant and reads every assistant file. As
    # `async def` it ran on the event loop, so on the owner's VPS the whole Partners page (and every static file) waited
    # behind it; FastAPI runs a `def` route on a worker thread.
    @app.get("/resonance/agents")
    def resonance_agents(brain: str = "brain", slug: str = "", session_id: str = ""):
        """Trợ lý của brain kèm trạng thái Cộng hưởng. Đọc không tạo kho: chưa có kho thì mọi trợ lý đều chưa đăng ký.

        Có `slug` và `session_id` (phiên đang mở ở trang Cộng sự) thì trả thêm `session`: ready, needs_new_session
        hay not_this_agent, hỏi host theo đúng luật của run_turn mà KHÔNG ghi liên kết (review A1 tích hợp, P2). Giao
        diện đọc trạng thái này mỗi lần mở trang, mở phiên hay tải lại, không dựa vào phản hồi của lần bật."""
        root, owner = _ctx(brain)
        if root is None:
            return _err(404, "Không tìm thấy brain", "Brain not found")
        metas = deps.agents_meta(root) or []
        if not _store_exists():
            return {"ok": True, "agents": [{"slug": m["slug"], "name": m.get("name") or m["slug"],
                                            "support": R.engine_support(m.get("provider") or ""), "registered": False,
                                            "agent_key": None, "enabled": False, "status": "unregistered",
                                            "config_version": None, "goals_open": 0, "reviewer": None,
                                            "pack": "", "pack_name": ""} for m in metas],
                    "orphans": [], "unassigned": 0, "legacy_brain_switch": R.enabled_for(root),
                    "session": "needs_new_session" if slug and session_id else None}
        store = deps.store()
        have = {m["slug"] for m in metas}
        # Mã còn `active` mà file đã mất: chốt `missing` ngay khi host thấy (review A1 tích hợp, P1-2), như cổng chung.
        # 2026-11-11: the same pass records which Store pack an assistant's file comes from, and puts a `missing`
        # assistant back without asking when there is nothing to decide (agent_presence).
        packs = agent_presence.pack_map(root)
        agent_presence.sync(store, root, have, packs)
        rows = [dict(_agent_row(store, root, m), **_pack_of(packs, m["slug"])) for m in metas]
        # Mã còn sống mà file không còn (xoá tay, đổi tên tay): hiện riêng để chủ dự án thấy, kèm mục tiêu đang kẹt.
        orphans = [{"slug": a["slug"], "agent_key": a["agent_key"], "status": a["status"], "enabled": a["enabled"],
                    "goals_open": len(store.list_open(owner, agent_key=a["agent_key"]))}
                   for a in store.agents(root) if a["slug"] not in have]
        return {"ok": True, "agents": rows, "orphans": orphans,
                "unassigned": len(store.list_open(owner, unassigned=True)), "legacy_brain_switch": R.enabled_for(root),
                "session": _session_state(store, root, slug, session_id, pin=False) if slug and session_id else None}

    def _session_state(store, root: str, slug: str, session_id: str, pin: bool = True) -> Optional[str]:
        """Phiên đang mở dùng được mã hiện tại của trợ lý không (review A1 vòng 2, P2). Cùng hàm phân giải với
        run_turn (`session_agent`), nên câu trả lời đúng với lượt kế tiếp. Không tự chuyển phiên cũ sang mã mới."""
        if not session_id:
            return None
        ss = deps.session_store()
        row = ss.get_session(session_id) or {}
        if not row or deps.brain_key(row.get("brain") or "") != root or row.get("channel") != f"agent:{slug}":
            return "not_this_agent"
        live = store.agent(root, slug)
        got = store.session_agent(root, session_id, slug, row.get("created_at") or 0, pin=pin)
        return "ready" if got is not None and live is not None and got["agent_key"] == live["agent_key"] \
            else "needs_new_session"

    @app.post("/resonance/agents/toggle")
    async def resonance_agent_toggle(request: Request, brain: str = "brain"):
        """Chủ dự án bật hay tắt Cộng hưởng cho MỘT trợ lý. Không tool nào gọi được route này (chỉ qua lớp auth/CSRF
        của dashboard). Bật đòi file trợ lý có thật; lần bật đầu cấp mã. Có `session_id` của phiên đang mở thì trả
        `session`: ready, hay needs_new_session khi phiên đó không dùng được mã hiện tại (mở phiên mới qua host)."""
        root, owner = _ctx(brain)
        if root is None:
            return _err(404, "Không tìm thấy brain", "Brain not found")
        body = await _body(request)
        slug = str(body.get("slug") or "").strip()
        on = str(body.get("enabled", "")).strip().lower() in ("1", "true", "on", "yes")
        if not slug:
            return _err(400, "Thiếu trợ lý", "Missing assistant")
        if slug.lower() == "javis-core" and not on:
            # Javis Core (owner, 05/11/2026): Auto is always on for the system assistant and cannot be switched off.
            return _err(403, "Javis Core luôn bật Auto, không tắt được",
                        "Auto is always on for Javis Core and cannot be switched off")
        if on and deps.agent_file(root, slug) is None:
            store = deps.store() if _store_exists() else None
            live = store.agent(root, slug) if store else None
            if live is not None and live["status"] == "active":
                store.agent_mark_missing(root, live["agent_key"])
            return _err(404, "Không có file trợ lý này trong brain", "No such assistant file in this brain")
        if not on and not _store_exists():
            await _announce_agents(deps)
            return {"ok": True, "agent": None, "session": None}
        store = deps.store()
        try:
            a = store.agent_set_enabled(owner, slug, on)
        except RS.AgentStateError as e:
            return _err(409, f"Trợ lý cần chủ dự án xác nhận trước: {e}", f"The assistant needs confirmation first: {e}",
                        agent=store.agent(root, slug))
        if on and a is not None:
            store.wake_agent_goals(root, a["agent_key"])
        await _announce_agents(deps)
        return {"ok": True, "agent": a,
                "session": _session_state(store, root, slug, str(body.get("session_id") or "")) if on else None}

    @app.post("/resonance/agents/confirm")
    async def resonance_agent_confirm(request: Request, brain: str = "brain"):
        """Trợ lý `missing` có file trở lại: `same=true` giữ mã (đúng trợ lý cũ), `same=false` cấp mã mới ở trạng thái
        tắt (mục tiêu và phiên cũ ở lại với mã cũ). Đòi file có thật."""
        root, owner = _ctx(brain)
        if root is None:
            return _err(404, "Không tìm thấy brain", "Brain not found")
        if not _store_exists():
            return _err(404, "Chưa có trợ lý nào đăng ký", "No registered assistant")
        body = await _body(request)
        store = deps.store()
        if str(body.get("pack") or "").strip():
            return await _confirm_pack(store, root, owner, str(body.get("pack")).strip())
        cur = store.agent_by_key(root, str(body.get("agent_key") or ""))
        if cur is None:
            return _err(404, "Không có trợ lý này trong brain", "No such assistant in this brain")
        if deps.agent_file(root, cur["slug"]) is None:
            return _err(409, "File trợ lý chưa có lại trong brain", "The assistant file is not back in this brain")
        same = str(body.get("same", "")).strip().lower() in ("1", "true", "on", "yes")
        try:
            a = store.agent_confirm(owner, cur["agent_key"], same)
        except RS.AgentStateError as e:
            return _err(409, str(e), str(e), agent=cur)
        if same and a["enabled"]:
            store.wake_agent_goals(root, a["agent_key"], "chủ dự án xác nhận trợ lý")
        await _announce_agents(deps)
        return {"ok": True, "agent": a}

    async def _confirm_pack(store, root: str, owner, pack_id: str):
        """`pack` in the body of /resonance/agents/confirm (2026-11-11): the owner says "same assistant" for EVERY
        assistant of one Store pack that is waiting, in one click. The set is worked out here, never taken from the
        client: `missing` keys whose file is back and is that pack's own untouched file. Always "same": a new
        identity is a per-assistant decision and stays on the assistant's own panel."""
        def _run():
            packs = agent_presence.pack_map(root)
            done = []
            for a in store.agents(root):
                if a["status"] != "missing" or packs.get(a["slug"]) != pack_id \
                        or deps.agent_file(root, a["slug"]) is None:
                    continue
                try:
                    got = store.agent_confirm(owner, a["agent_key"], True)
                except RS.AgentStateError:
                    continue
                if got["enabled"]:
                    store.wake_agent_goals(root, got["agent_key"], "chủ dự án xác nhận trợ lý")
                done.append(got)
            return done
        done = await asyncio.to_thread(_run)
        await _announce_agents(deps)
        return {"ok": True, "agents": done, "confirmed": len(done)}

    @app.post("/goals/{goal_id}/assign")
    async def goal_assign(goal_id: str, request: Request, brain: str = "brain"):
        """Gán MỘT LẦN một mục tiêu chưa gán cho một trợ lý đang hoạt động cùng brain. CAS bằng expected_revision."""
        root, owner, err = _manage(brain)
        if err:
            return err
        body = await _body(request)
        try:
            exp = int(body.get("expected_revision"))
        except (TypeError, ValueError):
            return _err(400, "Cần expected_revision", "expected_revision is required")
        store = deps.store()
        try:
            store.assign_goal(owner, goal_id, str(body.get("agent_key") or ""), exp)
        except RS.ScopeError:
            return _err(404, "Không có mục tiêu này trong brain", "No such goal in this brain")
        except RS.ConflictError as e:
            return _err(409, f"Mục tiêu đã đổi: {e}", f"The goal changed: {e}",
                        goal=await _view(store, owner, goal_id, root))
        except RS.AgentStateError as e:
            return _err(400, str(e), str(e))
        return {"ok": True, "goal": await _view(store, owner, goal_id, root)}


def register_learning(app, deps: ResonanceApiDeps):
    """Route A3 (học từ phản hồi): reaction trên tin báo do host ghi và bài học của trợ lý. Đăng ký SAU route cuối của
    main.py như A1. Chỉ owner qua lớp auth/CSRF của dashboard; không tool nào gọi được. Reaction không gọi `advance`,
    không đổi lịch, không gọi model (thiết kế A3 mục 4)."""
    import asyncio
    import hashlib
    import resonance_learning as L

    def _ctx(brain: str):
        root = deps.brain_key(brain or "")
        if not root or not Path(root).is_dir():
            return None, None
        return root, RS.Principal("owner", "owner", root)

    def _sha(text: str) -> str:
        return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()

    def _alive(ss):
        def alive(session_id: str, message_id: int, content_sha: str) -> bool:
            rec = ss.report_receipt_by_message(session_id, int(message_id))
            return rec is not None and _sha(rec.get("content")) == content_sha
        return alive

    def _not_notice() -> JSONResponse:
        return _err(400, "Chỉ phản hồi được trên tin báo của trợ lý", "Feedback is only for assistant notices")

    def _mref(args: dict) -> str:
        """`message_ref` (msg:<phiên>:<id>), hay bộ ba có sẵn trong khối thẻ của tin: phiên đang mở, khoá báo cáo và
        mục tiêu. Bộ ba được tra qua biên nhận của host (không có biên nhận thì không có tin báo). Trang chat gửi phiên
        trống (thiết kế mục 19, I12): server tra theo khoá báo cáo và mục tiêu."""
        mref = str(args.get("message_ref") or "")
        if mref:
            return mref
        sid, rep, gid = (str(args.get(k) or "") for k in ("session_id", "report", "goal_id"))
        if not (rep and gid):
            return ""
        ss = deps.session_store()
        if not sid:
            # Trang vẽ tin (nhất là ở trang Cộng sự) có thể chưa biết phiên đang mở. Khoá báo cáo chỉ thuộc một tin, nên
            # tra theo khoá và mục tiêu; có đúng một biên nhận mới dùng. Mọi kiểm brain, vai, khối thẻ vẫn chạy sau đó.
            rows = ss.report_receipts_for(rep, gid)
            return f"msg:{rows[0]['session_id']}:{rows[0]['message_id']}" if len(rows) == 1 else ""
        rec = ss.report_receipt(sid, rep, gid)
        return f"msg:{sid}:{rec['id']}" if rec else f"msg:{sid}:0"

    def _source(store, root: str, mref: str):
        """Dựng nguồn của reaction từ biên nhận báo cáo của host. Trả (src, None) hay (None, JSONResponse lỗi)."""
        parts = str(mref or "").split(":")
        if len(parts) != 3 or parts[0] != "msg" or not parts[2].isdigit():
            return None, _err(400, "message_ref phải có dạng msg:<phiên>:<id>", "message_ref must be msg:<session>:<id>")
        sid, mid = parts[1], int(parts[2])
        ss = deps.session_store()
        sess = ss.get_session(sid) or {}
        if not sess or deps.brain_key(sess.get("brain") or "") != root:
            return None, _err(404, "Không có phiên này trong brain", "No such session in this brain")
        rec = ss.report_receipt_by_message(sid, mid)
        key = str((rec or {}).get("report_key") or "")
        if rec is None or rec.get("role") != "assistant" or not key.startswith("outbox:") or \
                not key.split(":", 1)[1].isdigit():
            return None, _not_notice()
        blocks = R.parse_goal_blocks(rec.get("content") or "")
        if not any(b.get("report") == key and b.get("goal_id") == rec.get("goal_id") for b in blocks):
            return None, _not_notice()
        ob = store.outbox_row(int(key.split(":", 1)[1]))
        if ob is None or ob["goal_id"] != rec.get("goal_id"):
            return None, _not_notice()
        if ob["brain_id"] != root:
            return None, _err(404, "Không có tin này trong brain", "No such message in this brain")
        pay = ob.get("payload") or {}
        return {"session_id": sid, "message_id": mid, "report_key": key, "goal_id": ob["goal_id"],
                "revision": int(pay.get("revision") or 0), "notice_kind": ob["kind"],
                "presentation": str((pay.get("presentation") or {}).get("detail") or "full"),
                "content_sha": _sha(rec.get("content"))}, None

    @app.get("/resonance/reactions")
    async def resonance_reaction_get(brain: str = "brain", message_ref: str = "", session_id: str = "",
                                     report: str = "", goal_id: str = ""):
        """Reaction hiện tại của owner trên một tin báo (để hàng nút hiện đúng trạng thái)."""
        root, owner = _ctx(brain)
        if root is None:
            return _err(404, "Không tìm thấy brain", "Brain not found")

        def work():
            if not _store_exists():
                return {"ok": True, "reaction": None}
            store = deps.store()
            src, err = _source(store, root, _mref({"message_ref": message_ref, "session_id": session_id,
                                                   "report": report, "goal_id": goal_id}))
            if err:
                return err
            return {"ok": True, "reaction": store.reaction_of(owner, src["session_id"], src["message_id"]),
                    "notice_kind": src["notice_kind"]}
        return await asyncio.to_thread(work)

    @app.post("/resonance/reactions")
    async def resonance_reaction(request: Request, brain: str = "brain"):
        """Owner bấm thích hay không thích (kèm lý do) trên MỘT tin báo do host ghi. Đặt giá trị theo request; `nonce`
        chống ghi trùng khi gửi lại."""
        root, owner = _ctx(brain)
        if root is None:
            return _err(404, "Không tìm thấy brain", "Brain not found")
        if not _store_exists():
            return _err(404, "Chưa có trợ lý nào đăng ký", "No registered assistant")
        body = await _body(request)

        def work():
            store = deps.store()
            src, err = _source(store, root, _mref(body))
            if err:
                return err
            try:
                res = store.record_reaction(owner, src, str(body.get("value") or ""), str(body.get("reason") or ""),
                                            str(body.get("nonce") or ""), alive=_alive(deps.session_store()))
            except RS.ScopeError:
                return _err(404, "Không có mục tiêu này trong brain", "No such goal in this brain")
            except RS.AgentStateError as e:
                return _err(409, f"Trợ lý của tin này không còn: {e}", f"The assistant of this notice is gone: {e}")
            except R.GoalRejected as e:
                return _err(400, f"Chưa ghi được: {e}", f"Not recorded: {e}")
            except PermissionError as e:
                return _err(403, str(e), str(e))
            return {"ok": True, **res}
        return await asyncio.to_thread(work)

    def _preview(store, owner, ls: dict) -> Optional[dict]:
        """Bản xem trước của đề xuất làn P: câu cũ và câu mới của CÙNG một tin, dựng bằng mẫu cố định (0 model)."""
        if ls.get("lane") != "presentation":
            return None
        if ls.get("key") != "notice_detail":
            return {"kind": "ping", "from": ls.get("from_value"), "to": ls.get("to_value")}
        for ref in (ls.get("evidence") or {}).get("reactions") or []:
            try:
                rid = int(str(ref).split(":", 1)[1].split("@", 1)[0])
            except (IndexError, ValueError):
                continue
            rr = store.reaction_row(owner, rid)
            if not rr:
                continue
            ob = store.outbox_row(int(str(rr["report_key"]).split(":", 1)[1]))
            g = store.get(owner, rr["goal_id"])
            if ob is None or g is None:
                continue
            return {"kind": "detail", "notice_kind": ob["kind"],
                    "old": R.notice_text(g, ob["kind"], ob["payload"], {"detail": ls.get("from_value") or "full"}),
                    "new": R.notice_text(g, ob["kind"], ob["payload"], {"detail": ls.get("to_value") or "full"})}
        return None

    @app.get("/resonance/lessons")
    async def resonance_lessons(brain: str = "brain", agent_key: str = ""):
        """Bài học của một trợ lý: đề xuất (kèm xem trước), đang dùng, lịch sử ngắn, thống kê phản hồi 30 ngày."""
        root, owner = _ctx(brain)
        if root is None:
            return _err(404, "Không tìm thấy brain", "Brain not found")

        def work():
            if not _store_exists() or not agent_key:
                return {"ok": True, "lessons": [], "stats": {}, "presentation": L.default_presentation()}
            store = deps.store()
            if store.agent_by_key(root, agent_key) is None:
                return _err(404, "Không có trợ lý này trong brain", "No such assistant in this brain")
            data = store.agent_lessons(owner, agent_key, alive=_alive(deps.session_store()))
            for ls in data["lessons"]:
                if ls["status"] == "proposed":
                    ls["preview"] = _preview(store, owner, ls)
                if ls["lane"] == "method":
                    # Nhãn dịch được của cách làm và cách hiểu của mục tiêu, để mục Bài học không hiện mã thô.
                    g = store.get(owner, ls["goal_id"])
                    ls["to_label"] = R._t(*R._method_label(ls["to_value"]))
                    ls["goal_label"] = (g.understanding if g else "") or ""
            return {"ok": True, **data,
                    "presentation": {**L.default_presentation(), **store.presentation(root, agent_key)}}
        return await asyncio.to_thread(work)

    @app.post("/resonance/lessons/{lesson_id}/decision")
    async def resonance_lesson_decision(lesson_id: str, request: Request, brain: str = "brain"):
        """Owner Áp dụng (làn P), Bỏ qua, hay Thu hồi một bài học. Xung đột trạng thái hay cấu hình nền đã đổi trả 409
        kèm bài học hiện tại để giao diện vẽ lại (ví dụ đổi nút Bỏ qua thành Thu hồi khi phép thử đã áp dụng)."""
        root, owner = _ctx(brain)
        if root is None:
            return _err(404, "Không tìm thấy brain", "Brain not found")
        if not _store_exists():
            return _err(404, "Không có bài học này", "No such lesson")
        body = await _body(request)

        def work():
            store = deps.store()
            exp_at = body.get("expected_updated_at")
            try:
                # Áp dụng kiểm lại hạn và số tin căn cứ còn sống NGAY trong giao dịch (review mã A3, P2-2).
                res = store.lesson_decide(owner, lesson_id, str(body.get("action") or ""),
                                          str(body.get("expected_status") or "") or None,
                                          float(exp_at) if exp_at not in (None, "") else None,
                                          alive=_alive(deps.session_store()))
            except RS.ScopeError:
                return _err(404, "Không có bài học này trong brain", "No such lesson in this brain")
            except R.GoalRejected as e:
                return _err(400, str(e), str(e))
            except PermissionError as e:
                return _err(403, str(e), str(e))
            except (TypeError, ValueError):
                return _err(400, "expected_updated_at không hợp lệ", "Invalid expected_updated_at")
            if not res.get("ok"):
                return _err(409, "Bài học đã đổi, xem lại", "The lesson changed, please review",
                            lesson=res.get("lesson"), conflict=res.get("conflict"))
            ls = res["lesson"]
            return {"ok": True, "lesson": ls,
                    "presentation": {**L.default_presentation(), **store.presentation(root, ls["agent_key"])}}
        return await asyncio.to_thread(work)


def register_a4(app, deps: ResonanceApiDeps):
    """Route của A4, đăng ký SAU mọi route có sẵn (bảng route chỉ thêm ở cuối, không đổi thứ tự route cũ)."""
    def _manage(brain: str):
        root = deps.brain_key(brain or "")
        if not root or not Path(root).is_dir():
            return None, None, _err(404, "Không tìm thấy brain", "Brain not found")
        return root, RS.Principal("owner", "owner", root), None

    @app.get("/goals/{goal_id}/drafts/{submission_id}")
    async def goal_draft(goal_id: str, submission_id: str, brain: str = "brain"):
        """A4: xem trước MỘT bản nộp của mục tiêu (bản nháp chờ chủ dự án cho phép), chỉ đọc. Bytes đọc lại từ file nháp
        host đã ghi trong vùng làm việc của mục tiêu và phải khớp sha trong sổ; không đọc file nào khác."""
        root, owner, err = _manage(brain)
        if err:
            return err
        store = deps.store()

        def _read():
            g = store.get(owner, goal_id)
            s = store.submission(owner, submission_id)
            if g is None or s is None or s["goal_id"] != goal_id:
                return None
            f = Path(str(s.get("draft_ref") or ""))
            try:
                f.resolve().relative_to(Path(g.output_root).resolve())
                data = f.read_bytes()
            except Exception:  # noqa: BLE001
                return None
            if R._sha(data) != s["sha256"]:
                return None
            return {"submission_id": s["id"], "sha256": s["sha256"], "status": s["status"],
                    "content": data.decode("utf-8", errors="replace")}
        got = await asyncio.to_thread(_read)
        if got is None:
            return _err(404, "Không có bản nháp này", "No such draft")
        return {"ok": True, **got}


def register_a5(app, deps: ResonanceApiDeps):
    """Route của A5 (đội làm và review), đăng ký SAU mọi route có sẵn (bảng route chỉ thêm ở cuối)."""
    def _ctx(brain: str):
        root = deps.brain_key(brain or "")
        if not root or not Path(root).is_dir():
            return None, None
        return root, RS.Principal("owner", "owner", root)

    @app.post("/resonance/agents/reviewer")
    async def resonance_agent_reviewer(request: Request, brain: str = "brain"):
        """0.142.0: đã bỏ người review cố định cho mục tiêu mới. Route còn lại để dashboard cũ trong cache trình duyệt
        nhận một câu trả lời rõ thay vì lỗi lạ: bỏ chọn (rỗng) thì thành công và không làm gì, chọn người thì 410.
        Cần kiểm chứng thì giao một việc riêng cho trợ lý phù hợp ở tab Công việc."""
        root, _owner = _ctx(brain)
        if root is None:
            return _err(404, "Không tìm thấy brain", "Brain not found")
        body = await _body(request)
        if not str(body.get("reviewer_slug") or "").strip():
            return {"ok": True, "pair": None, "removed": True}
        return _err(410, "Javis đã bỏ người review cố định. Cần kiểm chứng thì giao một việc riêng cho trợ lý phù hợp "
                         "ở tab Công việc.",
                    "Fixed reviewers were removed. To get a check, assign a separate job to a suitable assistant on "
                    "the Jobs tab.", removed=True)

    @app.post("/goals/{goal_id}/reviewer/enable")
    async def goal_reviewer_enable(goal_id: str, request: Request, brain: str = "brain"):
        """A5 (review mã vòng 1, R2): nút "Bật lại người review" trên thẻ. Gửi MÃ BỀN của reviewer mà thẻ đang hiện; kho
        kiểm trong một giao dịch rằng mục tiêu vẫn ghim đúng mã đó và mã còn hoạt động rồi mới bật. Thẻ cũ (reviewer đã
        nghỉ, agent mới cùng slug, đội đã bỏ) nhận 409 kèm trạng thái mới, không bật ai. Nút bật ở trang trợ lý vẫn đi
        `/resonance/agents/toggle` như cũ."""
        root, owner = _ctx(brain)
        if root is None:
            return _err(404, "Không tìm thấy brain", "Brain not found")
        if not _store_exists():
            return _err(404, "Không có mục tiêu này", "No such goal")
        body = await _body(request)
        key = str(body.get("agent_key") or "").strip()
        store = deps.store()
        cur = await asyncio.to_thread(store.agent_by_key, root, key) if key else None
        if cur is not None and cur["status"] == "active" and deps.agent_file(root, cur["slug"]) is None:
            await asyncio.to_thread(store.agent_mark_missing, root, key)
            return _err(409, "File của người review không còn trong brain", "The reviewer file is missing from this brain",
                        goal=await _view(store, owner, goal_id, root))
        try:
            a = await asyncio.to_thread(store.team_reviewer_enable, owner, goal_id, key)
        except RS.ScopeError:
            return _err(404, "Không có mục tiêu này", "No such goal")
        except RS.ConflictError as e:
            return _err(409, f"Người review trên thẻ không còn là người review của mục tiêu ({e})",
                        f"The reviewer on this card is no longer the goal's reviewer ({e})",
                        goal=await _view(store, owner, goal_id, root))
        await asyncio.to_thread(store.wake_agent_goals, root, a["agent_key"])
        return {"ok": True, "agent": a, "goal": await _view(store, owner, goal_id, root)}
