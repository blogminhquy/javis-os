"""tests/run.py runs each test file as a plain script, so a file written for pytest (bare `def test_x():` functions)
runs nothing unless it ends with a `__main__` block that hands itself to pytest. Without one the file exits 0 and CI
stays green while not one of its tests ever ran (2026-12-16: eleven files were like that, and one of them hid a slow
memory rebuild that failed every other run).

A file passes when it has a `__main__` block, or when its module-level code calls a test_ function, walks globals() or
exits with SystemExit itself (the script style most files here use), or when it has no top-level test function or
Test class at all.
"""
from _paths import ROOT  # noqa: F401
import ast
from pathlib import Path

HERE = Path(__file__).resolve().parent

# Files another CI step runs with pytest itself, with the reason. Keep this list short.
RUN_ELSEWHERE = {
    # Needs a real browser; the Windows job runs it with pytest and fails on a skip.
    "test_browser_panel_smoke.py",
}


def _has_main_block(tree: ast.Module) -> bool:
    for node in tree.body:
        if isinstance(node, ast.If) and "__main__" in ast.unparse(node.test):
            return True
    return False


def _module_code_runs_tests(tree: ast.Module) -> bool:
    """True when a statement outside any def, class or assignment calls a test_ function or walks globals(), or when the
    module ends its run itself with SystemExit or sys.exit (the script style: checks at module level, then an exit code).
    A bare call to some other local helper, such as `_install_stubs()`, does not count."""
    for node in tree.body:
        if isinstance(node, ast.Raise) and node.exc is not None and "SystemExit" in ast.unparse(node.exc):
            return True
        if not isinstance(node, (ast.Expr, ast.For, ast.While, ast.If, ast.Try, ast.With)):
            continue
        for sub in ast.walk(node):
            if not (isinstance(sub, ast.Call)):
                continue
            name = ast.unparse(sub.func)
            if name.startswith("test_") or name in {"globals", "vars", "sys.exit"}:
                return True
    return False


def _is_test(node) -> bool:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return node.name.startswith("test_")
    return isinstance(node, ast.ClassDef) and node.name.startswith("Test")


def silent_files(folder: Path = HERE) -> list:
    out = []
    for path in sorted(folder.glob("test_*.py")):
        if path.name in RUN_ELSEWHERE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        tests = [n for n in tree.body if _is_test(n)]
        if not tests or _has_main_block(tree) or _module_code_runs_tests(tree):
            continue
        out.append(path.name)
    return out


def test_every_pytest_style_file_hands_itself_to_pytest():
    silent = silent_files()
    assert not silent, (
        "these files define test functions that tests/run.py never calls; end each with\n"
        '    if __name__ == "__main__":\n        raise SystemExit(pytest.main([__file__, "-q"]))\n'
        + "\n".join(silent))


def test_the_check_catches_a_silent_file(tmp_path):
    (tmp_path / "test_silent.py").write_text("def test_a():\n    assert False\n", encoding="utf-8")
    (tmp_path / "test_main.py").write_text(
        'import pytest\n\ndef test_a():\n    pass\n\nif __name__ == "__main__":\n'
        '    raise SystemExit(pytest.main([__file__]))\n', encoding="utf-8")
    (tmp_path / "test_script.py").write_text("def test_a():\n    pass\n\ntest_a()\n", encoding="utf-8")
    (tmp_path / "test_loop.py").write_text(
        "def test_a():\n    pass\n\nfor k, f in list(globals().items()):\n    if k.startswith('test_'):\n        f()\n",
        encoding="utf-8")
    (tmp_path / "test_checks.py").write_text(
        "def check(c):\n    assert c\n\ndef test_path(n):\n    return n\n\ncheck(1)\nraise SystemExit(0)\n",
        encoding="utf-8")
    (tmp_path / "test_setup_only.py").write_text(
        "import sys\n\ndef _setup():\n    return 1\n\nDATA = _setup()\n_setup()\nsys.path.insert(0, '.')\n\n"
        "def test_a():\n    assert False\n", encoding="utf-8")
    (tmp_path / "test_class_only.py").write_text(
        "class TestA:\n    def test_a(self):\n        assert False\n", encoding="utf-8")
    (tmp_path / "test_helpers.py").write_text("X = 1\n", encoding="utf-8")
    assert silent_files(tmp_path) == ["test_class_only.py", "test_setup_only.py", "test_silent.py"]


def test_the_exempt_file_is_still_run_by_ci():
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    for name in RUN_ELSEWHERE:
        assert (HERE / name).is_file(), name
        assert f"pytest -q -rs tests/python/{name}" in ci, f"{name} is exempt here but no CI step runs it"


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
