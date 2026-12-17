"""Việc chạy nền engine bỏ lại: Javis nhận theo dõi, xong tự báo, tự làm tiếp (0.64.66).

Chủ repo báo 2026-09-27: "Đang render nền, xong mình ghép tiếng và gửi video" rồi im; video xong
lúc 14:57, tới 16:14 hỏi "xong video chưa" mới biết. Test dựng lại đúng cơ chế bằng TIẾN TRÌNH
THẬT: một "engine" chạy session riêng, bật lệnh ngầm rồi thoát.

    python tests/run.py tien_trinh_nen
"""
import os
import sys
import tempfile
import time

from _paths import ROOT, SERVER  # noqa: E402,F401

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-ttn-")
import asyncio  # noqa: E402
import subprocess  # noqa: E402

import background_status  # noqa: E402
import tien_trinh_nen as T  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


if os.name == "nt":
    print("BỎ QUA: Windows không có nhóm tiến trình, mọi hàm là no-op.")
    sys.exit(0)

WD = tempfile.mkdtemp(prefix="javis-ttn-wd-")


def engine_bo_lai(lenh: str) -> int:
    """Giả một engine CLI: chạy session riêng (y như claude_cli/grok/agy), bật lệnh ngầm rồi thoát."""
    p = subprocess.Popen(["sh", "-c", "(" + lenh + ") &\nexit 0"], cwd=WD, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    p.wait()
    return p.pid


# ---- 1. Engine bỏ lại lệnh ngầm: hết lượt thì được nhận theo dõi ----
pid = engine_bo_lai("sleep 1.5; echo xong > video.mp4")
T.ghi_nhom("chat:abc:1", pid)
T.dat_loi_dan("web:abc", "ghép tiếng, kiểm tra, gửi video")
ds = T.nhan_nuoi_theo_tag("chat:abc:1", WD, "web:abc", hua=False)
check("lệnh ngầm còn sống được nhận theo dõi", len(ds) == 1, ds)
v = ds[0] if ds else {}
check("mô tả là lệnh thật chứ không phải vỏ sh", "sleep" in v.get("mo_ta", "") or "sh" in v.get("mo_ta", ""), v.get("mo_ta"))
check("lời dặn op=then gắn vào việc và bật lượt nối tiếp",
      v.get("sau_khi_xong") == "ghép tiếng, kiểm tra, gửi video" and v.get("noi_tiep") is True)
check("việc đang chạy hiện trong danh sách của khung chat", len(T.dang_chay("web:abc")) == 1)
check("chưa xong thì nhịp theo dõi không báo gì", T.kiem_mot_luot() == [])

# Dải trạng thái và cổng hứa suông thấy việc này.
view = background_status.active_view([], [], [], chat_id="web:abc", jobs=T.dang_chay())
check("dải trạng thái đếm việc chạy nền là đang chạy",
      view["running_count"] == 1 and view["items"][0]["kind"] == "job" and view["items"][0]["mine"])
check("có việc chạy nền thì KHÔNG coi lời hứa là hứa suông", background_status.has_pending_work(view))

time.sleep(2.2)
xong = T.kiem_mot_luot()
check("nhóm chết hết thì báo xong đúng một lần", len(xong) == 1 and xong[0]["trang_thai"] == "xong", xong)
check("báo xong kèm file mới sinh ra (video.mp4)",
      bool(xong) and any(f.endswith("video.mp4") for f in xong[0].get("file_moi") or []),
      xong[0].get("file_moi") if xong else "")
check("nhịp sau không báo lại", T.kiem_mot_luot() == [])
check("hết việc thì danh sách đang chạy rỗng", T.dang_chay("web:abc") == [])

# ---- 2. Engine không bỏ lại gì: không nhận, và lời dặn bị bỏ ----
p = subprocess.Popen(["sh", "-c", "exit 0"], start_new_session=True)
p.wait()
T.ghi_nhom("chat:def:1", p.pid)
T.dat_loi_dan("web:def", "gửi file")
check("không còn lệnh ngầm thì không nhận gì", T.nhan_nuoi_theo_tag("chat:def:1", WD, "web:def") == [])
check("lời dặn không có việc để gắn thì bị bỏ, không treo sang lượt sau", "web:def" not in T._LOI_DAN)

# ---- 3. Câu trả lời có hứa thì tự bật lượt nối tiếp dù model không dặn ----
pid = engine_bo_lai("sleep 5")
T.ghi_nhom("chat:ghi:1", pid)
ds = T.nhan_nuoi_theo_tag("chat:ghi:1", WD, "web:ghi", hua=True)
check("lời hứa trong câu trả lời bật lượt nối tiếp", len(ds) == 1 and ds[0]["noi_tiep"] is True)

# ---- 4. Dặn muộn (lượt sau) thì gắn vào việc đang chạy ----
g = T.gan_loi_dan_cho_viec_dang_chay("web:ghi", "gửi video")
check("dặn muộn gắn vào việc đang chạy", bool(g) and g.get("sau_khi_xong") == "gửi video")

# ---- 5. Dừng một việc ----
T.huy(ds[0]["id"])
time.sleep(0.5)
xong = T.kiem_mot_luot()
check("dừng việc thì nhóm chết và báo 'huy'", len(xong) == 1 and xong[0]["trang_thai"] == "huy", xong)

# ---- 6. Callback async được gọi ----
nhan = []


async def cb(v):
    nhan.append(v["id"])

T.dat_khi_xong(cb)
asyncio.run(T._goi_khi_xong({"id": "jtest"}))
check("callback báo xong (async) được gọi", nhan == ["jtest"])

# ---- 7. Lượt lỗi/bị dừng: bỏ ghi nhớ tag ----
T.ghi_nhom("chat:zzz:1", 999999)
T.bo_tag("chat:zzz:1")
check("bo_tag dọn tag của lượt không tới bước nhận nuôi", "chat:zzz:1" not in T._NHOM_THEO_TAG)

# ---- 8. Sổ sống sót qua khởi động lại ----
T._VIEC.clear()
T._nap()
check("sổ việc nạp lại được từ đĩa", len(T._VIEC) >= 2)

# ---- 9. Bộ bắt lời hứa: đúng các câu trong đoạn chat chủ repo gửi ----
bat = background_status.detect_promise
check("bắt 'Đang render nền, xong mình ghép tiếng và gửi video.'",
      bool(bat("Đang render nền, xong mình ghép tiếng và gửi video.")))
check("bắt 'khoảng 5 phút nữa xong'", bool(bat("Em đang render, khoảng 5 phút nữa xong.")))
check("bắt câu tiếng Anh 'once it is done I will send'",
      bool(bat("Rendering in the background, once it is done I will add audio and send it.")))
check("KHÔNG bắt câu giao hàng ngay 'Xong rồi, em gửi anh file đây.'",
      bat("Xong rồi, em gửi anh file đây.") == "")
check("KHÔNG bắt câu báo kết quả 'Xong rồi anh. Video đã có đủ hình'",
      bat("Xong rồi anh. Video đã có đủ hình và giọng đọc, file hoàn chỉnh lúc 14:57.") == "")

# ---- 9b. Tiến trình phụ của engine (máy chủ MCP) không bị nhận nhầm là việc nền ----
_mcp = os.path.join(WD, "mcp-server-demo")
with open(_mcp, "w") as f:
    f.write("#!/bin/sh\nsleep 3\n")
os.chmod(_mcp, 0o755)
pid = engine_bo_lai("./mcp-server-demo")
T.ghi_nhom("chat:mcp:1", pid)
check("co_nhom_song thấy nhóm còn sống mà không lấy khỏi sổ", T.co_nhom_song("chat:mcp:1")
      and "chat:mcp:1" in T._NHOM_THEO_TAG)
check("nhóm chỉ gồm tiến trình MCP thì không nhận nuôi",
      T.nhan_nuoi_theo_tag("chat:mcp:1", WD, "web:mcp") == [])

# ---- 9c. #2279: a helper a TOOL keeps for itself (HyperFrames' warmCheck.js) is not the owner's work ----
_hf = os.path.join(WD, "node_modules", "hyperframes", "dist")
os.makedirs(_hf, exist_ok=True)
with open(os.path.join(_hf, "warmCheck.js"), "w") as f:
    f.write("#!/bin/sh\nsleep 3\n")
os.chmod(os.path.join(_hf, "warmCheck.js"), 0o755)
pid = engine_bo_lai("./node_modules/hyperframes/dist/warmCheck.js 300000")
T.ghi_nhom("chat:hf:1", pid)
check("#2279: the warm-keeping helper HyperFrames leaves behind is not adopted, even after a promise",
      T.nhan_nuoi_theo_tag("chat:hf:1", WD, "web:hf", hua=True) == [])
check("helper patterns: tool daemons yes, the owner's own build no",
      T.is_tool_helper("node /x/node_modules/hyperframes/dist/warmCheck.js 300000")
      and T.is_tool_helper("/x/esbuild --service=0.21.5 --ping")
      and T.is_tool_helper("java -cp g.jar org.gradle.launcher.daemon.bootstrap.GradleDaemon 8.7")
      and not T.is_tool_helper("npx hyperframes render out.mp4")
      and not T.is_tool_helper("./gradlew build")
      and not T.is_tool_helper("node render.js"))
# A record a version without this check adopted (the reporter's tien_trinh_nen.json held many): dropped in silence.
T._VIEC["jold2279"] = {"id": "jold2279", "pgid": 999999, "mo_ta": "node /x/hyperframes/dist/warmCheck.js 300000",
                       "cwd": WD, "brain_root": WD, "chat_id": "web:hf", "bat_dau": time.time() - 400,
                       "trang_thai": "run", "sau_khi_xong": "", "noi_tiep": True, "do_sau": 0}
check("an old warmCheck record ends without a report or a follow-up turn",
      all(v.get("id") != "jold2279" for v in T.kiem_mot_luot()) and "jold2279" not in T._VIEC)

# ---- 9d. #2446: git's fsmonitor daemon, started by the Claude Code CLI through its sh wrapper, is not the owner's work
_git = os.path.join(WD, "git")
with open(_git, "w") as f:
    f.write("#!/bin/sh\nsleep 3\n")
os.chmod(_git, 0o755)
# The CLI's wrapper: sh -c 'exec 3<&0; "$@" & ...' sh git <args>. The git arguments stay on the root's command line.
_FSMON = ("sh -c 'exec 3<&0; \"$@\" & watcher=$!; wait' sh ./git -c protocol.ext.allow=never "
          "-c core.alternateRefsCommand=true -c core.hooksPath=/dev/null -c submodule.recurse=false "
          "-c core.fsmonitor=false -c gc.auto=0 fsmonitor--daemon run")
check("#2446: helper pattern matches git's fsmonitor daemon, not the owner's own git commands",
      T.is_tool_helper("/opt/homebrew/bin/git -c a=b fsmonitor--daemon run --detach --ipc-threads=8")
      and T.is_tool_helper(_FSMON)
      and not T.is_tool_helper("git status")
      and not T.is_tool_helper("git fsmonitor--daemon status")
      and not T.is_tool_helper("git push origin main"))
pid = engine_bo_lai(_FSMON)
T.ghi_nhom("chat:fsmon:1", pid)
time.sleep(0.2)
check("#2446: the fsmonitor daemon group is alive and not adopted, even after a promise",
      T.nhom_con_song(pid) and T.nhan_nuoi_theo_tag("chat:fsmon:1", WD, "web:fsmon", hua=True) == [])
# Without /proc (macOS) members come from `ps`: each needs its parent, or a plain child (here `sleep`) counts as a root.
_orig_path = T.Path
T.Path = lambda x, *a: _orig_path("/nonexistent-proc-2446") if str(x) == "/proc" else _orig_path(x, *a)
try:
    _ps = T._thanh_vien(pid)
finally:
    T.Path = _orig_path
check("#2446: the ps fallback gives each member its parent and state",
      bool(_ps) and all("ppid" in m and "state" in m for m in _ps), _ps)
check("#2446: through ps too, the fsmonitor group is a helper (its `sleep` child is not a root)",
      T.is_engine_helper(_ps), _ps)
# A record an older version adopted: its description is cut before "fsmonitor--daemon run". Dropped in silence.
T._VIEC["jold2446"] = {"id": "jold2446", "pgid": pid, "mo_ta": T.mo_ta_lenh(T._thanh_vien(pid)),
                       "cwd": WD, "brain_root": WD, "chat_id": "web:fsmon", "bat_dau": time.time() - 30,
                       "trang_thai": "run", "sau_khi_xong": "", "noi_tiep": True, "do_sau": 0}
check("#2446: an old fsmonitor record ends without a report or a follow-up turn",
      all(v.get("id") != "jold2446" for v in T.kiem_mot_luot()) and "jold2446" not in T._VIEC)
try:
    os.killpg(pid, 15)
except Exception:
    pass
# Durations follow the screen language too (the finish report carries one).
_tok = T.localefmt.dat_ngon_ngu_yeu_cau("en")
try:
    _en = (T.thoi_luong(42), T.thoi_luong(250), T.thoi_luong(1200), T.thoi_luong(3700))
finally:
    T.localefmt.bo_ngon_ngu_yeu_cau(_tok)
_tok = T.localefmt.dat_ngon_ngu_yeu_cau("vi")
try:
    _vi = (T.thoi_luong(42), T.thoi_luong(250), T.thoi_luong(1200), T.thoi_luong(3700))
finally:
    T.localefmt.bo_ngon_ngu_yeu_cau(_tok)
check("#2446: durations in English", _en == ("42 s", "4 min 10 s", "20 min", "1 h 1 min"), _en)
check("#2446: durations in Vietnamese unchanged", _vi == ("42 giây", "4 phút 10 giây", "20 phút", "1 giờ 1 phút"), _vi)

# ---- 10. Engine có shell đều ghi nhóm tiến trình ----
for f in ("claude_cli.py", "grok_cli.py", "antigravity_cli.py"):
    src = (SERVER / f).read_text(encoding="utf-8")
    check(f"{f} ghi nhóm tiến trình cho tien_trinh_nen", "tien_trinh_nen.ghi_nhom(self.tag, proc.pid)" in src)

MAIN = (SERVER / "main.py").read_text(encoding="utf-8")
i_nuoi = MAIN.find("_cau_nuoi = await _nhan_nuoi_tien_trinh(\n                        turn_tag")
i_hua = MAIN.find("_canh_bao = await _canh_bao_hua_suong(\n                        brain, WEB_CHAT_PREFIX")
check("khung chat web nhận theo dõi TRƯỚC khi xét hứa suông", 0 < i_nuoi < i_hua, (i_nuoi, i_hua))
check("lượt nối tiếp không chặn vòng theo dõi (create_task)",
      "t = asyncio.create_task(runner(" in MAIN)

if fails:
    raise SystemExit(f"\nFAIL - test_tien_trinh_nen: {len(fails)} lỗi")
print("\nOK - test_tien_trinh_nen: tất cả pass")
