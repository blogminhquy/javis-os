"""A scheduled script that keeps failing: the reason first, one card, closed when it works again (issue #2784).

    python tests/run.py run_failures
"""
import asyncio
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path

import pytest

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-run-failures-"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "server"))
import brain_wall  # noqa: E402
import inbox  # noqa: E402
import reminders  # noqa: E402
import run_failures  # noqa: E402

def kind(output, code=1):
    return run_failures.script_message("a.py", "", output, code)[3]


DEEP = "import asyncio\n" + "async def main():\n    raise RuntimeError('the shop key expired')\nasyncio.run(main())\n"


@pytest.fixture
def job(tmp_path, monkeypatch):
    """`run(source)` writes the script and fires the job as the schedule would: (what was posted, the open cards)."""
    monkeypatch.setattr(inbox, "STORE", tmp_path / "inbox.json")
    monkeypatch.setattr(reminders.localefmt, "chu", lambda vi, en: en)
    scripts = tmp_path / "Javis" / "scripts"
    scripts.mkdir(parents=True)
    script = scripts / "watch.py"
    script.write_text(DEEP, encoding="utf-8")
    posted, works = [], [True]

    async def send(chat_id, text, viec=None, web="", brain="", dedup="", notice=None, **_):
        posted.append(text)
        inbox.add(text, kind="report", dedup=dedup, title=notice["title"], summary=notice["summary"], level=notice["level"])
        return works[0], ""

    def atomic(path, text):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8")

    feature = reminders.RemindersFeature(reminders.RemindersDeps(
        brain_root=lambda _b: str(tmp_path), atomic_write_text=atomic, send_telegram=send, build_system_prompt=lambda _b: "",
        aux_model=lambda: None, safe_tools=[], readonly_tools=[], scheduler_brains=lambda: [str(tmp_path)]))
    rid = feature._create(str(tmp_path), "", label="Watch the shop", mode="script", script="watch.py", repeat_min=10,
                          delay_min=1)["id"]

    def stored():
        return next(r for r in feature._load(str(tmp_path))["reminders"] if r["id"] == rid)

    async def by_hand():
        await feature.run_now(str(tmp_path), rid)
        await feature.cho_viec_nen()

    def run(source=None, hand=False):
        if source is not None and source != script.read_text(encoding="utf-8"):
            script.write_text(source, encoding="utf-8")
        before = len(posted)
        asyncio.run(by_hand() if hand else feature._fire(str(tmp_path), {**stored(), "due_at": time.time()}))
        return posted[before:], [c for c in inbox.danh_sach() if not c["read"]]

    def paused(on):
        data = feature._load(str(tmp_path))
        next(r for r in data["reminders"] if r["id"] == rid)["status"] = "paused" if on else "pending"
        feature._save(str(tmp_path), data)

    run.stored, run.works, run.paused, run.brain = stored, works, paused, tmp_path
    return run


def test_the_reason_comes_first_and_the_traceback_after(job):
    (message,), (card,) = job()
    first = message.splitlines()[0]
    assert "watch.py" in first and first.endswith("RuntimeError: the shop key expired")
    assert "Javis itself is running fine" in message.splitlines()[2]
    assert message.index("Javis itself") < message.index("```") < message.index("Traceback")
    assert "the shop key expired" in card["body"][:120] and card["summary"] == "RuntimeError: the shop key expired"
    assert job.stored()["error"] == "RuntimeError: the shop key expired"


def test_the_same_failure_again_is_one_card_that_counts(job):
    assert len(job()[0]) == 1
    for _ in range(7):
        posted, cards = job()
        assert posted == [] and len(cards) == 1
    assert "8 times, last at" in cards[0]["summary"] and cards[0]["level"] == "urgent"


def test_a_run_that_works_closes_the_card(job):
    job(), job()
    posted, cards = job("print('[SILENT]')\n")
    assert posted == [] and cards == [] and "failing" not in job.stored()
    card = inbox.danh_sach()[0]
    assert card["title"] == "Watch the shop: works again" and card["level"] == "info"
    assert "the shop key expired" in card["summary"] and "2 times" in card["summary"]
    assert len(job(DEEP)[0]) == 1           # it breaks again later: that is news


