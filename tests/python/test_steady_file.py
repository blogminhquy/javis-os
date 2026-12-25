"""A state file keeps its content readable for programs that opened its spares before (server/steady_file.py).

    python tests/run.py steady_file

The part with the kernel wall is in test_brain_wall.py. This one holds the file itself: it changes in one step, a program
that reads it never gets half of a version, and nothing that is not a free spare is ever written.
"""
from _paths import SERVER  # noqa: E402,F401
import os
import sys
import tempfile
import threading
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-steady-")).resolve()
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")

import json_store  # noqa: E402
import secret_guard  # noqa: E402
import steady_file as sf  # noqa: E402

_fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        _fails.append(name)


def new(name):
    d = _TMP / name
    d.mkdir()
    p = d / "settings.json"
    p.write_bytes(b"first")
    return p


def no_leftovers(p):
    return sorted(x.name for x in p.parent.iterdir()) == ["brain-wall", p.name]


def inode(p):
    return os.stat(p).st_ino


p = new("plain")
check("a file without spares is left to the caller", sf.publish(p, b"x") is False and p.read_bytes() == b"first"
      and [x.name for x in p.parent.iterdir()] == [p.name])
check("the guard of the secret files knows the spares",
      secret_guard.check_text(f"cat {sf.spares(Path(os.environ['JAVIS_STATE_DIR']) / 'settings.json')[0]}") == "settings.json")

if not sys.platform.startswith("linux"):
    check("other systems get no spares", sf.prepare(p) == [] and not (p.parent / "brain-wall").exists())
elif sf.prepare(p) == [] or not sf.publish(p, b"try"):
    print("skip: this disk has no hard links or no leases, files are replaced as before")
