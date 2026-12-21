"""Việc nền chạy bằng ChatGPT phải đọc/ghi được file trong Docker.

    python tests/run.py codex_sandbox_docker      (KHÔNG mạng, không spawn codex)

Chủ repo báo 2026-08-07 kèm ảnh Telegram: loop "[CK] Tin Hot Chứng Khoán" chạy bằng ChatGPT,
mọi lệnh đọc/ghi file đều trả `bwrap: Failed to make / slave: Permission denied`, và bản báo
cáo gửi về là một bài dài model tự kể lại nỗi bối rối của nó.

Nguyên nhân nằm NGOÀI Javis. Codex bọc mọi lệnh đọc/ghi file của nó bằng bubblewrap, mà
bubblewrap cần tạo được user namespace + đổi propagation của `/`. Container Javis chạy user
thường, không có CAP_SYS_ADMIN, và Ubuntu 24.04 còn chặn user namespace không đặc quyền bằng
AppArmor. Nên trong Docker, hai mức rào `read-only` (mode suggest) và `workspace-write` (mode
auto) của Codex KHÔNG BAO GIỜ khởi động được. Loop tạo từ chat mặc định là suggest, nên mọi
việc nền chạy bằng ChatGPT trong Docker đều câm theo đúng kiểu này. Chạy bằng Claude thì không
sao vì Javis chặn theo TỪNG TOOL qua chính SDK, không cần bubblewrap.

Chủ repo chốt hướng xử lý (2026-08-07): ảnh Docker tắt rào riêng của Codex, để chính container
làm rào. Test này khoá ba thứ:
  1. cờ `JAVIS_CODEX_SANDBOX` đổi được bản đồ mức quyền → cờ sandbox của Codex
  2. ảnh Docker THẬT SỰ đặt cờ đó (không thì bản vá chỉ nằm trên giấy)
  3. Javis nhận ra dấu vết bwrap và dán lời giải thích vào chính bản báo cáo, thay vì để chủ
     đọc một bài model tự kể chuyện
"""
import os
import sys
import tempfile
from pathlib import Path

from _paths import ROOT, SERVER  # noqa: E402,F401

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-codexsb-"))
os.environ.pop("JAVIS_CODEX_SANDBOX", None)     # test tự đặt, đừng để môi trường máy chen vào

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import claude_cli  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


# ---- 1. Bản đồ mức quyền → cờ sandbox ----
def _ban_do():
    return {m: claude_cli.codex_sandbox_cho_mode(m) for m in ("suggest", "auto", "full")}


check("mặc định (không đặt cờ): giữ nguyên rào theo mức quyền",
      _ban_do() == {"suggest": "read-only", "auto": "workspace-write", "full": None})

for tat in ("off", "OFF", "0", "false", "none"):
    os.environ["JAVIS_CODEX_SANDBOX"] = tat
    check(f"JAVIS_CODEX_SANDBOX={tat!r} → bỏ rào ở MỌI mức",
          _ban_do() == {"suggest": None, "auto": None, "full": None})

os.environ["JAVIS_CODEX_SANDBOX"] = "auto"
check("JAVIS_CODEX_SANDBOX=auto → bật lại rào như cũ",
      _ban_do() == {"suggest": "read-only", "auto": "workspace-write", "full": None})
os.environ["JAVIS_CODEX_SANDBOX"] = "linh tinh"
check("giá trị lạ → giữ hành vi mặc định chứ không nổ",
      _ban_do()["suggest"] == "read-only")
os.environ.pop("JAVIS_CODEX_SANDBOX", None)

check("mức lạ (không có trong bản đồ) → không đặt rào, không nổ",
      claude_cli.codex_sandbox_cho_mode("mức-chưa-có") is None
      and claude_cli.codex_sandbox_cho_mode("") is None)


# ---- 2. Đường dây thật: aux_engine phải đi qua hàm này, không đọc dict cứng ----
import aux_engine  # noqa: E402


class _Vo:
    cwd = None
    tag = "loop"
    system_prompt = None
    javis_vault = None
    javis_mode = "suggest"


os.environ["JAVIS_CODEX_SANDBOX"] = "off"
cc = aux_engine._build_codex({"model": "gpt-5.5"}, _Vo(), "suggest", "loop")
check("loop mode suggest + cờ off → CodexCLI không nhận cờ --sandbox", cc.sandbox is None)
check("argv không còn --sandbox, và dùng đường bypass", "--sandbox" not in cc._build_args()
      and "--dangerously-bypass-approvals-and-sandbox" in cc._build_args())
