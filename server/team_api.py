"""Route của nhóm chat team (T1) cho dashboard. Spec: docs/superpowers/specs/2026-10-13-team-chat-design.md mục 15.1.

Dashboard có một tài khoản đăng nhập duy nhất; middleware auth và CSRF của main.py chặn trước khi tới đây, nên request
tới được route này là của chủ nhóm (owner). Mọi route kiểm nhóm thuộc đúng brain đang mở: id nhóm của brain khác coi
như không có (404).

G1 (2026-12-17): a signed-in person who is not the owner uses the same page through `/me/teams` (class "member" in
route_access.json), registered by team_member_api.py: which of the routes below has a twin there, and what the person
needs for it, is one table (team_access.py, 2026-12-31). A route added below without a line in that table stays the
owner's, and a test asks for the line.

Gửi tin đi bằng `POST /teams/{id}/messages` (phán quyết R2 của kế hoạch T1); câu trả lời, trạng thái hàng đợi đẩy về
qua WebSocket chung bằng gói `team_message` / `team_state`. Lượt trả lời và bộ điều phối chạy NỀN (`deps.spawn`), route
trả ngay.

Kho `team.sqlite3` mở lười: chưa ai dùng nhóm thì không có file, vòng điều phối và phục hồi sau restart thoát ngay.
"""
from __future__ import annotations

import asyncio
import contextlib
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse

import avatar_upload
import identity
import kept
import localefmt
import resonance_store as RS
import task_store
import team_files
import team_links
import team_people
import team_store
from team_runner import TeamRunner, run_io
from team_store import TeamError

LOOP_EVERY_S = 5.0          # nhịp điều phối (spec 8.3: cùng nhịp 5 giây của Kanban)
REMIND_EVERY_S = 3600.0     # nhịp nhắc việc bị chặn quá 24 giờ
RECONCILE_EVERY_S = 60.0    # nhịp đối soát sổ lượt chung với team_turns (T2, thiết kế 9.1)
FINISHED_SHOWN = 30          # việc đã xong hiện ở tab Việc của nhóm (0.193.0)
# Jobs tab redesign (owner, 16/11/2026): the archive grows without a ceiling the owner can feel, so it is listed light
# (title, who, when) up to this many rows and paged on the page; the report of one job loads when it is opened.
ARCHIVE_SHOWN = 500
STEP_BRIEF_MAX = 240         # a step's brief on a job card: one or two lines, never the whole instruction


def _step_rows(steps: list) -> list:
    """What a job card shows of each step: who, which kind, where it stands, and the first lines of its brief."""
    return [{"agent_key": x.get("agent_key") or "", "kind": x.get("kind") or "", "status": x.get("status") or "",
             "brief": " ".join(str(x.get("brief") or "").split())[:STEP_BRIEF_MAX]} for x in steps][:20]
PINNED_SHOWN = 20            # tin đã ghim hiện ở dải trên khung chat (0.192.0), như Sổ quyết định của lượt
CREATE_DOCS_MAX = 10         # files, and links, a team may be given in its create box (team_docs.MAX_PER_SEND)
NEW_TEAM_UNCAPPED = ("task_turns", "task_steps")   # caps a new team starts without (TeamOps.create)


# Performance (2026-11-05): the usage block of GET /teams/{id} reads the usage index, its events log and two more
# databases, on every team open and on every refetch an agent message triggers. It feeds a side panel, so a few
# seconds of staleness is invisible, while computing it each time made switching teams wait on it.
#
# 2026-11-13 (customer report: pages lose their connection when a Team is used a lot). The block is added up from
# every model call the team ever made, so its cost grows with the team's age. Two rules keep one old, busy team from
# taking the server with it:
# - one call adds a team up at a time. Calls that arrive meanwhile get the last figures at once (or, the very first
#   time, wait for that one call) instead of each starting the same work on another thread;
# - figures that took long to add up are kept longer (_USAGE_COST_FACTOR times as long, at most _USAGE_TTL_MAX_S), so
#   the work never takes more than a small share of one core however large the team's history is.
#
# 2026-11-18 (owner: opening a team showed "Loading the team's messages..." for a long time). The dashboard stopped
# showing this block on 17/11/2026 (the short Team settings tab), yet GET /teams/{id} kept adding it up on every open,
# and the chat waits for that answer before it draws a single message. It now lives only behind
# GET /teams/{id}/usage, still through this cache.
_USAGE_TTL_S = 15.0
_USAGE_TTL_MAX_S = 600.0
_USAGE_COST_FACTOR = 20.0
_USAGE_FIRST_WAIT_S = 60.0
_usage_cache: Dict[str, tuple] = {}            # team_id -> (computed at, value, seconds it stays fresh)
_usage_flights: Dict[str, threading.Event] = {}  # team_id -> set when the call adding it up is done
_usage_lock = threading.Lock()


def _usage_ttl(took_s: float) -> float:
    return min(_USAGE_TTL_MAX_S, max(_USAGE_TTL_S, float(took_s) * _USAGE_COST_FACTOR))


def _team_usage_cached(team_id: str) -> dict:
    import team_usage
    waited = False
    while True:
        with _usage_lock:
            hit = _usage_cache.get(team_id)
            if hit and time.monotonic() - hit[0] < hit[2]:
                return hit[1]
            flight = _usage_flights.get(team_id)
            if flight is None or waited:
                # Nobody is adding this team up (or the call we waited for left nothing): this call does it.
                mine = _usage_flights[team_id] = threading.Event()
                break
            if hit:
                return hit[1]
        flight.wait(_USAGE_FIRST_WAIT_S)
        waited = True
    started = time.monotonic()
    try:
        val = team_usage.team_usage(team_id)
        with _usage_lock:
            _usage_cache[team_id] = (time.monotonic(), val, _usage_ttl(time.monotonic() - started))
            if len(_usage_cache) > 256:
                for k in sorted(_usage_cache, key=lambda k: _usage_cache[k][0])[:128]:
                    _usage_cache.pop(k, None)
        return val
    finally:
        with _usage_lock:
            if _usage_flights.get(team_id) is mine:
                _usage_flights.pop(team_id, None)
        mine.set()


# G1: one sender naming the same person again within this many seconds gets a quiet notice, not another urgent one.
MENTION_COOLDOWN_S = 60.0
TELLING_S = 5.0              # one "read again" that never got out (no event loop yet) holds the next back this long at most
FAN_OUT_WAIT_S = 0.15        # changes of a team this close together reach its people as one "read again"
LINK = re.compile(r"https?://[^\s<>\"\\\[\]|`]+")
LINKS_SHOWN = 200
DESCRIBE_TIMEOUT_S = 120.0   # tả ảnh đính kèm trước lượt thành viên (0.192.0): quá thì lượt vẫn chạy, không có mô tả


@dataclass
class TeamApiDeps:
    brain_key: Callable[[str], str]                    # tên brain trên dashboard -> đường dẫn đã resolve
    session_store: Callable[[], Any]                   # () -> SessionStore
    task_store: Callable[[], Any]                      # () -> TaskStore của Kanban (kanban.sqlite3)
    resonance_store: Callable[[], Any]                 # () -> GoalStore (sổ danh tính agent)
    agents_meta: Callable[[str], list]                 # root -> [{slug, name, ...}]
    agent_info: Callable[[str, str], Optional[dict]]   # (root, agent_key) -> {slug, name, system} | None
    engine_for: Callable[[dict, str, str], tuple]      # (team, agent_key, role) -> (engine, model, async fn)
    broadcast: Optional[Callable[[dict], Any]] = None  # gói WS tới mọi tab (async)
    notify: Optional[Callable[[str, str], Any]] = None  # (session_id nhóm, chữ) -> hộp thư (async)
    # 18/11/2026: ref -> mark the owner's notices filed under that ref read (an approval card already answered).
    notice_done: Optional[Callable[[str], Any]] = None
    spawn: Callable[[Any], Any] = field(default=asyncio.ensure_future)
    store_path: Optional[Path] = None                  # mặc định STATE_DIR/team.sqlite3
    admin: Any = None                                  # thao tác host cho lệnh quản trị Toàn quyền (T3)
    owner_name: Optional[Callable[[], str]] = None     # tên đăng nhập của chủ máy (người tạo nhóm, 0.142.0)
    ceiling: Optional[Callable[[], Any]] = None        # () -> agent_ledger.TeamCeiling (T2, trần lượt chung) | None
    projector: Optional[Callable[[], Any]] = None      # () -> feedback_projector.FeedbackProjector (T2) | None
    judge: Optional[Callable[[], Any]] = None          # () -> agent_judge.Judge (T3 phần J) | None
    learning: Optional[Callable[[], Any]] = None       # () -> agent_lessons.TeamLearning (T3 phần L) | None
    router: Optional[Callable] = None                  # async (team, prompt) -> str: who answers (team_router) | None
    contrib_reader: Optional[Callable[[str], list]] = None  # result_ref -> pulse_contrib còn hiệu lực (T4, lịch sử dài)
    attach: Optional[Callable[[dict, list], list]] = None  # (team, attachments) -> [{name, path, image}] (0.191.0)
    docs_block: Optional[Callable[[dict], str]] = None    # team -> documents/folder block of member turns (0.191.0)
    # (brain_id, agent_key, query) -> the member's matching long-term memory (agent_recall.py, 2026-11-27)
    recall_block: Optional[Callable[[str, str, str], str]] = None
    # (team, files, caption) -> awaitable: pictures among `files` get a pinned text description, read by member turns
    # (team turns are text only). Awaited BEFORE the member turns of the message that carried them (0.192.0).
    describe: Optional[Callable[[dict, list, str], Any]] = None
    # 0.208.0: what the department mandate needs from the host (team_mandate.MandateEngine deps): brain_root,
    # kanban_failures, mcp_status, run_test, open_job. None: mandates can be written but are never observed.
    mandate_deps: Optional[Callable[[], Any]] = None
    # 0.209.0: runs a `command_ok` acceptance criterion: (command, cwd) -> {ran, exit, output, error}. None: unknown.
    check_command: Optional[Callable[[str, Any], dict]] = None
    brain_root: Optional[Callable[[dict], Any]] = None   # team -> Path of its brain (acceptance product paths)
    work_dir: Optional[Callable[[dict], str]] = None     # team -> pinned working folder, "" when none (0.260.0)
    job_done: Optional[Callable[[dict, dict], Any]] = None  # (team, task) after a job closed as done (0.449.0)
    skill_block: Optional[Callable[[dict, list], str]] = None  # (team, slugs) -> skills named by /skill (0.449.0)
    # 0.357.0: report a job Javis Core gave the team back where it was asked (main._notify_owner):
    # (owner_chat, text, *, kind, label, source, ngan, brain, dedup) -> (ok, error), sync or async. None: no reports.
    report: Optional[Callable[..., Any]] = None
    # G1 (2026-12-17), signed-in people in a team. All None on a host that has no accounts: then no person ever enters.
    # (user_id, brain_id) -> "" when the account may open that brain, else the refusal (member_chat.brain_refusal).
    member_brain: Optional[Callable[[str, str], str]] = None
    # (user_id, frame) -> awaitable: one live frame to every open socket of that account (main._member_send).
    member_publish: Optional[Callable[[str, dict], Any]] = None
    # (user_id, text, dedup, urgent=bool) -> awaitable: one notice in that account's own inbox.
    member_notify: Optional[Callable[..., Any]] = None
    # The same for the owner's own bell (session_id, text, dedup, urgent=bool), and taking such notices away again
    # when the message they quote is taken down ([dedup]).
    owner_named: Optional[Callable[..., Any]] = None
    notice_forget: Optional[Callable[[list], Any]] = None
    # 2026-12-31, the Team page for people. A brain folder -> its name in the brain list (what the permission provider
    # is asked about), and back: a name -> the folder, "" for the default brain and for a name that is not there.
    # What the owner is called on other people's pages (main._ten_hien_thi); `owner_name` is the sign-in name.
    owner_shown: Optional[Callable[[], str]] = None
    brain_name: Optional[Callable[[str], str]] = None
    brain_of_name: Optional[Callable[[str], str]] = None
    # (team, path of a team document) -> its file on this machine, None outside the brain.
    doc_file: Optional[Callable[[dict, str], Optional[Path]]] = None
    # async (user_id, team, slug, prompt) -> {"text"} or {"why"}: one answer of an AI coworker to a person, run with that
    # person's own rights, tools and AI account (main._team_member_answer). None: coworkers answer the owner only.
    member_answer: Optional[Callable[..., Any]] = None
    # user_id -> [{"name", "label", "root"}], the brains whose teams this account runs: it may make teams there and choose
    # their AI coworkers. None: only the owner does.
    brains_run: Optional[Callable[[str], list]] = None


async def _body(request: Request) -> dict:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _err(code: int, vi: str, en: str, **extra) -> JSONResponse:
    return JSONResponse({"ok": False, "error": localefmt.chu(vi, en), **extra}, status_code=code)


