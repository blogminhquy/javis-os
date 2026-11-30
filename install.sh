#!/usr/bin/env bash
# ============================================================================
# Javis OS - Linux/macOS native installer (no Docker)
#   ./install.sh
# Installs python3 + node + Claude Code CLI, creates a venv, installs deps,
# seeds .env, and registers a systemd service (or falls back to nohup).
#
# NHIEU BAN TREN CUNG MOT MAY: clone vao THU MUC KHAC roi dat hai bien truoc khi chay.
#   JAVIS_NAME=javis-shop JAVIS_PORT=7778 ./install.sh
# JAVIS_NAME dat ten dich vu systemd (javis-shop.service); JAVIS_PORT la cong nghe.
# Bo trong ca hai = javis.service + cong 7777, y het truoc day.
# ============================================================================
set -euo pipefail

CYAN='\033[0;36m'; GREEN='\033[0;32m'; YELLOW='\033[0;33m'; RED='\033[0;31m'; NC='\033[0m'
log()  { echo -e "${CYAN}->${NC} $*"; }
ok()   { echo -e "${GREEN}OK${NC} $*"; }
warn() { echo -e "${YELLOW}!!${NC} $*"; }
err()  { echo -e "${RED}xx${NC} $*" >&2; }

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"

# Ten dich vu + cong cua BAN NAY. Truoc day ca hai deu dong cung, nen cai ban thu hai la ghi de
# /etc/systemd/system/javis.service cua ban thu nhat va hai ban tranh nhau cong 7777.
SVC="${JAVIS_NAME:-javis}"
PORT="${JAVIS_PORT:-7777}"
case "$SVC" in
  *[!A-Za-z0-9._-]*) err "JAVIS_NAME may only contain letters, digits, '.', '_' and '-' (got: $SVC)"; exit 1;;
esac

SUDO=""; [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1 && SUDO="sudo"

# --- 0. Which account runs Javis ---
#
# A FRESH install started by root on Linux no longer runs Javis as root (owner, 2026-11-12). At Full access Javis
# lets Claude Code run any command without asking, and Claude Code refuses that mode under root: every turn died with
# "SDK engine: ProcessError: Command failed with exit code 1" (customer report, 2026-11-12). Its way around, the
# IS_SANDBOX=1 flag, would hand a model that reads Zalo, mail and web pages the whole machine. So root only does what
# needs root (system packages, the systemd unit), and the service runs as a regular account that owns this folder.
#
# An install that ALREADY exists is never moved to another account: its Claude sign-in, brains and state live under
# the account it has run as. The unit's User= (or, with no unit, the owner of .env) decides, so a second run of this
# script keeps whatever the first one chose.
#   JAVIS_USER=name        the account to create or use (default: javis)
#   JAVIS_INSTALL_DIR=/x   where to move a clone the account cannot reach, e.g. one under /root (default: /opt/<folder>)
#   JAVIS_RUN_AS_ROOT=1    keep the old behaviour and run as root
RUN_AS=""                               # set = root installs on behalf of this regular account
RUN_USER="$(whoami)"; RUN_HOME="$HOME"  # the account the service runs as, and its home
UNIT_FILE="${UNIT_FILE:-/etc/systemd/system/$SVC.service}"

# Run a command as the service account, with ITS home: installers that write to ~/.local/bin must not land in /root.
as_user() {
  if [ -n "$RUN_AS" ]; then runuser -u "$RUN_AS" -- env HOME="$RUN_HOME" USER="$RUN_AS" LOGNAME="$RUN_AS" "$@"
  else "$@"; fi
}
# Hand files root just wrote to the service account. A no-op unless root installs for another account.
own() { [ -z "$RUN_AS" ] || chown -R "$RUN_AS": "$@"; }

pick_run_user() {
  local want fresh=0 dest
  [ "$(id -u)" -eq 0 ] && [ "$(uname -s)" = "Linux" ] || return 0
  if [ "${JAVIS_RUN_AS_ROOT:-0}" = "1" ]; then want=root
  elif [ -f "$UNIT_FILE" ]; then want="$(sed -n 's/^User=//p' "$UNIT_FILE" | head -1)"; want="${want:-root}"
  elif [ -f .env ]; then want="$(stat -c %U .env 2>/dev/null || echo root)"
  else
    want="${JAVIS_USER:-javis}"; fresh=1
    case "$want" in
      *[!a-z0-9_-]*|[!a-z_]*|"") err "JAVIS_USER must be a plain account name such as 'javis' (got: $want)"; exit 1;;
    esac
  fi
  if [ "$want" != root ] && ! command -v runuser >/dev/null 2>&1; then
    warn "'runuser' is missing, so this install cannot hand Javis to a regular account."; want=root
  fi
  if [ "$want" != root ] && ! id -u "$want" >/dev/null 2>&1; then
    if command -v useradd >/dev/null 2>&1; then
      log "Creating the account '$want' to run Javis (not root)..."
      useradd --create-home --shell /bin/bash "$want"
    else
      warn "'useradd' is missing, so the account '$want' cannot be created."; want=root
    fi
  fi
  if [ "$want" = root ]; then
    warn "Javis will run as root. Claude Code refuses Full access under root, so Claude chats fail unless"
    warn "IS_SANDBOX=1 is in .env. Only add it on a machine dedicated to Javis: it gives the AI the whole machine."
    return 0
  fi
  RUN_AS="$want"; RUN_USER="$want"; RUN_HOME="$(getent passwd "$want" | cut -d: -f6)"
  [ -n "$RUN_HOME" ] || { err "The account '$want' has no home folder."; exit 1; }
  # A clone under /root (mode 700) cannot be entered by any other account. A fresh clone holds no data yet, so move it.
  if ! as_user test -x "$(dirname "$APP_DIR")"; then
    dest="${JAVIS_INSTALL_DIR:-/opt/$(basename "$APP_DIR")}"
    if [ "$fresh" != 1 ]; then
      err "The account '$RUN_AS' cannot reach $APP_DIR. Move the folder somewhere it can (for example /opt) and re-run."
      exit 1
    fi
    if [ -e "$dest" ]; then
      err "The account '$RUN_AS' cannot reach $APP_DIR, and $dest already exists."
      err "Set JAVIS_INSTALL_DIR=<another folder> and re-run, or JAVIS_RUN_AS_ROOT=1 to run as root."
      exit 1
    fi
    mkdir -p "$(dirname "$dest")"
    as_user test -x "$(dirname "$dest")" || { err "The account '$RUN_AS' cannot reach $(dirname "$dest") either."; exit 1; }
    warn "The account '$RUN_AS' cannot enter $(dirname "$APP_DIR"), so this install moves to $dest"
    mv "$APP_DIR" "$dest"
    chown -R "$RUN_AS": "$dest"
    cd "$dest"
    exec bash "$dest/install.sh" "$@"
  fi
  own "$APP_DIR"
  ok "Javis will run as the regular account '$RUN_AS' (home $RUN_HOME), not as root"
}
pick_run_user "$@"