os.environ["JAVIS_CODEX_SANDBOX"] = "auto"
cc2 = aux_engine._build_codex({"model": "gpt-5.5"}, _Vo(), "suggest", "loop")
check("cờ auto → loop suggest vẫn chạy read-only như cũ", cc2.sandbox == "read-only")
check("argv có --sandbox read-only kèm không hỏi duyệt",
      "--sandbox" in cc2._build_args() and "read-only" in cc2._build_args()
      and "never" in cc2._build_args())
os.environ.pop("JAVIS_CODEX_SANDBOX", None)


# ---- 3. Ảnh Docker phải THẬT SỰ tắt rào, không thì bản vá chỉ nằm trên giấy ----
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
check("Dockerfile đặt JAVIS_CODEX_SANDBOX=off", "ENV JAVIS_CODEX_SANDBOX=off" in DOCKERFILE)
check("Dockerfile nói rõ vì sao (bubblewrap không chạy nổi trong container)",
      "bubblewrap" in DOCKERFILE and "CAP_SYS_ADMIN" in DOCKERFILE)
check("Dockerfile nói rõ ĐÁNH ĐỔI, không lặng lẽ hạ rào",
      "suggest" in DOCKERFILE and "MCP Hub" in DOCKERFILE)
# Chú thích phải nằm NGOÀI khối ENV nối dòng: chen vào giữa các dòng nối bằng "\" là trò may
# rủi theo phiên bản trình dựng, mà hỏng Dockerfile thì VPS không cập nhật được nữa.
_khoi_env = DOCKERFILE[DOCKERFILE.index("ENV JAVIS_HOST"):DOCKERFILE.index("ENV JAVIS_CODEX_SANDBOX")]
_noi_dong = _khoi_env[:_khoi_env.rindex("\\") + 1] if "\\" in _khoi_env else ""
check("không chen chú thích vào giữa khối ENV nối dòng",
      not any(d.strip().startswith("#") for d in _noi_dong.split("\n")))


# ---- 4. Nhận ra dấu vết bwrap và nói ra bằng tiếng người ----
DAU_VET = ('{"type":"item.completed","item":{"type":"command_execution","aggregated_output":'
           '"bwrap: Failed to make / slave: Permission denied\\n"}}')
check("nhận ra dấu vết bwrap trong dòng thô của Codex",
      bool(claude_cli._SANDBOX_HONG.search(DAU_VET)))
check("không bắt nhầm một lượt chạy bình thường",
      not claude_cli._SANDBOX_HONG.search('{"item":{"type":"command_execution",'
                                          '"aggregated_output":"đã ghi xong báo cáo"}}'))
blocked = {"type": "command_execution", "aggregated_output": "bwrap: Failed to make / slave"}
for item, expected in [(blocked, True), (dict(blocked, exit_code=0), False),
                       (dict(blocked, type="agent_message"), False)]:
    check("only a failed sandbox command triggers the warning " + str(item),
          claude_cli._codex_sandbox_failed({"type": "item.completed", "item": item}) is expected)
NOTE = claude_cli._NOTE_SANDBOX_HONG
check("lời giải thích nói đúng thủ phạm chứ không đổ cho lượt chạy",
      "container" in NOTE and "không phải lỗi của lượt chạy" in NOTE)
check("lời giải thích chỉ đủ HAI lối ra thật",
      "JAVIS_CODEX_SANDBOX=off" in NOTE and "Claude" in NOTE)
check("lời giải thích không dùng em dash (luật CLAUDE.md)", "—" not in NOTE)

SRC = (SERVER / "claude_cli.py").read_text(encoding="utf-8")
check("lời giải thích được dán vào chính bản báo cáo cuối lượt",
      "_NOTE_SANDBOX_HONG" in SRC.split("turn.completed")[1][:600])
check("aux_engine gọi hàm chung, không đọc lại dict cứng",
      "codex_sandbox_cho_mode(" in (SERVER / "aux_engine.py").read_text(encoding="utf-8"))

check("lời giải thích chỉ đúng chỗ ghi cờ (.env) và nhắc khởi động lại",
      ".env" in NOTE and "khởi động lại" in NOTE
      and ".env" in claude_cli._NOTE_SANDBOX_HONG_EN and "restart" in claude_cli._NOTE_SANDBOX_HONG_EN)
check("lời giải thích nói cả máy cài thẳng (Ubuntu 24.04), không chỉ container",
      "Ubuntu 24.04" in NOTE and "Ubuntu 24.04" in claude_cli._NOTE_SANDBOX_HONG_EN)