@pytest.mark.parametrize("change", ["another reason", "the script was edited", "run by hand", "a day later"])
def test_what_is_news_is_told_again_and_leaves_one_open_card(job, monkeypatch, change):
    job()
    source, hand = None, False
    if change == "another reason":
        source = DEEP.replace("key expired", "address moved")
    elif change == "the script was edited":
        source = "# tried a fix\n" + DEEP
    elif change == "run by hand":
        hand = True
    elif change == "a day later":
        monkeypatch.setattr(run_failures, "REPEAT_S", 0)
    posted, cards = job(source, hand)
    assert len(posted) == 1 and len(cards) == 1
    news = change in ("another reason", "the script was edited")
    assert ("failed this way 2 times" in posted[0].partition("Traceback")[0]) == (not news)


def test_a_channel_that_is_down_changes_nothing(job):
    """Telegram blocked: the chat and the bell have the message, so the next run does not post it again."""
    job.works[0] = False
    assert len(job()[0]) == 1
    posted, cards = job()
    assert posted == [] and len(cards) == 1


def test_a_paused_job_tried_by_hand_leaves_no_old_state(job):
    """Fixed outside the script and tried while paused: when it breaks again after that, the owner is told."""
    job()
    job.paused(True)
    posted, cards = job("import os, sys\nsys.exit(0 if os.path.exists('key') else 'no key')\n", hand=True)
    assert len(posted) == 1 and job.stored()["failing"]["cause"] == "no key" and len(cards) == 1
    (job.brain / "key").write_text("x", encoding="utf-8")
    assert job(hand=True) == ([], []) and "failing" not in job.stored()
    (job.brain / "key").unlink()
    job.paused(False)
    assert len(job()[0]) == 1


@pytest.mark.parametrize("one, two, same", [
    ("2026-12-27 05:46:59,722 ERROR the shop key expired", "2026-12-28 11:02:10,004 ERROR the shop key expired", True),
    ("APIError: overloaded (req_011CSxk2)", "APIError: overloaded (req_019ZqpL7)", True),
    ("no job 550e8400-e29b-41d4-a716-446655440000", "no job 6ba7b810-9dad-11d1-80b4-00c04fd430c8", True),
    ("retry after 37 seconds", "retry after 52 seconds", True),
    ("read 12 orders\nno module axios", "read 7 orders\nno module axios", True),
    ("node (pid 4121) lost the shop at 0x7f21aa90", "node (pid 733) lost the shop at 0x7f90bb10", True),
    ("HTTPError: 404 Not Found", "HTTPError: 500 Server Error", False),
    ("curl: (22) The requested URL returned error: 503", "curl: (22) The requested URL returned error: 401", False),
    ("the shop answered 503 again", "the shop answered 401 again", False),
    ("POS API failed, code 10013", "POS API failed, code 10002", False),
    ("connect ECONNREFUSED 127.0.0.1:5432", "connect ECONNREFUSED 127.0.0.1:6379", False),
    ("No module named 'oauth2client'", "No module named 'html5lib_x'", False),
    ("no table orders_2026", "no table customers_2026", False),
    ("the shop key expired", "the shop closed your account", False),
])
def test_one_reason_is_known_again_by_its_words(one, two, same):
    assert (kind(one) == kind(two)) == same
    assert (kind(one + "\nthe report was not sent") == kind(two + "\nthe report was not sent")) == same


def test_uuids_are_one_reason():
    assert len({kind(f"no job {uuid.uuid4()}") for _ in range(60)}) == 1


def test_a_long_output_is_known_again_wherever_it_was_cut():
    cut = "x" * 40 + " a\n" + "one line\n" * 200
    assert kind(cut) == kind(cut[9:]) != kind(cut + "and another")