# A Node.js tarball and the links to it go where the service account can reach them.
if [ -n "$RUN_AS" ]; then NODE_DIR=/opt/javis-node; LINK_DIR=/usr/local/bin; TAR_OWNER="--no-same-owner"
else NODE_DIR="$HOME/.javis/node"; LINK_DIR="$HOME/.local/bin"; TAR_OWNER=""; fi

# --- 1. python3 >= 3.10 + venv + pip ---
# HARD FLOOR 3.10: uvicorn pinned in requirements.txt needs >=3.10 (every release from
# 0.40 up dropped 3.9). Do NOT trust a bare `python3` here - macOS ships /usr/bin/python3
# = 3.9 and it sits AHEAD of Homebrew in PATH, so the old code happily printed
# "OK Python 3.9.6" and then died 40 lines later with the useless pip error
# "No matching distribution found for uvicorn==0.51.0". Probe for a real interpreter.
PY_MIN="3.10"
py_ok() { "$1" -c 'import sys; sys.exit(0 if sys.version_info[:2] >= (3, 10) else 1)' >/dev/null 2>&1; }

PYTHON_BIN=""
find_python() {
  local c d
  # NOT newest-first. requirements.txt pins hard (fastapi 0.141.1, cryptography, uvloop,
  # watchfiles, pydantic-core - all need compiled wheels), so prefer the versions with the
  # widest wheel coverage and fall back to a bleeding-edge interpreter only if nothing else
  # exists: on a brand-new 3.x, pip finds no wheel and tries to BUILD from source, which
  # fails on any machine without a compiler toolchain. 3.11/3.12 is the verified sweet spot.
  for c in python3.12 python3.11 python3.13 python3.10 python3 python3.14 python; do
    if py_ok "$c"; then PYTHON_BIN="$(command -v "$c")"; return 0; fi
  done
  # Homebrew python is keg-only on some setups (never linked into PATH); look directly.
  # Same preference order, explicit rather than a glob (a glob sorts 3.10 ahead of 3.12).
  for d in /opt/homebrew/bin /usr/local/bin; do
    for c in python3.12 python3.11 python3.13 python3.10 python3.14; do
      if py_ok "$d/$c"; then PYTHON_BIN="$d/$c"; return 0; fi
    done
  done
  return 1
}

