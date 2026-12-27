"""A dashboard turn knows the owner's own request to notify an assistant, even when its caller passes no `user_text`
(issue #2728), and a turn Javis opened by itself never counts as such a request.

    python tests/run.py notice_request_turn
"""
from _paths import ROOT, SERVER  # noqa: F401

import ast
import sys

import pytest

import agent_notices
import notice_names
import nghe_sua
from turn_origin import SELF_STARTED_TURN

ASK = "Chuyển 4 lịch về DỰNG VIDEO"


def notice_request(user_message, user_text):
    """Run the very expression `run_turn` puts under "notice_request" (run_turn is a closure of the socket route)."""
    tree = ast.parse((SERVER / "main.py").read_text(encoding="utf-8"))
    run_turn = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == "run_turn")
    lines = {}
    for n in ast.walk(run_turn):
        if isinstance(n, ast.Assign) and '"notice_request"' in ast.unparse(n.targets[0]).replace("'", '"'):
            lines["set"], value = n.lineno, n.value
        if isinstance(n, ast.Call) and ast.unparse(n.func) == "turn_context.bind":
            lines["bind"] = n.lineno
    assert lines["set"] < lines["bind"]
    return eval(compile(ast.Expression(value), "main.py", "eval"), {   # noqa: S307 - our own source
        "request_text": agent_notices.request_text, "nghe_sua": nghe_sua, "SELF_STARTED_TURN": SELF_STARTED_TURN,
        "user_message": user_message, "user_text": user_text})


def test_the_message_is_the_request_when_no_text_is_passed():
    got = notice_request(ASK, None)
    assert agent_notices.request_text(got, update=True) and notice_names.recipients(got, [("video", "DỰNG VIDEO")])
    assert notice_request("host note\n\n" + ASK, ASK) == got


def test_a_turn_javis_opened_is_not_the_owner_asking():
    token = SELF_STARTED_TURN.set(True)
    try:
        assert notice_request(ASK, None) == ""
    finally:
        SELF_STARTED_TURN.reset(token)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
