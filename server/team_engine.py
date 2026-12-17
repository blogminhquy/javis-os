"""Engine của một lượt nhóm chat (0.142.0): hợp đồng CHAT TƯƠNG TÁC và GIAO VIỆC, tách khỏi hợp đồng Cộng hưởng.

Vì sao có module này. Trước 0.142.0 lượt nhóm dựng engine bằng `main._resonance_engine`, tức hợp đồng của Cộng hưởng:
model VIỆC NỀN, và chỉ nhận đúng hai cơ chế chỉ chữ đã kiểm (Claude có cổng `can_use_tool`, engine API có `no_tools`).
Máy để model việc nền là Codex (gói ChatGPT) thì `resonance.pick_text_only_link` chặn trước khi gọi model, bộ chạy coi
là lỗi dựng engine, còn tầng gọi bỏ kết quả lỗi đi: nhóm im lặng, không một dòng báo nào.

Hợp đồng ở đây:
- **Model:** model riêng của trợ lý (trường `model` + `model_provider` trong file agent). Trợ lý không đặt model, hay
  provider của nó chưa cấu hình được (thiếu khoá, chưa cài CLI) thì theo **model chính** ở trang Models. KHÔNG dùng model
  việc nền, KHÔNG tự đổi sang provider thứ ba, KHÔNG có chuỗi dự phòng: provider đã chọn không chạy được chỉ chữ thì lượt
  báo lỗi rõ lý do trong khung chat, chủ đổi model của trợ lý hay bấm Thử lại.
- **Quyền:** giữ nguyên giới hạn đã có của lượt nhóm (phán quyết R3): chỉ chữ, thư mục trống, không MCP, không hub.
  Sự kiện công cụ nào lọt ra vẫn làm hỏng lượt (`team_runner.TextOnlyOutcome`). Không nâng quyền, không bật Auto.
  Ngoại lệ từ 0.194.0: lượt Làm và Hỗ trợ của một việc nhóm (`team_runner.TOOL_ROLES`) chạy CÓ công cụ như chat riêng
  (`build_tools`). Lượt trò chuyện, lập kế hoạch, tổng hợp, quét và học vẫn chỉ chữ.

Cơ chế chỉ chữ theo provider:
- `anthropic-cli`: engine Claude hộp cát của caller (`allowed_tools` không khớp công cụ nào, MCP rỗng).
- `openai-oauth` (Codex): không profile `-p` (nơi có hub), `mcp_servers={}`, tắt các công cụ native bằng cờ `features.*`,
  và LUÔN `--sandbox read-only` kể cả khi máy đặt `JAVIS_CODEX_SANDBOX=off`: lượt chỉ chữ không chạy lệnh nào nên rào hỏng
  trong Docker không làm hỏng câu trả lời, còn công cụ còn sót (`apply_patch`) bị Codex từ chối ở tầng chính sách
  ("writing is blocked by read-only sandbox"). Đã thử với Codex 0.153.4 qua một máy chủ Responses giả: danh sách công cụ
  gửi cho model chỉ còn `request_user_input` và `apply_patch`, và một `apply_patch` ghi file ngoài thư mục bị từ chối.
- Engine API: `no_tools` (không hỏi hub, model không được đưa công cụ nào).
- Antigravity (`agy`, từ 2026-12-17, issue #2271): `AntigravityTextOnly`, cùng vòng giữ của lượt bot khách (#2314,
  agy_acp.py): chỉ đường `agy acp`, "javis" và mọi server trong file MCP chung của máy đều thay bằng server không công
  cụ, mọi yêu cầu cấp quyền bị từ chối, không `--dangerously-skip-permissions`, thư mục trống riêng của lượt với TMPDIR
  bên trong, và bẫy dừng lượt ngay khi model với tới một công cụ native. Lượt bị bẫy dừng thì bỏ chữ, hỏi lại một lần
  với lời dặn chặt hơn, lần hai vẫn vậy thì lượt lỗi có lý do. `agy` chưa có lệnh `acp` thì báo cập nhật.
- Grok Build: chưa có cơ chế chỉ chữ được kiểm (còn công cụ đọc native). Báo lỗi rõ, không chạy thay bằng provider khác.
"""
from __future__ import annotations

import asyncio
import hashlib
import shutil
import sys
import time
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Optional

import antigravity_cli
import aux_engine
import localefmt

CLAUDE = aux_engine.CLAUDE
CODEX = aux_engine.CODEX