log "Checking Python >= $PY_MIN..."
if ! find_python; then
  log "No Python >= $PY_MIN found - installing..."
  if command -v apt-get >/dev/null 2>&1; then
    $SUDO apt-get update -qq && $SUDO apt-get install -y python3 python3-venv python3-pip
  elif command -v dnf >/dev/null 2>&1; then $SUDO dnf install -y python3 python3-pip
  elif command -v brew >/dev/null 2>&1; then brew install python
  else err "Install Python $PY_MIN or newer manually, then re-run."; exit 1; fi
  find_python || {
    err "Still no Python >= $PY_MIN after install (found: $(python3 --version 2>&1 || echo none))."
    err "Install it manually (macOS: brew install python), then re-run."
    exit 1
  }
fi
"$PYTHON_BIN" -m venv --help >/dev/null 2>&1 || { command -v apt-get >/dev/null 2>&1 && $SUDO apt-get install -y python3-venv; }
ok "$("$PYTHON_BIN" --version) ($PYTHON_BIN)"

# --- 2. system deps: git, ripgrep, ffmpeg (best-effort) ---
log "Installing system deps (git, ripgrep, ffmpeg)..."
if command -v apt-get >/dev/null 2>&1; then
  $SUDO apt-get install -y git ripgrep ffmpeg curl >/dev/null 2>&1 || warn "some deps skipped"
elif command -v dnf >/dev/null 2>&1; then
  $SUDO dnf install -y git ripgrep ffmpeg curl >/dev/null 2>&1 || warn "some deps skipped"
elif command -v brew >/dev/null 2>&1; then
  brew install git ripgrep ffmpeg >/dev/null 2>&1 || warn "some deps skipped"
fi

# --- 3. Node.js 22 LTS (system pkg -> nodejs.org tarball fallback) ---
# First patched release of each supported line (Node.js security release of 2026-10-21, incl.
# CVE-2026-111497 Brotli RCE). Keep in sync with PATCHED in server/node_security.py.
node_floor() { case "$1" in 22) echo 22.23.4;; 24) echo 24.22.1;; 26) echo 26.12.1;; esac; }
ver_num() { echo "$1" | awk -F. '{ printf "%d%04d%04d\n", $1, $2, $3 }'; }
# ok | outdated (supported line, patch missing) | eol (line gets no fix) | missing
node_status() {
  command -v node >/dev/null 2>&1 || { echo missing; return; }
  local v major floor
  v=$(node -v | sed 's/^v//'); major=${v%%.*}; floor=$(node_floor "$major")
  if [ -n "$floor" ]; then
    [ "$(ver_num "$v")" -lt "$(ver_num "$floor")" ] && echo outdated || echo ok
  elif [ "$major" -gt 26 ]; then echo ok
  else echo eol; fi
}
# Install 22 LTS when Node is missing, older than 22, or an unpatched 22. A 24/26 the owner
# installed on purpose is only warned about below: swapping it for 22 would be a downgrade.
need_node() {
  case "$(node_status)" in
    missing) return 0;;
    ok) return 1;;
  esac
  local major; major=$(node -v | sed 's/^v//;s/\..*//')
  [ "$major" -le 22 ]
}
if need_node; then
  log "Installing Node.js 22 LTS (patched)..."
  if command -v apt-get >/dev/null 2>&1; then
    curl -fsSL https://deb.nodesource.com/setup_22.x | $SUDO -E bash - >/dev/null 2>&1 && $SUDO apt-get install -y nodejs || true
  elif command -v brew >/dev/null 2>&1; then brew upgrade node@22 2>/dev/null || brew install node@22 || true; fi
  if need_node; then
    arch=$(uname -m); case "$arch" in x86_64) na=x64;; aarch64|arm64) na=arm64;; *) err "unsupported arch $arch"; exit 1;; esac
    # A Mac without Homebrew lands here too (the desktop installer never installs brew), and a
    # linux tarball does not run there: pick the build for this OS.
    nos=linux; [ "$(uname -s)" = "Darwin" ] && nos=darwin
    tb=$(curl -fsSL https://nodejs.org/dist/latest-v22.x/ | grep -oE "node-v22\.[0-9]+\.[0-9]+-${nos}-${na}\.tar\.xz" | head -1)
    tmp=$(mktemp -d); curl -fsSL "https://nodejs.org/dist/latest-v22.x/${tb}" -o "$tmp/n.tar.xz"
    mkdir -p "$(dirname "$NODE_DIR")"; rm -rf "$NODE_DIR"
    tar xf "$tmp/n.tar.xz" $TAR_OWNER -C "$tmp"; mv "$tmp"/node-v22* "$NODE_DIR"; rm -rf "$tmp"
    mkdir -p "$LINK_DIR"
    ln -sf "$NODE_DIR/bin/node" "$LINK_DIR/node"
    ln -sf "$NODE_DIR/bin/npm"  "$LINK_DIR/npm"
    ln -sf "$NODE_DIR/bin/npx"  "$LINK_DIR/npx"
    export PATH="$LINK_DIR:$PATH"
  fi
fi
case "$(node_status)" in
  ok) ok "Node $(node -v)";;
  outdated) warn "Node $(node -v) is missing the 2026-10-21 security fix. Upgrade to $(node_floor "$(node -v | sed 's/^v//;s/\..*//')") or newer: https://nodejs.org/en/blog/vulnerability/october-2026-security-releases";;
  eol) warn "Node $(node -v) is end of life and gets no security fixes. Install Node.js 22 LTS (22.23.4 or newer) from https://nodejs.org";;
  *) warn "Node.js not found; Claude Code and Codex need it.";;