check("lời giải thích nói rõ đánh đổi khi tắt rào",
      "MCP Hub" in NOTE and "MCP Hub" in claude_cli._NOTE_SANDBOX_HONG_EN)
check("bản tiếng Anh không dùng em dash", "—" not in claude_cli._NOTE_SANDBOX_HONG_EN)


# ---- 5. install.sh dò rào của Codex trên máy cài thẳng (khách báo 30/11/2026) ----
# A native install on Ubuntu 24.04 hit the same bwrap failure as Docker, and the docs said "outside Docker, keep auto".
# install.sh now asks Codex itself and writes the flag only when the sandbox really fails. Run the real function
# against a fake `codex` so the three outcomes stay as designed.
import shutil  # noqa: E402
import subprocess  # noqa: E402

INSTALL = (ROOT / "install.sh").read_text(encoding="utf-8")
check("install.sh có bước dò rào Codex và gọi nó",
      "codex_sandbox_probe() {" in INSTALL and "\ncodex_sandbox_probe\n" in INSTALL)
_start = INSTALL.index("codex_sandbox_probe() {")
_probe_fn = INSTALL[_start:INSTALL.index("\n}\n", _start) + 3]
check("bước dò chạy bằng tài khoản chạy Javis (as_user), không phải root",
      "as_user timeout 60 codex sandbox -- true" in _probe_fn)
check("bước dò giữ giá trị chủ máy đã đặt", "JAVIS_CODEX_SANDBOX[[:space:]]*=" in _probe_fn
      and "return 0" in _probe_fn.split("JAVIS_CODEX_SANDBOX[[:space:]]*=")[1].split("\n")[0])
check("bước dò nằm SAU khi tạo .env", INSTALL.index("cp env.example .env") < INSTALL.index("\ncodex_sandbox_probe\n"))


def _run_probe(codex_body, env_text):
    with tempfile.TemporaryDirectory(prefix="javis-probe-") as d:
        d = Path(d)
        (d / "bin").mkdir()
        fake = d / "bin" / "codex"
        fake.write_text("#!/bin/sh\n" + codex_body + "\n", encoding="utf-8")
        fake.chmod(0o755)
        (d / ".env").write_text(env_text, encoding="utf-8")
        script = ("set -euo pipefail\nok(){ echo \"OK $*\"; }\nwarn(){ echo \"WARN $*\"; }\n"
                  "as_user(){ \"$@\"; }\n" + _probe_fn + "codex_sandbox_probe\n")
        env = dict(os.environ, PATH=f"{d / 'bin'}:{os.environ.get('PATH', '')}")
        r = subprocess.run(["bash", "-c", script], cwd=d, env=env, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr, (d / ".env").read_text(encoding="utf-8")


if sys.platform.startswith("linux") and shutil.which("bash") and shutil.which("timeout"):
    BROKEN = "echo 'bwrap: No permissions to create a new namespace' >&2; exit 1"
    rc, out, env_after = _run_probe(BROKEN, "JAVIS_HOST=127.0.0.1\n")
    check("rào hỏng → ghi JAVIS_CODEX_SANDBOX=off vào .env và cảnh báo đánh đổi",
          rc == 0 and "\nJAVIS_CODEX_SANDBOX=off\n" in env_after and "Trade-off" in out)
    check("rào hỏng → không làm mất dòng cũ của .env", env_after.startswith("JAVIS_HOST=127.0.0.1\n"))

    rc, out, env_after = _run_probe("exit 0", "JAVIS_HOST=127.0.0.1\n")
    check("rào chạy được → .env giữ nguyên", rc == 0 and "JAVIS_CODEX_SANDBOX" not in env_after)

    rc, out, env_after = _run_probe(BROKEN, "JAVIS_CODEX_SANDBOX=auto\n")
    check("chủ máy đã đặt giá trị → giữ nguyên, kể cả khi rào hỏng",
          rc == 0 and env_after == "JAVIS_CODEX_SANDBOX=auto\n")

    rc, out, env_after = _run_probe("echo 'network error' >&2; exit 1", "")
    check("lỗi khác (không phải bwrap) → không đụng .env, không làm hỏng lần cài",
          rc == 0 and "JAVIS_CODEX_SANDBOX" not in env_after)
else:
    print("skip install.sh probe run (not Linux)")


if _fails:
    raise SystemExit(f"\nFAIL - test_codex_sandbox_docker: {len(_fails)} lỗi: {_fails}")
print("\nOK - test_codex_sandbox_docker: tất cả pass")