# Công thức chỉ chữ của Codex nằm ở claude_cli (từ 2026-11-30), dùng chung cho lượt nhóm, `aux_engine.strip_tools` và
# lượt Auto của mục tiêu. Hai tên dưới giữ lại cho nơi gọi cũ.
from claude_cli import CODEX_TEXT_ONLY_OFF_FEATURES as CODEX_OFF_FEATURES  # noqa: E402
from claude_cli import codex_text_only  # noqa: E402,F401


class TeamEngineUnavailable(RuntimeError):
    """Không dựng được engine chỉ chữ cho provider đã chọn. `reason` là câu cho chủ đọc."""

    def __init__(self, reason: str, provider: str = ""):
        super().__init__(reason)
        self.reason = reason
        self.provider = provider


def choose_spec(agent_model: str, agent_provider: str, main: dict, resolve: Callable[[str, str], str],
                available: Callable[[dict], tuple], tools: bool = False) -> dict:
    """Spec {provider, model, source, note} cho lượt nhóm của một trợ lý.

    `resolve(model, provider)` là luật chọn provider của agent (main._agent_model_provider). `available(spec)` trả
    (ok, lý do). Model riêng không chạy được thì theo model chính, kèm `note` nói vì sao (hiện trên tin).
    `tools=True` (0.194.0): spec cho lượt Làm/Hỗ trợ CÓ công cụ, nơi Grok Build và Antigravity cũng chạy được."""
    model = str(agent_model or "").strip()
    if model:
        prov = resolve(model, str(agent_provider or ""))
        spec = {"provider": prov, "model": model, "source": "agent", "note": ""}
        if not (tools_supported(prov) if tools else text_only_supported(prov)):
            # Grok Build: chưa có cơ chế chỉ chữ được kiểm. Chạy bằng model chính và NÓI RÕ trên tin (không
            # âm thầm đổi provider), thay vì để trợ lý im hay báo lỗi mỗi tin.
            ok, why = False, "chưa chạy được lượt nhóm chỉ chữ (còn công cụ native không tắt riêng được)"
        else:
            ok, why = available(spec)
        if ok:
            return spec
        note = f"Model riêng của trợ lý ({prov}) chưa dùng được: {str(why or '').strip().rstrip('.')}. Lượt này chạy bằng model chính."
    else:
        note = ""
    m = dict(main or {})
    return {"provider": str(m.get("provider") or CLAUDE), "model": str(m.get("model") or ""), "source": "main",
            "note": note}


def text_only_supported(provider: str) -> bool:
    """Provider có cơ chế chỉ chữ đã kiểm cho lượt nhóm: Claude (cổng chặn), Codex (cờ + sandbox read-only), Antigravity
    (vòng giữ của `agy acp`, `AntigravityTextOnly`), engine API."""
    p = str(provider or "")
    return p in (CLAUDE, CODEX, aux_engine.ANTIGRAVITY) or p in aux_engine.API_PROVIDERS


def tools_supported(provider: str) -> bool:
    """Provider dựng được engine CÓ công cụ cho lượt Làm/Hỗ trợ (0.194.0): mọi provider có builder việc nền."""
    p = str(provider or "")
    return p in (CLAUDE, CODEX, aux_engine.GROK_CLI, aux_engine.ANTIGRAVITY) or p in aux_engine.API_PROVIDERS


