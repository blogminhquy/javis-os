"""The daily install count (server/install_ping.py, decided 2026-12-14).

    python tests/run.py install_ping        (no network: a local HTTP server on 127.0.0.1 stands in for CL8)

Offline by construction: _paths sets JAVIS_INSTALL_PING_URL to "" and this file only ever points it at the local
stand-in, and the sender itself is wrapped so a request to any other address fails the test instead of leaving.

What it pins:
1. No URL configured: nothing is sent and no file is written.
2. Once a day: the first pass sends, a second pass the same day sends nothing, the next day sends again.
3. The payload has exactly the documented fields; the id is random-looking and stable across restarts.
4. Off: no request at all, no file. Missing key means on.
5. Failures never raise; a slow server never blocks (timeout), and poke() returns at once.
6. Triggers: the server start (startup hook) and every place that starts a turn (chat turns, background jobs).
7. PRIVACY.md, the dashboard wording and the settings plumbing say and do what was decided.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import http.server
import importlib
import json
import os
import re
import stat
import sys
import tempfile
import threading
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-installping-")
for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(k, None)
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

import config          # noqa: E402
import install_ping    # noqa: E402
import access          # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- a stand-in for the counting server ----
class _Server:
    def __init__(self):
        self.requests = []
        self.status = 200
        self.delay = 0.0
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                outer.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                if outer.delay:
                    time.sleep(outer.delay)
                self.send_response(outer.status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/count"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


srv = _Server()
STATE = install_ping._state_path()
LIVE = "https://api.javisos.com/api/ping"
_escaped = []
_real_post = install_ping._post


def _offline_post(target, body):
    """Only the local stand-in may be called; anything else is recorded and refused, never sent."""
    if not target.startswith("http://127.0.0.1:"):
        _escaped.append(target)
        raise OSError("test tried to leave the machine")
    return _real_post(target, body)


install_ping._post = _offline_post


def fresh(url=None):
    """A new day for the module: memory forgotten, state file removed, URL set or cleared ("" = no address)."""
    install_ping._post = _offline_post   # a reload() put the real sender back
    install_ping.forget()
    try:
        STATE.unlink()
    except FileNotFoundError:
        pass
    os.environ[install_ping.ENV_URL] = "" if url is None else url
    srv.requests.clear()
    srv.status, srv.delay = 200, 0.0


def wait_pass():
    t = install_ping._last_thread
    if t is not None:
        t.join(10)


# ---- 1. No URL: nothing is sent, nothing is written ----
fresh(None)
check("the shipped constant is the live counting server", install_ping.PING_URL == LIVE)
check("_paths keeps every test away from it (the override is set, to an empty address)",
      os.environ.get(install_ping.ENV_URL) == "")
check("an override set to \"\" means no address (self-hosting off, tests)", install_ping.url() == "")
check("no URL: poke starts nothing", install_ping.poke("test") is False)
check("no URL: send_now sends nothing", install_ping.send_now("test") is False)
check("no URL: no request reached any server", srv.requests == [])
check("no URL: no state file was written", not STATE.exists())
os.environ.pop(install_ping.ENV_URL)
check("with no override the live address is used", install_ping.url() == LIVE)
os.environ[install_ping.ENV_URL] = ""
os.environ[install_ping.ENV_URL] = "file:///etc/passwd"
check("a non-http(s) override is ignored", install_ping.url() == "")
os.environ[install_ping.ENV_URL] = "ftp://example.invalid/x"
check("an ftp override is ignored", install_ping.url() == "")

# ---- 2. Once a day ----
fresh(srv.url)
check("first pass of the day sends", install_ping.send_now("test") is True)
check("exactly one request", len(srv.requests) == 1, len(srv.requests))
check("second pass the same day sends nothing", install_ping.send_now("test") is False)
check("still one request after the second pass", len(srv.requests) == 1, len(srv.requests))
install_ping.forget()   # a restart the same day: the day is read back from the file
check("after a restart the same day nothing is sent", install_ping.send_now("test") is False and len(srv.requests) == 1)
check("poke the same day costs nothing (no thread)", install_ping.poke("test") is False)
first_id = json.loads(srv.requests[0]["body"])["id"]
real_today = install_ping._today
install_ping._today = lambda: "2999-01-02"
try:
    check("the next day sends again", install_ping.send_now("test") is True and len(srv.requests) == 2)
    check("the next day carries the same id", json.loads(srv.requests[1]["body"])["id"] == first_id)
finally:
    install_ping._today = real_today

# ---- 3. The payload ----
req = srv.requests[0]
body = json.loads(req["body"])
check("payload has exactly the documented fields", set(body) == set(install_ping.FIELDS) == {"id", "version", "paid"},
      sorted(body))
check("id is 32 lowercase hex characters", re.fullmatch(r"[0-9a-f]{32}", body["id"]) is not None, body["id"])
check("version is the VERSION file", body["version"] == (ROOT / "VERSION").read_text(encoding="utf-8").strip())
check("paid is a boolean, false with no permission provider", body["paid"] is False)
headers = {k.lower(): v for k, v in req["headers"].items()}
check("User-Agent is only the app name and version", headers.get("user-agent") == f"JavisOS/{body['version']}",
      headers.get("user-agent"))
check("no cookie and no authorization header", "cookie" not in headers and "authorization" not in headers)
check("JSON content type", headers.get("content-type") == "application/json")
saved = json.loads(STATE.read_text(encoding="utf-8"))
check("the state file holds only the id and the last day", set(saved) == {"id", "day"} and saved["id"] == first_id)
if os.name == "posix":
    check("the state file is private (0600)", stat.S_IMODE(os.stat(STATE).st_mode) == 0o600,
          oct(stat.S_IMODE(os.stat(STATE).st_mode)))
importlib.reload(install_ping)   # a restart of the process
check("id is stable across restarts", install_ping.install_id() == first_id)
fresh(srv.url)
other = install_ping.install_id()
check("a new install gets another random id", other != first_id and re.fullmatch(r"[0-9a-f]{32}", other) is not None)
STATE.write_text('{"id": "not-an-id", "day": ""}', encoding="utf-8")
check("a broken id is replaced by a fresh random one", re.fullmatch(r"[0-9a-f]{32}", install_ping.install_id()) is not None)

# paid: a permission provider active
fresh(srv.url)
access.set_provider(lambda q: False, name="test-install-ping")
try:
    check("paid is true while a permission provider is active", install_ping.payload("0" * 32)["paid"] is True)
finally:
    access.clear_provider("test-install-ping")
check("paid is false again once the provider is gone", install_ping.payload("0" * 32)["paid"] is False)

# ---- 4. The switch ----
check("missing key means on", install_ping.enabled({}) is True)
check("install_ping false means off", install_ping.enabled({"install_ping": False}) is False)
check("the settings default is on", config._DEFAULT.get("install_ping") is True)
fresh(srv.url)
real_read = config.read_settings
config.read_settings = lambda: {"install_ping": False}
try:
    check("off: send_now sends nothing", install_ping.send_now("test") is False)
    check("off: no request at all", srv.requests == [])
    check("off: no file written", not STATE.exists())
    install_ping.forget()
    check("off: poke starts a pass that sends nothing", install_ping.poke("test") is True)
    wait_pass()
    check("off: still no request after poke", srv.requests == [])
    check("off: the next pokes wait instead of checking on every turn", install_ping.poke("test") is False)
finally:
    config.read_settings = real_read
config.read_settings = lambda: (_ for _ in ()).throw(OSError("unreadable"))
try:
    check("unreadable settings count as off", install_ping.enabled() is False)
finally:
    config.read_settings = real_read

# ---- 5. Failures and timeouts ----
fresh(srv.url)
srv.status = 500
ok = True
try:
    r = install_ping.send_now("test")
except Exception:  # noqa: BLE001
    ok, r = False, None
check("a 500 answer does not raise and does not count as sent", ok and r is False and not install_ping._sent_day)
check("after a failure the next turn does not retry at once", install_ping.poke("test") is False)
check("a failed day is not recorded as sent", json.loads(STATE.read_text(encoding="utf-8")).get("day", "") == "")
check("one 500 waits about an hour, not the whole day",
      0 < install_ping._wait_until - time.time() <= install_ping.RETRY_AFTER_S + 1)

fresh(srv.url)
srv.status = 400
check("a 4xx answer is not sent", install_ping.send_now("test") is False)
def _waits_for_next_day():
    want = max(install_ping._seconds_to_next_day(), install_ping.RETRY_AFTER_S)
    return abs((install_ping._wait_until - time.time()) - want) < 5


check("a 4xx (the server refused the message) waits for the next UTC day", _waits_for_next_day())

fresh(srv.url)
srv.status = 503
for _ in range(install_ping.MAX_FAILS_PER_DAY - 1):
    install_ping.send_now("test")
check("before the daily limit a failure still retries in an hour",
      abs((install_ping._wait_until - time.time()) - install_ping.RETRY_AFTER_S) < 5)
install_ping.send_now("test")
check("after MAX_FAILS_PER_DAY failures the next try is the next UTC day", _waits_for_next_day())
check("forget() clears the failure count", (install_ping.forget(), install_ping._fails)[1] == ("", 0))

fresh("http://127.0.0.1:9/closed")
try:
    r = install_ping.send_now("test")
    raised = False
except Exception:  # noqa: BLE001
    raised = True
check("an unreachable server does not raise", not raised and r is False)

fresh(srv.url)
srv.delay = 3.0
old_timeout = install_ping.TIMEOUT_S
install_ping.TIMEOUT_S = 0.5
try:
    t0 = time.time()
    r = install_ping.send_now("test")
    took = time.time() - t0
    check("a slow server is cut off by the timeout", r is False and took < 2.5, round(took, 2))
    install_ping.forget()
    t0 = time.time()
    started = install_ping.poke("test")
    took = time.time() - t0
    check("poke returns at once while the server is slow (never blocks a turn)", started is True and took < 0.2,
          round(took, 3))
    wait_pass()
finally:
    install_ping.TIMEOUT_S = old_timeout
    srv.delay = 0.0

# ---- 6. Triggers ----
# turn_context.py is pinned by the native profile evidence (improvement_claude.PROFILE_SOURCES), so the poke sits at
# each place that starts a turn, right before it binds the turn.
fresh(srv.url)
install_ping.poke("activity")
wait_pass()
check("a poke on activity sends the day's count", len(srv.requests) == 1, len(srv.requests))
fresh(None)
install_ping.poke("activity")
check("with no URL a turn starts nothing", install_ping._last_thread is None or not install_ping._last_thread.is_alive())
check("turn_context.py is untouched (pinned by the native profile evidence)",
      "install_ping" not in (SERVER / "turn_context.py").read_text(encoding="utf-8"))

POKE = 'install_ping.poke("activity")'


def poked_before_bind(src: str, marker: str) -> bool:
    """The turn bound right after `marker` is announced to the install count on the line before the bind."""
    at = src.find(marker)
    if at < 0:
        return False
    bind = src.find("turn_context.bind(", at)
    if bind < 0:
        return False
    return POKE in _line_before(src, bind)


def _line_before(src: str, pos: int) -> str:
    """The whole line above the line that holds `pos`."""
    line_start = src.rfind("\n", 0, pos)
    return src[src.rfind("\n", 0, line_start) + 1:line_start]


TURNS = (
    ("main.py", "async def _member_answer(", "a chat turn of a member account"),
    ("main.py", "async def _tg_answer(", "a turn on Telegram, Zalo and the other channels"),
    ("main.py", "async def _webhook_run_workflow(", "a webhook run"),
    ("main.py", "def _pulse_engine_for(", "an agent pulse turn"),
    ("tasks.py", "async def _run_worker(", "a Kanban task"),
    ("reminders.py", "async def _fire(", "a reminder"),
    ("reminders.py", "async def _run_task(", "a reminder's background task"),
    ("main.py", "def _team_engine_for(", "a team step (every step, text or tool, any work mode)"),
    ("webhook_worker.py", "def _background(self, hook, brain, level):", "a webhook AI triage turn"),
    ("self_improve.py", "async def run_cycle(", "a loop"),
)
for f, marker, what in TURNS:
    src = (SERVER / f).read_text(encoding="utf-8")
    check(f"{what} pokes the count as it starts ({f})", poked_before_bind(src, marker))

# The web chat turn registers in luot_dang_chay as it starts (both web paths of _chat_socket call bat_dau); the poke
# lives there because tests run the extracted turn body of _chat_socket with their own globals.
main_src = (SERVER / "main.py").read_text(encoding="utf-8")
check("both web chat paths register the turn with luot_dang_chay.bat_dau",
      main_src.count("_khoa_luot = luot_dang_chay.bat_dau(f\"{WEB_CHAT_PREFIX}{conv_sid}\"") == 2)
import luot_dang_chay  # noqa: E402
fresh(srv.url)
key = luot_dang_chay.bat_dau("web:s1", str(ROOT), 1, "hi")
luot_dang_chay.ket_thuc(key)
wait_pass()
check("a web chat turn starting (luot_dang_chay.bat_dau) sends the day's count", len(srv.requests) == 1, len(srv.requests))

main_src = (SERVER / "main.py").read_text(encoding="utf-8")
m = re.search(r'@app\.on_event\("startup"\)\nasync def _install_count_on_start\(\):[\s\S]*?install_ping\.poke\("start"\)',
              main_src)
check("the server start pokes the count (startup hook)", m is not None)
check("the count is not tied to the update check", "install_ping" not in
      main_src[main_src.index('@app.get("/version")'):main_src.index('@app.get("/version")') + 3000])

# ---- 7. Wording and plumbing ----
privacy = (ROOT / "PRIVACY.md").read_text(encoding="utf-8")
check("PRIVACY.md names the switch and where it is", "**Count this install**" in privacy and "**Settings**" in privacy)
check("PRIVACY.md names the counting server address", "`https://api.javisos.com/api/ping`" in privacy)
check("PRIVACY.md says 12 months", "12 months" in privacy)
check("PRIVACY.md says no IP address is stored", "does not store your IP address" in privacy)
check("PRIVACY.md says on by default", "on by default" in privacy)
check("PRIVACY.md says once a day", "once a day" in privacy)
check("PRIVACY.md lists the three fields", all(f'"{f}"' in privacy for f in install_ping.FIELDS))
check("PRIVACY.md says nothing is sent when off", "Off means nothing is sent at all" in privacy)
check("PRIVACY.md no longer promises no tracking of any kind", "no tracking of any kind" not in privacy)
for name in ("before-install.en.txt", "before-install.vi.txt"):
    page = (ROOT / "packaging" / "windows" / name).read_text(encoding="utf-8-sig")
    check(f"{name} no longer promises no tracking", "no tracking" not in page and "Không theo dõi" not in page)

vi = json.loads((ROOT / "dashboard" / "i18n" / "vi.json").read_text(encoding="utf-8"))
en = json.loads((ROOT / "dashboard" / "i18n" / "en.json").read_text(encoding="utf-8"))
check("vi label", vi.get("settings.install_count") == "Thống kê số máy dùng Javis")
check("en label", en.get("settings.install_count") == "Count this install")
check("vi explanation", vi.get("settings.install_count_info") == (
    "Mỗi ngày Javis gửi một mã ngẫu nhiên, số phiên bản và việc có đang dùng gói trả phí hay không, để chúng tôi "
    "biết có bao nhiêu máy đang cài Javis. Không gửi tên, nội dung trò chuyện, file hay dữ liệu nào của bạn."))
check("en explanation", en.get("settings.install_count_info") == (
    "Once a day Javis sends a random ID, its version number and whether a paid add-on is active, so we know "
    "how many machines run Javis. No names, chats, files or any of your data are sent."))
check("the Settings save route stores the switch (section general)",
      re.search(r'if "install_ping" in patch:[^\n]*\n\s+cfg\["install_ping"\] = bool\(patch\["install_ping"\]\)', main_src)
      is not None)
route_access = json.loads((SERVER / "route_access.json").read_text(encoding="utf-8"))
check("that route is owner only", route_access.get("POST /settings") == "owner")

for f in (SERVER / "install_ping.py", ROOT / "PRIVACY.md", ROOT / "docs" / "dev" / "install-count.md"):
    t = f.read_text(encoding="utf-8")
    check(f"{f.name} has no em or en dash", "\u2014" not in t and "\u2013" not in t)

check("no request ever left for an address other than the local stand-in", _escaped == [], _escaped)
check("the live address was never called", LIVE not in _escaped)

print()
if _fails:
    print(f"{len(_fails)} FAILED: " + ", ".join(_fails))
    sys.exit(1)
print("All install_ping tests passed.")
