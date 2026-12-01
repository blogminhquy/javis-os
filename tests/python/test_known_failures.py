"""The release check: `python tests/run.py --known tests/known_failures.json` (0.686.1).

    python tests/run.py known_failures

Every listed file exists and says why it fails; a red that is not listed fails the run, and so does a listed file
that passes again, so the list cannot hide a new failure or outlive its reason.
"""
from _paths import ROOT  # noqa: E402,F401
import importlib.util
import json

spec = importlib.util.spec_from_file_location("javis_test_runner", ROOT / "tests" / "run.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        fails.append(name)


known_path = ROOT / "tests" / "known_failures.json"
known = runner.read_known(known_path)
check("the list is not empty and is a mapping of file to reason", isinstance(known, dict) and bool(known))
for name, reason in known.items():
    exists = (ROOT / "tests" / "python" / name).is_file() or (ROOT / "tests" / "js" / name).is_file()
    check(f"{name}: the test exists", exists)
    check(f"{name}: the reason is written out", len(reason.strip()) >= 20, reason)
check("the file explains itself", "_note" in json.loads(known_path.read_text(encoding="utf-8")))

new, expected, green_again = runner.split_known(
    ["test_a.py", "test_b.py"], ["test_a.py", "test_b.py", "test_c.py", "test_d.py"],
    {"test_a.py": "r", "test_c.py": "r", "test_x.py": "r"})
check("a red that is not listed is new", new == ["test_b.py"], new)
check("a listed red is expected", expected == ["test_a.py"], expected)
check("a listed file that ran green must leave the list", green_again == ["test_c.py"], green_again)
check("a listed file that did not run says nothing", "test_x.py" not in green_again)

for args in (["--known", "tests/known_failures.json"], ["--known=tests/known_failures.json"]):
    check(f"the runner reads {' '.join(args)}", runner.doc_tham_so(args)["known"] == "tests/known_failures.json")
check("without --known the runner behaves as before", runner.doc_tham_so(["--jobs", "4"])["known"] is None)
runner_src = (ROOT / "tests" / "run.py").read_text(encoding="utf-8")
check("the release check refuses to run without pytest, as CI installs it",
      'known is not None and subprocess.run([py, "-c", "import pytest"]' in runner_src)

if fails:
    print(f"\nFAIL - test_known_failures: {len(fails)} failed: {fails}")
    raise SystemExit(1)
print("\nOK - test_known_failures")