else:
    sf.REST_S = 0           # the pause between two uses of one spare is checked on its own below
    p = new("save")
    made = sf.prepare(p)
    known = {inode(s) for s in made}
    check("the spares are private and empty", len(made) == sf.COUNT == len(known)
          and all(os.stat(s).st_mode & 0o777 == 0o600 and not os.stat(s).st_size for s in made))
    os.chmod(p, 0o644)
    ok = []
    for i in range(3 * sf.COUNT):
        ok.append(sf.publish(p, b"version %d" % i) and p.read_bytes() == b"version %d" % i and inode(p) in known)
    check("every save lands in a file that was there before", all(ok), ok)
    kept = sorted(s.read_bytes() for s in sf.spares(p) if s.stat().st_size)
    check("only the version before it is kept", kept == sorted(b"version %d" % (3 * sf.COUNT - i) for i in (1, 2)), kept)
    check("a file others could read is private after a save", os.stat(p).st_mode & 0o777 == 0o600)
    sf.prepare(p)
    check("the next start behind the wall empties that one too", [s.read_bytes() for s in sf.spares(p) if s.stat().st_size]
          == [p.read_bytes()])
    check("no leftovers, and the spares are not made anew", no_leftovers(p) and sf.prepare(p) == made
          and {inode(s) for s in made} == known)

    p = new("reader")
    sf.prepare(p)
    sf.publish(p, b"A" * 9000)
    with open(p, "rb", buffering=0) as slow:
        got = slow.read(4000)
        for i in range(2 * sf.COUNT):
            sf.publish(p, b"B" * 7000)
        got += slow.read()
    check("a program in the middle of reading gets the whole of its version", got == b"A" * 9000, len(got))

    p = new("backup")
    sf.prepare(p)
    sf.publish(p, b"in the backup")
    copy = p.parent.parent / "copy.json"
    os.link(p, copy)                            # a backup made of hard links
    for i in range(2 * sf.COUNT):
        sf.publish(p, b"later")
    check("a file with a second name elsewhere is never written", copy.read_bytes() == b"in the backup" and p.read_bytes() == b"later")

    p = new("edited")
    sf.prepare(p)
    sf.publish(p, b"one")
    other = p.with_name("editor")
    other.write_bytes(b"by hand")
    os.replace(other, p)
    check("a file an editor replaced is read as it is, and saved again", p.read_bytes() == b"by hand"
          and sf.publish(p, b"two") and p.read_bytes() == b"two")

    p = new("absent")
    p.unlink()
    sf.prepare(p)
    check("the first save of a file that was not there", sf.publish(p, b"new") and p.read_bytes() == b"new")

    p = new("fails")
    sf.prepare(p)
    real = os.replace

    def broken(*a, **k):
        raise OSError("no")
    os.replace = broken
    try:
        done = sf.publish(p, b"lost")
    finally:
        os.replace = real
    check("a save that fails changes nothing", done is False and p.read_bytes() == b"first" and no_leftovers(p)
          and not any(s.stat().st_size for s in sf.spares(p)))

    p = new("turns")
    known = [inode(s) for s in sf.prepare(p)]
    sf.REST_S = 60
    burst = [known.index(inode(p)) for i in range(3 * sf.COUNT) if sf.publish(p, b"%d" % i)]
    check("in a burst of saves the spares take turns", burst == [i % sf.COUNT for i in range(3 * sf.COUNT)], burst)
    readers = [open(s, "rb") for i, s in enumerate(sf.spares(p)) if i < sf.COUNT - 2]
    check("the version replaced a moment ago is not written, even as the only one left", sf.publish(p, b"x") is False)
    sf.REST_S = 0
    check("later it is", sf.publish(p, b"again") and p.read_bytes() == b"again")
    for f in readers:
        f.close()

    p = new("leftover")
    first = Path(sf.prepare(p)[0])
    first.write_bytes(b"half")
    os.link(first, sf._second_name(first))      # Javis stopped between the link and the rename
    check("a save that was cut off costs no spare", sf.publish(p, b"next") and inode(p) == inode(first)
          and not sf._second_name(first).exists())

    p = new("rights")
    for s in sf.prepare(p):
        os.chmod(s, 0)
    os.chmod(p, 0)                              # the wall does not stop a program from changing the rights of a file
    check("rights taken away come back with the next save", all(sf.publish(p, b"%d" % i) and p.read_bytes() == b"%d" % i
                                                                for i in range(sf.COUNT + 2)) and len(sf.prepare(p)) == sf.COUNT)

    p = new("one-name")
    sf.prepare(p)
    real = os.fstat
    os.fstat = lambda fd: os.stat_result([*real(fd)[:3], 1, *real(fd)[4:]])
    try:
        done = sf.publish(p, b"x")
    finally:
        os.fstat = real
    check("a disk that does not count names is left alone", done is False and p.read_bytes() == b"first" and no_leftovers(p))

    p = new("start")
    sf.prepare(p)
    stop, short = threading.Event(), []

    def saves():
        while not stop.is_set():
            sf.publish(p, b"x" * 3000)
    t = threading.Thread(target=saves)
    t.start()
    for _ in range(300):
        if len(sf.prepare(p)) != sf.COUNT:
            short.append(1)
    stop.set()
    t.join()
    check("a program that starts in the middle of a save gets every spare", not short, len(short))

    p = new("threads")
    sf.prepare(p)
    p.write_bytes(b"0" * 5000)
    sf.REST_S, stop, torn = 0.02, threading.Event(), []

    def write(c):
        while not stop.is_set():
            if not sf.publish(p, c * 5000):
                tmp = p.with_name(f"{c.decode()}.t")
                tmp.write_bytes(c * 5000)
                os.replace(tmp, p)

    def read():
        while not stop.is_set():
            d = p.read_bytes()
            if len(d) != 5000 or len(set(d)) != 1:
                torn.append(d[:20])
    ts = [threading.Thread(target=write, args=(c,)) for c in (b"a", b"b")] + [threading.Thread(target=read) for _ in range(3)]
    for t in ts:
        t.start()
    stop.wait(1.5)
    stop.set()
    for t in ts:
        t.join()
    check("two writers at once never leave half a file", not torn and no_leftovers(p), torn[:3])

    p = new("store").with_name("chatbots.json")
    sf.prepare(p)
    sf.REST_S = 0
    text = json_store.save(p, {"bots": ["tên"]})
    check("a JSON store is saved the same way", inode(p) in {inode(s) for s in sf.spares(p)}
          and p.read_text(encoding="utf-8") == text and json_store.load(p) == {"bots": ["tên"]})

print()
if _fails:
    print(f"FAIL {len(_fails)}: " + "; ".join(_fails))
    sys.exit(1)
print("ALL PASS")