esac

# --- 4. Claude Code CLI (the brain) ---
if ! command -v claude >/dev/null 2>&1; then
  log "Installing Claude Code CLI globally via npm..."
  if ! npm install -g @anthropic-ai/claude-code >/dev/null 2>&1; then
    warn "global npm install needs sudo; retrying..."
    $SUDO npm install -g @anthropic-ai/claude-code
  fi
fi
ok "Claude CLI $(claude --version 2>/dev/null || echo installed)"

# --- 4b. Codex CLI (gói ChatGPT) ---
#
# BEST-EFFORT, cố ý khác Claude ở trên: thiếu Claude thì Javis không còn bộ não mặc định nào
# để chạy, còn thiếu cái này chỉ mất đúng một engine. Nên lỗi ở đây chỉ cảnh báo chứ không cho
# `set -e` giết cả lần cài.
#
# Bộ não Google cho tài khoản cá nhân hiện nay là Antigravity CLI (`agy`), KHÔNG cài ở đây:
# trình cài của Google là một script tải về chạy thẳng, để chủ máy tự quyết. Trang Models có
# sẵn lệnh cài trên thẻ.
cai_them_cli() {   # <gói npm> <tên binary> <tên hiển thị>
  # Codex supplies the live model catalog; an installed old CLI must be upgraded.
  if [ "$2" != "codex" ] && command -v "$2" >/dev/null 2>&1; then return 0; fi
  log "Installing $3 globally via npm (best-effort)..."
  if npm install -g "$1" >/dev/null 2>&1 || $SUDO npm install -g "$1" >/dev/null 2>&1; then
    ok "$3 $("$2" --version 2>/dev/null || echo installed)"
  else
    warn "Could not install $3 - that engine will not show on the Models page. Install it by hand: npm i -g $1"
  fi
}
# Engine Gemini CLI đã GỠ HẲN ở 0.50.0 (Google ngắt mọi tài khoản cá nhân từ 18/06/2026).
cai_them_cli @openai/codex@latest codex "Codex CLI"
# With a tarball Node, npm keeps its global binaries inside that Node's own bin/. Link them next to node, where the
# service account looks.
if [ -n "$RUN_AS" ] && [ -d "$NODE_DIR/bin" ]; then
  for b in claude codex; do
    if [ -x "$NODE_DIR/bin/$b" ]; then ln -sf "$NODE_DIR/bin/$b" "$LINK_DIR/$b"; fi
  done
fi