def build(spec: dict, base: Any, tag: str, settings: Optional[dict] = None) -> Any:
    """Engine chỉ chữ cho `spec`. `base` là engine Claude hộp cát (thư mục trống, MCP rỗng, cổng từ chối mọi công cụ)
    mà caller đã dựng với lời nhắc hệ thống của trợ lý. Ném TeamEngineUnavailable khi không dựng được."""
    prov = str(spec.get("provider") or CLAUDE)
    model = str(spec.get("model") or "")
    if prov == CLAUDE:
        if not getattr(base, "allowed_tools", None):
            raise TeamEngineUnavailable("engine Claude không có cổng chặn công cụ", prov)
        base.model = model or None
        return base
    ok, why = aux_engine.availability({"provider": prov, "model": model}, settings)
    if not ok:
        raise TeamEngineUnavailable(str(why or "provider chưa sẵn sàng"), prov)
    if prov == CODEX:
        from claude_cli import CodexCLI
        cc = CodexCLI(cwd=getattr(base, "cwd", None), tag=tag, model=model or None,
                      instructions=getattr(base, "system_prompt", None))
        return codex_text_only(cc)
    if prov in aux_engine.API_PROVIDERS:
        eng = aux_engine._ApiAuxEngine(provider=prov, model=model, system_prompt=getattr(base, "system_prompt", None),
                                       vault_root=None, mode="suggest", tag=tag)
        eng.no_tools = True
        return eng
    if prov == aux_engine.ANTIGRAVITY:
        import agy_acp
        if not agy_acp.available():
            raise TeamEngineUnavailable(localefmt.chu(
                "bản Antigravity CLI trên máy chưa có lệnh `agy acp`, thứ Javis cần để chạy lượt nhóm chỉ chữ mà không "
                "đụng công cụ và cấu hình MCP của máy. Cập nhật agy (cài lại bằng lệnh trên trang Models)",
                "this Antigravity CLI has no `agy acp` command, which Javis needs to run a text-only team turn without "
                "touching the machine's own tools and MCP config. Update agy (reinstall with the command on the Models "
                "page)"), prov)
        return AntigravityTextOnly(tag=tag, model=model or None, instructions=getattr(base, "system_prompt", None))
    raise TeamEngineUnavailable(
        f"{prov} chưa chạy được lượt nhóm chỉ chữ (còn công cụ native không tắt riêng cho lượt này được). "
        "Đổi model của trợ lý ở trang Cộng sự sang Claude, ChatGPT (Codex), Antigravity hay một model API", prov)


# Thư mục trống của các lượt chỉ chữ trên Antigravity, mỗi lượt một thư mục con (theo tag). Xoá khi lượt xong; thư mục
# nào sót lại (tiến trình còn giữ trên Windows, máy tắt giữa lượt) quá AGY_TEXT_DIR_MAX_AGE_S thì lượt sau dọn.
AGY_TEXT_DIR = "agy_text_cwd"
AGY_TEXT_DIR_MAX_AGE_S = 6 * 3600


def _agy_text_root() -> Path:
    import config as cfgmod
    return Path(cfgmod.STATE_DIR) / AGY_TEXT_DIR


def _agy_text_rule(again: bool) -> str:
    """Dòng nối vào lời nhắc của lượt chỉ chữ trên Antigravity: công cụ riêng của CLI đã tắt, với tới là mất lượt."""
    head = ("Your previous attempt at this message reached for a tool, so it was stopped and nothing was posted. "
            if again else "")
    return ("\n\n# === TOOLS IN THIS TURN ===\n" + head + "This turn is text only: you have no tools. Do not use any "
            "file, terminal, browser, search or web tool of your own: they are switched off here, and reaching for one "
            "ends the turn without an answer. Answer from the conversation above.")


