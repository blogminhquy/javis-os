"""Python runs this file by itself at the start of every program that has this folder on its path: the programs of a coworker or
a background job behind the wall between brains (server/brain_wall.py). See javis_inbox.py. It never stops a program."""
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))

if os.environ.get("JAVIS_BRAIN_INBOX"):
    try:
        import javis_inbox
        javis_inbox.install()
    except Exception:
        pass


def _the_other_one():
    """The sitecustomize this one stands in front of (a Linux distribution or a virtual environment may have its own)."""
    from importlib.machinery import PathFinder
    from importlib.util import module_from_spec
    spec = PathFinder.find_spec("sitecustomize", [p for p in sys.path if os.path.abspath(p or ".") != _here])
    if spec is not None and spec.loader is not None:
        spec.loader.exec_module(module_from_spec(spec))


try:
    _the_other_one()
except Exception:
    pass