# --- 4c. agy (Antigravity CLI, đường Google) + grok (Grok Build, đường xAI) ---
#
# Hai engine này KHÔNG cài bằng npm: mỗi nhà một script tải về chạy thẳng. Trước 0.59.13 cài
# xong Javis là người dùng còn phải tự mở terminal gõ hai dòng của hai nhà khác nhau, và chủ
# dự án báo đúng chỗ đó làm người không quen kỹ thuật tắc ở màn Models với hai thẻ "CLI chưa
# cài" (16/09). Nay cài luôn một lượt.
#
# BEST-EFFORT tuyệt đối: chạy script của nhà thứ ba nên hỏng là chuyện bình thường (mạng, máy
# lạ, nhà cung cấp đổi URL) - hỏng thì nói một dòng rồi đi tiếp, không được giết lần cài.
# ĐĂNG NHẬP thì vẫn là việc của người dùng, làm ở trang Models sau khi Javis chạy.
# These installers write into the HOME of whoever runs them, so they run as the service account, and "is it there"
# is asked as that account too: a binary in /root/.local/bin is out of its reach.
user_has() { as_user env PATH="$RUN_HOME/.local/bin:$PATH" bash -c 'command -v "$1" >/dev/null 2>&1' _ "$1"; }
# The command to install one by hand, written for the account that must run it.
by_hand() { if [ -n "$RUN_AS" ]; then echo "su - $RUN_AS -c 'curl -fsSL $1 | bash'"; else echo "curl -fsSL $1 | bash"; fi; }
cai_cli_script() {   # <tên binary> <tên hiển thị> <URL script cài>
  if user_has "$1"; then ok "$2 da co san"; return 0; fi
  log "Installing $2 (best-effort, script cua nha cung cap)..."
  if curl -fsSL "$3" | as_user bash >/dev/null 2>&1; then
    export PATH="$HOME/.local/bin:$PATH"
    if user_has "$1"; then ok "$2"; else
      warn "$2: the installer finished but binary '$1' is not on PATH yet. Open a new terminal and retry: $(by_hand "$3")"
    fi
  else
    warn "Could not install $2 - that engine will not show on the Models page. Install it by hand: $(by_hand "$3")"
  fi
}
cai_cli_script agy "Antigravity CLI (Google)" https://antigravity.google/cli/install.sh
cai_cli_script grok "Grok Build (xAI)" https://x.ai/cli/install.sh

# --- 5. venv + python deps ---
log "Creating virtualenv (.venv)..."
# A .venv left over from a failed run can be built on 3.9 - reusing it reproduces the
# exact uvicorn resolve error the probe above exists to prevent. Rebuild instead.
if [ -d .venv ] && ! py_ok ./.venv/bin/python; then
  warn ".venv runs $(./.venv/bin/python --version 2>&1 || echo 'an unusable Python') - rebuilding with $PYTHON_BIN"
  rm -rf .venv
fi
[ -d .venv ] || "$PYTHON_BIN" -m venv .venv
./.venv/bin/pip install --upgrade pip -q
./.venv/bin/pip install -r requirements.txt -q
ok "Python deps installed"

# --- 6. .env (chmod 600 - holds tokens) ---
if [ ! -f .env ]; then cp env.example .env; chmod 600 .env; ok "Created .env from template"; else chmod 600 .env 2>/dev/null || true; ok ".env exists"; fi
# Owned by the service account from its first second: a re-run after a failure reads the account off this file.
own .env

# --- 7. minimal config prompt ---
if [ -t 0 ]; then
  read -rp "Vault path [blank = in-repo vault/]: " VP || true
  if [ -n "${VP:-}" ]; then
    if grep -q '^OBSIDIAN_VAULT_PATH=' .env; then sed -i.bak "s|^OBSIDIAN_VAULT_PATH=.*|OBSIDIAN_VAULT_PATH=$VP|" .env && rm -f .env.bak; else echo "OBSIDIAN_VAULT_PATH=$VP" >> .env; fi
    if [ -n "$RUN_AS" ] && [ -e "$VP" ] && ! as_user test -w "$VP"; then
      warn "The account '$RUN_AS' cannot write to $VP. Give it access (chown -R $RUN_AS: \"$VP\") or Javis cannot use that vault."
    fi
  fi
fi
grep -q '^JAVIS_HOST=' .env || echo "JAVIS_HOST=127.0.0.1" >> .env
own .env

# --- 7b. Tài khoản quản trị: ĐẶT SẴN ngay lúc cài ---
#
# Trước đây bước này không tồn tại, nên ai mở Javis ra công khai đều đụng "MÃ THIẾT LẬP":
# server in một chuỗi ngẫu nhiên vào log lúc khởi động, và người dùng phải SSH vào VPS đọc log
# rồi dán vào trình duyệt mới tạo được tài khoản. Cái mã đó có lý do tồn tại - nó chặn người
# lạ chỉ-có-URL chiếm quyền admin lần đầu - nhưng bắt người ta đi đọc log là một trải nghiệm
# tệ, và tệ ĐÚNG LÚC họ mới cài xong và chưa quen gì cả.
#
# Đặt sẵn tài khoản ở đây giải quyết cả hai đầu: người đang chạy script này vốn ĐÃ ngồi trên
# máy chủ rồi, nên hỏi họ một câu không thêm bước nào; mà server thì boot lên đã có admin nên
# `setup_token_required()` trả về false và MÃ THIẾT LẬP không bao giờ hiện ra.
#
# KHÔNG bỏ hẳn cơ chế mã: nó vẫn là lưới cho ai deploy bằng cách khác (compose tay, image trần).
# Bỏ nó đi là mở toang `/auth/setup` cho bất kỳ ai gõ trúng URL trước chủ máy - mà thứ họ chiếm
# được là một máy có Bash, chạy full quyền, cắm sẵn vào POS/quảng cáo/email của chủ.
_gen_pw() { python3 -c "import secrets,string; a=string.ascii_letters+string.digits; print(''.join(secrets.choice(a) for _ in range(20)))"; }