def test_a_reason_that_was_printed_counts(job):
    """Many scripts print why and stop, with nothing but a warning in the error output."""
    source = ("import pathlib, sys, warnings\nwarnings.warn('old api')\nprint('Reading')\n"
              "print(pathlib.Path('why').read_text())\nsys.exit(1)\n")
    (job.brain / "why").write_text("the shop is down", encoding="utf-8")
    (message,), _ = job(source)
    assert message.splitlines()[0].endswith("failed: the shop is down") and "old api" in message
    assert job()[0] == []
    (job.brain / "why").write_text("the shop key expired", encoding="utf-8")
    assert job()[0][0].splitlines()[0].endswith("failed: the shop key expired")
    assert kind("", code=2) != kind("", code=7)


@pytest.mark.parametrize("state", [{"count": "x", "since": "x", "told": "x", "last": "x", "key": 5}, {"key": "k"}, [], "x"])
def test_a_spoilt_state_stops_nothing(job, state):
    run_failures.worked(state, "Watch", None)
    kept = {**state, "kind": "1"} if isinstance(state, dict) else state
    assert run_failures.failed(kept, "no key", "1", "k", None)[1]
    assert run_failures.failed({"kind": "1", "count": 1, "told": time.time() + 9e6}, "no key", "1", "k", None)[1]   # clock moved back


@pytest.mark.parametrize("output, reason", [
    ("Traceback (most recent call last):\n  File \"a.py\"\nKeyError: 'id'\n", "KeyError: 'id'"),
    ("Traceback (most recent call last):\n  File \"a.py\"\nKeyError: 'token'\n\nDuring handling of the above exception, "
     "another exception occurred:\n\nTraceback (most recent call last):\n  File \"a.py\"\n    ~~~^^^\n"
     "KeyExpired: renew the shop key\nUnclosed client session\n", "KeyExpired: renew the shop key"),
    ("  File \"a.py\", line 3\n    x = = 1\n        ^\nSyntaxError: invalid syntax", "SyntaxError: invalid syntax"),
    ("Traceback (most recent call last):\n  File \"a.py\"\nValueError: 1 error\nfield\n  Input is wrong", "ValueError: 1 error"),
    ("  + Exception Group Traceback (most recent call last):\n  |   File \"a.py\"\n  | ExceptionGroup: two (1 sub-exception)\n"
     "  +-+---------------- 1 ----------------\n    | Traceback (most recent call last):\n    |   File \"a.py\"\n"
     "    | RuntimeError: no stock\n    +------------------------------------", "RuntimeError: no stock"),
    ("/x/a.js:3\n    throw new Error('no key')\n    ^\n\nError: no key\n    at main (/x/a.js:3)\n    at run (/x/a.js:9)\n\n"
     "Node.js v22.1.0", "Error: no key"),
    ("/x/a.js:1\nthrow 'the shop key expired'\n^\nthe shop key expired\n(Use `node --trace-uncaught ...` to show where the "
     "exception was thrown)\n\nNode.js v22.24.0", "the shop key expired"),
    ("Get-Content : Cannot find path 'C:\\x'.\nAt C:\\b\\a.ps1:3 char:1\n+ Get-Content x\n+ ~~~~~~~~~~~~~\n"
     "    + CategoryInfo          : ObjectNotFound: (C:\\x:String)\n    + FullyQualifiedErrorId : PathNotFound",
     "Get-Content : Cannot find path 'C:\\x'."),
    ("Get-Content: /b/a.ps1:3\nLine |\n   3 |  Get-Content x\n     |  ~~~~~~~~~~~~~\n     | Cannot find path 'x'.",
     "Cannot find path 'x'."),
    ("node:internal/modules/cjs/loader:1228\n  throw err;\n  ^\n\nError: Cannot find module 'axios'\nRequire stack:\n"
     "- /b/watch.js\n    at Module._resolveFilename (node:internal:1225)\n    at a (b:1) {\n  code: 'MODULE_NOT_FOUND',\n"
     "  requireStack: [ '/b/watch.js' ]\n}\n\nNode.js v22.24.0", "Error: Cannot find module 'axios'"),
    ("Traceback (most recent call last):\n  File \"a.py\"\nRuntimeError: the shop key expired\nException ignored in: <function "
     "B.__del__ at 0x7f>\nTraceback (most recent call last):\n  File \"b.py\"\nRuntimeError: Event loop is closed",
     "RuntimeError: the shop key expired"),
    ("Exception ignored in: <function B.__del__ at 0x7f>\nTraceback (most recent call last):\n  File \"b.py\"\nKeyError: 1\n"
     "Traceback (most recent call last):\n  File \"a.py\"\nRuntimeError: the shop is down", "RuntimeError: the shop is down"),
    ("node:events:497\n      throw er; // Unhandled 'error' event\n      ^\n\nError: connect ECONNREFUSED 127.0.0.1:39111\n"
     "    at TCPConnectWrap.afterConnect (node:net:1611)\nEmitted 'error' event on ClientRequest instance at:\n"
     "    at emitErrorEvent (node:_http_client:108:11)\n  errno: -111,\n}\n\nNode.js v22.24.0",
     "Error: connect ECONNREFUSED 127.0.0.1:39111"),
    ("'jq' is not recognized as an internal or external command,\r\noperable program or batch file.\r\n",
     "'jq' is not recognized as an internal or external command,"),
    ("  % Total    % Received % Xferd  Average Speed   Time\n                                 Dload  Upload   Total\n"
     "\r  0     0    0     0    0     0      0      0 --:--:--\r100  1534  100  1534    0     0  1937k      0 --:--:--\n"
     "jq: error: no field\n", "jq: error: no field"),
    ("The term 'jqq' is not recognized as the name of a cmdlet. Check the spelling of the name, or if a path was\n"
     "included, verify that the path is correct and try again.\nAt C:\\b\\a.ps1:3 char:1\n+ jqq\n    + CategoryInfo : x",
     "The term 'jqq' is not recognized as the name of a cmdlet. Check the spelling of the name, or if a path was "
     "included, verify that the path is correct and try again."),
    ("reading\nbash: line 3: jq: command not found\n", "bash: line 3: jq: command not found"),
    ("Could not read the orders:\n  shop A: key expired\n", "Could not read the orders: shop A: key expired"),
    ("Could not read the orders:\n", "Could not read the orders:"),
    ("[UnhandledPromiseRejection: This error originated either by throwing. The promise rejected with the reason "
     "\"the shop key expired\".] {\n  code: 'ERR_UNHANDLED_REJECTION'\n}\n\nNode.js v22.24.0", "the shop key expired"),
    ("/b/a.py:2: UserWarning: old api\n  warnings.warn('old api')\n", ""),
    ("  only indented\n", "only indented"), ("^^^\n", ""), ("", ""),
])
def test_the_line_that_says_why(output, reason):
    assert run_failures.error_line(output) == reason


