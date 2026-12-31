"""Trang Công cụ: phần "công cụ tuỳ chọn" - thứ Javis dùng được nhưng không nhét sẵn vào bản cài.

Hiện chỉ có một mục: trình duyệt cho Javis tự kiểm thử giao diện. Lý do tách thành một tầng
riêng thay vì nhét thẳng vào ảnh nằm ở `server/optional_tools.py`.

Xác thực: theo đúng luật của trang Gói (`routes/packs.py`). Cài một công cụ là tải mã lạ về máy
và chạy nó, nên đường này đòi PHIÊN ĐĂNG NHẬP THẬT và KHÔNG nhận API token - "tự động tải một
trình duyệt về máy chủ" đúng là thứ không nên có đường tồn tại.
"""
import asyncio
import sys
import threading
from dataclasses import dataclass
from typing import Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import localefmt
import optional_tools

router = APIRouter()

EAR_FIRST_LOOK = 90             # seconds after start: not together with the rest of startup
EAR_LOOK_EVERY = 10 * 60        # a look costs a few small file reads
EAR_LOOK_AFTER_RUN = 6 * 3600   # after a download, failed or not: whatever goes wrong, 40 MB never comes every 10 minutes


@dataclass
class ToolsDeps:
    co_phien: Callable[[Request], bool]
    lam_moi_hub: Callable[[], None]


_DEPS: "ToolsDeps" = None   # type: ignore
_TASKS: set = set()   # strong refs so the startup download task is not garbage-collected


def _tu_choi():
    return JSONResponse({"ok": False, "error": localefmt.chu("cần đăng nhập", "sign-in required")}, status_code=401)


def register(app, deps: ToolsDeps):
    global _DEPS
    _DEPS = deps
    # Dọn thư viện playwright mà model ChatGPT Web (gỡ ở 0.64.20) để lại. Chạy ở thread riêng:
    # xoá cả trăm MB file nhỏ mất vài giây, không được bắt server chờ lúc khởi động.
    threading.Thread(target=optional_tools.don_thu_vien_cu, daemon=True,
                     name="javis-don-pylibs").start()

    @app.on_event("startup")
    async def _auto_install_browser_on_start():
        """0.375.0: a machine with no browser gets one in the background, no button needed.

        A startup hook, not a call in `register()`: tests import main.py without starting the
        app, and they must never download a real browser. Waits a minute so the download does
        not compete with the rest of startup.
        """
        async def _run():
            await asyncio.sleep(60)
            try:
                outcome = await optional_tools.auto_install_browser(on_ready=_DEPS.lam_moi_hub)
            except Exception as e:  # noqa: BLE001 - the Tools button remains the fallback
                outcome = f"error: {type(e).__name__}: {e}"
            print(f"[cong-cu] automatic browser download: {outcome}", file=sys.stderr)
        _TASKS.add(t := asyncio.create_task(_run()))
        t.add_done_callback(_TASKS.discard)

    @app.on_event("startup")
    async def _keep_ear_on_start():
        """The light offline ear downloads itself, and again when a Javis update brings a newer one (2026-12-31).

        It keeps looking, unlike the browser: on a new machine the owner picks the language in the first minutes, and a
        failed download must not wait for the next restart."""
        async def _run():
            await asyncio.sleep(EAR_FIRST_LOOK)
            said = ""
            while True:
                try:
                    outcome = await optional_tools.auto_install_ear()
                except Exception as e:  # noqa: BLE001 - the Install button remains
                    outcome = f"error: {type(e).__name__}: {e}"
                if outcome != said:
                    print(f"[cong-cu] offline ear: {outcome}", file=sys.stderr)
                said = outcome
                await asyncio.sleep(EAR_LOOK_EVERY if outcome.startswith("skipped") else EAR_LOOK_AFTER_RUN)
        _TASKS.add(t := asyncio.create_task(_run()))
        t.add_done_callback(_TASKS.discard)

    @router.get("/tools/optional")
    async def tools_list(request: Request):
        if not _DEPS.co_phien(request):
            return _tu_choi()
        # 0.444.4: a worker thread. The status walks the installed folders (the offline ear is about 1 GB) to show
        # their size, and the page polls every 2 s during an install.
        return {"ok": True, "tools": await asyncio.to_thread(optional_tools.danh_sach)}

    @router.post("/tools/optional/install")
    async def tools_install(request: Request):
        """Bắt đầu tải ở NỀN rồi trả về ngay: tải cả trăm MB, giữ kết nối HTTP chờ nó xong là
        trình duyệt tự ngắt giữa chừng rồi người dùng tưởng hỏng. Màn hình hỏi tiến độ qua
        `GET /tools/optional`."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await request.json()
        r = optional_tools.bat_dau_cai(str(d.get("id") or "browser"))
        return r if r.get("ok") else JSONResponse(r, status_code=400)

    @router.post("/tools/optional/remove")
    async def tools_remove(request: Request):
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await request.json()
        r = optional_tools.go(str(d.get("id") or "browser"))
        if r.get("ok"):
            _DEPS.lam_moi_hub()
        return r if r.get("ok") else JSONResponse(r, status_code=400)

    app.include_router(router)
    return router