# Ghi .env bằng python chứ không bằng sed: mật khẩu người dùng tự gõ có thể chứa | & \ " '
# và mọi ký tự đó đều làm vỡ một lệnh sed viết theo lối thường gặp. Giá trị đi qua argv nên
# không qua tay shell lần nào; ghi ra dạng nháy kép có escape để python-dotenv đọc lại đúng.
_env_set() {
  python3 - "$1" "$2" <<'PY'
import pathlib, sys
key, val = sys.argv[1], sys.argv[2]
esc = val.replace("\\", "\\\\").replace('"', '\\"')
p = pathlib.Path(".env")
lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
out, done = [], False
for ln in lines:
    if ln.split("=", 1)[0].strip() == key and not ln.lstrip().startswith("#"):
        if not done:
            out.append(f'{key}="{esc}"')
            done = True
    else:
        out.append(ln)
if not done:
    out.append(f'{key}="{esc}"')
p.write_text("\n".join(out) + "\n", encoding="utf-8")
PY
}

_env_has() { grep -qE "^[[:space:]]*$1=[\"']?[^\"'[:space:]]" .env 2>/dev/null; }

ADMIN_PW_SINH=""      # chỉ có giá trị khi script TỰ SINH - để in ra đúng một lần ở cuối
if _env_has JAVIS_ADMIN_PASSWORD; then
  ok "Admin account already set in .env - keeping it"
else
  ADMIN_USER="admin"
  ADMIN_PW=""
  if [ -t 0 ]; then
    echo ""
    log "Javis admin account (required: the AI brain runs with full rights on this machine):"
    read -rp "  Username [admin]: " AU || true
    [ -n "${AU:-}" ] && ADMIN_USER="$AU"
    while :; do
      read -rsp "  Password (Enter = generate a strong one): " AP || true; echo ""
      if [ -z "${AP:-}" ]; then ADMIN_PW="$(_gen_pw)"; ADMIN_PW_SINH="$ADMIN_PW"; break; fi
      # Server cũng chặn dưới 8 ký tự (main.py /auth/setup). Chặn luôn ở đây để người ta biết
      # ngay lúc gõ, thay vì lúc đăng nhập lần đầu mới phát hiện .env có mật khẩu không xài được.
      if [ "${#AP}" -lt 8 ]; then warn "  At least 8 characters."; continue; fi
      read -rsp "  Repeat it: " AP2 || true; echo ""
      if [ "$AP" = "${AP2:-}" ]; then ADMIN_PW="$AP"; break; fi
      warn "  The two entries do not match, try again."
    done
  else
    # Chạy không có bàn phím (curl | bash, CI, script khác gọi vào). Tự sinh chứ KHÔNG bỏ trống:
    # bỏ trống là đẩy người dùng về đúng cái màn đọc-log mà bước này sinh ra để xoá đi.
    ADMIN_PW="$(_gen_pw)"; ADMIN_PW_SINH="$ADMIN_PW"
  fi
  _env_set JAVIS_ADMIN_USER "$ADMIN_USER"
  _env_set JAVIS_ADMIN_PASSWORD "$ADMIN_PW"
  chmod 600 .env
  ok "Admin account saved in .env"
fi

# --- 7c. Xác thực 2 lớp: HỎI ở đây, BẬT ở trình duyệt ---
#
# Cố ý không làm trọn vẹn trong terminal. Bật 2FA cần quét một mã QR, mà vẽ QR ra terminal thì
# nửa số máy hiện sai (font, tỉ lệ ô, nền sáng/tối) và người dùng phải soi điện thoại vào cửa
# sổ SSH. Trong khi vài giây nữa họ sẽ mở trình duyệt để đăng nhập - chỗ hiện QR đúng đắn.
#
# Nên bước này chỉ ghi Ý ĐỊNH vào .env. Server đọc cờ đó rồi mở sẵn màn bật 2FA ở trang Tài
# khoản. Cờ này KHÔNG phải rào bảo mật và không tự bật gì cả: 2FA chỉ thật sự bật sau khi
# người dùng quét QR và nhập đúng một mã, vì bật trước lúc họ chứng minh app sinh đúng mã là
# tự khoá họ ra ngoài chính máy vừa cài.
if ! _env_has JAVIS_SETUP_2FA && [ -t 0 ]; then
  read -rp "  Turn on two-factor sign-in (Google Authenticator)? [y/N]: " TFA || true
  case "${TFA:-}" in
    [yY]*)
      _env_set JAVIS_SETUP_2FA 1
      ok "Noted - the first time you open the dashboard, the Account page will show the QR code to scan"
      ;;
    *) log "Skipped - you can turn it on any time under Dashboard → Account" ;;
  esac