def test_what_the_wall_between_brains_says_is_not_folded_away(job, monkeypatch):
    """The words that caused the hint may be cut off a long traceback: the hint is known by itself."""
    hint = brain_wall.script_hint("Permission denied", job.brain)

    async def walled(self, brain, script):
        return "", hint + "\n\n  File \"a.py\"\n" * 9 + "ShopError: closed", 1
    monkeypatch.setattr(reminders.RemindersFeature, "_run_script", walled)
    (message,), _ = job()
    assert hint and message.index("ShopError: closed") < message.index(hint) < message.index("Technical details:")
    assert "Javis itself" not in message


def test_what_javis_itself_says_is_not_blamed_on_the_script(monkeypatch):
    monkeypatch.setattr(reminders.localefmt, "chu", lambda vi, en: en)
    message, cause, details = run_failures.script_message("a.py", "", "script exceeded 120s -> killed", -1)[:3]
    assert message == "⚠ Script a.py failed: script exceeded 120s -> killed" and cause in message and not details
    walled, cause, details, _ = run_failures.script_message(
        "a.py", "", "It may only open this brain.\n\nTraceback\nPermissionError: no", 1, "It may only open this brain.")
    assert cause == "PermissionError: no" and "It may only open" in walled and "Javis itself" not in walled
    assert "Traceback" in details and "It may only open" not in details
    long = run_failures.script_message("a.py", "", "x" * 900, 1)
    assert len(long[1]) == 300 and "x" * 900 in long[2]
    assert "exit code 3" in run_failures.script_message("a.py", "", "", 3)[0]


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
