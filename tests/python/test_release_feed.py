"""The scheduled release check (server/release_feed.py, 2026-12-21).

On 2026-12-21 the Worker behind git.javisos.com ran out of its daily requests: every dashboard call downloaded
VERSION, and CHANGELOG.md and ANNOUNCEMENTS.json were downloaded again every one to two minutes. This file locks
the rule that replaced it:

  1. Only VERSION is asked on the schedule: at most once per six hours (plus a random part), and once at start.
  2. CHANGELOG.md and ANNOUNCEMENTS.json are downloaded only when VERSION names a release whose files are not here.
  3. Every request sends If-None-Match once a copy is kept, and the copies survive a restart.
  4. The routes of main.py never reach the network, however often they are called.
  5. The "Check again" button asks at once (2026-12-22), past the copy Cloudflare keeps at its edge; only two
     presses within a few seconds share one request, and a loop of presses stops at a ceiling.
  6. A scheduled check answered by an edge copy from before a release does not undo what a press saw.

A stand-in server on 127.0.0.1 counts every request. Run: python tests/run.py release_feed
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import http.server
import os
import tempfile
import threading
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-release-feed-")

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def changelog(*versions):
    return "# Log\n\n" + "".join(f"## [{v}] - 2026-12-21\n### Fixes\n- Fix {v}.\n\n" for v in versions)


FILES = {"VERSION": "0.9.0\n", "CHANGELOG.md": changelog("0.9.0"), "CHANGELOG.en.md": changelog("0.9.0"),
         "ANNOUNCEMENTS.json": '{"announcements": [{"id": "news-1", "title": "First"}]}'}
SEEN = []          # (name, If-None-Match or "", status, query string or "")
DOWN = {"on": False}
SLOW = {"s": 0.0}  # every answer waits this long
EDGE = {}          # name -> the body an edge cache still holds: it answers a request that carries no query


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        # Like a static file host: the query does not choose the file. It is only recorded.
        path, _sep, query = self.path.partition("?")
        name = path.rsplit("/", 1)[-1]
        inm = self.headers.get("If-None-Match") or ""
        if SLOW["s"]:
            time.sleep(SLOW["s"])
        if DOWN["on"]:
            SEEN.append((name, inm, 503, query))
            self.send_response(503); self.end_headers(); return
        body = FILES.get(name) if query else EDGE.get(name, FILES.get(name))
        if body is None:
            SEEN.append((name, inm, 404, query))
            self.send_response(404); self.end_headers(); return
        etag = '"%d-%d"' % (len(body), sum(body.encode("utf-8")))
        if inm == etag:
            SEEN.append((name, inm, 304, query))
            self.send_response(304); self.send_header("ETag", etag); self.end_headers(); return
        SEEN.append((name, inm, 200, query))
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("ETag", etag)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["JAVIS_RELEASE_FEED_URL"] = f"http://127.0.0.1:{srv.server_address[1]}/javis-os/raw"
for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
    os.environ.pop(k, None)     # the stand-in is on this machine

import release_feed as rf  # noqa: E402

NAMES = ["CHANGELOG.md", "ANNOUNCEMENTS.json", "CHANGELOG.en.md", "CHANGELOG.xx.md"]


def names_of(rows):
    return [r[0] for r in rows]


def run(reason, installed):
    del SEEN[:]
    ok = asyncio.run(rf.check(reason, installed, NAMES))
    return ok, list(SEEN)


def age(seconds):
    """Make the last check look `seconds` old, with the next scheduled one already due."""
    st = rf._load()
    st["checked_at"] = time.time() - seconds
    st["next_at"] = time.time() - 1


# ── 1. A machine already on the newest release: one request, no file downloaded ──────────────
ok, rows = run("boot", "0.9.0")
check("first check asks VERSION once and nothing else", ok and names_of(rows) == ["VERSION"], str(rows))
check("VERSION is known without the network afterwards", rf.latest() == "0.9.0")
check("no release file was kept: the install has them", rf.text("CHANGELOG.md") is None)

# ── 2. Inside the six hours nothing is asked, whatever the reason ────────────────────────────
ok, rows = run("timer", "0.9.0")
check("timer inside the interval: no request", not ok and rows == [])
ok, rows = run("boot", "0.9.0")
check("a restart right after a check: no request (restart loops)", not ok and rows == [])
st = rf._load()
wait = st["next_at"] - st["checked_at"]
check("next check is six hours away plus a random part",
      rf.INTERVAL <= wait <= rf.INTERVAL + rf.JITTER, str(wait))
check("the random part differs between checks", len({round(rf._wait(rf.INTERVAL), 3) for _ in range(8)}) > 1)
st["checked_at"] = time.time()                 # a check ended this very second, however slow this machine is
ok, rows = run("manual", "0.9.0")
check("Check again in the same seconds as a check: no second request", not ok and rows == [])

# ── 3. Six hours later, nothing new: one conditional request answered 304 ────────────────────
age(rf.INTERVAL + 60)
ok, rows = run("timer", "0.9.0")
check("timer after the interval: VERSION only, with If-None-Match, 304",
      ok and len(rows) == 1 and rows[0][0] == "VERSION" and rows[0][1] and rows[0][2] == 304, str(rows))

# ── 4. VERSION changes: now, and only now, the release files are downloaded ──────────────────
FILES["VERSION"] = "0.9.1\n"
FILES["CHANGELOG.md"] = changelog("0.9.1", "0.9.0")
FILES["CHANGELOG.en.md"] = changelog("0.9.1", "0.9.0")
age(rf.INTERVAL + 60)
ok, rows = run("timer", "0.9.0")
check("new VERSION: every release file is asked exactly once",
      ok and sorted(names_of(rows)) == sorted(["VERSION"] + NAMES), str(rows))
check("a file the release does not have (404) is not a failure", rf.error() == "" and rf.latest() == "0.9.1")
check("the changelog and the news are kept on disk",
      "0.9.1" in (rf.text("CHANGELOG.md") or "") and "news-1" in (rf.text("ANNOUNCEMENTS.json") or ""))
check("a kept file has a stamp for parse caches", rf.stamp("CHANGELOG.md") is not None and rf.stamp("nope") is None)

age(rf.INTERVAL + 60)
ok, rows = run("timer", "0.9.0")
check("same VERSION at the next check: the files are not asked again", names_of(rows) == ["VERSION"], str(rows))

# ── 5. The copies survive a restart, and the next download is conditional ────────────────────
rf.forget()
check("after a restart VERSION and the files are still known",
      rf.latest() == "0.9.1" and "0.9.1" in (rf.text("CHANGELOG.md") or ""))
FILES["VERSION"] = "0.9.2\n"
FILES["CHANGELOG.md"] = changelog("0.9.2", "0.9.1", "0.9.0")
age(rf.INTERVAL + 60)
ok, rows = run("timer", "0.9.0")
by = {r[0]: r for r in rows}
check("next release: the changed file is downloaded, the unchanged ones answer 304",
      by["CHANGELOG.md"][2] == 200 and by["ANNOUNCEMENTS.json"][2] == 304 and by["CHANGELOG.en.md"][2] == 304, str(rows))
check("every repeated request carried If-None-Match",
      all(r[1] for r in rows if r[0] != "CHANGELOG.xx.md"), str(rows))

# ── 6. Check again: asks at once, whatever the schedule says ─────────────────────────────────
check("the gap between two presses is seconds, not minutes", 1 <= rf.MANUAL_GAP <= 30, str(rf.MANUAL_GAP))
age(60)                                        # a check ran one minute ago (start-up, the schedule or a press)
rf._load()["next_at"] = time.time() + 3600     # and the schedule is not due
ok, rows = run("timer", "0.9.0")
check("the schedule itself still waits", rows == [])
ok, rows = run("manual", "0.9.0")
check("Check again one minute after a check: one VERSION request, now",
      ok and names_of(rows) == ["VERSION"] and rows[0][2] == 304, str(rows))
check("it goes past the edge copy: the request carries a query the cache has not seen",
      rows[0][3].startswith("t=") and rows[0][3][2:].isdigit(), str(rows))
next_at = rf._load()["next_at"]
check("and the schedule starts again from this check", rf.INTERVAL <= next_at - time.time() <= rf.INTERVAL + rf.JITTER + 5)
ok, rows = run("manual", "0.9.0")
check("pressed again in the same seconds (a double click, a second tab): no second request", rows == [])

# A release published since the last check is seen by the press, files included, each past the edge copy.
FILES["VERSION"] = "0.9.3\n"
FILES["CHANGELOG.md"] = changelog("0.9.3", "0.9.2", "0.9.1", "0.9.0")
age(rf.MANUAL_GAP + 1)
rf._load()["next_at"] = time.time() + 3600
ok, rows = run("manual", "0.9.0")
check("a release published a moment ago shows on the press",
      ok and rf.latest() == "0.9.3" and "0.9.3" in (rf.text("CHANGELOG.md") or ""), str(rows))
check("every file of that press was asked past the edge copy",
      sorted(names_of(rows)) == sorted(["VERSION"] + NAMES) and all(r[3].startswith("t=") for r in rows), str(rows))
age(rf.INTERVAL + 60)
ok, rows = run("timer", "0.9.0")
check("a scheduled check sends no query: it may use the edge copy", names_of(rows) == ["VERSION"] and rows[0][3] == "", str(rows))

# Two presses a few seconds apart must not send the same query, or the second is answered from the edge.
stamps = []
for back in (20, 10):
    age(back)
    st = rf._load()
    st["next_at"] = time.time() + 3600
    real = time.time
    time.time = lambda b=back: real() - b + 20  # the press happens "20 - back" seconds after the first one
    try:
        ok, rows = run("manual", "0.9.0")
    finally:
        time.time = real
    stamps.append(rows[0][3] if rows else "")
check("two presses ten seconds apart carry different queries", len(set(stamps)) == 2 and all(stamps), str(stamps))

# Two tabs press while a check is still on its way, and the schedule comes due in the same moment: one request.
SLOW["s"] = 0.4
age(rf.INTERVAL + 60)
del SEEN[:]


async def together():
    return await asyncio.gather(rf.check("manual", "0.9.0", NAMES), rf.check("manual", "0.9.0", NAMES),
                                rf.check("timer", "0.9.0", NAMES))


res = asyncio.run(together())
SLOW["s"] = 0.0
check("three checks at once make one request", sorted(res) == [False, False, True] and names_of(SEEN) == ["VERSION"],
      str((res, SEEN)))

# The ceiling: a loop of presses (a page gone wrong) stops, the schedule does not, and the button comes back.
rf._load()["manual_at"] = []
asked = 0
for _ in range(rf.MANUAL_MAX + 5):
    age(rf.MANUAL_GAP + 1)
    rf._load()["next_at"] = time.time() + 3600
    ok, rows = run("manual", "0.9.0")
    asked += len(rows)
check("a loop of presses reaches the network MANUAL_MAX times, then stops", asked == rf.MANUAL_MAX, str(asked))
check("no person reaches the ceiling, and a loop stays far below one request every few seconds",
      15 <= rf.MANUAL_MAX <= 60 and rf.MANUAL_WINDOW >= 300 and rf.MANUAL_MAX * 86400 / rf.MANUAL_WINDOW <= 5000)
age(rf.INTERVAL + 60)
ok, rows = run("timer", "0.9.0")
check("the schedule is not held back by a spent ceiling", ok and names_of(rows) == ["VERSION"], str(rows))
st = rf._load()
st["manual_at"] = [t - rf.MANUAL_WINDOW for t in st["manual_at"]]
age(rf.MANUAL_GAP + 1)
ok, rows = run("manual", "0.9.0")
check("after the window the button asks again", ok and names_of(rows) == ["VERSION"], str(rows))
rf._load()["manual_at"] = []

# ── 7. The address is down: the kept copy stays, and the retry is not immediate ──────────────
DOWN["on"] = True
age(rf.INTERVAL + 60)
ok, rows = run("timer", "0.9.0")
st = rf._load()
check("a failed check keeps the last VERSION and says why",
      not ok and rf.latest() == "0.9.3" and rf.error() != "" and len(rows) == 1, str(rows))
check("after a failure the next try waits about RETRY, not six hours and not zero",
      rf.RETRY <= st["next_at"] - st["checked_at"] <= rf.RETRY * 1.4)
ok, rows = run("timer", "0.9.0")
check("no hammering while the address is down", rows == [])
age(rf.MANUAL_GAP + 1)
st = rf._load()
st["next_at"] = time.time() + 3600
ok, rows = run("manual", "0.9.0")
st = rf._load()
check("a press while the address is down: one request, the failure is said, the kept release stays",
      not ok and len(rows) == 1 and rf.error() != "" and rf.latest() == "0.9.3", str(rows))
check("that failed press is stamped, and the next scheduled try is about RETRY away, not six hours",
      time.time() - st["checked_at"] < 5 and rf.RETRY <= st["next_at"] - st["checked_at"] <= rf.RETRY * 1.4)
ok, rows = run("manual", "0.9.0")
check("pressed again at once while it is down: no request", rows == [])
DOWN["on"] = False

# ── 8. main.py's routes read the disk only ───────────────────────────────────────────────────
import main  # noqa: E402

main._read_version = lambda: "0.9.0"
del SEEN[:]


async def many():
    out = None
    for _ in range(40):
        out = await main.version_info()
        await main._notifications_data()
        await main.changelog_index(limit=20)
        main._NOTIFICATION_CACHE.update({"at": 0.0, "data": None})
    return out


d = asyncio.run(many())
check("40 rounds of /version, /notifications and /changelog make no request", SEEN == [], str(SEEN[:5]))
check("/version still reports the newer release from the kept copy",
      d["latest"] == "0.9.3" and d["update_available"] is True, str(d.get("latest")))

# The Check again button of the Update page asks /changelog?refresh=1, then reads /version.
FILES["VERSION"] = "0.9.5\n"
FILES["CHANGELOG.md"] = changelog("0.9.5", "0.9.3", "0.9.2", "0.9.1", "0.9.0")
age(60)
rf._load()["next_at"] = time.time() + 3600
del SEEN[:]
asyncio.run(main.changelog_info(limit=20, offset=0, refresh=1))
check("/changelog?refresh=1 asks now and takes in the release just published",
      rf.latest() == "0.9.5" and "0.9.5" in (rf.text("CHANGELOG.md") or "") and "VERSION" in names_of(SEEN)
      and all(r[3].startswith("t=") for r in SEEN), str((rf.latest(), SEEN[:3])))
del SEEN[:]
d = asyncio.run(main.version_info())
check("/version then reports that release without asking again", d["latest"] == "0.9.5" and SEEN == [], str(d.get("latest")))
sett = (ROOT / "dashboard" / "console-settings.js").read_text(encoding="utf-8")
press = sett.split('const check = q("updVerCheck");', 1)[1].split("const update = q(", 1)[0]
check("the button fetches the first page with refresh before it redraws the version",
      "await _clFetchPage(0, true)" in press and press.index("await _clFetchPage(0, true)") < press.index("await loadVersion();"))

# An edge copy from before the release must not undo the press: the scheduled check asks the stored file before it
# believes an older VERSION.
EDGE["VERSION"] = "0.9.3\n"
age(rf.INTERVAL + 60)
ok, rows = run("timer", "0.9.0")
check("a scheduled check answered by an older edge copy keeps the newer release",
      ok and rf.latest() == "0.9.5" and "0.9.5" in (rf.text("CHANGELOG.md") or ""), str((rf.latest(), rows)))
check("it asked the stored file once, past the edge, and no release file",
      names_of(rows) == ["VERSION", "VERSION"] and rows[0][3] == "" and rows[1][3].startswith("t="), str(rows))
check("older means by number, not by text: 0.9.9 is older than 0.9.10",
      rf._older("0.9.9", "0.9.10") and not rf._older("0.9.10", "0.9.9") and not rf._older("0.9.10", "0.9.10"))
EDGE.clear()
age(rf.INTERVAL + 60)
ok, rows = run("timer", "0.9.0")
check("with the edge copy gone the scheduled check is one plain request again",
      names_of(rows) == ["VERSION"] and rows[0][3] == "" and rf.latest() == "0.9.5", str(rows))
FILES["VERSION"] = "0.9.4\n"                  # the release was withdrawn: the stored file itself says so
FILES["CHANGELOG.md"] = changelog("0.9.4", "0.9.3", "0.9.2", "0.9.1", "0.9.0")
age(rf.INTERVAL + 60)
ok, rows = run("timer", "0.9.0")
check("a release that really was withdrawn is still followed",
      ok and rf.latest() == "0.9.4" and names_of(rows)[:2] == ["VERSION", "VERSION"], str((rf.latest(), rows)))

news, _err = asyncio.run(main._load_community_announcements())
check("the kept ANNOUNCEMENTS.json reaches the news feed", any(x["id"] == "news-1" for x in news))
check("the release files asked for include the install's translations",
      {"CHANGELOG.md", "ANNOUNCEMENTS.json", "CHANGELOG.en.md"} <= set(main._release_feed_names()))

# ── 9. No address configured: nothing runs ───────────────────────────────────────────────────
os.environ["JAVIS_RELEASE_FEED_URL"] = ""
rf.forget()
ok, rows = run("boot", "0.9.0")
check('JAVIS_RELEASE_FEED_URL="" means never ask', not ok and rows == [] and rf.latest() == "")
asyncio.run(asyncio.wait_for(rf.run_forever(lambda: "0.9.0", lambda: NAMES), 2))
check("the background task ends at once without an address", True)

src = (SERVER / "main.py").read_text(encoding="utf-8")
check("main.py no longer downloads VERSION, CHANGELOG or ANNOUNCEMENTS itself",
      not any(x in src for x in ("{RELEASE_RAW}/VERSION", "{RELEASE_RAW}/CHANGELOG", "{RELEASE_RAW}/ANNOUNCEMENTS")))

srv.shutdown()
if fails:
    print("\nFAIL:", len(fails), fails)
    raise SystemExit(1)
print("\nall ok")