fi

own .env

# --- 7d. Codex's own sandbox: probe it once ---
#
# Codex wraps every file command of a background job at a lighter level (suggest, auto) in bubblewrap, which needs an
# unprivileged user namespace. Ubuntu 24.04 blocks those through AppArmor by default, and so does a locked-down VPS
# kernel. On such a machine every ChatGPT background job reads no file at all (`bwrap: ...` on each command), and the
# owner only learns why from a note under its report (customer report, 30/11/2026: a native install on a VPS, where
# the docs still said "outside Docker, keep auto"). So ask Codex itself, as the account that runs Javis: when its
# sandbox cannot start here, write JAVIS_CODEX_SANDBOX=off into .env, as the Docker image does, and say what that
# trades away. A value the owner already set is kept, and any other failure changes nothing.
codex_sandbox_probe() {
  local out
  [ "$(uname -s)" = "Linux" ] || return 0
  grep -qE '^[[:space:]]*JAVIS_CODEX_SANDBOX[[:space:]]*=' .env 2>/dev/null && return 0
  command -v codex >/dev/null 2>&1 || return 0
  command -v timeout >/dev/null 2>&1 || return 0
  out="$(as_user timeout 60 codex sandbox -- true 2>&1)" && { ok "Codex sandbox works on this machine"; return 0; }
  printf '%s' "$out" | grep -qE 'bwrap:|Failed to make / slave' || return 0
  printf '\n# Set by install.sh: Codex (ChatGPT) cannot start its own sandbox on this machine (bubblewrap is blocked).\nJAVIS_CODEX_SANDBOX=off\n' >> .env
  warn "Codex (ChatGPT) cannot start its own sandbox here (the system blocks user namespaces, common on Ubuntu 24.04)."
  warn "Wrote JAVIS_CODEX_SANDBOX=off to .env so ChatGPT background jobs can read and write files, as in Docker."
  warn "Trade-off: a ChatGPT job at the read-only level is no longer stopped from writing files. Money, orders,"
  warn "posting and messaging stay guarded by the MCP Hub. To keep the sandbox instead, see docs/16-cau-hinh-env.md."
}
codex_sandbox_probe
own .env

# --- 8. one-time Claude auth reminder ---
# The sign-in belongs to the account that runs Javis: one made as root would sit in /root, out of its reach.
if ! as_user claude auth status >/dev/null 2>&1; then
  if [ -n "$RUN_AS" ]; then
    warn "Claude is not signed in for the account '$RUN_AS'. Sign in on the Models page of the dashboard, or run ONCE:"
    echo "      su - $RUN_AS -c 'claude auth login --claudeai'"
  else
    warn "Claude CLI is not logged in. Run this ONCE (opens a browser-login URL):"
    echo "      claude auth login --claudeai"
  fi
fi

# Everything root wrote into this folder above (venv, .env) now belongs to the account that runs Javis.
own "$APP_DIR"

# --- 9. service: systemd if available, else nohup ---
PY="$APP_DIR/.venv/bin/python"
# 0.306.0, chủ repo 24/10/2026: "mặc định cài javis trên win hoặc trên mac os thì cài khởi động cùng trình duyệt".
# macOS: dùng LaunchAgent (bin/javis-autostart.sh) thay cho nohup: đăng nhập máy là server tự chạy, rồi dashboard tự
# mở trên trình duyệt; cài xong cũng mở luôn. Không muốn: JAVIS_NO_AUTOSTART=1 (chạy nohup như cũ, không mở gì).
# Bản thứ hai (JAVIS_NAME) vẫn đi nohup: LaunchAgent dùng một nhãn chung com.javis.os, hai bản sẽ đè nhau.
if [ "$(uname -s)" = "Darwin" ] && [ "${JAVIS_NO_AUTOSTART:-0}" != "1" ] && [ -z "${JAVIS_NAME:-}" ] && [ -f "$APP_DIR/bin/javis-autostart.sh" ]; then
  log "Installing login auto-start (LaunchAgent, port $PORT)..."
  JAVIS_PORT="$PORT" bash "$APP_DIR/bin/javis-autostart.sh" install
  ok "Starts at login and opens the dashboard. Turn off: ./bin/javis-autostart.sh uninstall"