def _team_err(ex: Exception, code: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": str(ex)}, status_code=code)


def _regs_of(rs, root: str, members) -> dict:
    """Registry rows of `members` by agent_key, read in one query when the store can (agents_by_keys), else one by one."""
    keys = [m["agent_key"] for m in members or []]
    batch = getattr(rs, "agents_by_keys", None)
    if callable(batch):
        return batch(root, keys)
    return {k: rs.agent_by_key(root, k) for k in keys}


class TeamApi:
    def __init__(self, deps: TeamApiDeps):
        self.deps = deps
        self._teams = None
        self._runner = None
        self._loop_task = None
        self._loop = None
        self._loop_thread = None
        self._init_lock = threading.RLock()
        self._bg: set = set()
        self._owner_line = 0            # frames for the owner being dressed off the event loop, in order
        self._owner_turn = (None, None)
        self._telling: dict = {}        # {(team, kind): when} of a "read again" on its way to the people of the team
        self._files = None
        self._answers = None

    def path(self) -> Path:
        if self.deps.store_path:
            return Path(self.deps.store_path)
        import config as cfgmod
        return Path(cfgmod.STATE_DIR) / "team.sqlite3"

    def exists(self) -> bool:
        return self._teams is not None or self.path().is_file()

    def teams(self) -> team_store.TeamStore:
        # Tạo lười từ nhiều luồng phụ (route chạy qua run_io): khoá để không ra hai kho, hai bộ chạy, hai accept_lock.
        with self._init_lock:
            if self._teams is None:
                self._teams = team_store.TeamStore(self.path())
        return self._teams

    def _spawn(self, value: Any) -> None:
        if asyncio.iscoroutine(value):
            # Issue #798: route bodies run in a worker thread (`io` -> run_io), where `ensure_future` has no event loop,
            # so a recheck scheduled there never ran and the job stayed in acceptance_checking. Hand it to the main loop.
            loop = self._loop
            if loop is not None and threading.get_ident() != self._loop_thread and not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(self._spawn, value)
                    return
                except RuntimeError:   # the loop closed in between: fall through and report below
                    pass
            try:
                task = self.deps.spawn(value)
            except Exception as ex:  # noqa: BLE001
                value.close()
                if loop is None:
                    return          # nothing runs yet (a pack settling its teams during start-up): no page is open either
                print(f"[team] không tạo được việc nền: {type(ex).__name__}: {ex}", file=sys.stderr)
                return
            # Giữ tham chiếu tới khi xong: event loop chỉ giữ tham chiếu yếu, việc nền không ai giữ có thể bị dọn rác
            # giữa chừng (lượt trả lời, gói WS, tin hộp thư).
            if isinstance(task, asyncio.Future):
                self._bg.add(task)
                task.add_done_callback(self._bg.discard)

    def runner(self) -> TeamRunner:
        with self._init_lock:
            return self._make_runner()

    def _make_runner(self) -> TeamRunner:
        if self._runner is None:
            def publish(ev: dict) -> None:
                if self.deps.broadcast is not None:
                    if self._loop is not None and threading.get_ident() == self._loop_thread and (
                            self._owner_line or self._dressed(ev)):
                        self._owner_line += 1
                        self._spawn(self._tell_owner(ev))        # names and rights are read off the event loop
                    else:
                        self._spawn(self.deps.broadcast(self.owner_frame(ev)))
                self.fan_out(ev)

            def notify(team_id: str, text: str, ref: str = "") -> None:
                if self.deps.notify is None:
                    return

                async def go():
                    team = await asyncio.to_thread(self.teams().get, team_id)
                    # 0.197.0: a muted team never reaches the owner's inbox or devices ("team nào bị tắt thông báo thì dù
                    # có tag tên cũng không báo về máy").
                    if team and not team.get("muted"):
                        try:
                            res = (self.deps.notify(team["session_id"], text, ref=ref) if ref
                                   else self.deps.notify(team["session_id"], text))
                        except TypeError:   # a host notify without `ref` (older host, tests)
                            res = self.deps.notify(team["session_id"], text)
                        if asyncio.iscoroutine(res):
                            await res
                self._spawn(go())

            def notice_done(ref: str) -> None:
                # 18/11/2026: the request a notice was about is handled (approval answered): the bell stops ringing.
                if self.deps.notice_done is None:
                    return
                res = self.deps.notice_done(ref)
                if asyncio.iscoroutine(res):
                    self._spawn(res)

            self._runner = TeamRunner(
                teams=self.teams(), tasks=self.deps.task_store(), sessions=self.deps.session_store(),
                engine_for=lambda team, key, role: self.deps.engine_for(team, key, role),
                agent_info=lambda root, key: self.deps.agent_info(root, key),
                publish=publish, notify=notify, worker_id="team-runner", admin=self.deps.admin,
                ceiling=self.deps.ceiling() if self.deps.ceiling is not None else None,
                projector=self.deps.projector() if self.deps.projector is not None else None,
                judge=self.deps.judge() if self.deps.judge is not None else None,
                learning=self.deps.learning() if self.deps.learning is not None else None,
                contrib_reader=self.deps.contrib_reader, docs_block=self.deps.docs_block,
                recall_block=self.deps.recall_block,
                check_command=self.deps.check_command, brain_root=self.deps.brain_root,
                work_dir=self.deps.work_dir, job_done=self.deps.job_done, skill_block=self.deps.skill_block,
                router=self.deps.router)
            self._runner.notice_done = notice_done
            if self._loop is not None:
                self._runner._loop, self._runner._loop_thread = self._loop, self._loop_thread
        return self._runner

    def mandates(self):
        """0.208.0: the department mandate store, in the team store's file."""
        if getattr(self, "_mandates", None) is None:
            import team_mandate
            self._mandates = team_mandate.MandateStore(self.teams().path)
        return self._mandates

    def mandate_engine(self):
        if self.deps.mandate_deps is None:
            return None
        if getattr(self, "_mandate_engine", None) is None:
            import team_mandate
            self._mandate_engine = team_mandate.MandateEngine(self.mandates(), self.runner(), self.deps.mandate_deps())
        return self._mandate_engine

    def kick(self) -> None:
        """Đánh thức bộ điều phối ngay (không đợi nhịp 5 giây). Gọi được từ luồng phụ."""
        r = self.runner()
        r._on_loop(lambda: self._spawn(r.dispatch_once(wait=False)))

    def guard(self):
        """Khoá chấp nhận đầu ra của bộ chạy (R3) cho thao tác làm đầu ra nhóm hết hợp lệ từ ngoài (xoá agent). Chưa có
        kho nhóm thì không có lượt nhóm nào: không khoá gì."""
        return self.runner().accept_lock if self.exists() else contextlib.nullcontext()

    async def io(self, fn: Callable, *args, **kwargs) -> Any:
        """Phần thân của route ghi chạy ở luồng phụ (R5), cùng cách chờ khi bị huỷ như bộ chạy."""
        self._loop, self._loop_thread = asyncio.get_running_loop(), threading.get_ident()
        if self._runner is not None:
            self._runner._bind_loop()
        return await run_io(self._answer_once, fn, *args, **kwargs)

    @staticmethod
    def _answer_once(fn: Callable, *args, **kwargs) -> Any:
        with kept.one_look():           # who may do what is asked once per person of a team, the disk once
            return fn(*args, **kwargs)

    # ───────────── people (G1) ─────────────

    def files(self) -> team_files.TeamFiles:
        """Pictures and files people send in the chats (team_files.py), next to the team store."""
        with self._init_lock:
            if self._files is None:
                self._files = team_files.TeamFiles(self.path().parent / team_files.FOLDER)
        return self._files

    def answers(self):
        """AI coworkers answering people (team_answers.py)."""
        with self._init_lock:
            if self._answers is None:
                import team_answers
                self._answers = team_answers.TeamAnswers(self)
        return self._answers

    def brain_name(self, root: str) -> str:
        try:
            return str(self.deps.brain_name(root) or "") if self.deps.brain_name is not None else ""
        except Exception:  # noqa: BLE001 - an unknown brain is one nobody was given
            return ""

    def rights(self, user_id: str, team: Optional[dict]) -> dict:
        """team_people.rights with this host's checks. Asked on every person's call and every live frame."""
        return team_people.rights(user_id, team, self.teams() if self.exists() else None, self.deps.member_brain,
                                  self.brain_name)

    def reads(self, user_id: str, team_id: str) -> bool:
        """May this person read a message sent in that team now. In a view, both must be in it (team_people.person_seen)."""
        team = self.teams().get(str(team_id or "")) if self.exists() else None
        return bool(team) and self.rights(user_id, team)["enter"] and team_people.person_seen(
            self.teams().person(team["team_id"], user_id), self.teams()) is not None

    def may_enter(self, user_id: str, team: Optional[dict]) -> bool:
        return self.rights(user_id, team)["enter"]

    def people_on(self) -> bool:
        """Does this Team page have people on it: a pack keeps them (team_links.py), and this host can check them."""
        return self.deps.member_brain is not None and team_links.active()

    def _others(self) -> bool:
        """Can anyone but the owner sign in here at all."""
        if self.deps.member_publish is None or not self.exists():
            return False
        try:
            import accounts
            return accounts.count() > 0
        except Exception:  # noqa: BLE001 - unreadable accounts store: nobody else can sign in
            return False

    def fan_out(self, ev: dict) -> None:
        """Send what happened in a team to its people, each a frame of their own, each asked for their rights now: a
        message as they may see it, and "something changed, read again" for the team and for who is writing. The owner's
        frame is not changed. Nothing at all on an install with no other account."""
        kind = ev.get("type") if isinstance(ev, dict) else ""
        if kind not in ("team_message", "team_state", "team_typing") or not self._others() \
                or kind == "team_message" and not ev.get("message"):
            return
        if kind != "team_message":
            # "Read again" says nothing about what changed, so changes close together are told once.
            key, now = (str(ev.get("team_id") or ""), kind), time.monotonic()
            with self._init_lock:
                if now - self._telling.get(key, -TELLING_S) < TELLING_S:
                    return
                self._telling[key] = now
        self._spawn(self._fan_out(dict(ev)))

    def _person_frames(self, ev: dict) -> list:
        team = self.teams().get(str(ev.get("team_id") or ""))
        if not team:
            return []
        msg = ev.get("message") or {}
        out = []
        book = self.book(team)
        writing = self.person_typing(team, book) if ev.get("type") == "team_typing" else []
        for row in self.teams().people(team["team_id"]):
            uid = row["user_id"]
            may = self.rights(uid, team)
            if not may["enter"]:
                continue
            if ev.get("type") == "team_state":
                out.append((uid, {"type": "team_state", "team_id": team["team_id"]}))
                continue
            if ev.get("type") == "team_typing":
                out.append((uid, {"type": "team_typing", "team_id": team["team_id"],
                                  "typing": writing}))
                continue
            if float(msg.get("ts") or 0) < float(row["joined_at"] or 0):
                continue
            clean = self.person_message(team, msg, uid, book, may)
            if clean:
                out.append((uid, {"type": "team_message", "team_id": team["team_id"], "message": clean}))
        return out

    async def _fan_out(self, ev: dict) -> None:
        if ev.get("type") != "team_message":
            await asyncio.sleep(FAN_OUT_WAIT_S)
            with self._init_lock:
                self._telling.pop((str(ev.get("team_id") or ""), ev.get("type")), None)
        try:
            frames = await asyncio.to_thread(self._answer_once, self._person_frames, ev)
        except Exception as ex:  # noqa: BLE001 - people's live view must never break the owner's
            print(f"[team] people frames: {type(ex).__name__}: {ex}", file=sys.stderr)
            return
        for uid, frame in frames:
            try:
                res = self.deps.member_publish(uid, frame)
                if asyncio.iscoroutine(res):
                    await res
            except Exception as ex:  # noqa: BLE001
                print(f"[team] people frame to {uid}: {type(ex).__name__}: {ex}", file=sys.stderr)

    # ---- who is who, and what one viewer sees ----

    def owner_label(self) -> str:
        """The owner's name for other people: their own name, never an e-mail or the default sign-in name."""
        name = ""
        for fn in (self.deps.owner_shown, self.deps.owner_name):
            try:
                name = str(fn() or "").split("@")[0].strip()[:80] if fn is not None else ""
            except Exception:  # noqa: BLE001 - a name is decoration
                name = ""
            if name and name.lower() != "admin":
                return name
        return localefmt.chu("Chủ máy", "Owner")

    def book(self, team: dict) -> team_people.Book:
        """Names, pictures and badges of one team, looked up once per answer (team_people.Book)."""
        authors: list = []

        def agent(key: str) -> dict:
            if not authors:
                authors.append(self.authors(team))
            return authors[0].get(key) or {"slug": "", "name": self.runner()._name(team, key), "avatar": None}
        return team_people.Book(lambda uid: self.rights(uid, team)["role"], agent, self.owner_label())

    def person_message(self, team: dict, msg: Optional[dict], viewer: str, book: Optional[team_people.Book] = None,
                       may: Optional[dict] = None) -> Optional[dict]:
        may = self.rights(viewer, team) if may is None else may
        return team_people.clean_message(msg, viewer, book=book or self.book(team), takes_down=may["chat"])

    def owner_message(self, team: dict, msg: dict, book: Optional[team_people.Book] = None) -> dict:
        """A row as the owner's page draws it: a person's one gets names and pictures (team_people.dress)."""
        if (msg or {}).get("author_kind") != "member":
            return team_people.taken_down(team_people.with_quote(msg), identity.OWNER_ID)
        return team_people.dress(msg, identity.OWNER_ID, book or self.book(team), takes_down=True)

    def typing(self, team_id: str) -> list:
        """Who is writing in a team right now: turns of its AI coworkers, and answers they are giving to people."""
        return self.teams().active_turns(team_id) + (self._answers.typing(team_id) if self._answers else [])

    def person_typing(self, team: dict, book: Optional[team_people.Book] = None) -> list:
        """The same for a person: AI coworkers by their slug, never by the internal key."""
        book = book or self.book(team)
        rows = [{"agent_key": book.agent(t["agent_key"])["slug"], "role": "member_reply", "engine_at": t["engine_at"]}
                for t in self.typing(team["team_id"])]
        return [r for r in rows if r["agent_key"]]

    def shared(self, team: dict, viewer: str, since: float = 0.0) -> list:
        """The files of a team's chat a viewer may open, with who sent each."""
        book = self.book(team)
        return [{"id": f["id"], "name": f["name"], "size": f["size"], "image": f["image"], "ts": f["ts"],
                 "message_id": f["message"], "by": book.person(f["author"])["name"], "you": f["author"] == viewer}
                for f in self.files().listed(team["team_id"], since)]

    def links(self, team: dict, since: float = 0.0) -> list:
        """The web addresses in the messages a person may read, newest first, each once: [{"url", "ts"}]."""
        out: dict = {}
        for m in self.deps.session_store().team_messages_with_links(team["session_id"], since):
            for url in LINK.findall(m["content"]):
                out.setdefault(url.rstrip(".,;:!?)]}'\"*_"), m["ts"])
            if len(out) >= LINKS_SHOWN:
                break
        return [{"url": u, "ts": ts} for u, ts in list(out.items())[:LINKS_SHOWN]]

    def found(self, team: dict, results: list, viewer: str, since: float = 0.0) -> list:
        """Search results with the names a viewer sees: an answer to a person under its AI coworker's name."""
        book, out = self.book(team), []
        for r in results:
            meta = r.pop("meta", None) or {}
            if float(r.get("ts") or 0) < since:
                continue
            if meta.get("agent"):
                r = dict(r, author_name=book.agent(str(meta["agent"]))["name"] or str(meta.get("agent_name") or ""))
            if viewer != identity.OWNER_ID:
                name = r.get("author_name") or ""
                if r["author_kind"] == "agent":
                    name = book.agent(r["author_ref"])["name"]
                elif r["author_kind"] == "owner":
                    name = self.owner_label()
                elif r["author_kind"] != "member":
                    continue            # a system line's own words are the owner's (team_people.system_text)
                r = {"id": r["id"], "ts": r["ts"], "author_kind": r["author_kind"], "author_ref": "",
                     "author_name": name, "snippet": r["snippet"]}
            out.append(r)
        return out

    def _dressed(self, ev: dict) -> bool:
        """Does `owner_frame` have to read anything for this event."""
        kind = ev.get("type") if isinstance(ev, dict) else ""
        return kind == "team_typing" and bool(self._answers) or kind == "team_message" and (
            (ev.get("message") or {}).get("author_kind") == "member")

    async def _tell_owner(self, ev: dict) -> None:
        """One after another, in the order they happened."""
        loop = asyncio.get_running_loop()
        if self._owner_turn[0] is not loop:
            self._owner_turn = (loop, asyncio.Lock())
        try:
            async with self._owner_turn[1]:
                await self.deps.broadcast(await asyncio.to_thread(self._answer_once, self.owner_frame, ev))
        finally:
            self._owner_line -= 1

    def owner_frame(self, ev: dict) -> dict:
        if isinstance(ev, dict) and ev.get("type") == "team_typing" and self._answers:
            return dict(ev, typing=self.typing(str(ev.get("team_id") or "")))
        if isinstance(ev, dict) and ev.get("type") == "team_message" \
                and (ev.get("message") or {}).get("author_kind") == "member":
            team = self.teams().get(str(ev.get("team_id") or ""))
            if team:
                return dict(ev, message=self.owner_message(team, ev["message"]))
        if isinstance(ev, dict) and ev.get("type") == "team_message":
            return dict(ev, message=team_people.with_quote(ev.get("message")))
        return ev

    def person_unread(self, team: dict, person: dict) -> dict:
        return self.deps.session_store().team_unread_for(team["session_id"], person.get("read_msg_id") or 0,
                                                         person["user_id"], person.get("joined_at") or 0)

    def people_view(self, team_id: str, viewer: str = identity.OWNER_ID, may: Optional[dict] = None) -> list:
        """The people of a team for its settings: the owner first, then whoever leads, then by name. `remove`: this
        viewer may take them out now."""
        team = self.teams().get(team_id)
        if not team:
            return []
        book = self.book(team)
        may = self.rights(viewer, team) if may is None else may
        out = team_links.removable(viewer, team_id) if may["people"] and self.people_on() else set()
        me = book.person(identity.OWNER_ID)
        rows = [{"user_id": identity.OWNER_ID, "name": me["name"], "avatar": me["avatar"], "role": identity.OWNER_ID,
                 "you": viewer == identity.OWNER_ID, "remove": False}]
        people = []
        for p in self.teams().people(team_id):
            who = book.person(p["user_id"])
            people.append({"user_id": p["user_id"], "name": who["name"], "avatar": who["avatar"], "role": who["role"],
                           "you": p["user_id"] == viewer, "remove": p["user_id"] in out,
                           **({"joined_at": p["joined_at"], "added_by": p["added_by"], "muted": p["muted"]}
                              if viewer == identity.OWNER_ID else {})})
        people.sort(key=lambda p: (p["role"] != "lead", str(p["name"]).casefold()))
        return rows + people

    def people_faces(self, team: dict, viewer: str, book: Optional[team_people.Book] = None) -> tuple:
        """(up to 4 faces, how many) of the people of a team other than the viewer; the owner is one of them."""
        book = book or self.book(team)
        ids = ([] if viewer == identity.OWNER_ID else [identity.OWNER_ID]) + [
            p["user_id"] for p in self.teams().people(team["team_id"]) if p["user_id"] != viewer]
        return [dict(person=True, name=book.person(u)["name"], avatar=book.person(u)["avatar"]) for u in ids[:4]], len(ids)

    def notify_people(self, team: dict, author: str, message_id: int, text: str, people: list) -> int:
        """One inbox notice for each person a message names, at most once per (team, message, person), none for a
        person who muted the team or may no longer enter it. Urgent at most once a minute per (team, sender, person);
        later ones in that minute are quiet notices. The owner, named by a person, hears of it in the owner's own bell,
        unless they muted the team. Returns how many were sent."""
        if self.deps.member_notify is None or not people:
            return 0
        # Plain words only: a notice may carry a control block of Javis's own, never one somebody typed.
        # Nor the words it answers: they are another message's, which may be taken down before this one.
        plain = lambda s: " ".join(re.sub(r"<!--.*?(?:-->|$)", " ", str(s or ""), flags=re.S).split())  # noqa: E731
        preview = plain(team_people.lift_quote(str(text or ""))[1])[:160]
        name = self.owner_label() if author == identity.OWNER_ID else team_people.display_name(author)
        body = localefmt.chu("{ten} nhắc bạn trong nhóm \"{nhom}\": {xem}", "{ten} mentioned you in team \"{nhom}\": {xem}",
                             ten=plain(name), nhom=plain(team.get("name")), xem=preview)
        sent = 0
        recent = self.__dict__.setdefault("_mention_at", {})
        now = time.monotonic()

        def rings(uid: str) -> bool:
            key = (team["team_id"], author, uid)
            with self._init_lock:
                urgent = now - recent.get(key, -MENTION_COOLDOWN_S) >= MENTION_COOLDOWN_S
                if urgent:
                    recent[key] = now
                if len(recent) > 4096:
                    recent.clear()
            return urgent
        if identity.OWNER_ID in people and author != identity.OWNER_ID and self.deps.owner_named is not None \
                and not team.get("muted"):
            res = self.deps.owner_named(team["session_id"], body, mention_ref(team, message_id, identity.OWNER_ID),
                                        urgent=rings(identity.OWNER_ID))
            if asyncio.iscoroutine(res):
                self._spawn(res)
            sent += 1
        for uid in people:
            row = self.teams().person(team["team_id"], uid)
            if not row or row["status"] != "active" or row["muted"] or not self.may_enter(uid, team):
                continue
            res = self.deps.member_notify(uid, body, mention_ref(team, message_id, uid), urgent=rings(uid))
            if asyncio.iscoroutine(res):
                self._spawn(res)
            sent += 1
        return sent

    def send_to_person(self, user_id: str, frame: dict) -> None:
        """A frame for one account only (its own read event). Never the owner's sockets."""
        if self.deps.member_publish is None:
            return
        res = self.deps.member_publish(user_id, frame)
        if asyncio.iscoroutine(res):
            self._spawn(res)

    # ───────────── khung nhìn ─────────────

    def _identity(self, team: dict, m: dict, reg: dict, by_slug: dict) -> dict:
        """Nhân dạng {slug, name, avatar} của một thành viên, GIỮ THEO agent_key (review 4f6268bd #1).

        File trợ lý hiện tại chỉ được dùng khi xác nhận nó thuộc đúng mã này: dòng danh tính của mã còn `active` (mã đã
        nghỉ vì trợ lý bị xoá, hay `missing` chờ chủ xác nhận, thì file cùng slug có thể là trợ lý KHÁC). Khi xác nhận
        được thì chụp lại nhân dạng vào kho nhóm. Không xác nhận được thì dùng ảnh chụp gần nhất của chính mã đó; chưa
        từng chụp (bản ghi cũ) thì dự phòng theo chính mã: tên theo slug lúc vào nhóm, ảnh suy từ mã (`avatar_seed`),
        không bao giờ lấy tên hay ảnh của trợ lý mới cùng slug."""
        slug = reg.get("slug") or m["slug_at_join"]
        info = by_slug.get(slug) if reg.get("status") == "active" else None
        if info:
            ident = {"slug": slug, "name": info.get("name") or slug, "avatar": info.get("avatar")}
            if m.get("identity") != ident:
                self.teams().set_identity(team["team_id"], m["agent_key"], ident)
            return ident
        if m.get("identity"):
            return dict(m["identity"])
        return {"slug": slug, "name": m["slug_at_join"] or slug, "avatar": None, "avatar_seed": m["agent_key"]}

    def member_views(self, team: dict, meta: Optional[list] = None, members: Optional[list] = None,
                     regs: Optional[dict] = None) -> list:
        """Thành viên đang hoạt động của nhóm kèm tên và ảnh đại diện ĐÚNG ảnh trợ lý đang dùng (`avatar` của file trợ lý;
        trợ lý chưa chọn ảnh thì dashboard tự suy từ slug như trang Cộng sự). Nhân dạng giữ theo agent_key (`_identity`)."""
        root = team["brain_id"]
        meta = self.deps.agents_meta(root) if meta is None else meta
        by_slug = {m["slug"]: m for m in (meta or [])}
        rs = self.deps.resonance_store()
        out = []
        # `members`/`regs`: already read by the caller for many teams at once (the Teams list, see teams_list).
        members = self.teams().members(team["team_id"]) if members is None else members
        regs = _regs_of(rs, root, members) if regs is None else regs
        for m in members:
            reg = regs.get(m["agent_key"]) or {}
            ident = self._identity(team, m, reg, by_slug)
            # The model this member's turns run on (owner, 18/11/2026), only while its file is confirmed as this member.
            info = (by_slug.get(ident.get("slug")) or {}) if reg.get("status") == "active" else {}
            model = {"model": str(info.get("model") or ""), "label": str(info.get("model_label") or ""),
                     "main": bool(info.get("model_main"))} if info.get("model_label") else None
            out.append(dict(ident, agent_key=m["agent_key"], model=model,
                            title=str((by_slug.get(ident.get("slug")) or {}).get("title") or "")
                            if reg.get("status") == "active" else "",
                            role=m["role"], status=m["status"], agent_status=reg.get("status") or "",
                            resonance_enabled=bool(reg.get("enabled")), joined_at=m["joined_at"],
                            managed=bool(m.get("managed_by_team"))))
        return out

    def authors(self, team: dict, meta: Optional[list] = None) -> dict:
        """Sổ tác giả {agent_key: {slug, name, avatar}} của MỌI trợ lý từng ở nhóm, kể cả đã rời: tin cũ giữ đúng tên và
        ảnh của người viết (review b93c46bd #2), theo agent_key chứ không theo slug (review 4f6268bd #1). Ảnh nhóm và gợi ý
        @ không dùng sổ này, chỉ dùng thành viên đang hoạt động."""
        root = team["brain_id"]
        meta = self.deps.agents_meta(root) if meta is None else meta
        by_slug = {m["slug"]: m for m in (meta or [])}
        rs = self.deps.resonance_store()
        members = self.teams().members(team["team_id"], include_removed=True)
        regs = _regs_of(rs, root, members)
        return {m["agent_key"]: self._identity(team, m, regs.get(m["agent_key"]) or {}, by_slug) for m in members}

    def faces(self, team: dict, meta: list, members: Optional[list] = None, regs: Optional[dict] = None) -> dict:
        """Ảnh nhóm ở danh sách: tối đa 4 gương mặt thành viên đang hoạt động (trưởng nhóm trước) và tổng số người."""
        active = [m for m in self.member_views(team, meta, members, regs) if m["status"] == "active"]
        active.sort(key=lambda m: (m["agent_key"] != team.get("leader_key"), m["joined_at"]))
        ai = [{"slug": m["slug"], "name": m["name"], "avatar": m["avatar"]} for m in active[:4]]
        return self.with_people(team, identity.OWNER_ID, ai, len(active))

    def with_people(self, team: dict, viewer: str, ai: list, n_ai: int, book: Optional[team_people.Book] = None) -> dict:
        """The team's picture with its people in it (2026-12-31): people first, then AI coworkers, and how many of each.
        A team with nobody but the owner looks as it always did."""
        people, n = self.people_faces(team, viewer, book) if self.people_on() or viewer != identity.OWNER_ID else ([], 0)
        return {"faces": (people + ai)[:4], "member_count": n + n_ai, "people_count": n + 1 if n else 0, "ai_count": n_ai}

    def counts(self, team_id: str) -> dict:
        q = self.deps.task_store().team_queue(team_id)
        return {"running": len(q["running"]), "waiting": len(q["waiting"]), "blocked": len(q["blocked"])}

    def last_message(self, team: dict) -> Optional[dict]:
        """Tin cuối của nhóm cho dòng xem trước ở danh sách (T5): loại người gửi, tên, 120 ký tự đầu, giờ."""
        page = self.deps.session_store().get_team_messages_page(team["session_id"], limit=1)
        msgs = page.get("messages") or []
        if not msgs:
            return None
        m = msgs[-1]
        if m.get("author_kind") == "member":
            m = self.owner_message(team, m)
            return self.preview(m, m.get("author_name") or "")
        author = self.runner()._name(team, m["author_ref"]) if m.get("author_kind") == "agent" and m.get("author_ref") else ""
        return {"author_kind": m.get("author_kind") or "", "author": author,
                "text": " ".join(str(m.get("content") or "").split())[:120], "ts": m.get("ts") or 0}

    @staticmethod
    def preview(m: dict, author: str) -> dict:
        """The line under a team's name for a dressed message: who, and what they said, sent or did."""
        kind, text = m.get("author_kind") or "", " ".join(str(m.get("content") or "").split())
        if m.get("event"):
            kind, author = "system", ""
        elif m.get("gone"):
            text = localefmt.chu("Tin đã gỡ", "Message taken down")
        elif m.get("agent"):
            kind, author = "agent", str(m["agent"].get("name") or "")
        if not text:
            files = [str(f.get("name") or "") for f in (m.get("meta") or {}).get("files") or []]
            text = ", ".join(files)
        return {"author_kind": kind, "author": author, "text": text[:120], "ts": m.get("ts") or 0,
                **({"mine": True} if m.get("mine") else {})}

    def unread(self, team: dict) -> dict:
        """0.197.0: messages from assistants and the system since the owner last read the team (`n`, at most 99), and how
        many of them call the owner (`at`), for the badge and the @ mark on the team list."""
        return self.deps.session_store().team_unread(team["session_id"], team.get("read_at") or 0)

    def unread_teams(self, brain: str) -> int:
        """How many teams of the brain have messages the owner has not read (owner, 2026-11-19): the red dot on the
        Team entry of the rail. 0 for a brain that is not there, and before any team exists (no store is opened)."""
        root = self.deps.brain_key(brain or "")
        if not root or not Path(root).is_dir() or not self.exists():
            return 0
        return sum(1 for t in self.teams().list_teams(root, limit=200, company=team_links.active()) if (self.unread(t) or {}).get("n"))

    def view(self, team: dict) -> dict:
        q = self.deps.task_store().team_queue(team["team_id"])
        meta = self.deps.agents_meta(team["brain_id"]) or []
        return dict(page_row(team), members=self.member_views(team, meta), authors=self.authors(team, meta),
                    creator=self.creator(team),
                    counts={"running": len(q["running"]), "waiting": len(q["waiting"]), "blocked": len(q["blocked"])},
                    running=[{"id": t["id"], "title": t["title"]} for t in q["running"]],
                    busy=self.runner().busy_view(team["team_id"]),
                    authority=self.runner().authority_view(team["team_id"]),
                    usage=self.runner().usage(team["team_id"]),
                    quality_policy=self.runner().quality.policy(team["team_id"]),
                    acceptance_template=self.runner().quality.template(team["team_id"]),
                    mandate=self.mandate_summary(team["team_id"]),
                    # 2026-12-31: the people of the team, only on an install that has a pack keeping them.
                    **({"people_on": True, "people": self.people_view(team["team_id"])} if self.people_on() else {}))

    def mandate_summary(self, team_id: str) -> Optional[dict]:
        """0.208.0: the team's mandate for the Team tab (None = no mandate), with each source's last state."""
        import team_mandate
        st = self.mandates()
        m = st.get(team_id)
        if not m:
            return None
        return dict(m, sources_state=team_mandate.sources_view(st, m), observing=self.deps.mandate_deps is not None)

    def creator(self, team: dict) -> dict:
        """Người tạo, quản lý nhóm (0.142.0): người thật, không phải trợ lý. Javis có một tài khoản chủ máy nên mọi nhóm,
        kể cả nhóm tạo trước 0.142.0, thuộc chủ đó; tên lấy từ cấu hình đăng nhập của server, không từ client."""
        name = ""
        if self.deps.owner_name is not None:
            try:
                name = str(self.deps.owner_name() or "")[:80]
            except Exception:  # noqa: BLE001
                name = ""
        return {"kind": str(team.get("created_by") or "owner"), "you": True, "name": name}

    def register_agent(self, root: str, slug: str) -> dict:
        return self.deps.resonance_store().agent_register(RS.Principal("owner", "owner", root), slug)

    # ───────────── nền ─────────────

    def prime(self) -> None:
        """Lúc khởi động: chỉ khi kho nhóm ĐÃ có từ trước mới cần phục hồi. Cài mới (chưa có kho) thì không có gì để phục
        hồi; nếu để phục hồi chạy lúc kho vừa được tạo, nó sẽ chặn nhầm việc đang chạy và hoàn nhầm lượt đang giữ chỗ."""
        self._recovered = not self.exists()
        self._last_remind = 0.0
        self._last_reconcile = 0.0

    async def tick(self) -> None:
        """Một vòng: phục hồi (một lần, nếu cần), nhận việc đầu hàng, mỗi giờ nhắc việc chặn quá 24 giờ."""
        if not hasattr(self, "_recovered"):
            self.prime()
        if not self.exists():
            await self._judge_tick_without_teams()
            return
        r = self.runner()
        if not self._recovered:
            self._recovered = True
            await r._io(r.archive_orphans)
            rep = await r._io(r.recover)
            if rep["resumed"]:
                self._spawn(r.resume_jobs(rep["resumed"]))
            if rep.get("replies"):
                self._spawn(r.retry_cut_replies(rep["replies"]))
            for tid in rep.get("rechecks") or []:
                self._spawn(r.recheck(tid))
        # 0.207.0: approval requests past their deadline close before dispatch, so their jobs stay stopped with the reason.
        await r._io(r.expire_approvals)
        # 0.208.0: department mandates observe their granted sources when due (code only, no model).
        # In the background with no overlap (review 0.208.0): a slow check command must not hold up team dispatch.
        me = self.mandate_engine()
        t_now = asyncio.get_running_loop().time()
        busy_at = getattr(self, "_mandate_busy_at", 0.0)
        if me is not None and (not getattr(self, "_mandate_busy", False) or t_now - busy_at > 900):
            self._mandate_busy, self._mandate_busy_at = True, t_now

            async def _observe():
                try:
                    if await r._io(me.tick):
                        self.kick()
                except Exception as ex:  # noqa: BLE001 - one broken source must not stop the team loop
                    print(f"[team mandate] {type(ex).__name__}: {ex}", file=sys.stderr)
                finally:
                    self._mandate_busy = False
            self._spawn(_observe())
        # 0.436.0: jobs blocked by a temporary error whose retry time has come go back to the queue before dispatch.
        try:
            await r._io(r.retry_due)
        except Exception as ex:  # noqa: BLE001 - one broken retry must not stop the team loop
            print(f"[team retry] {type(ex).__name__}: {ex}", file=sys.stderr)
        await r.dispatch_once(wait=False)
        # T3 phần J: lần chờ của bộ phán xử quá 30 phút thì hết hạn (nhóm và chat riêng), xử lý nền.
        await r._io(r.judge_tick)
        now = asyncio.get_running_loop().time()
        if r.ceiling is not None and now - getattr(self, "_last_reconcile", 0.0) >= RECONCILE_EVERY_S:
            self._last_reconcile = now
            await r._io(r.reconcile_ceiling)
        if now - self._last_remind >= REMIND_EVERY_S:
            self._last_remind = now
            await r._io(r.remind_blocked)
        await self.core_reports()

    async def core_reports(self) -> int:
        """0.357.0 (issue #826): jobs Javis Core gave a team report back to the chat that asked, once per state worth
        reporting (done, cancelled, stopped for the owner). A failed send is retried next tick; the inbox copy dedupes."""
        if self.deps.report is None:
            return 0
        import team_dispatch
        sent = 0
        for it in await self.io(team_dispatch.due_reports, self):
            try:
                res = self.deps.report(it["report_to"], it["text"], kind="report", label=localefmt.chu("Team", "Team"),
                                       source="team", ngan=it["short"], brain=it["brain"], dedup=it["dedup"])
                if asyncio.iscoroutine(res):
                    res = await res
            except Exception as ex:  # noqa: BLE001 - one bad channel never stops the team loop
                print(f"[team core report] {type(ex).__name__}: {ex}", file=sys.stderr)
                continue
            if isinstance(res, tuple) and res and not res[0]:
                continue
            await self.io(self.deps.task_store().team_core_said, it["task_id"], it["key"], it["closed"])
            sent += 1
        return sent

    async def _judge_tick_without_teams(self) -> None:
        """Chưa có kho nhóm (chỉ dùng chat riêng): vẫn cho lần chờ của tin chủ động ở chat riêng hết hạn đúng giờ."""
        if self.deps.judge is None:
            return
        judge = self.deps.judge()
        if judge is None:
            return
        items = await asyncio.to_thread(judge.tick)
        if items:
            self._spawn(judge.process_released(items))

    async def loop(self) -> None:
        """Vòng điều phối mỗi 5 giây (spec 8.3)."""
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as ex:  # noqa: BLE001
                print(f"[team loop] {type(ex).__name__}: {ex}", file=sys.stderr)
            await asyncio.sleep(LOOP_EVERY_S)


class OpError(Exception):
    """Lỗi của một thao tác nhóm, có mã HTTP và câu hai thứ tiếng (route trả JSON, công cụ `javis_team` trả chữ)."""

    def __init__(self, code: int, vi: str, en: str, **extra):
        super().__init__(vi)
        self.code, self.vi, self.en, self.extra = code, vi, en, extra


def mention_ref(team: dict, message_id: int, uid: str) -> str:
    """The key the notice of a mention is filed under, so it goes when the message is taken down."""
    return f"team-mention:{team['team_id']}:{int(message_id)}:{uid}"


def page_row(team: dict) -> dict:
    """A team as a page gets it: without what only the turns read, and "everywhere" only while that means something."""
    return dict({k: v for k, v in team.items() if k not in ("ai_name", "ai_about")}, everywhere=company_team(team))


def company_team(team: Optional[dict]) -> bool:
    """The team of the whole company, while the pack that keeps it is on. Without the pack it is a team like any other."""
    return bool((team or {}).get("everywhere")) and team.get("kept_by") == team_links.holder() and team_links.active()


class TeamOps:
    """Thao tác quản lý nhóm dùng chung cho route `/teams/*` và công cụ `javis_team` (0.173.0): một chỗ duy nhất giữ luật
    (kiểm trợ lý có thật, khoá `accept_lock`, huỷ việc khi lưu trữ, chạy lại khi mở lại), nên trang web và Javis trong chat
    làm y như nhau. Mọi hàm chạy ở luồng phụ (route qua `api.io`, công cụ qua `asyncio.to_thread`). Lỗi: `OpError` hay
    `TeamError` của kho."""

    def __init__(self, api: "TeamApi"):
        self.api = api
        self.deps = api.deps

    # ───────────── tra cứu ─────────────

    def root(self, brain: str) -> str:
        root = self.deps.brain_key(brain or "")
        if not root or not Path(root).is_dir():
            raise OpError(404, "Không tìm thấy brain", "Brain not found")
        return root

    def team(self, root: str, team_id: str) -> dict:
        team = self.api.teams().get(team_id) if self.api.exists() else None
        if not team_store.in_brain(team, root):
            raise OpError(404, "Không có nhóm này", "Team not found")
        return team

    def slugs(self, root: str) -> set:
        return {m["slug"] for m in (self.deps.agents_meta(root) or [])}

    def member_key(self, team: dict, who: str) -> str:
        """`who` là agent_key hay slug của một thành viên (đang hoạt động hay đã rời) của nhóm."""
        who = str(who or "").strip()
        for m in self.api.teams().members(team["team_id"], include_removed=True):
            if who in (m["agent_key"], m.get("slug_at_join")):
                return m["agent_key"]
        reg = self.deps.resonance_store().agent(team["brain_id"], who) if who else None
        if reg:
            return reg["agent_key"]
        raise OpError(404, f"Không có thành viên: {who}", f"No such member: {who}")

    # ───────────── thao tác ─────────────

    def create(self, brain: str, root: str, name: str, members: list, leader: str = "", description: str = "",
               client_req_id: str = "", by: str = identity.OWNER_ID) -> dict:
        """Tạo nhóm. Trả {"team": dòng nhóm, "duplicate": bool}. `by`: who made it, the owner or an account that runs the
        brain (its caller checked that)."""
        name = str(name or "").strip()
        members = [str(s) for s in (members or []) if str(s or "").strip()]
        leader = str(leader or "").strip()
        if not name:
            raise OpError(400, "Thiếu tên nhóm", "Team name is required")
        if leader and leader not in members:
            members.append(leader)
        # Nhóm cần ít nhất một trợ lý (0.142.0): người tạo là người thật, không tính là thành viên AI. 2026-12-31: with
        # people on this install a team may be people only.
        if not members and not self.api.people_on():
            raise OpError(400, "Chọn ít nhất một trợ lý", "Pick at least one assistant")
        have = self.slugs(root)
        missing = [s for s in members if s not in have]
        if missing:
            raise OpError(400, f"Không có trợ lý: {', '.join(missing)}", f"No such assistant: {', '.join(missing)}")
        teams = self.api.teams()
        # Bấm Tạo hai lần hay mạng chậm gửi lại cùng mã: trả nhóm đã tạo, không tạo phiên hay nhóm thứ hai.
        req = str(client_req_id or "").strip()[:80]
        old = teams.find_by_request(root, req) if req else None
        if old is not None:
            return {"team": old, "duplicate": True}
        keys = {slug: self.api.register_agent(root, slug)["agent_key"] for slug in dict.fromkeys(members)}
        tid = team_store.new_team_id()
        # The title of a chat is read by Javis's own turns: only the owner's words (team_store.ai_words).
        sid = self.deps.session_store().create_session(brain=brain, channel=f"team:{tid}",
                                                       title=name[:120] if by == identity.OWNER_ID else "Team")
        # Người tạo: luôn là chủ máy đã qua cổng đăng nhập của server (Javis có một tài khoản), không đọc từ client.
        try:
            team = teams.create_team(root, name, str(description or ""), sid, team_id=tid,
                                     members=[(keys[s], s) for s in keys], leader_key=keys[leader] if leader else None,
                                     client_req_id=req or None, by=by)
        except Exception:
            # Không tạo được nhóm (kho bận quá lâu...): phiên vừa mở không gắn nhóm nào thì bỏ, không để mồ côi.
            self._drop_session(sid)
            raise
        if team["team_id"] != tid:
            # Hai yêu cầu cùng mã chạy song song: yêu cầu kia thắng, phiên vừa mở không gắn nhóm nào thì bỏ.
            self._drop_session(sid)
            return {"team": team, "duplicate": True}
        # 2026-11-12 (owner, after a customer: "tốn token xíu cũng ok, mục tiêu đã ghép team là phải giải quyết được
        # việc"): a NEW team has no cap on the replies and steps of one job, so a job runs to its end instead of
        # stopping at 12 replies or 8 steps to wait for "Cho thêm lượt". The daily cap of the team, the stop at two
        # identical results and the engine limits still hold. Teams made before keep what they had; the owner sets
        # a number again under Advanced.
        try:
            team = teams.set_caps(tid, {k: None for k in NEW_TEAM_UNCAPPED}, by="host")
        except Exception as ex:  # noqa: BLE001 - the team exists; it only keeps the default caps
            print(f"[team] new team {tid}: per-job caps kept at their defaults ({type(ex).__name__}: {ex})", file=sys.stderr)
        team_links.changed(tid, "made", by)
        return {"team": team, "duplicate": False}

    # ───────────── teams a pack keeps (2026-12-31, team_links.py) ─────────────

    def ensure_kept(self, slug: str, key: str, name: str, brain: str, everywhere: bool) -> dict:
        """The team the pack `slug` knows by `key`, made when it is not there (no AI coworker, no leader)."""
        if not slug or not re.match(r"^[A-Za-z0-9._:-]{1,80}$", str(key or "")):
            raise ValueError("a kept team needs a plain key")
        teams = self.api.teams()
        old = teams.kept(slug, key)
        if old is not None:
            if old["everywhere"] != bool(everywhere):
                old = teams.keep(old["team_id"], slug, key, everywhere)
            if everywhere and old["status"] == "archived":       # put away while the pack was off; everyone is in it again
                old = teams.update(old["team_id"], by="host", status="active")
            return old
        where = "brain"
        if brain and self.deps.brain_of_name is not None:
            where = str(self.deps.brain_of_name(brain) or "") or "brain"
        root = self.root(where)
        tid = team_store.new_team_id()
        sid = self.deps.session_store().create_session(brain=where, channel=f"team:{tid}", title="Team")
        try:
            team = teams.create_team(root, name, "", sid, team_id=tid, words_by=f"pack:{slug}")
            team = teams.keep(team["team_id"], slug, key, everywhere)
        except Exception:
            # Another load of the pack made the same one a moment ago: that one stays, this half is taken away.
            self._drop_session(sid)
            with contextlib.suppress(Exception):
                teams.update(tid, status="archived")
                teams.delete_team(tid)
            got = teams.kept(slug, key)
            if got is None:
                raise
            return got
        self.api.runner()._state(tid)
        return team

    def set_people(self, team_id: str, people: dict, told: dict, by: str) -> dict:
        """Mirror who is in a team as its pack keeps it, tell the chat about the changes named in `told`, and have every
        open page read the team again, those of the people who just left included."""
        teams = self.api.teams()
        team = teams.get(team_id)
        if not team:
            raise OpError(404, "Không có nhóm này", "Team not found")
        clean = {uid: at for uid, at in people.items() if team_people.is_person(uid)}
        added, removed = teams.set_people(team_id, clean, by=by)
        runner = self.api.runner()
        for uid, what in told.items():
            what = what if isinstance(what, dict) else {}
            if what.get("event") in team_people.EVENTS:
                runner.post_event(team, team_people.event_meta(what["event"], uid, team_people.display_name(uid),
                                                               str(what.get("by") or ""), str(what.get("by_name") or "")))
        if added or removed or told:
            runner._state(team_id)
            for uid in removed:
                self.api.send_to_person(uid, {"type": "team_state", "team_id": team_id, "gone": True})
        return {"added": added, "removed": removed}

    def bring(self, team_id: str, slug: str, messages: list, marks: dict, muted: list) -> dict:
        """Move an older chat into a team (team_links.Teams.bring). A second run finds each message by its id and adds
        nothing twice, so a move cut short goes on where it stopped."""
        teams, store = self.api.teams(), self.deps.session_store()
        team = teams.get(team_id)
        if not team:
            raise OpError(404, "Không có nhóm này", "Team not found")
        sid, out, ids = team["session_id"], {"moved": 0, "files": 0, "lost": []}, {}
        for m in messages:
            old_id = str(m.get("id") or "")
            if not old_id:
                raise ValueError("a moved message needs an id")
            cmid = f"moved:{slug}:{old_id}"
            here = store.message_by_client_id(sid, cmid)
            if here is not None:
                ids[old_id] = (int(here["id"]), float(here["ts"]))
                # Cut short between the message and its files: they were copied, and wait for it.
                self.api.files().carry([f.get("id") for f in (here.get("meta") or {}).get("files") or []
                                        if isinstance(f, dict) and f.get("id")], team_id, int(here["id"]))
                continue
            author, ts = str(m.get("author") or ""), float(m.get("ts") or 0) or time.time()
            was = team_people._one_line(m.get("name")) if not team_people.is_person(author) else ""
            files = []
            try:
                for f in list(m.get("files") or [])[:team_files.PER_MESSAGE]:
                    got = self.api.files().move_in(Path(str(f.get("path") or "")), team_id, author, f.get("name"), ts)
                    files.append(got or {"name": str(f.get("name") or ""), "image": False})
            except Exception:
                self.api.files().drop_moving(team_id)       # tried again from this message: no copy waits for that
                raise
            out["lost"] += [f["name"] for f in files if not f.get("id")]
            meta: dict = {}
            kind, role, ref, text = "member", "member", author, str(m.get("text") or "")
            if isinstance(m.get("event"), dict):
                ev = m["event"]
                meta = team_people.event_meta(ev.get("event"), ev.get("who"), ev.get("who_name"), ev.get("by"),
                                              ev.get("by_name"), ev.get("name"))
                ref, text = identity.clean_user_id(ev.get("who")) or "system", ""
                ref = "system" if ref == identity.OWNER_ID else ref
            elif isinstance(m.get("gone"), dict):
                meta = {"gone": ts, "gone_by": str(m["gone"].get("by") or ""), "gone_name": str(m["gone"].get("name") or "")}
                text = ""
            else:
                named = [str(u) for u in m.get("people") or []]
                if named:
                    meta["people"] = named[:team_people.PEOPLE_MAX]
                if files:
                    meta["files"] = team_people.clean_files(files)
            if was and not meta.get("event") and author != identity.OWNER_ID:
                meta["was"] = was           # the account is gone; its name stays with what it wrote
            if ref == identity.OWNER_ID:
                kind, role, ref = "owner", "user", ""
            elif not identity.clean_user_id(ref):
                ref = "system"
            mid, created = store.append_team_message(sid, role, text, author_kind=kind, author_ref=ref, client_msg_id=cmid,
                                                     meta=meta or None, ts=ts)
            ids[old_id] = (mid, ts)
            if created:
                self.api.files().carry([f["id"] for f in files if f.get("id")], team_id, mid)
                out["moved"] += 1
                out["files"] += sum(1 for f in files if f.get("id"))
        self.api.files().drop_moving(team_id)
        for uid, old_id in marks.items():
            at = ids.get(str(old_id))
            if at and uid == identity.OWNER_ID:
                teams.set_owner_read(team_id, at[1])
            elif at:
                teams.set_person_read(team_id, uid, at[0])
        for uid in muted:
            teams.set_muted(team_id, True, by=slug) if uid == identity.OWNER_ID else teams.set_person_muted(team_id, uid, True)
        self.api.runner()._state(team_id)
        return out

    def take_down(self, team: dict, message_id: int, by: str, may_others: bool) -> dict:
        """Take a person's message down for good: its words and files. One's own, or anyone's with the right to."""
        store = self.deps.session_store()
        msg = store.team_message(team["session_id"], int(message_id))
        meta = (msg or {}).get("meta") or {}
        if not msg or meta.get("event") or msg.get("author_kind") not in ("member", "owner"):
            raise OpError(404, "Không tìm thấy tin này", "Message not found")
        if msg["author_kind"] == "owner":
            # The owner's own words. One that a coworker answered or that became a job stays: their work stands on it.
            if by != identity.OWNER_ID:
                raise OpError(403, "Bạn không gỡ được tin này", "You cannot take this message down")
            if meta.get("as_job") or meta.get("path") or self.api.teams().replies_of(team["team_id"], int(message_id)):
                raise OpError(409, "Tin này đã giao cho cộng sự nên không gỡ được",
                              "This message was given to a coworker and cannot be taken down")
        elif msg.get("author_ref") != by and not may_others:
            raise OpError(403, "Bạn không gỡ được tin này", "You cannot take this message down")
        name = self.api.owner_label() if by == identity.OWNER_ID else team_people.display_name(by)
        if not store.take_down_team_message(team["session_id"], int(message_id), by, name):
            return store.team_message(team["session_id"], int(message_id))
        self.api.files().drop_message(team["team_id"], int(message_id))
        named = [str(u) for u in meta.get("people") or []]
        if named and self.deps.notice_forget is not None:       # the notice quotes the message
            self.deps.notice_forget([mention_ref(team, message_id, u) for u in named])
        msg = store.team_message(team["session_id"], int(message_id))
        self.api.runner()._publish({"type": "team_message", "team_id": team["team_id"], "message": msg})
        return msg

    @staticmethod
    def _company_team(team: dict) -> bool:
        return company_team(team)

    def update(self, root: str, team_id: str, by: str = identity.OWNER_ID, **fields) -> dict:
        """Đổi tên, mô tả, ảnh nhóm, trạng thái (`active`/`paused`/`archived`). Lưu trữ huỷ việc đang chờ hay bị chặn;
        mở lại thì chạy tiếp. Trả dòng nhóm sau khi đổi."""
        team = self.team(root, team_id)
        fields = {k: v for k, v in fields.items() if k in ("name", "description", "status", "avatar_image", "tags")
                  and v is not None}
        if not fields:
            return team
        if fields.get("status") in ("archived", "paused") and self._company_team(team):
            raise OpError(409, "Team này luôn có mọi người nên không lưu trữ hay tạm dừng được",
                          "This team always has everyone in it, so it cannot be archived or paused")
        mine = by == identity.OWNER_ID
        if not mine and "status" in fields and fields["status"] != team["status"] \
                and "paused" in (fields["status"], team["status"]):
            # A pause holds the owner's coworkers back; it is the owner's to set and to lift.
            raise OpError(403, "Chỉ chủ máy tạm dừng hoặc cho team chạy lại được",
                          "Only the owner pauses a team or lets it run again")
        runner = self.api.runner()
        with runner.accept_lock:
            updated = self.api.teams().update(team_id, by=by, **fields)
        if "name" in fields and str(fields["name"]).strip() != team["name"]:
            team_links.changed(team_id, "renamed", by)
        if fields.get("status") in ("archived", "active") and fields["status"] != team["status"]:
            team_links.changed(team_id, "archived" if fields["status"] == "archived" else "opened", by)
        if fields.get("status") == "archived":
            q = self.deps.task_store().team_queue(team_id)
            for t in q["waiting"] + q["blocked"]:
                runner.cancel_job(t["id"], "nhóm đã lưu trữ")
            runner.cancel_idle_running(team_id, "nhóm đã lưu trữ")
        elif fields.get("status") == "active" and team["status"] != "active" and mine:
            # Opened again by someone else it is a chat again; the owner's coworkers go on when the owner says so.
            runner._on_loop(lambda: self.api._spawn(runner.resume_team(team_id)))
            self.api.kick()
        runner._state(team_id)
        return updated

    def add_member(self, root: str, team_id: str, slug: str) -> dict:
        self.team(root, team_id)
        slug = str(slug or "").strip()
        if slug not in self.slugs(root):
            raise OpError(400, f"Không có trợ lý: {slug}", f"No such assistant: {slug}")
        reg = self.api.register_agent(root, slug)
        self.api.teams().add_member(team_id, reg["agent_key"], slug)
        self.api.runner()._state(team_id)
        return self.api.teams().get(team_id)

    def remove_member(self, root: str, team_id: str, agent_key: str) -> dict:
        self.team(root, team_id)
        with self.api.runner().accept_lock:
            removed = self.api.teams().remove_member(team_id, agent_key)
        if not removed:
            raise OpError(404, "Không phải thành viên đang hoạt động", "Not an active member")
        self.api.runner()._state(team_id)
        return self.api.teams().get(team_id)

    def set_leader(self, root: str, team_id: str, agent_key: Optional[str], by: str = identity.OWNER_ID) -> dict:
        self.team(root, team_id)
        with self.api.runner().accept_lock:
            updated = self.api.teams().set_leader(team_id, str(agent_key) if agent_key else None, by=by)
        if updated["leader_key"] and by == identity.OWNER_ID:       # jobs that waited for a leader run on the owner's word
            self.api.runner().resume_no_leader(team_id)
            self.api.kick()
        self.api.runner()._state(team_id)
        return updated

    def delete(self, root: str, team_id: str, by: str = identity.OWNER_ID) -> dict:
        """Xoá hẳn một nhóm ĐÃ LƯU TRỮ (0.173.0): dòng của nhóm trong kho nhóm và phiên chat của nhóm. Trả dòng đã xoá."""
        team = self.team(root, team_id)
        if self._company_team(team):
            raise OpError(409, "Team này luôn có mọi người nên không xoá được",
                          "This team always has everyone in it, so it cannot be deleted")
        people = [p["user_id"] for p in self.api.teams().people(team_id)]
        with self.api.runner().accept_lock:
            self.api.teams().may_delete(team_id)          # refused here: nothing of the team has ended yet
        if team["status"] == "archived":
            # What its people had from the team ends first (team_links.deleting): a team that is gone must give nothing.
            try:
                team_links.deleting(team_id, by)
            except team_links.Refused as ex:
                raise OpError(ex.status, ex.text, ex.text) from ex
        with self.api.runner().accept_lock:
            gone = self.api.teams().delete_team(team_id)
        self._drop_session(gone["session_id"])
        self.api.files().purge(team_id)
        self.api.runner()._publish({"type": "team_state", "team_id": team_id, "deleted": True})
        for uid in people:
            self.api.send_to_person(uid, {"type": "team_state", "team_id": team_id, "gone": True, "deleted": True})
        return gone

    def _drop_session(self, sid: str) -> None:
        try:
            self.deps.session_store().delete(sid)
        except Exception:  # noqa: BLE001
            pass
        # 0.449.0: the team chat's GitHub worktrees go with it, except one still holding unsaved or unpushed work.
        try:
            import github_repos
            import github_store
            github_repos.forget_session(sid)
            github_store.store().delete_session(sid)
        except Exception:  # noqa: BLE001 - cleanup is best effort
            pass


_CURRENT: list = [None]


def current() -> Optional[TeamOps]:
    """`TeamOps` của tiến trình (đặt trong `register`), cho plugin `javis_team` gọi mà không import main. None khi chưa
    đăng ký (test không dựng host)."""
    return _CURRENT[0]



async def _described_then(api: "TeamApi", team: dict, pics: list, caption: str, then: Any) -> None:
    """Describe the pictures of a team message, then run what comes after it (`then()`, its member turns). A failed or slow
    description never stops the turns: they run anyway and the documents block says the picture could not be read."""
    try:
        await asyncio.wait_for(api.deps.describe(team, pics, caption), DESCRIBE_TIMEOUT_S)
    except Exception as ex:  # noqa: BLE001 - timeouts and engine errors alike
        print(f"[team] không tả được ảnh: {type(ex).__name__}: {str(ex)[:200]}", file=sys.stderr)
    if then is not None:
        await then()

def register(app, deps: TeamApiDeps) -> TeamApi:
    """Đăng ký route `/teams/*`. Gọi SAU route cuối của main.py để bảng route cũ giữ nguyên thứ tự."""
    api = TeamApi(deps)
    ops = TeamOps(api)
    api.ops = ops
    _CURRENT[0] = ops

    def _op_err(ex: Exception) -> JSONResponse:
        if isinstance(ex, OpError):
            return _err(ex.code, ex.vi, ex.en, **ex.extra)
        return _team_err(ex)

    @app.on_event("startup")
    async def _team_loop_start():
        api._loop, api._loop_thread = asyncio.get_running_loop(), threading.get_ident()
        api.prime()
        api._loop_task = asyncio.create_task(api.loop())

    def _root(brain: str) -> Optional[str]:
        root = deps.brain_key(brain or "")
        return root if root and Path(root).is_dir() else None

    def _team(team_id: str, brain: str):
        root = _root(brain)
        if root is None:
            return None, _err(404, "Không tìm thấy brain", "Brain not found")
        if not api.exists():
            return None, _err(404, "Không có nhóm này", "Team not found")
        team = api.teams().get(team_id)
        if not team_store.in_brain(team, root):
            return None, _err(404, "Không có nhóm này", "Team not found")
        return team, None

    def _own_task(team_id: str, task_id: str) -> Optional[dict]:
        t = deps.task_store().get_task(task_id)
        return t if t and t.get("lane") == "team" and t.get("team_id") == team_id else None

    # Review T1, R5: thân của MỌI route (kể cả bước tìm nhóm, đọc kho phiên, kho việc, kho nhóm, file agent) chạy ở luồng
    # phụ qua `api.io`, event loop chỉ đọc body của request. Gói WS và việc nền do thân route tạo được bộ chạy xếp về
    # loop (call_soon_threadsafe). Thao tác làm đầu ra nhóm hết hợp lệ (bỏ thành viên, đổi trưởng nhóm, sửa yêu cầu,
    # lưu trữ) giữ `accept_lock` của bộ chạy (R3).

    @app.get("/teams")
    async def teams_list(brain: str = "brain", before: Optional[float] = None, limit: int = 50):
        def _do():
            root = _root(brain)
            if root is None:
                return _err(404, "Không tìm thấy brain", "Brain not found")
            if not api.exists():
                return {"ok": True, "teams": [], "next": None, **({"people_on": True} if api.people_on() else {})}
            meta = deps.agents_meta(root) or []
            teams = api.teams().list_teams(root, limit=limit, before=before, company=team_links.active())
            # 2026-11-09: the members of every listed team, and their registry rows in ONE query, instead of one
            # connection per member (225 for 15 teams, most of the list's time).
            mems = {t["team_id"]: api.teams().members(t["team_id"]) for t in teams}
            regs = _regs_of(deps.resonance_store(), root, [m for ms in mems.values() for m in ms])
            rows = [dict(page_row(t), counts=api.counts(t["team_id"]), last=api.last_message(t), unread=api.unread(t),
                         **api.faces(t, meta, mems[t["team_id"]], regs))
                    for t in teams]
            # Con trỏ trang sau chỉ tính nhóm không ghim (nhóm ghim luôn nằm ở trang đầu).
            plain = [t for t in rows if not t.get("pinned_at")]
            nxt = plain[-1]["updated_at"] if len(plain) >= max(1, min(int(limit), 200)) else None
            return {"ok": True, "teams": rows, "next": nxt, **({"people_on": True} if api.people_on() else {})}
        return await api.io(_do)

    @app.get("/teams/unread")
    async def teams_unread(brain: str = "brain"):
        """How many teams of the brain have messages the owner has not read (owner, 2026-11-19): the red dot on the
        Team entry of the rail, in place of a bell notification for every team answer. The rail itself reads this
        count through GET /rail/summary since 2026-12-13."""
        return await api.io(lambda: {"ok": True, "teams": api.unread_teams(brain)})

    @app.post("/teams")
    async def teams_create(request: Request, brain: str = "brain"):
        body = await _body(request)

        def _do():
            try:
                root = ops.root(brain)
                got = ops.create(brain, root, body.get("name"), list(body.get("members") or []),
                                 body.get("leader_slug") or "", body.get("description") or "",
                                 body.get("client_req_id") or "")
            except (OpError, TeamError) as ex:
                return _op_err(ex)
            out = {"ok": True, "team": api.view(got["team"])}
            if got["duplicate"]:
                out["duplicate"] = True
            elif body.get("attachments") or body.get("links"):
                # 2026-11-12 (owner): documents and links picked in the create box. A resend of the same request finds
                # the team already made (duplicate) and adds nothing twice. A document that cannot be added never
                # undoes the team: the answer says how many were asked and how many went in.
                out["documents"] = _add_documents(got["team"], body.get("attachments"), body.get("links"))
            return out
        return await api.io(_do)

    def _left_out_note(team: dict, n: int) -> tuple:
        """(vi, en) for `n` attached files the team did not keep: the list is full, or the file did not arrive."""
        import sessions as _sessions
        cap = _sessions.SESSION_ASSETS_MAX
        try:
            full = len(deps.session_store().list_session_files(team.get("session_id") or "")) >= cap
        except Exception:  # noqa: BLE001 - the note must never fail the send
            full = False
        if full:
            return (f"{n} file chưa vào được team: team đã đủ {cap} tài liệu. Gỡ bớt tài liệu ở tab Thông tin rồi gửi lại.",
                    f"{n} file(s) did not get into the team: it already holds {cap} documents. Remove some in the Info "
                    "tab, then send again.")
        return (f"{n} file chưa vào được team (file không còn ở chỗ tải lên). Chọn lại file rồi gửi lại.",
                f"{n} file(s) did not get into the team (the upload is no longer there). Pick the file again and resend.")

    def _copies_for_people(team: dict, files: list) -> list:
        """The files the owner sends in a team with people in it, each with a copy those people may open
        (team_files.py): the original stays a document inside the brain, which they may not open."""
        if deps.doc_file is None or not api.people_on() or not api.teams().people(team["team_id"]):
            return files
        out = []
        for f in files:
            path = None
            with contextlib.suppress(Exception):
                path = deps.doc_file(team, f.get("path") or "")
            got = api.files().add_copy(path, team["team_id"], identity.OWNER_ID, f.get("name")) \
                if path is not None and Path(path).is_file() else None
            out.append(dict(f, id=got["id"], size=got["size"]) if got else f)
        return out

    def _add_files(team: dict, attachments: Any) -> list:
        """Files (uploaded, or already in the brain) become documents of the team; pictures get described."""
        if api.deps.attach is None:
            return []
        files = api.deps.attach(team, [a for a in list(attachments or []) if isinstance(a, dict)])
        pics = [f for f in files if f.get("image")] if api.deps.describe is not None else []
        if pics:
            api.runner()._on_loop(lambda: api._spawn(_described_then(api, team, pics, "", None)))
        return files

    def _add_documents(team: dict, attachments: Any, links: Any) -> dict:
        asked_files = [a for a in list(attachments or []) if isinstance(a, dict)][:CREATE_DOCS_MAX]
        asked_links = [str(u or "").strip() for u in list(links or []) if str(u or "").strip()][:CREATE_DOCS_MAX]
        files = _add_files(team, asked_files) if asked_files else []
        added_links, sid = 0, team.get("session_id") or ""
        for u in dict.fromkeys(asked_links):
            # http and https only, the rule of POST /sessions/{id}/assets/links: nothing else may become a link to click.
            if sid and re.match(r"^https?://", u, re.I) and deps.session_store().add_session_link(sid, u, ""):
                added_links += 1
        return {"files": files, "links": added_links,
                "failed": (len(asked_files) - len(files)) + (len(dict.fromkeys(asked_links)) - added_links)}

    @app.get("/teams/{team_id}")
    async def teams_get(team_id: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            # 0.192.0: who is writing right now, for the "is typing" strip when the chat opens or reconnects.
            if err:
                return err
            # 0.192.0: pinned messages for the pinned strip on top of the chat (the same list member turns follow).
            pinned = [{"id": m["id"], "ts": m["ts"], "author_kind": m["author_kind"], "author_ref": m["author_ref"],
                       "content": str(m.get("content") or "")[:400]}
                      for m in deps.session_store().team_decisions(team["session_id"], PINNED_SHOWN)]
            # No usage block here (2026-11-18): nothing on the page reads it, and adding it up made every open wait.
            return {"ok": True, "team": api.view(team), "typing": api.typing(team_id), "pinned": pinned}
        return await api.io(_do)

    @app.patch("/teams/{team_id}")
    async def teams_patch(team_id: str, request: Request, brain: str = "brain"):
        body = await _body(request)

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            fields = {k: body[k] for k in ("name", "description", "status", "avatar_image", "tags") if k in body}
            # Ảnh nhóm (0.176.0): "" gỡ ảnh (về ảnh ghép từ thành viên); tên ảnh phải có trong kho ảnh đã tải lên.
            if "avatar_image" in fields:
                img = fields["avatar_image"]
                if img is None:
                    fields["avatar_image"] = ""
                elif img != "" and not avatar_upload.hop_le(img):
                    return JSONResponse({"ok": False, "error": localefmt.chu("Ảnh team không hợp lệ, tải lại ảnh.",
                                                                             "Invalid team picture, upload it again.")},
                                        status_code=400)
            try:
                updated = ops.update(team["brain_id"], team_id, **fields)
            except (OpError, TeamError) as ex:
                return _op_err(ex)
            return {"ok": True, "team": api.view(updated)}
        return await api.io(_do)

    @app.delete("/teams/{team_id}")
    async def teams_delete(team_id: str, brain: str = "brain"):
        """Xoá hẳn một nhóm đã lưu trữ (0.173.0). Nhóm chưa lưu trữ: 400 kèm lời nhắc lưu trữ trước."""
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            try:
                gone = ops.delete(team["brain_id"], team_id)
            except (OpError, TeamError) as ex:
                return _op_err(ex)
            return {"ok": True, "deleted": gone["team_id"]}
        return await api.io(_do)

    @app.post("/teams/{team_id}/members")
    async def teams_member_add(team_id: str, request: Request, brain: str = "brain"):
        slug = str((await _body(request)).get("slug") or "").strip()

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            try:
                return {"ok": True, "team": api.view(ops.add_member(team["brain_id"], team_id, slug))}
            except (OpError, TeamError) as ex:
                return _op_err(ex)
        return await api.io(_do)

    @app.delete("/teams/{team_id}/members/{agent_key}")
    async def teams_member_remove(team_id: str, agent_key: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            try:
                return {"ok": True, "team": api.view(ops.remove_member(team["brain_id"], team_id, agent_key))}
            except (OpError, TeamError) as ex:
                return _op_err(ex)
        return await api.io(_do)

    @app.post("/teams/{team_id}/leader")
    async def teams_leader(team_id: str, request: Request, brain: str = "brain"):
        key = (await _body(request)).get("agent_key")

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            try:
                return {"ok": True, "team": api.view(ops.set_leader(team["brain_id"], team_id, key))}
            except (OpError, TeamError) as ex:
                return _op_err(ex)
        return await api.io(_do)

    @app.post("/teams/{team_id}/caps")
    async def teams_caps(team_id: str, request: Request, brain: str = "brain"):
        caps = (await _body(request)).get("caps") or {}

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            try:
                updated = api.teams().set_caps(team_id, caps)
            except TeamError as ex:
                return _team_err(ex)
            return {"ok": True, "team": api.view(updated)}
        return await api.io(_do)

    @app.get("/teams/{team_id}/queue")
    async def teams_queue(team_id: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            out = dict(deps.task_store().team_queue(team_id), ok=True, busy=api.runner().busy_view(team_id))
            # Owner, 16/11/2026: "anh cần biết các agent đang có những nhiệm vụ gì". A job that runs or waits for the
            # owner carries its steps, so the card can list every member under the job.
            for t in out["running"] + out["blocked"]:
                try:
                    t["steps"] = _step_rows(api.teams().steps(t["id"]))
                except Exception:  # noqa: BLE001 - a broken step list never hides the job
                    t["steps"] = []
            out.update(_finished(team))
            return out
        return await api.io(_do)

    def _finished(team: dict) -> dict:
        """0.193.0: finished jobs of the team for the Jobs tab: `finished` (not yet marked Done by the owner, each with a
        short report: result, who did which step) and `archived` (marked Done). Deleted ones are left out.

        16/11/2026: the archive is a light list (title, who, when) of up to ARCHIVE_SHOWN jobs, without result or
        steps; the page reads one job's report from GET /teams/{id}/tasks/{task_id} when the owner opens it."""
        import job_marks
        rows = deps.task_store().team_history(team["team_id"], ARCHIVE_SHOWN)
        results = {}
        jobs = []
        for t in rows:
            results[t["id"]] = str(t.get("result") or "")[:4000]
            jobs.append({"id": f"team:{t['id']}", "task_id": t["id"], "title": t.get("title") or "", "bucket": "done",
                         "status": t.get("status") or "", "cancelled": t.get("status") == "cancelled",
                         "created_at": t.get("created_at"), "updated_at": t.get("updated_at")})
        try:
            kept, archived = job_marks.split(jobs, job_marks.marks(team["brain_id"]), archive_max=ARCHIVE_SHOWN)
        except Exception:  # noqa: BLE001
            kept, archived = jobs, []
        kept = kept[:FINISHED_SHOWN]
        for j in kept:
            j["result"] = results.get(j["task_id"], "")
            try:
                j["steps"] = _step_rows(api.teams().steps(j["task_id"]))
            except Exception:  # noqa: BLE001 - a broken step list never hides the job
                j["steps"] = []
        try:
            who = api.teams().step_agents([j["task_id"] for j in archived])
        except Exception:  # noqa: BLE001
            who = {}
        for j in archived:
            j["agents"] = who.get(j["task_id"], [])
        return {"finished": kept, "archived": archived}

    @app.post("/teams/{team_id}/queue/{task_id}/priority")
    async def teams_priority(team_id: str, task_id: str, request: Request, brain: str = "brain"):
        body = await _body(request)

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if not _own_task(team_id, task_id):
                return _err(404, "Không có việc này trong nhóm", "No such job in this team")
            try:
                q = deps.task_store().team_priority(task_id, bool(body.get("on", True)),
                                                    int(body.get("expected_queue_version") or 0))
            except task_store.QueueConflict as ex:
                return JSONResponse({"ok": False, "code": "queue_changed", "queue": ex.queue,
                                     "error": localefmt.chu("Hàng đợi vừa thay đổi", "The queue just changed")},
                                    status_code=409)
            except task_store.QueueError:
                return _err(409, "Việc này không còn ở hàng chờ", "This job is no longer waiting")
            api.runner()._state(team_id)
            return {"ok": True, "queue": q}
        return await api.io(_do)

    @app.get("/teams/{team_id}/tasks/{task_id}")
    async def teams_task(team_id: str, task_id: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            task = _own_task(team_id, task_id)
            if not task:
                return _err(404, "Không có việc này trong nhóm", "No such job in this team")
            msgs = deps.session_store().team_messages_of_task(team["session_id"], task_id)
            # Khung lọc theo việc dùng danh sách này: thiếu phản hồi thì bấm emoji ở đây sẽ xoá lý do, góp ý (review T2).
            got = api.teams().reactions_for(team["session_id"], [m["id"] for m in msgs])
            agents = api.teams().agent_reactions_for(team["session_id"], [m["id"] for m in msgs])
            for m in msgs:
                m["reaction"] = got.get(int(m["id"]))
                m["agent_reactions"] = api.runner().agent_reactions_view(team, agents.get(int(m["id"])))
            import team_usage
            acceptance = api.runner().acceptance_view(team, task_id)
            return {"ok": True, "task": task, "steps": api.teams().steps(task_id), "messages": msgs,
                    "acceptance": acceptance,
                    "completion_valid": acceptance.get("completion_valid", False) if acceptance else False,
                    "usage": team_usage.task_usage(team_id, task_id)}
        return await api.io(_do)

    @app.post("/teams/{team_id}/tasks/{task_id}/cancel")
    async def teams_task_cancel(team_id: str, task_id: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if not _own_task(team_id, task_id):
                return _err(404, "Không có việc này trong nhóm", "No such job in this team")
            prev = api.runner().cancel_job(task_id, owner_cancel=True)
            if prev is None:
                return _err(409, "Việc đã kết thúc", "The job has already ended")
            api.kick()
            return {"ok": True, "previous": prev}
        return await api.io(_do)

    @app.post("/teams/{team_id}/tasks/{task_id}/amend")
    async def teams_task_amend(team_id: str, task_id: str, request: Request, brain: str = "brain"):
        text = str((await _body(request)).get("text") or "").strip()

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if not _own_task(team_id, task_id):
                return _err(404, "Không có việc này trong nhóm", "No such job in this team")
            if not text:
                return _err(400, "Thiếu nội dung sửa", "The change is empty")
            runner = api.runner()
            with runner.accept_lock:
                shares = runner.result_shares(deps.task_store().get_task(task_id))
                rev = deps.task_store().team_amend(task_id, text)
                if rev is not None:
                    runner.on_job_amended(task_id)
            if rev is None:
                return _err(409, "Việc đã kết thúc", "The job has already ended")
            runner._state(team_id)
            # T3 (6.1): sửa yêu cầu SAU khi đã có kết quả: -0.4 cho người nộp kết quả của bản trước, phân bổ theo 6.5 khi
            # có bản tổng hợp (review T3 P P3).
            runner.pulse_task_event("revise", team_id, list(shares), f"revise:{task_id}:{rev}", shares=shares)
            return {"ok": True, "revision": rev}
        return await api.io(_do)

    @app.post("/teams/{team_id}/tasks/{task_id}/answer")
    async def teams_task_answer(team_id: str, task_id: str, request: Request, brain: str = "brain"):
        """19/11/2026: the owner answers a job stopped on a step (the "Reply" box of a "Waiting for you" card). The
        answer goes to the chat and the stopped step runs again with it."""
        body = await _body(request)
        answer = str(body.get("answer") or "").strip()
        text = str(body.get("text") or "").strip()
        cmid = str(body.get("client_msg_id") or "").strip()[:120]

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if not _own_task(team_id, task_id):
                return _err(404, "Không có việc này trong nhóm", "No such job in this team")
            if not answer:
                return _err(400, "Gõ câu trả lời trước khi gửi", "Type your answer first")
            res = api.runner().answer_blocked(task_id, answer, text=text, client_msg_id=cmid)
            if res is None:
                return _err(409, "Việc này không còn chờ câu trả lời; tải lại để xem trạng thái mới",
                            "This job no longer waits for an answer; reload to see where it stands")
            api.kick()
            api.runner()._state(team_id)
            return {"ok": True, **res}
        return await api.io(_do)

    @app.post("/teams/{team_id}/tasks/{task_id}/unblock")
    async def teams_task_unblock(team_id: str, task_id: str, request: Request, brain: str = "brain"):
        action = str((await _body(request)).get("action") or "resume")

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if not _own_task(team_id, task_id):
                return _err(404, "Không có việc này trong nhóm", "No such job in this team")
            if action not in ("retry", "resume"):
                return _err(400, "Thao tác không hợp lệ", "Invalid action")
            cur = deps.task_store().get_task(task_id) or {}
            if cur.get("block_kind") in api.runner().APPROVAL_BLOCKS:
                return _err(409, "Việc này đang chờ quyết định trên thẻ duyệt; hãy duyệt, sửa yêu cầu hay huỷ việc",
                            "This job waits for a decision on its approval card; decide, edit or cancel the job")
            if not api.runner().unblock(task_id, action):
                return _err(409, "Việc không ở trạng thái bị chặn", "The job is not blocked")
            api.kick()
            api.runner()._state(team_id)
            return {"ok": True}
        return await api.io(_do)

    @app.post("/teams/{team_id}/pin")
    async def teams_pin(team_id: str, request: Request, brain: str = "brain"):
        """Ghim (`on: true`) hay bỏ ghim nhóm lên đầu danh sách."""
        on = bool((await _body(request)).get("on"))

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            api.teams().set_pinned(team_id, on)
            return {"ok": True, "pinned": on}
        return await api.io(_do)

    @app.post("/teams/{team_id}/tasks/{task_id}/extend")
    async def teams_task_extend(team_id: str, task_id: str, brain: str = "brain"):
        """Nút "Cho thêm lượt" (T5): nâng đúng giới hạn việc vừa chạm thêm một nấc rồi cho chạy tiếp."""
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if not _own_task(team_id, task_id):
                return _err(404, "Không có việc này trong nhóm", "No such job in this team")
            out = api.runner().extend_job(task_id)
            if out is None:
                return _err(409, "Việc không bị chặn vì hết lượt", "The job is not blocked by a limit")
            api.kick()
            return dict(out, ok=True)
        return await api.io(_do)

    @app.get("/teams/{team_id}/messages")
    async def teams_messages(team_id: str, brain: str = "brain", before_ts: Optional[float] = None,
                             before_id: Optional[int] = None, limit: int = 30):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            before = (before_ts, before_id) if before_ts is not None and before_id is not None else None
            page = deps.session_store().get_team_messages_page(team["session_id"], limit, before)
            # Phản hồi của chủ (T2) đi kèm từng tin, đọc một lần cho cả trang.
            ids = [m["id"] for m in page["messages"]]
            got = api.teams().reactions_for(team["session_id"], ids)
            agents = api.teams().agent_reactions_for(team["session_id"], ids)
            # Kết cục lượt trả lời (0.142.0) đi kèm tin của chủ nhóm: tải lại trang vẫn thấy chờ, đang trả lời, lỗi.
            replies = api.teams().replies_for(team_id, ids)
            # Tên việc của các tin gắn việc (0.142.0): việc đã xong không còn trong hàng đợi, tải lại trang thì nhãn chỉ
            # còn mã việc. Đọc thẳng bản ghi gốc, chỉ việc thuộc đúng nhóm này.
            titles = {}
            for tid in {m.get("task_id") for m in page["messages"] if m.get("task_id")}:
                tk = deps.task_store().get_task(tid)
                if tk and tk.get("team_id") == team_id:
                    titles[tid] = tk.get("title") or ""
            book = api.book(team)
            page["messages"] = [api.owner_message(team, m, book) for m in page["messages"]]
            for m in page["messages"]:
                if m.get("task_id") in titles:
                    m["task_title"] = titles[m["task_id"]]
                m["reaction"] = got.get(int(m["id"]))
                m["agent_reactions"] = api.runner().agent_reactions_view(team, agents.get(int(m["id"])))
                if replies.get(int(m["id"])):
                    m["replies"] = replies[int(m["id"])]
            return dict(page, ok=True)
        return await api.io(_do)

    @app.post("/teams/{team_id}/messages/{message_id}/reaction")
    async def teams_reaction(team_id: str, message_id: int, request: Request, brain: str = "brain"):
        """Thả cảm xúc, lý do, trục nói/im, góp ý (spec 14; hợp đồng T2 mục 5). Không mở lượt, không gọi model. Gửi lại cùng
        `nonce` trả trạng thái hiện tại (200); `nonce` đã dùng cho tin khác: 409."""
        body = await _body(request)

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            reasons = body.get("reasons")
            if reasons is not None and not isinstance(reasons, list):
                return _err(400, "Lý do phải là danh sách", "Reasons must be a list")
            try:
                state = api.runner().react(team_id, message_id, body.get("value"), reasons=reasons,
                                           comment=str(body.get("comment") or ""), nonce=str(body.get("nonce") or ""),
                                           axis=str(body.get("axis") or ""), seen_sha=body.get("seen_sha") or None)
            except team_store.NonceConflict as ex:
                return _team_err(ex, 409)
            except TeamError as ex:
                return _team_err(ex)
            return {"ok": True, "reaction": state}
        return await api.io(_do)

    @app.post("/teams/{team_id}/messages")
    async def teams_send(team_id: str, request: Request, brain: str = "brain"):
        body = await _body(request)

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if team["status"] == "archived":
                return _err(409, "Nhóm đã lưu trữ, không gửi tin được", "The team is archived")
            runner = api.runner()
            # 0.195.0: the owner works here now; the Teams page opens this team next time, on any device.
            api.teams().mark_owner(team_id)
            text = str(body.get("text") or "").strip()
            files, left_out = [], 0
            people = body.get("people") if isinstance(body.get("people"), list) and api.people_on() else []
            if body.get("attachments") and api.deps.attach is not None:
                # 0.191.0: the files become the team's documents (text ones are read by every member turn); the
                # message keeps their names so everyone in the chat sees what was sent.
                asked = [a for a in list(body.get("attachments") or []) if isinstance(a, dict)]
                files = api.deps.attach(team, asked)
                left_out = max(0, len(asked) - len(files))
                if files:
                    files = _copies_for_people(team, files)
                    text = (text + "\n\n" if text else "") + "📎 " + ", ".join(f["name"] for f in files)
                elif left_out and not text:
                    # Nothing to send at all: say why instead of "the message is empty".
                    return _err(400, _left_out_note(team, left_out)[0], _left_out_note(team, left_out)[1])
            try:
                sub = runner.submit(team_id, text, mentions=list(body.get("mentions") or []),
                                    as_job=bool(body.get("as_job")),
                                    client_msg_id=str(body.get("client_msg_id") or ""), files=files,
                                    mention_all=bool(body.get("mention_all")), people=people,
                                    quote_of=body.get("quote_of"))
            except TeamError as ex:
                return _team_err(ex)
            if sub.get("created"):
                api.files().carry([f["id"] for f in files if f.get("id")], team_id, sub["message_id"])
                if sub.get("people"):
                    api.notify_people(team, identity.OWNER_ID, sub["message_id"], body.get("text") or "", sub["people"])
            if body.get("approval_id"):
                # 18/11/2026: a Reply (Ask) on an approval card: the owner has seen the request, its notice stops ringing.
                runner.approval_answered(team_id, str(body.get("approval_id") or "")[:80])
            pics = [f for f in files if f.get("image")] if api.deps.describe is not None else []
            if sub["replies"] or sub.get("judge"):
                # Lượt trả lời theo @ (như cũ), rồi bộ phán xử cho người không được gọi (T3 phần J), đều chạy nền.
                # 0.192.0: ảnh đính kèm được tả thành chữ TRƯỚC, để lượt của thành viên đọc được ảnh (lượt chỉ chữ).
                if pics:
                    turns = lambda: runner.run_message(sub)  # noqa: E731 - created only once the pictures are described
                    runner._on_loop(lambda: api._spawn(_described_then(api, team, pics, sub["text"], turns)))
                else:
                    runner._on_loop(lambda: api._spawn(runner.run_message(sub)))
            elif pics:
                runner._on_loop(lambda: api._spawn(_described_then(api, team, pics, sub["text"], None)))
            if sub.get("task_id") and sub["created"]:
                api.kick()
            out = dict(sub, ok=True)
            if left_out:
                # 2026-11-12: a file the team could not keep used to vanish without a word (a customer: "up hình tới
                # một lúc nó không cho up nữa"). The page shows a note that is not a bare code.
                vi, en = _left_out_note(team, left_out)
                out["notes"] = list(out.get("notes") or []) + [localefmt.chu(vi, en)]
            return out
        return await api.io(_do)

    @app.post("/teams/{team_id}/files")
    async def teams_add_files(team_id: str, request: Request, brain: str = "brain"):
        """Add documents to a team from its info panel, without a message (0.191.0). Same rules as attaching in chat."""
        body = await _body(request)

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if api.deps.attach is None:
                return _err(501, "Máy chủ chưa hỗ trợ tài liệu nhóm", "Team documents are not supported here")
            files = _add_files(team, body.get("attachments"))
            if not files:
                return _err(400, "Không thêm được file nào", "No file could be added")
            return {"ok": True, "files": files, "session_id": team["session_id"]}
        return await api.io(_do)

    @app.post("/teams/{team_id}/messages/{message_id}/replies/{agent_key}/retry")
    async def teams_reply_retry(team_id: str, message_id: int, agent_key: str, brain: str = "brain"):
        """Thử lại một lượt trả lời bị lỗi (0.142.0). Bấm lặp hay bấm khi lượt đã xong thì trả trạng thái hiện tại, không
        chạy thêm lượt nào."""
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            runner = api.runner()
            try:
                sub = runner.retry_reply(team_id, message_id, agent_key)
            except TeamError as ex:
                return _team_err(ex, 409)
            if sub is not None:
                runner._on_loop(lambda: api._spawn(runner.run_replies(sub)))
            return {"ok": True, "retried": sub is not None, "replies": api.teams().replies_of(team_id, message_id)}
        return await api.io(_do)

    @app.post("/teams/{team_id}/messages/{message_id}/accept")
    async def teams_accept(team_id: str, message_id: int, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if team["status"] == "archived":
                return _err(409, "Nhóm đã lưu trữ, không tạo việc mới được", "The team is archived")
            try:
                tid = api.runner().accept_proposal(team_id, message_id)
            except TeamError as ex:
                return _team_err(ex)
            api.kick()
            return {"ok": True, "task_id": tid}
        return await api.io(_do)

    @app.post("/teams/{team_id}/messages/{message_id}/reject")
    async def teams_reject(team_id: str, message_id: int, brain: str = "brain"):
        """Bác thẻ đề xuất việc (T3, nút Bỏ qua): -0.4 cho agent đề xuất, thẻ đổi trạng thái ở mọi tab."""
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            try:
                changed = api.runner().reject_proposal(team_id, message_id)
            except TeamError as ex:
                return _team_err(ex, 409)
            return {"ok": True, "rejected": True, "changed": changed}
        return await api.io(_do)

    @app.post("/teams/{team_id}/messages/{message_id}/decision")
    async def teams_decision(team_id: str, message_id: int, request: Request, brain: str = "brain"):
        on = bool((await _body(request)).get("on", True))

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            ss = deps.session_store()
            if on and (ss.team_message(team["session_id"], message_id) or {}).get("author_kind") == "member":
                # G1: a pinned decision is an instruction every agent turn follows with the owner's rights.
                return _err(409, "Không ghim tin của một người làm quyết định của nhóm",
                            "A person's message cannot be pinned as a team decision")
            if not ss.update_team_message_meta(team["session_id"], message_id, {"decision": on}):
                return _err(404, "Không có tin này trong nhóm", "No such message in this team")
            msg = ss.team_message(team["session_id"], message_id)
            api.runner()._publish({"type": "team_message", "team_id": team_id, "message": msg})
            # T3 (6.1): chốt quyết định trên tin của agent là bằng chứng hữu ích (+0.6); bỏ chốt thì tín hiệu `void`.
            src = f"decision:{team_id}:{int(message_id)}"
            if on and (msg or {}).get("author_kind") == "agent":
                api.runner().pulse_task_event("decision", team_id, [msg.get("author_ref") or ""], src,
                                              f"team:{team['session_id']}:{int(message_id)}")
            elif not on:
                api.runner()._pulse("void_task_event", src)
            return {"ok": True}
        return await api.io(_do)

    @app.get("/teams/{team_id}/turns")
    async def teams_turns(team_id: str, brain: str = "brain", since: float = 0, limit: int = 500):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            return {"ok": True, "turns": api.teams().turns(team_id, since, max(1, min(int(limit), 2000)))}
        return await api.io(_do)

    # ───────────── Toàn quyền (T3, spec 13, 15.1) ─────────────

    @app.post("/teams/{team_id}/authority")
    async def teams_authority(team_id: str, request: Request, brain: str = "brain"):
        """Chủ bật, sửa hay thu hồi Toàn quyền cho trưởng nhóm `{mode: "full"|"limited", grant}`. Route của dashboard
        (auth, CSRF); không lệnh JAVIS_TEAM nào gọi tới đây, nên trưởng nhóm không tự nâng mình lên Toàn quyền."""
        body = await _body(request)

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            mode = str(body.get("mode") or "")
            runner = api.runner()
            try:
                if mode == "full":
                    grant = body.get("grant")
                    if not isinstance(grant, dict):
                        return _err(400, "Thiếu hộp cấp quyền", "Missing grant")
                    runner.grant_authority(team_id, grant, by="owner")
                elif mode == "limited":
                    runner.revoke_authority(team_id, by="owner", reason=str(body.get("reason") or "chủ thu hồi")[:200])
                else:
                    return _err(400, "Chế độ không hợp lệ", "Invalid mode")
            except TeamError as ex:
                return _team_err(ex)
            return {"ok": True, "team": api.view(api.teams().get(team_id))}
        return await api.io(_do)

    @app.post("/teams/{team_id}/members/{agent_key}/managed")
    async def teams_member_managed(team_id: str, agent_key: str, request: Request, brain: str = "brain"):
        """Chủ đánh dấu (hay bỏ) "giao cho nhóm này quản lý" (spec 13.3). Mỗi agent tối đa một nhóm quản lý: 409."""
        on = bool((await _body(request)).get("on", True))

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            try:
                api.runner().set_managed(team_id, agent_key, on, by="owner")
            except TeamError as ex:
                return _team_err(ex, 409)
            return {"ok": True, "team": api.view(api.teams().get(team_id))}
        return await api.io(_do)

    # ───────────── Lịch sử dài (T4, spec 19) ─────────────

    @app.get("/teams/{team_id}/search")
    async def teams_search(team_id: str, q: str = "", limit: int = 50, brain: str = "brain"):
        """Tìm tin trong CHÍNH nhóm này: không phân biệt hoa thường và dấu, mới nhất trước, có đoạn trích."""
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            try:
                results = api.runner().search(team_id, q, max(1, min(int(limit), 200)))
            except TeamError as ex:
                return _team_err(ex)
            return {"ok": True, "results": api.found(team, results, identity.OWNER_ID)}
        return await api.io(_do)

    @app.post("/teams/{team_id}/opened")
    async def teams_opened(team_id: str, brain: str = "brain"):
        """The owner opened this team (0.195.0). GET /teams returns `owner_at`, so the Teams page opens the team worked in
        last, on any device. Not an edit: the list order and the team's history stay as they are."""
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            api.teams().mark_owner(team_id)
            # 0.197.0: the team is read now; other open pages and devices clear its unread badge.
            api.runner()._publish({"type": "team_read", "team_id": team_id})
            return {"ok": True}
        return await api.io(_do)

    @app.get("/teams/{team_id}/approvals")
    async def teams_approvals(team_id: str, brain: str = "brain", task_id: str = ""):
        """Owner approval requests of the team (0.207.0), newest first, or of one job with `task_id`."""
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            return {"ok": True, "approvals": api.runner().approvals_view(team_id, task_id or None)}
        return await api.io(_do)

    @app.post("/teams/{team_id}/approvals/{approval_id}/decide")
    async def teams_approval_decide(team_id: str, approval_id: str, request: Request, brain: str = "brain"):
        """The owner's decision on one approval card (0.207.0): `decision` approve | reject | changes | revoke, `note`,
        `decision_key` (one per click: a retry replays the first answer, a second tab gets already_decided) and
        `expected_rev` (the job revision the card showed). Owner-only by construction: the dashboard's login and CSRF
        stand in front of this route, and no JAVIS_TEAM directive or chat text reaches it."""
        body = await _body(request)
        decision = str(body.get("decision") or "").strip().lower()
        note = str(body.get("note") or "")[:2000]
        key = str(body.get("decision_key") or "").strip()[:80]
        try:
            rev = int(body["expected_rev"]) if body.get("expected_rev") not in (None, "") else None
        except (TypeError, ValueError):
            rev = None

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if decision not in ("approve", "reject", "changes", "revoke"):
                return _err(400, "Quyết định không hợp lệ", "Invalid decision")
            if decision != "revoke" and not key:
                return _err(400, "Thiếu mã lần bấm", "Missing decision key")
            if decision in ("reject", "changes") and not note.strip():
                return _err(400, "Ghi lý do để trợ lý biết hướng sửa", "Add a reason so the assistant knows what to change")
            out = api.runner().decide_approval(team_id, approval_id, decision, note=note, decision_key=key,
                                               expected_rev=rev, by="owner")
            if not out.get("ok"):
                code = 404 if out.get("error") == "not_found" else 409
                msgs = {"not_found": ("Không có yêu cầu này", "No such request"),
                        "already_decided": ("Yêu cầu đã được quyết ở nơi khác", "This request was already decided"),
                        "stale": ("Việc đã sửa, yêu cầu này không còn hợp lệ", "The job changed; this request is void"),
                        "expired": ("Yêu cầu đã hết hạn", "This request has expired"),
                        "job_ended": ("Việc đã kết thúc", "The job has already ended"),
                        "member_left": ("Người xin đã rời nhóm", "The member who asked left the team"),
                        "not_revocable": ("Chỉ thu hồi được yêu cầu đã duyệt mà chưa dùng",
                                          "Only an approved, unused request can be revoked"),
                        "key_reused": ("Mã lần bấm đã dùng cho yêu cầu khác", "This decision key was used elsewhere")}
                vi, en = msgs.get(out.get("error") or "", ("Không quyết được", "Could not decide"))
                return _err(code, vi, en, error=out.get("error"), approval=out.get("approval"))
            api.kick()
            return {"ok": True, "status": out.get("status"), "replay": bool(out.get("replay")),
                    "approval": out.get("approval")}
        return await api.io(_do)

    @app.post("/teams/{team_id}/work_mode")
    async def teams_work_mode(team_id: str, request: Request, brain: str = "brain"):
        """Owner's switch (0.207.0): `mode` gated (outside actions wait for approval, default) or full (the team acts on
        its own). Takes effect from the next step; a step already running keeps the level it started with."""
        mode = str((await _body(request)).get("mode") or "").strip().lower()

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if mode not in ("gated", "full"):
                return _err(400, "Quyền làm việc không hợp lệ", "Invalid work mode")
            before = team.get("work_mode") or "gated"
            api.teams().set_work_mode(team_id, mode)
            if before != mode:
                r = api.runner()
                r._post(api.teams().get(team_id), "Chủ nhóm cho nhóm tự làm hành động ra ngoài, không cần hỏi từng bước."
                        if mode == "full" else "Chủ nhóm đặt lại: hành động ra ngoài của nhóm phải chờ duyệt.",
                        author_kind="system", meta={"kind": "work_mode", "work_mode": mode})
                r._publish({"type": "team_state", "team_id": team_id})
            return {"ok": True, "work_mode": mode}
        return await api.io(_do)

    # Quality policy and default acceptance templates are owner settings, never agent directives.
    def _quality_error(ex: ValueError) -> JSONResponse:
        code = getattr(ex, "code", "invalid_quality_setting")
        conflict = code in ("version_conflict", "stale_version")
        return _err(409 if conflict else 400, "Thiết lập chất lượng chưa hợp lệ",
                    "The quality setting is invalid", quality_code=code, detail=str(ex))

    @app.get("/teams/{team_id}/quality-policy")
    async def teams_quality_policy_get(team_id: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            return {"ok": True, "policy": api.runner().quality.policy(team_id)}
        return await api.io(_do)

    @app.put("/teams/{team_id}/quality-policy")
    async def teams_quality_policy_put(team_id: str, request: Request, brain: str = "brain"):
        body = await _body(request)
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            try:
                policy = api.runner().quality.set_policy(team_id, body)
            except ValueError as ex:
                return _quality_error(ex)
            api.runner()._state(team_id)
            return {"ok": True, "policy": policy}
        return await api.io(_do)

    @app.get("/teams/{team_id}/acceptance-template")
    async def teams_acceptance_template_get(team_id: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            return {"ok": True, "template": api.runner().quality.template(team_id)}
        return await api.io(_do)

    @app.put("/teams/{team_id}/acceptance-template")
    async def teams_acceptance_template_put(team_id: str, request: Request, brain: str = "brain"):
        body = await _body(request)
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            try:
                template = api.runner().quality.set_template(team_id, body)
            except ValueError as ex:
                return _quality_error(ex)
            api.runner()._state(team_id)
            return {"ok": True, "template": template}
        return await api.io(_do)

    @app.get("/teams/{team_id}/usage")
    async def teams_usage_get(team_id: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            # Through the cache: several readers of the same busy team add it up once.
            return {"ok": True, "usage": _team_usage_cached(team_id)}
        return await api.io(_do)

    @app.get("/teams/{team_id}/tasks/{task_id}/usage")
    async def teams_task_usage_get(team_id: str, task_id: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if not _own_task(team_id, task_id):
                return _err(404, "Không có việc này trong nhóm", "No such job in this team")
            import team_usage
            return {"ok": True, "usage": team_usage.task_usage(team_id, task_id)}
        return await api.io(_do)

    # ───────────── 0.209.0: product acceptance ─────────────

    @app.get("/teams/{team_id}/tasks/{task_id}/acceptance")
    async def teams_acceptance_get(team_id: str, task_id: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if not _own_task(team_id, task_id):
                return _err(404, "Không có việc này trong nhóm", "No such job in this team")
            r = api.runner()
            return {"ok": True, "acceptance": r.acceptance_view(team, task_id),
                    "history": r.acceptance.history(task_id) if r.acceptance is not None else []}
        return await api.io(_do)

    @app.put("/teams/{team_id}/tasks/{task_id}/acceptance")
    async def teams_acceptance_put(team_id: str, task_id: str, request: Request, brain: str = "brain"):
        """Owner sets the job's acceptance criteria (owner only: no JAVIS_TEAM directive reaches this)."""
        body = await _body(request)

        def _do():
            import team_acceptance
            team, err = _team(team_id, brain)
            if err:
                return err
            if not _own_task(team_id, task_id):
                return _err(404, "Không có việc này trong nhóm", "No such job in this team")
            try:
                got = api.runner().set_acceptance(team_id, task_id, body.get("criteria"), body.get("fix_rounds"))
                if got.get("recheck"):
                    api._spawn(api.runner().recheck(task_id))
            except team_acceptance.AcceptanceError as ex:
                return _err(400, f"Tiêu chí chưa hợp lệ: {ex}", f"Criteria are not valid: {ex}")
            api.runner()._system(api.teams().get(team_id), "Chủ nhóm đã đặt tiêu chí nghiệm thu cho việc này.",
                                 "acceptance_set")
            return {"ok": True, "acceptance": api.runner().acceptance_view(team, task_id)}
        return await api.io(_do)

    @app.post("/teams/{team_id}/tasks/{task_id}/acceptance/decide")
    async def teams_acceptance_decide(team_id: str, task_id: str, request: Request, brain: str = "brain"):
        body = await _body(request)

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            def _int(v):
                try:
                    return int(v) if v not in (None, "") else None
                except (TypeError, ValueError):
                    return None
            out = api.runner().decide_acceptance(team_id, task_id, str(body.get("decision") or "").lower(),
                                                 note=str(body.get("note") or "")[:2000],
                                                 revision=_int(body.get("revision")), round_=_int(body.get("round")),
                                                 contract_version=_int(body.get("contract_version")),
                                                 output_manifest_hash=(str(body["output_manifest_hash"])
                                                     if body.get("output_manifest_hash") is not None else None),
                                                 decision_key=str(body.get("decision_key") or "")[:200])
            if not out.get("ok"):
                msgs = {"not_found": ("Việc này chưa có tiêu chí nghiệm thu", "This job has no acceptance criteria"),
                        "not_waiting": ("Việc không ở bước chờ nghiệm thu", "The job is not waiting for acceptance"),
                        "product_changed": ("Sản phẩm đã đổi sau lần kiểm, cần kiểm lại", "The product changed after the check"),
                        "note_required": ("Ghi điều cần sửa", "Say what should change"),
                        "stale_card": ("Thẻ này đã cũ, xem thẻ nghiệm thu mới nhất", "This card is out of date; see the latest one"),
                        "bad_decision": ("Quyết định không hợp lệ", "Invalid decision")}
                vi, en = msgs.get(out.get("error") or "", ("Không quyết được", "Could not decide"))
                return _err(404 if out.get("error") == "not_found" else 409, vi, en, error=out.get("error"))
            api.kick()
            return out
        return await api.io(_do)

    # ───────────── 0.208.0: department mandate ─────────────

    def _mandate_view(team_id: str) -> dict:
        import team_mandate
        st = api.mandates()
        m = st.get(team_id)
        return {"ok": True, "mandate": m, "sources": team_mandate.sources_view(st, m),
                "opportunities": [team_mandate.view(o) for o in st.opportunities(team_id, limit=30)],
                "versions": [{"version": v["version"], "by": v["by"], "at": v["at"]} for v in st.versions(team_id)],
                "observing": api.deps.mandate_deps is not None}

    @app.get("/teams/{team_id}/mandate")
    async def teams_mandate_get(team_id: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            return _mandate_view(team_id)
        return await api.io(_do)

    @app.put("/teams/{team_id}/mandate")
    async def teams_mandate_put(team_id: str, request: Request, brain: str = "brain"):
        """Owner writes or edits the team's mandate (a new version). Never reachable from a JAVIS_TEAM directive."""
        body = await _body(request)

        def _do():
            import team_mandate
            team, err = _team(team_id, brain)
            if err:
                return err
            try:
                api.mandates().put(team_id, body, by="owner", status=body.get("status") or None)
            except team_mandate.MandateError as ex:
                return _err(400, f"Mục tiêu chưa hợp lệ: {ex}", f"The mandate is not valid: {ex}")
            m = api.mandates().get(team_id)
            api.runner()._system(api.teams().get(team_id), f"Chủ nhóm đã cập nhật mục tiêu phòng ban (bản {m['version']}).",
                                 "mandate_edited")
            api.runner()._state(team_id)
            return _mandate_view(team_id)
        return await api.io(_do)

    @app.post("/teams/{team_id}/mandate/status")
    async def teams_mandate_status(team_id: str, request: Request, brain: str = "brain"):
        """`status` active | paused | off | revoked. Revoke cancels the mandate's jobs that have not started."""
        status = str((await _body(request)).get("status") or "").strip().lower()

        def _do():
            import team_mandate
            team, err = _team(team_id, brain)
            if err:
                return err
            if status not in team_mandate.STATUSES:
                return _err(400, "Trạng thái không hợp lệ", "Invalid status")
            try:
                if status == "revoked":
                    me = api.mandate_engine() or team_mandate.MandateEngine(api.mandates(), api.runner(), None)
                    out = me.revoke(team_id, by="owner")
                else:
                    api.mandates().set_status(team_id, status, by="owner")
                    out = {}
            except team_mandate.MandateError as ex:
                return _err(409, str(ex), str(ex))
            label = {"active": "bật", "paused": "tạm dừng", "off": "tắt", "revoked": "thu hồi"}[status]
            api.runner()._system(api.teams().get(team_id), f"Chủ nhóm đã {label} mục tiêu phòng ban.", "mandate_status")
            api.runner()._state(team_id)
            return dict(_mandate_view(team_id), cancelled=out.get("cancelled", []))
        return await api.io(_do)

    @app.post("/teams/{team_id}/mandate/opportunities/{opp_id}/decide")
    async def teams_mandate_decide(team_id: str, opp_id: str, request: Request, brain: str = "brain"):
        decision = str((await _body(request)).get("decision") or "").strip().lower()

        def _do():
            import team_mandate
            team, err = _team(team_id, brain)
            if err:
                return err
            me = api.mandate_engine() or team_mandate.MandateEngine(api.mandates(), api.runner(), None)
            if decision == "accept" and me.deps is None:
                return _err(409, "Máy chủ chưa bật quan sát mục tiêu", "Mandate observation is not enabled")
            out = me.decide(team_id, opp_id, decision, by="owner")
            if not out.get("ok"):
                return _err(404 if out.get("error") == "not_found" else 409, "Không quyết được cơ hội này",
                            "Could not decide this opportunity", error=out.get("error"))
            api.kick()
            return out
        return await api.io(_do)

    @app.get("/teams/{team_id}/mandate/trace/{opp_id}")
    async def teams_mandate_trace(team_id: str, opp_id: str, brain: str = "brain"):
        """mandate version -> observation -> opportunity -> decision -> approvals -> job -> steps (-> acceptance)."""
        def _do():
            import team_mandate
            team, err = _team(team_id, brain)
            if err:
                return err
            me = api.mandate_engine() or team_mandate.MandateEngine(api.mandates(), api.runner(), None)
            tr = me.trace(team_id, opp_id)
            if tr is None:
                return _err(404, "Không có cơ hội này", "No such opportunity")
            return {"ok": True, "trace": tr}
        return await api.io(_do)

    @app.post("/teams/{team_id}/mute")
    async def teams_mute(team_id: str, request: Request, brain: str = "brain"):
        """Turn this team's notifications off (`on: true`) or back on (0.197.0). Muted: nothing from the team reaches the
        owner's inbox or devices, not even a message calling the owner; the unread count still shows on the list."""
        on = bool((await _body(request)).get("on"))

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            api.teams().set_muted(team_id, on)
            api.runner()._publish({"type": "team_state", "team_id": team_id})
            return {"ok": True, "muted": on}
        return await api.io(_do)

    @app.get("/teams/{team_id}/shared")
    async def teams_shared(team_id: str, brain: str = "brain"):
        """The pictures and files people sent in this team's chat (team_files.py), newest first, for the Info tab."""
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            return {"ok": True, "files": api.shared(team, identity.OWNER_ID)}
        return await api.io(_do)

    @app.get("/teams/{team_id}/shared/{file_id}")
    async def teams_shared_file(team_id: str, file_id: str, brain: str = "brain", dl: int = 0):
        def _do():
            team, err = _team(team_id, brain)
            return (None, err) if err else (api.files().file(team_id, file_id), None)
        f, err = await api.io(_do)
        return err or file_answer(f, bool(dl))

    @app.post("/teams/{team_id}/messages/{message_id}/takedown")
    async def teams_takedown(team_id: str, message_id: int, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            try:
                msg = ops.take_down(team, message_id, identity.OWNER_ID, True)
            except (OpError, TeamError) as ex:
                return _op_err(ex)
            return {"ok": True, "message": api.owner_message(team, msg)}
        return await api.io(_do)

    # ---- people (G1, 2026-12-17; kept by a pack since 2026-12-31, team_links.py) ----

    def _people(team: dict) -> dict:
        team = api.teams().get(team["team_id"]) or team
        return {"ok": True, "people": api.people_view(team["team_id"]),
                "add": [] if company_team(team) else team_links.addable(identity.OWNER_ID, team["team_id"])}

    def _change(team: dict, user_id: str, op: str):
        """One change of a team's people: handed to the pack that keeps them, or, with none, made here as before."""
        if team["status"] == "archived":
            return _err(409, "Nhóm đã lưu trữ", "The team is archived")
        try:
            if api.people_on():
                team_links.change(identity.OWNER_ID, team["team_id"], user_id, op)
            elif op == "add":
                if not team_people.may_be_added(user_id, team, deps.member_brain):
                    return _err(400, "Chỉ thêm được người dùng đang hoạt động đã được cấp brain của nhóm này.",
                                "Only an active user who is granted this team's brain can be added.")
                api.teams().add_person(team["team_id"], user_id)
            elif op == "remove":
                if not api.teams().remove_person(team["team_id"], user_id):
                    return _err(404, "Người này không ở trong nhóm", "This person is not in the team")
            else:
                return _err(409, "Phần nhiều người chưa bật trên máy này.", "This Javis is not set up for more people.")
        except team_links.Refused as ex:
            return _err(ex.status, ex.text, ex.text)
        except TeamError as ex:
            return _team_err(ex)
        api.runner()._state(team["team_id"])
        return _people(team)

    @app.get("/teams/{team_id}/people")
    async def teams_people(team_id: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            return err or _people(team)
        return await api.io(_do)

    @app.post("/teams/{team_id}/people")
    async def teams_people_add(team_id: str, request: Request, brain: str = "brain"):
        uid = str((await _body(request)).get("user_id") or "").strip()

        def _do():
            team, err = _team(team_id, brain)
            return err or _change(team, uid, "add")
        return await api.io(_do)

    @app.delete("/teams/{team_id}/people/{user_id}")
    async def teams_people_remove(team_id: str, user_id: str, brain: str = "brain"):
        def _do():
            team, err = _team(team_id, brain)
            return err or _change(team, user_id, "remove")
        return await api.io(_do)

    @app.post("/teams/{team_id}/people/{user_id}/role")
    async def teams_people_role(team_id: str, user_id: str, request: Request, brain: str = "brain"):
        role = str((await _body(request)).get("role") or "")

        def _do():
            team, err = _team(team_id, brain)
            if err:
                return err
            if role not in ("lead", "member"):
                return _err(400, "Vai trong team không hợp lệ", "Invalid role")
            return _change(team, user_id, role)
        return await api.io(_do)

    import team_member_api
    team_member_api.register(app, api)
    return api


def file_answer(f: Optional[dict], download: bool = False):
    """A file of a team chat. Pictures open in the page; anything else is saved, so nothing sent in a chat ever runs as
    a page of this address."""
    if not f:
        return _err(404, "File này không còn", "This file is gone")
    inline = f["mime"].startswith("image/") and not download
    return FileResponse(str(f["path"]), media_type=f["mime"] if inline else "application/octet-stream",
                        filename=f["name"], content_disposition_type="inline" if inline else "attachment",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600",
                                 "Content-Security-Policy": "default-src 'none'; sandbox"})
