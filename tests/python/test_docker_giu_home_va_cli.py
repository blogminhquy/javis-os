"""Đăng nhập agy sống qua update image + thẻ Models nói thật khi máy thiếu binary CLI.

    python tests/run.py docker_giu_home_va_cli     (KHÔNG mạng)

Hai báo cáo 16/08:
1. "Mỗi lần cập nhật là mất đăng nhập Antigravity" - agy do user tự cài vào ~/.local/bin,
   đăng nhập nằm trong ~/.antigravity / ~/.config, mà HOME của container KHÔNG nằm trên
   volume nào (chỉ /data, /brains, ~/.claude, ~/.codex). Update = container mới = HOME
   mới tinh → bay cả binary lẫn đăng nhập, lần nào cũng vậy. Fix: entrypoint link các
   thư mục đó vào /data/home (volume sẵn có, KHÔNG cần user sửa compose).
2. "Người mới cài không có codex... kết nối được nhưng không sử dụng được" - hai lỗ:
   image từng phát hành với codex cài best-effort (lỗi bị nuốt bằng `|| echo`), và thẻ
   Codex báo "Đã kết nối" thuần theo OAuth token (Javis tự lo, không cần binary) nên
   thiếu binary vẫn xanh, vào chat mới vỡ. Fix: build thiếu codex phải ĐỎ, và thẻ
   Models lộ cli_found để cảnh báo ngay tại chỗ.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


EP = ROOT / "docker" / "entrypoint.sh"
check("có docker/entrypoint.sh", EP.is_file())
check("entrypoint có quyền thực thi (git giữ bit +x)", os.access(EP, os.X_OK))


def chay_ep(home, persist, cmd=("sh", "-c", "echo DA_CHAY"), node_major=None):
    # Tự cài agy/grok (0.85.1) TẮT ở đây: test này canh việc giữ HOME, không được ra mạng thật.
    # Phần tự cài có test riêng với curl giả: test_docker_tu_cai_cli.py.
    env = dict(os.environ, HOME=str(home), JAVIS_HOME_PERSIST=str(persist), JAVIS_AUTO_INSTALL_CLIS="0")
    if node_major is not None:
        # A stand-in `node` first on PATH, so the test decides which Node major the "image" has.
        gia = Path(home).parent / f"node-gia-{node_major}"
        gia.mkdir(exist_ok=True)
        (gia / "node").write_text(f"#!/bin/sh\necho {node_major}\n")
        os.chmod(gia / "node", 0o755)
        env["PATH"] = str(gia) + os.pathsep + env.get("PATH", "")
    return subprocess.run(["sh", str(EP), *cmd], env=env, capture_output=True,
                          text=True, timeout=30)


if os.name == "nt":
    print("ok   (bỏ qua phần chạy entrypoint - script POSIX, image là Linux)")
else:
    with tempfile.TemporaryDirectory() as td:
        home = Path(td) / "home"
        persist = Path(td) / "data" / "home"
        # Hiện trường: user ĐÃ cài agy trong container hiện tại (trước khi có bản này).
        (home / ".local" / "bin").mkdir(parents=True)
        (home / ".local" / "bin" / "agy").write_text("#!/bin/sh\necho agy\n")
        (home / ".antigravity").mkdir()
        (home / ".antigravity" / "auth.db").write_text("token-cu")
        # ...và đã đăng nhập Grok Build (báo cáo 29/08, xem khối dưới).
        (home / ".local" / "bin" / "grok").write_text("#!/bin/sh\necho grok\n")
        (home / ".grok").mkdir()
        (home / ".grok" / "auth.json").write_text('{"oauth": {"accessToken": "xai-cu"}}')
        # ...và có cấu hình Claude Code + phiên Google Workspace MCP (báo cáo 13/10/2026).
        (home / ".claude.json").write_text('{"mcpServers": {"x": {}}}')
        (home / ".google_workspace_mcp").mkdir()
        (home / ".google_workspace_mcp" / "token.json").write_text("gws-cu")

        r = chay_ep(home, persist)
        check("entrypoint exec lệnh chính (server vẫn lên)", r.returncode == 0
              and "DA_CHAY" in r.stdout)
        # `.gemini` vào danh sách từ 0.43.0: `agy` để cấu hình MCP ở
        # ~/.gemini/config/mcp_config.json (chỗ Javis đấu hub vào) và token OAuth của MCP
        # ở đó. Thiếu nó thì cập nhật xong là mất sạch kết nối MCP người dùng tự thêm.
        # `.grok` vào danh sách từ 0.50.4. Người dùng báo 29/08: "mỗi lần nâng cấp bản mới
        # là grok lại bị logout". Đúng hạng lỗi của `agy` hồi 16/08, chỉ khó thấy hơn một
        # bậc - binary `grok` nằm ở ~/.local/bin nên VẪN CÒN sau update, thẻ Models vẫn báo
        # "Đã cài CLI", nên trông như một lỗi đăng nhập chứ không phải lỗi ổ đĩa.
        for d in (".local", ".antigravity", ".config", ".gemini", ".grok", ".google_workspace_mcp"):
            check(f"CANARY: ~/{d} thành symlink vào volume",
                  (home / d).is_symlink()
                  and str((home / d).resolve()).startswith(str(persist.resolve())))
        check("agy đã cài trước đó được DỌN SANG volume, không mất",
              (persist / ".local" / "bin" / "agy").is_file()
              and (home / ".local" / "bin" / "agy").is_file())
        check("đăng nhập cũ đi theo", (persist / ".antigravity" / "auth.db").read_text()
              == "token-cu")
        check("đăng nhập Grok cũng được dọn sang volume",
              (persist / ".grok" / "auth.json").read_text() == '{"oauth": {"accessToken": "xai-cu"}}')

        # Update kế tiếp: container MỚI, HOME mới tinh, volume còn nguyên.
        home2 = Path(td) / "home2"
        home2.mkdir()
        r2 = chay_ep(home2, persist)
        check("CANARY: sau 'update' (HOME mới) agy + đăng nhập VẪN CÒN",
              r2.returncode == 0 and (home2 / ".local" / "bin" / "agy").is_file()
              and (home2 / ".antigravity" / "auth.db").read_text() == "token-cu")
        check("CANARY: và Grok KHÔNG bị logout sau update - đúng lỗi người dùng báo 29/08",
              (home2 / ".grok" / "auth.json").read_text()
              == '{"oauth": {"accessToken": "xai-cu"}}')
        check("binary grok cũng còn (nó vốn đã còn - đó là lý do lỗi này khó thấy)",
              (home2 / ".local" / "bin" / "grok").is_file())
        check("~/.claude.json sống qua update (link sang volume)",
              (home2 / ".claude.json").is_symlink()
              and (home2 / ".claude.json").read_text() == '{"mcpServers": {"x": {}}}')
        check("phiên Google Workspace MCP sống qua update",
              (home2 / ".google_workspace_mcp" / "token.json").read_text() == "gws-cu")

        # Bản trên volume là bản SỐNG QUA UPDATE - nội dung mới tinh trong HOME không đè nó.
        home3 = Path(td) / "home3"
        (home3 / ".antigravity").mkdir(parents=True)
        (home3 / ".antigravity" / "auth.db").write_text("rong-moi-tinh")
        chay_ep(home3, persist)
        check("nội dung volume THẮNG nội dung home mới (không mất đăng nhập)",
              (persist / ".antigravity" / "auth.db").read_text() == "token-cu")

        # 2026-11-13: what npx and uvx installed for the MCP sources lives through an update too. Lost with the
        # container, every such source reinstalled itself right after each update, all at once, and the VPS froze.
        home5 = Path(td) / "home5"
        (home5 / ".npm" / "_npx" / "abc123" / "node_modules" / "some-mcp").mkdir(parents=True)
        (home5 / ".npm" / "_npx" / "abc123" / "node_modules" / "some-mcp" / "package.json").write_text("{}")
        (home5 / ".npm" / "_cacache").mkdir()
        (home5 / ".npm" / "_cacache" / "tarball").write_text("tgz")
        (home5 / ".cache" / "uv" / "archive-v0").mkdir(parents=True)
        (home5 / ".cache" / "uv" / "archive-v0" / "wheel").write_text("whl")
        persist5 = Path(td) / "data5" / "home"
        chay_ep(home5, persist5, node_major=22)
        for d in (".npm", ".cache"):
            check(f"CANARY: ~/{d} becomes a link into the volume",
                  (home5 / d).is_symlink() and str((home5 / d).resolve()).startswith(str(persist5.resolve())))
        home6 = Path(td) / "home6"
        home6.mkdir()
        r6 = chay_ep(home6, persist5, node_major=22)
        check("CANARY: after an 'update' (new HOME) the packages npx installed are still there",
              r6.returncode == 0
              and (home6 / ".npm" / "_npx" / "abc123" / "node_modules" / "some-mcp" / "package.json").is_file())
        check("CANARY: and so is what uvx downloaded",
              (home6 / ".cache" / "uv" / "archive-v0" / "wheel").read_text() == "whl")
        check("the Node major the packages were installed under is recorded",
              (persist5 / ".npm" / ".javis-node-major").read_text().strip() == "22")
        home7 = Path(td) / "home7"
        home7.mkdir()
        r7 = chay_ep(home7, persist5, node_major=24)
        check("an update to another Node major drops the installed packages (built for the old one)",
              r7.returncode == 0 and not (persist5 / ".npm" / "_npx").exists())
        check("but keeps the download cache, so the reinstall needs little network",
              (persist5 / ".npm" / "_cacache" / "tarball").read_text() == "tgz")
        check("and records the new major",
              (persist5 / ".npm" / ".javis-node-major").read_text().strip() == "24")

        # /data hỏng (mkdir fail) → bỏ link nhưng server VẪN LÊN, không chết app.
        hong = Path(td) / "chan.txt"
        hong.write_text("file thường, không mkdir con được")
        home4 = Path(td) / "home4"
        home4.mkdir()
        r4 = chay_ep(home4, hong / "sub")
        check("volume hỏng thì server vẫn lên (nhịn lỗi, không crash)",
              r4.returncode == 0 and "DA_CHAY" in r4.stdout)

# ---- Dockerfile: codex hết best-effort + entrypoint được nối dây ----
df = (ROOT / "Dockerfile").read_text(encoding="utf-8")
dong_codex = next((l for l in df.splitlines() if "npm install -g @openai/codex" in l), "")
check("CANARY: cài codex KHÔNG còn nuốt lỗi (thiếu codex là build đỏ, hết ship image què)",
      dong_codex != "" and "||" not in dong_codex)
check("codex --version vẫn là cổng kiểm sau cài", "codex --version" in df)
check("ENTRYPOINT chạy qua entrypoint.sh", "/app/docker/entrypoint.sh" in df)

# #2251: máy dựng clone với umask 077 thì COPY giữ quyền chỉ-root, `USER javis` không exec nổi
# entrypoint.sh và container khởi động lại mãi. Dòng chmod phải nằm SAU `COPY . .`, TRƯỚC
# compileall (để .pyc cũng đọc được) và trước `USER javis`.
_dong_df = [l.strip() for l in df.splitlines()]
def _vi_tri(dk):
    return next((i for i, l in enumerate(_dong_df) if dk(l)), -1)
_i_copy = _vi_tri(lambda l: l == "COPY . .")
_i_chmod = _vi_tri(lambda l: l.startswith("RUN chmod -R a+rX /app"))
_i_compile = _vi_tri(lambda l: l.startswith("RUN python -m compileall"))
_i_user = _vi_tri(lambda l: l == "USER javis")
check("CANARY: Dockerfile mở quyền đọc cho mã nguồn sau COPY (umask 077 không làm chết container)",
      _i_chmod != -1 and "chmod 755 /app/docker/entrypoint.sh" in _dong_df[_i_chmod])
check("dòng chmod nằm sau COPY . ., trước compileall và trước USER javis",
      -1 < _i_copy < _i_chmod < _i_compile < _i_user)

# Danh sách thư mục nằm trong MỘT dòng `for` của entrypoint. Canh thẳng vào đó: thêm một
# engine CLI mới mà quên dòng này là người dùng bị đăng xuất mỗi lần cập nhật, im lặng, và
# triệu chứng trông giống hệt lỗi đăng nhập nên đi lần nhầm hướng (đã xảy ra hai lần).
_ep = EP.read_text(encoding="utf-8")
_dong_for = next((l for l in _ep.splitlines() if l.startswith("for d in ")), "")
for _d in (".local", ".antigravity", ".config", ".gemini", ".grok", ".npm", ".cache"):
    check(f"CANARY: entrypoint còn giữ {_d} trong danh sách", _d in _dong_for.replace(";", " ").split())

# ---- Trang Models nói thật khi thiếu binary ----
src = (SERVER / "main.py").read_text(encoding="utf-8")
check("CANARY: thẻ Codex lộ cli_found (OAuth xanh không còn che được máy thiếu binary)",
      'item["cli_found"] = bool(find_codex_cli())' in src)
check("thẻ Claude Code cũng kiểm binary", 'item["cli_found"] = bool(find_claude_cli())' in src)

# 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
cjs = (ROOT / "dashboard" / "console-models.js").read_text(encoding="utf-8")
check("UI có cảnh báo thiếu CLI ngay trên thẻ provider",
      cjs.count('cliWarn(p, "codex")') == 2 and cjs.count('cliWarn(p, "claude")') == 2)   # card to connect + popup
check("cảnh báo chỉ nổ khi cli_found === false (thẻ không thuộc diện thì im)",
      "p.cli_found === false" in cjs)

if _fails:
    print(f"\nFAIL {len(_fails)} muc: " + ", ".join(_fails))
    sys.exit(1)
print("\nOK - test_docker_giu_home_va_cli: tat ca pass")