elif command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
  log "Installing systemd service ($SVC.service, port $PORT)..."
  $SUDO tee "/etc/systemd/system/$SVC.service" >/dev/null <<UNIT
[Unit]
Description=Javis OS ($SVC)
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=0

[Service]
Type=simple
User=$RUN_USER
WorkingDirectory=$APP_DIR/server
Environment="JAVIS_HOST=127.0.0.1"
Environment="JAVIS_PORT=$PORT"
Environment="JAVIS_STATE_DIR=$APP_DIR/server"
Environment="PATH=$APP_DIR/.venv/bin:/usr/local/bin:/usr/bin:/bin"
ExecStart=$PY -m uvicorn main:app --host 127.0.0.1 --port $PORT
Restart=always
RestartSec=5
KillSignal=SIGTERM
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
UNIT
  $SUDO systemctl daemon-reload
  $SUDO systemctl enable --now "$SVC.service"
  # The Update button of a service that is not root restarts Javis through the account's own systemd manager
  # (server/updater.py), which only exists while nobody is logged in if the account lingers.
  if [ -n "$RUN_AS" ]; then loginctl enable-linger "$RUN_AS" >/dev/null 2>&1 || warn "Could not enable linger for '$RUN_AS': the Update button may ask for a manual restart."; fi
  ok "Service installed. Logs: journalctl -u $SVC -f"
else
  warn "systemd not available - starting under nohup..."
  if [ -n "$RUN_AS" ]; then
    # runuser stays behind as the parent of the server. setsid takes it out of this terminal's session, so closing
    # the SSH window does not hang it up and take Javis with it. The subshell hands its place to it (exec) with its
    # own output going nowhere, so `./install.sh | tee` still ends. The log redirect sits inside the account's own
    # shell: javis.log is not left owned by root.
    DETACH=""; command -v setsid >/dev/null 2>&1 && DETACH="setsid"
    ( cd "$APP_DIR/server" && export JAVIS_STATE_DIR="$APP_DIR/server" JAVIS_PORT="$PORT" && \
      exec $DETACH runuser -u "$RUN_AS" -- env HOME="$RUN_HOME" USER="$RUN_AS" LOGNAME="$RUN_AS" \
        bash -c 'exec nohup "$0" -m uvicorn main:app --host 127.0.0.1 --port "$1" > "$2" 2>&1' \
        "$PY" "$PORT" "$APP_DIR/server/javis.log" ) </dev/null >/dev/null 2>&1 &
  else
    ( cd "$APP_DIR/server" && JAVIS_STATE_DIR="$APP_DIR/server" JAVIS_PORT="$PORT" nohup "$PY" -m uvicorn main:app --host 127.0.0.1 --port "$PORT" > "$APP_DIR/server/javis.log" 2>&1 & )
  fi
  ok "Started. Logs: $APP_DIR/server/javis.log"
fi

echo ""
ok "Javis OS is up at: http://127.0.0.1:$PORT"
if [ -n "$RUN_AS" ]; then log "Installed in $APP_DIR, running as the regular account '$RUN_AS' (not root). Update later with: $APP_DIR/update.sh"; fi
log "Remote access (SSH tunnel): ssh -L $PORT:localhost:$PORT $(whoami)@<vps-ip>"

# Mật khẩu tự sinh chỉ in ra ĐÚNG chỗ này, đúng một lần. Không ghi vào log service, không in
# lại ở lần chạy sau - `.env` (chmod 600) là nơi giữ nó. In sau phần khởi động để nó nằm ở
# cuối màn hình, chỗ người ta chắc chắn còn nhìn.
if [ -n "${ADMIN_PW_SINH:-}" ]; then
  echo ""
  echo "=================================================================="
  echo "  ADMIN ACCOUNT (saved in .env, shown only ONCE):"
  echo "      Username:  ${ADMIN_USER:-admin}"
  echo "      Password:  $ADMIN_PW_SINH"
  echo "  Copy it somewhere safe now. You can change it later under Dashboard → Account."
  echo "=================================================================="
fi
echo ""
log "Remote access through a Cloudflare Tunnel (no open port, HTTPS included):"
echo "    1) Sign in with the admin account above (the AI brain runs with full rights!)."
if command -v cloudflared >/dev/null 2>&1; then
  echo "    2) cloudflared tunnel --url http://localhost:$PORT   → open https://<random>.trycloudflare.com"
else
  echo "    2) Install cloudflared:  curl -fsSL https://pkg.cloudflare.com/cloudflared.deb -o /tmp/cf.deb && $SUDO dpkg -i /tmp/cf.deb"
  echo "       Then:  cloudflared tunnel --url http://localhost:$PORT"
fi
