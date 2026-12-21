"""Terminal của tab Code: phiên pty thật, bộ đệm màn hình, trần số phiên, và các hàng rào.

    python tests/run.py terminal

Ba nhóm được canh ở đây, theo đúng thứ tự "hỏng thì đau tới đâu":

1. **Hàng rào** (quét mã nguồn main.py). Đây là endpoint chạy lệnh tuỳ ý trên máy chủ, tức là
   thứ nguy hiểm nhất dashboard có. Ai đó sửa nhầm một dòng làm mất nhát kiểm `valid_session`
   thì cả VPS thành shell công cộng, mà chạy thử bằng mắt sẽ KHÔNG thấy gì bất thường - trang
   vẫn mở, terminal vẫn chạy. Nên phải là test.
2. **Phiên sống lâu hơn WebSocket.** Đổi trang là socket đứt; shell chết theo thì đang `npm
   install` mà lỡ bấm sang tab khác là mất. Test nối lại rồi đòi xem màn hình cũ.
3. **Không bỏ lại tiến trình mồ côi.** Shell chạy trong process group riêng nên nó KHÔNG chết
   theo server; đóng phiên phải giết cả nhóm.

Chạy được trên Linux/macOS. Trên Windows phần pty tự bỏ qua (ở đó Javis chạy chế độ ống) -
nhưng nhánh ống vẫn được test ở mọi hệ bằng cách ép CO_PTY=False, vì đó là nhánh không ai ngồi
Linux chạy thử được.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - nạp server/ vào sys.path
import asyncio
import os
import queue
import re
import sys
import threading
import time

import terminal  # noqa: E402

# Trần cho mọi phép đo "trả về NGAY, không chặn" trong file này. Thứ các phép đo đó
# cần bác bỏ đều là một cú CHỜ tính bằng giây (chờ shell chết, chờ hàng ghi thông),
# nên trần rộng vẫn bắt đúng lỗi mà không biến phép đo thành phép đo tốc độ máy.
TRAN_NGAY_S = 2.0

_fails = []


def check(name, cond, them=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(them) + "]") if them and not cond else ""))
    if not cond:
        _fails.append(name)


# ============================================================
# 1. Hàng rào - quét mã nguồn (không import main: nó kéo cả app lên)
# ============================================================
SRC = (SERVER / "main.py").read_text(encoding="utf-8")
_ws = re.search(r"@app\.websocket\(\"/ws/terminal\"\).*?(?=\n@app\.|\n# =====)", SRC, re.S)
_than = _ws.group(0) if _ws else ""

check("có endpoint WebSocket /ws/terminal", bool(_than))
check("WS terminal đòi ĐÚNG session đăng nhập như /ws",
      "cfgmod.gate_active()" in _than and "cfgmod.valid_session" in _than
      and "javis_session" in _than)
check("CANARY: WS terminal KHÔNG nhận token API (_token_ok là đường của script, không phải shell)",
      "_token_ok" not in _than)
check("WS terminal tôn trọng công tắc tắt JAVIS_TERMINAL", "terminal.bat()" in _than)
check("/terminal/status + /terminal/close không nằm trong danh sách khỏi đăng nhập",
      "/terminal" not in re.search(r"_AUTH_PUBLIC_EXACT = \((.*?)\)", SRC, re.S).group(1)
      and "/terminal" not in re.search(r"_AUTH_LOCAL_EXACT = \((.*?)\)", SRC, re.S).group(1))
check("tắt server thì đóng hết shell (không bỏ lại tiến trình mồ côi)",
      "terminal.KHO.dong_het()" in SRC)
check("rời tab chỉ GỠ NGƯỜI XEM, không giết shell",
      "phien.go_ra(q)" in _than and "phien.dong()" not in _than)


# ============================================================
# 2. Công tắc + cấu hình
# ============================================================
_cu = os.environ.get("JAVIS_TERMINAL")
try:
    os.environ.pop("JAVIS_TERMINAL", None)
    check("mặc định terminal BẬT", terminal.bat() is True)
    for v in ("0", "off", "false", "no", "OFF"):
        os.environ["JAVIS_TERMINAL"] = v
        check(f"JAVIS_TERMINAL={v} -> tắt", terminal.bat() is False)
finally:
    os.environ.pop("JAVIS_TERMINAL", None)
    if _cu is not None:
        os.environ["JAVIS_TERMINAL"] = _cu

check("shell_argv() luôn trả ít nhất một lệnh", len(terminal.shell_argv()) >= 1)
check("che_do() ra 'pty' trên POSIX / 'ong' trên Windows",
      terminal.che_do() == ("ong" if os.name == "nt" else "pty"))

_st = terminal.trang_thai("/tmp")
check("trang_thai() đủ trường cho giao diện",
      all(k in _st for k in ("bat", "che_do", "shell", "cwd", "phien", "max_phien", "reap_phut")))


# ============================================================
# 3. Tiện ích: cắt bộ đệm + hàng đợi đầy
# ============================================================
_dai = ("x" * 50 + "\n") * 8000
_cat = terminal._cat_dem(_dai)
check("bộ đệm màn hình bị cắt về trong hạn mức", len(_cat) <= terminal.MAN_TOI_DA)
check("cắt ở ĐẦU DÒNG (không để lại nửa chuỗi thoát ANSI)", not _cat or _cat.startswith("x"))
check("bộ đệm ngắn thì giữ nguyên", terminal._cat_dem("abc") == "abc")


async def _thu_hang_doi():
    q = asyncio.Queue(maxsize=2)
    for i in range(5):
        terminal._day(q, {"type": "out", "data": str(i)})
    con = [q.get_nowait()["data"] for _ in range(q.qsize())]
    return con


check("hàng đợi đầy thì bỏ gói CŨ nhất, giữ gói mới (người xem chậm không làm nghẽn shell)",
      asyncio.run(_thu_hang_doi()) == ["3", "4"])


# ============================================================
# 4. Phiên thật
# ============================================================
async def _doc(q, dieu_kien, giay=6.0):
    """Gom output tới khi dieu_kien(buf) đúng, hoặc hết giờ."""
    buf = ""
    het = time.time() + giay
    while time.time() < het:
        try:
            g = await asyncio.wait_for(q.get(), timeout=0.4)
        except asyncio.TimeoutError:
            continue
        if g["type"] == "out":
            buf += g["data"]
        elif g["type"] == "exit":
            buf += f"\n<exit {g['code']}>"
        if dieu_kien(buf):
            break
    return buf


async def _phien_that():
    loop = asyncio.get_running_loop()
    p = terminal.KHO.mo("", "/tmp", 100, 30, loop)
    q = p.gan()
    p.go("echo KQ=$((6*7))\n")
    buf = await _doc(q, lambda b: "KQ=42" in b)
    check("chạy được lệnh và trả output", "KQ=42" in buf, repr(buf[-160:]))

    if terminal.CO_PTY:
        p.go("tty; stty size\n")
        buf = await _doc(q, lambda b: "30 100" in b)
        # Linux đặt tên pty là /dev/pts/N, macOS là /dev/ttysNNN - cả hai đều là pty thật.
        check("là pty THẬT (có /dev/pts hoặc /dev/ttys) chứ không phải ống",
              "/dev/pts" in buf or "/dev/ttys" in buf, repr(buf[-160:]))
        check("khổ giấy truyền đúng xuống shell (30 dòng x 100 cột)", "30 100" in buf, repr(buf[-160:]))
        p.doi_co(140, 45)
        # The resize contract is the kernel's window size of the pty: read it straight back. A broken doi_co fails here
        # on every run, with no shell timing involved.
        import fcntl, struct, termios
        rows, cols = struct.unpack("HHHH", fcntl.ioctl(p._fd, termios.TIOCGWINSZ, b"\0" * 8))[:2]
        check("đổi cỡ khung -> pty mang ngay cỡ mới (45 dòng x 140 cột)", (rows, cols) == (45, 140), (rows, cols))
        # What the shell prints is asked up to three times. A CI run (PR #1053, 05/11/2026) once got the old "30 100"
        # back from the first `stty size` although nothing in the resize path had changed, and it never reproduced
        # here in 50 runs, idle or under full CPU load. With the kernel size checked above, a stale first answer is
        # shell timing on a loaded runner, not a missed resize.
        buf = ""
        for _ in range(3):
            p.go("stty size\n")
            buf = await _doc(q, lambda b: "45 140" in b, giay=3.0)
            if "45 140" in buf:
                break
        check("đổi cỡ khung -> shell biết ngay", "45 140" in buf, repr(buf[-160:]))

    # Nối lại: y như đổi trang rồi quay về tab Code.
    p.go_ra(q)
    check("gỡ người xem KHÔNG giết shell", p.song())
    p2 = terminal.KHO.mo(p.id, "/tmp", 100, 30, asyncio.get_running_loop())
    check("mo() với id cũ trả về ĐÚNG phiên cũ", p2 is p)
    q2 = p2.gan()
    dau = await asyncio.wait_for(q2.get(), timeout=2)
    check("nối lại thì vẽ lại màn hình cũ", dau["type"] == "out" and "KQ=42" in dau["data"])

    # Trần số phiên: mở thêm cho đủ rồi đòi một cái nữa.
    #
    # Vòng ĐẾM chứ không phải `while chưa đủ phiên sống`: nếu shell trên máy đang chạy test
    # chết ngay khi mở (thiếu bash, /tmp không ghi được), vòng theo điều kiện sẽ đẻ và dọn
    # phiên chết vô hạn - test không đỏ mà TREO, kiểu hỏng tệ nhất trên CI.
    them = []
    for _ in range(terminal.MAX_PHIEN + 2):
        if len([x for x in terminal.KHO._phien.values() if x.song()]) >= terminal.MAX_PHIEN:
            break
        try:
            them.append(terminal.KHO.mo("", "/tmp", 80, 24, asyncio.get_running_loop()))
        except RuntimeError:
            break
    tran = False
    try:
        terminal.KHO.mo("", "/tmp", 80, 24, asyncio.get_running_loop())
    except RuntimeError:
        tran = True
    check(f"quá {terminal.MAX_PHIEN} phiên thì từ chối kèm lời giải thích", tran)

    # Thoát shell -> có mã thoát, và phiên chết được dọn.
    p2.go("exit 7\n")
    await _doc(q2, lambda b: "<exit" in b)
    check("shell thoát -> báo đúng mã thoát", p2.ma_thoat == 7, p2.ma_thoat)
    p2.go_ra(q2)
    terminal.KHO.don()
    check("phiên đã chết bị dọn khỏi kho", terminal.KHO.lay(p2.id) is None)

    # Dọn theo thời gian: giả vờ người xem cuối rời đi từ lâu.
    con = [x for x in terminal.KHO._phien.values() if x.song()]
    if con:
        moc = con[0]
        moc.roi_luc = time.time() - terminal.REAP_GIAY - 10
        terminal.KHO.don()
        check("phiên không ai xem quá lâu bị dọn", terminal.KHO.lay(moc.id) is None)

    pids = [x.proc.pid for x in terminal.KHO._phien.values() if x.song()]
    terminal.KHO.dong_het()
    await asyncio.sleep(1.2)
    check("dong_het() đóng sạch kho", terminal.KHO.danh_sach() == [])
    con_song = [pid for pid in pids if _con_song(pid)]
    check("đóng phiên thì tiến trình shell chết thật, không mồ côi", not con_song, con_song)


def _con_song(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


asyncio.run(_phien_that())


# ============================================================
# 5. Chống deadlock close-vs-read (vụ treo 14/08/2026)
# ============================================================
async def _dong_khong_treo_loop():
    """Vụ treo 14/08/2026: dong() từng os.close(master) ngay trên event loop trong khi thread
    đọc còn kẹt os.read cùng fd. Trên macOS, close() một fd đang có read dở sẽ ngủ chờ read
    xong → loop đứng vĩnh viễn, server phớt SIGTERM, phải kill -9. Linux không treo kiểu đó
    nên không tái hiện được trên CI - thay vào đó chốt hai BẤT BIẾN mà bản lỗi vi phạm ở mọi
    hệ: (1) dong() trả về ngay, không làm việc chặn nào trên loop; (2) mọi cú os.close(master)
    chỉ xảy ra khi shell ĐÃ CHẾT hoặc thread đọc ĐÃ THOÁT."""
    loop = asyncio.get_running_loop()
    p = terminal.Phien("test-dong-an-toan", "/tmp", 80, 24, loop)
    q = p.gan()
    p.go("echo SAN_SANG=1\n")
    await _doc(q, lambda b: "SAN_SANG=1" in b)  # shell ở prompt -> thread đọc đang kẹt os.read

    ghi = []
    goc = p._dong_fd

    def _theo_doi():
        ghi.append({
            "proc_chet": p.proc.poll() is not None,
            "doc_thoat": not (p._doc_thread and p._doc_thread.is_alive()),
            "go_thoat": not (p._go_thread and p._go_thread.is_alive()),
        })
        goc()

    p._dong_fd = _theo_doi
    t0 = time.time()
    p.dong()
    tre = time.time() - t0
    # Trần 2s chứ không 0.5s: thứ cần bác bỏ là "dong() ngồi chờ shell chết hẳn", mà cú
    # chờ đó tính bằng giây (vòng chờ ngay dưới cho hẳn 8s). 0.5s không bắt thêm được lỗi
    # nào so với 2s, chỉ thêm một chỗ đỏ oan khi máy chạy CI đang tải nặng.
    check("dong() trả về ngay, không giữ event loop", tre < TRAN_NGAY_S, f"{tre:.2f}s")

    het = time.time() + 8
    while time.time() < het and (p._fd >= 0 or p.song()):
        await asyncio.sleep(0.1)
    check("sau dong(): shell chết thật và fd master đã đóng", not p.song() and p._fd < 0,
          f"song={p.song()} fd={p._fd}")
    check("os.close(master) chỉ chạy khi shell đã chết hoặc cả hai thread đọc/ghi đã thoát "
          "(bất biến chống deadlock close-vs-read và close-vs-write)",
          bool(ghi) and all(g["proc_chet"] or (g["doc_thoat"] and g["go_thoat"]) for g in ghi),
          ghi)


if terminal.CO_PTY:
    asyncio.run(_dong_khong_treo_loop())


# ============================================================
# 6. Ghi xuống shell không được chặn loop (anh em của vụ 14/08/2026, phía GHI)
# ============================================================
async def _go_khong_chan_loop():
    """go() từng os.write(master) ngay trên event loop. Ghi vào pty master CHẶN khi bộ đệm
    input của slave đầy mà tiến trình foreground không đọc stdin - dán một khối chữ lớn vào
    lệnh đang bận là đủ - và loop bị giữ tới khi tiến trình chịu đọc. Ba bất biến chốt ở đây:
    (1) go() trả về ngay cả khi shell không đọc stdin; (2) hàng ghi đầy thì go() bỏ gói chứ
    không chặn; (3) đóng phiên đang kẹt ghi thì thread ghi tự thoát, không rò thread."""
    loop = asyncio.get_running_loop()
    p = terminal.Phien("test-go-an-toan", "/tmp", 80, 24, loop)
    q = p.gan()
    # Biến foreground thành tiến trình KHÔNG BAO GIỜ đọc stdin. Marker viết dạng tính toán
    # (N$((...)) -> N1337) để không khớp nhầm với dòng tty echo lại chính lệnh vừa gõ.
    p.go("echo N$((1000+337)); exec sleep 300\n")
    await _doc(q, lambda b: "N1337" in b)
    await asyncio.sleep(0.3)           # cho exec kịp thay shell bằng sleep

    # (1) Dán 300k NHIỀU DÒNG khi không ai đọc stdin: các dòng trọn vẹn dồn đầy bộ đệm
    # canonical của tty (4KB) là os.write lên master bị chặn - bản lỗi đứng ở đó vô hạn.
    # PHẢI nhiều dòng: một dòng đơn dài quá 4095 thì n_tty VỨT BỚT ký tự chứ không chặn
    # (đã thử, bản lỗi vẫn xanh với một dòng), tức là không tái hiện được bug. Gọi qua
    # thread phụ + join có hạn để nếu tái phát thì test ĐỎ chứ không TREO - kiểu hỏng tệ
    # nhất trên CI.
    dan = ("x" * 50 + "\n") * 6000
    t = threading.Thread(target=lambda: p.go(dan), daemon=True)
    t.start()
    t.join(2.0)
    check("go() với khối dán lớn khi shell không đọc stdin: trả về ngay, không chặn",
          not t.is_alive())

    # (2) Nhét hàng ghi cho đầy hẳn rồi go() thêm: phải về ngay (bỏ gói mới), không chặn.
    while True:
        try:
            p._go_doi.put_nowait(b"x")
        except queue.Full:
            break
    t0 = time.time()
    p.go("y")
    tre = time.time() - t0
    check("hàng ghi đầy -> go() bỏ gói mới ngay, không chặn", tre < TRAN_NGAY_S, f"{tre:.2f}s")

    # (3) Đóng phiên khi thread ghi đang kẹt giữa cú os.write: giết shell trước (trật tự đã
    # chốt ở vụ 14/08/2026) làm cú ghi nhận EIO, thread ghi phải tự thoát - không để lại một
    # thread kẹt vĩnh viễn sau mỗi phiên kiểu này.
    p.dong()
    het = time.time() + 8
    while time.time() < het and (p.song() or p._fd >= 0
                                 or (p._go_thread and p._go_thread.is_alive())):
        await asyncio.sleep(0.1)
    check("đóng phiên đang kẹt ghi: shell chết thật và fd master đã đóng",
          not p.song() and p._fd < 0, f"song={p.song()} fd={p._fd}")
    check("thread ghi tự thoát sau khi đóng phiên (không rò thread kẹt)",
          not (p._go_thread and p._go_thread.is_alive()))
    p.go_ra(q)


if terminal.CO_PTY:
    asyncio.run(_go_khong_chan_loop())


# ============================================================
# 7. Mã thoát tính xong TRƯỚC khi lên event loop
# ============================================================
async def _ma_thoat_khong_tren_loop():
    """_het() từng tự chờ tiến trình (proc.wait(timeout=1)) ngay trên event loop: shell đóng
    ống mà chưa chết hẳn là loop đứng trọn một giây. Giờ việc chờ nằm trong thread đọc và mã
    thoát được TRUYỀN SANG _het.

    Đo bằng chữ ký lời gọi chứ không đo giờ: _het phải nhận mã thoát qua tham số. Bản lỗi gọi
    _het() rỗng - tức là nó còn phải tự đi chờ trên loop. Đo giờ trên CI là mời flaky vào
    nhà, còn bất biến cấu trúc này thì đúng ở mọi tốc độ máy."""
    loop = asyncio.get_running_loop()
    p = terminal.Phien("test-wait-thread", "/tmp", 80, 24, loop)
    q = p.gan()
    goc = p._het
    goi = []

    def _het_theo_doi(*a, **kw):
        goi.append({"args": a, "tren_loop": threading.get_ident()})
        return goc(*a, **kw)

    p._het = _het_theo_doi
    p.go("exit 5\n")
    await _doc(q, lambda b: "<exit" in b)
    check("mã thoát vẫn về đúng qua đường mới", p.ma_thoat == 5, p.ma_thoat)
    check("_het nhận sẵn mã thoát qua tham số (việc chờ tiến trình đã xong ngoài loop)",
          bool(goi) and all(g["args"] and g["args"][0] == 5 for g in goi), goi)
    p.go_ra(q)
    p.dong()


asyncio.run(_ma_thoat_khong_tren_loop())


# ============================================================
# 8. Nhánh ỐNG (Windows) - ép chạy trên mọi hệ, vì không ai ngồi Linux thử được nhánh này
# ============================================================
async def _nhanh_ong():
    that = terminal.CO_PTY
    terminal.CO_PTY = False
    try:
        check("ép CO_PTY=False -> che_do() báo 'ong'", terminal.che_do() == "ong")
        loop = asyncio.get_running_loop()
        p = terminal.Phien("test-ong", "/tmp", 80, 24, loop)
        check("phiên ống mở được", p.song() and p.che_do == "ong")
        q = p.gan()
        p.go("echo ONG=$((3*5))\n")
        buf = await _doc(q, lambda b: "ONG=15" in b)
        check("chế độ ống vẫn chạy được lệnh", "ONG=15" in buf, repr(buf[-160:]))
        p.doi_co(120, 40)
        check("đổi cỡ ở chế độ ống không làm nổ gì (không có khổ giấy để báo)", p.cols == 120)
        p.dong()
        await asyncio.sleep(0.8)
        check("đóng phiên ống -> tiến trình chết", not p.song())
    finally:
        terminal.CO_PTY = that


if os.name != "nt":
    asyncio.run(_nhanh_ong())

# ============================================================
# 6. Mở shell không bao giờ treo server (vụ treo 20/12/2026)
# ============================================================
# Bản lỗi: Popen(preexec_fn=...) gọi thẳng trên event loop. preexec_fn bắt CPython chạy mã
# Python (kèm mọi hook os.register_at_fork) trong tiến trình con giữa fork và exec; một thread
# khác đang giữ khoá đúng lúc fork là con kẹt, Popen bên cha chờ mãi, loop đứng, /health im.
TERMINAL_SRC = (SERVER / "terminal.py").read_text(encoding="utf-8")
_code_only = "\n".join(line.split("#", 1)[0] for line in TERMINAL_SRC.splitlines())
check("terminal.py KHÔNG dùng preexec_fn (không chạy Python giữa fork và exec)",
      "preexec_fn=" not in _code_only)
check("WS terminal mở shell qua open_async (fork/exec ngoài event loop)",
      "terminal.KHO.open_async(" in _than and "terminal.KHO.mo(" not in _than)


def _fork_lock_probe() -> tuple[bool, str]:
    """Mở một phiên trong tiến trình Python RIÊNG có hook at-fork cần một khoá đang bị thread
    khác giữ. Bản preexec_fn treo ở đây vĩnh viễn; bản đúng không chạy hook nào trong con."""
    import subprocess as sp
    code = (
        "import asyncio, os, sys, threading, time\n"
        f"sys.path.insert(0, {str(SERVER)!r})\n"
        "import terminal\n"
        "held = threading.Lock()\n"
        "os.register_at_fork(after_in_child=held.acquire)\n"
        "def hold():\n"
        "    with held:\n"
        "        time.sleep(60)\n"
        "threading.Thread(target=hold, daemon=True).start()\n"
        "time.sleep(0.2)\n"
        "async def main():\n"
        "    p = terminal.Phien('probe', '/tmp', 80, 24, asyncio.get_running_loop())\n"
        "    q = p.gan()\n"
        "    p.go('echo PROBE=$((20+22))\\n')\n"
        "    buf = ''\n"
        "    end = time.monotonic() + 15\n"
        "    while 'PROBE=42' not in buf and time.monotonic() < end:\n"
        "        try:\n"
        "            g = await asyncio.wait_for(q.get(), timeout=0.5)\n"
        "        except asyncio.TimeoutError:\n"
        "            continue\n"
        "        buf += g.get('data', '')\n"
        "    p.dong()\n"
        "    print('PROBE_OK' if 'PROBE=42' in buf else 'PROBE_NO_OUTPUT: ' + repr(buf[-200:]), flush=True)\n"
        "asyncio.run(main())\n"
        # os._exit: thread giữ khoá còn ngủ 60 giây, đừng chờ nó. flush ở trên vì _exit không xả đệm.
        "os._exit(0)\n"
    )
    try:
        r = sp.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=40)
    except sp.TimeoutExpired:
        return False, "treo quá 40 giây"
    return "PROBE_OK" in r.stdout, f"rc={r.returncode} " + (r.stdout + r.stderr)[-300:]


def _helper_gives_ctty() -> tuple[bool, str]:
    """Tiến trình chạy qua _spawn_argv phải có controlling terminal: mở được /dev/tty.

    Đo thẳng cái helper làm (TIOCSCTTY), không qua shell: bash trên Linux có lúc tự nhận tty
    nên Ctrl-C ở trên vẫn chạy kể cả khi helper hỏng, còn shell khác và macOS thì không."""
    import pty as _pty
    import subprocess as sp
    master, slave = _pty.openpty()
    try:
        r = sp.run(terminal._spawn_argv([sys.executable, "-c",
                                         "import os; os.open('/dev/tty', os.O_RDWR); print('CTTY' + '_OK')"]),
                   stdin=slave, stdout=sp.PIPE, stderr=sp.STDOUT, text=True,
                   start_new_session=True, timeout=15)
    finally:
        os.close(slave)
        os.close(master)
    # Chữ dấu hiệu ghép lúc chạy: traceback in lại dòng mã, nên chữ nằm sẵn trong mã sẽ khớp nhầm.
    return r.returncode == 0 and "CTTY_OK" in r.stdout, r.stdout[-200:]


async def _ctrl_c_and_off_loop_open():
    if terminal.CO_PTY:
        ok, detail = _helper_gives_ctty()
        check("helper nhận pty làm controlling terminal (mở được /dev/tty)", ok, detail)
        loop = asyncio.get_running_loop()
        p = terminal.Phien("ctrl-c", "/tmp", 80, 24, loop)
        q = p.gan()
        p.go("sleep 30; echo SLEPT$((1+1))\n")
        await asyncio.sleep(0.5)
        t0 = time.monotonic()
        p.go("\x03")
        p.go("echo AFTER=$((40+2))\n")
        buf = await _doc(q, lambda b: "AFTER=42" in b, giay=5.0)
        check("Ctrl-C giết đúng lệnh đang chạy (pty là controlling terminal của shell)",
              "AFTER=42" in buf and "SLEPT2" not in buf and time.monotonic() - t0 < 4, repr(buf[-200:]))
        p.dong()

    # Tạo shell chậm (giả lập fork/exec kẹt) không được làm loop đứng: chỉ người mở phải chờ.
    real = terminal.Phien

    class SlowSession(real):
        def __init__(self, *a, **kw):
            time.sleep(1.5)
            super().__init__(*a, **kw)

    terminal.Phien = SlowSession
    ticks = 0

    async def ticker():
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(0.05)

    tick_task = asyncio.create_task(ticker())
    kho = terminal.Kho()
    try:
        p = await kho.open_async("", "/tmp", 80, 24)
        check("open_async: tạo shell chậm 1.5 giây mà event loop vẫn chạy (không chặn loop)",
              ticks >= 15, f"ticks={ticks}")
        check("open_async trả về phiên sống", p.song())
        p2 = await kho.open_async(p.id, "/tmp", 80, 24)
        check("open_async với id cũ nối lại đúng phiên cũ", p2 is p)
    finally:
        terminal.Phien = real
        tick_task.cancel()
        kho.dong_het()


if os.name != "nt":
    asyncio.run(_ctrl_c_and_off_loop_open())
    if terminal.CO_PTY:
        ok, detail = _fork_lock_probe()
        check("mở terminal khi một thread khác đang giữ khoá at-fork: không treo, shell chạy", ok, detail)

print()
if _fails:
    print(f"{len(_fails)} test HỎNG: " + ", ".join(_fails))
    sys.exit(1)
print("Tất cả test terminal đã qua.")