class AntigravityTextOnly(antigravity_cli.AntigravityCLI):
    """Một lượt CHỈ CHỮ trên Antigravity CLI (issue #2271): lượt nhóm, lượt quét, lượt học, lượt tự học.

    Dựa trên vòng giữ đã đo của lượt bot khách (`bot_turn`, issue #2314, agy 1.5.32 ngày 2026-12-16, agy_acp.py):
    - chỉ đường `agy acp`; `hub_entry=None` nên "javis" là server không công cụ, và mọi server trong file MCP chung của
      máy (hub của chủ, server riêng của chủ) cũng bị che bằng server không công cụ;
    - `--sandbox` khi bản CLI còn khai, không bao giờ `--dangerously-skip-permissions`; mọi yêu cầu cấp quyền bị từ chối
      (không có "javis" thật nào để cho qua), nên ngoài thư mục làm việc không đọc ghi được gì, không chạy được lệnh;
    - thư mục làm việc trống riêng của lượt (dọn trước mỗi lần thử, xoá khi xong), TMPDIR nằm trong nó;
    - bẫy: bước công cụ nào lộ ra là lượt bị huỷ ngay, chữ bị bỏ (`bot_tripped`). Ở đây hỏi lại MỘT lần cùng model với
      lời dặn chặt hơn: không có công cụ nào chạy được ra ngoài thư mục trống, nên hỏi lại không lặp hành động nào. Lần
      hai vẫn bị bẫy thì phát một lỗi có lý do, `team_runner.TextOnlyOutcome` đọc thành lượt lỗi.
    Kết quả chỉ phát ra khi lần thử đã xong và không bị bẫy, nên chữ của lần bị bẫy không bao giờ lọt ra.
    Không giữ tiến trình ấm, không nối mạch cũ, không lùi sang stream-json hay one-shot (hai đường đó nạp nguyên file MCP
    chung của máy)."""

    def __init__(self, tag: str = "team", model: Optional[str] = None, instructions: Optional[str] = None,
                 root: Optional[Path] = None):
        self._root = Path(root) if root is not None else _agy_text_root()
        folder = self._root / hashlib.sha1(str(tag).encode("utf-8")).hexdigest()[:16]
        super().__init__(cwd=str(folder), tag=tag, model=model, instructions=instructions)
        self.base_instructions = str(instructions or "")
        self.mode = "suggest"
        self.bot_turn = True
        self.hub_entry = None

    def _fresh_folder(self) -> None:
        now = time.time()
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            for old in self._root.iterdir():
                try:
                    if old.is_dir() and str(old) != str(self.cwd) and now - old.stat().st_mtime > AGY_TEXT_DIR_MAX_AGE_S:
                        shutil.rmtree(old, ignore_errors=True)
                except OSError:
                    continue
            p = Path(self.cwd)
            if p.exists():
                shutil.rmtree(p, ignore_errors=True)
            p.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            print(f"[team antigravity] {self.cwd}: {type(e).__name__}: {e}", file=sys.stderr)

    async def query(self, prompt: str) -> AsyncIterator[dict]:
        tripped = ""
        try:
            for again in (False, True):
                await asyncio.to_thread(self._fresh_folder)       # disk work off the event loop
                self.instructions = self.base_instructions + _agy_text_rule(again)
                self.session_id = None
                held = []
                async for ev in super().query(prompt):
                    held.append(ev)
                tripped = str(self.bot_tripped or "")
                if not tripped:
                    for ev in held:
                        yield ev
                    return
                print(f"[team antigravity] {self.tag}: native step {tripped[:80]!r}"
                      f"{', asking again' if not again else ', giving up'}", file=sys.stderr)
            yield {"type": "error", "content": localefmt.chu(
                f"Antigravity CLI dừng lượt chỉ chữ này hai lần vì model cố dùng công cụ riêng của CLI "
                f"({tripped[:60]}), thứ lượt này không được dùng. Bấm Thử lại, hoặc ghi rõ trong vai trò của trợ lý là "
                "chỉ trả lời bằng lời.",
                f"Antigravity CLI stopped this text-only turn twice because the model reached for the CLI's own tools "
                f"({tripped[:60]}), which this turn may not use. Press Retry, or say in the assistant's role to answer "
                "in words only.")}
        finally:
            await asyncio.to_thread(shutil.rmtree, self.cwd, True)


def build_tools(spec: dict, base: Any, tag: str, settings: Optional[dict] = None, mode: str = "full",
                codex_profile: Optional[Callable[[], Any]] = None) -> Any:
    """Engine CÓ công cụ cho lượt Làm/Hỗ trợ của việc nhóm (0.194.0, chủ 17/10/2026: "team phải đầy đủ các quyền thì mới
    làm việc được"). `base` là engine Claude caller đã dựng như chat riêng: cwd là thư mục làm việc của nhóm (hay bộ não),
    hub MCP gắn ở mức `mode`, `javis_vault` là bộ não. Provider khác Claude dựng bằng đúng các builder của việc nền
    (`aux_engine._build_*`), nên quyền đi theo cùng một chỗ: hub chặn theo mức, sandbox Codex và cờ deny của Grok theo mức.
    Không có chuỗi dự phòng (như việc nền mức full): provider đã chọn không chạy được thì báo lỗi rõ."""
    prov = str(spec.get("provider") or CLAUDE)
    model = str(spec.get("model") or "")
    if prov == CLAUDE:
        base.model = model or None
        return base
    ok, why = aux_engine.availability({"provider": prov, "model": model}, settings)
    if not ok:
        raise TeamEngineUnavailable(str(why or "provider chưa sẵn sàng"), prov)
    sp = {"provider": prov, "model": model}
    if prov == CODEX:
        return aux_engine._build_codex(sp, base, mode, tag, codex_profile)
    if prov == aux_engine.GROK_CLI:
        return aux_engine._build_grok(sp, base, mode, tag)
    if prov == aux_engine.ANTIGRAVITY:
        return aux_engine._build_antigravity(sp, base, mode, tag)
    if prov in aux_engine.API_PROVIDERS:
        return aux_engine._build_api(sp, base, mode, tag)
    raise TeamEngineUnavailable(f"{prov} chưa dựng được lượt làm việc có công cụ", prov)
