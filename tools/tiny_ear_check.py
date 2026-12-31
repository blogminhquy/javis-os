"""Does the offline ear really hear on this machine? Real library, real model, one real recording.

    python tools/tiny_ear_check.py                 # the library committed in third_party/tinyasr/native
    python tools/tiny_ear_check.py --lib X.so      # a library just built (see .github/workflows/tinyasr-native.yml)

Downloads about 40 MB into a temporary folder, then goes through the same worker process Javis uses. Exit code 1 when the
words are wrong. The recording: tests/fixtures/tiny_ear/README.md.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLIP = ROOT / "tests" / "fixtures" / "tiny_ear" / "vi.ogg"
WORDS = ROOT / "tests" / "fixtures" / "tiny_ear" / "vi.txt"
EXTENSION = {"linux": "so", "win32": "dll", "darwin": "dylib"}


def words(text):
    return re.sub(r"[^\w\s]", " ", text.lower()).split()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--lib", default="")
    a = p.parse_args()
    os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-ear-check-")
    sys.path.insert(0, str(ROOT / "server"))
    import tiny_ear

    key = tiny_ear.platform_key()
    if a.lib:
        # The worker only unpacks a library that is not there yet, so putting one in its place is enough.
        entry = {"file": f"{key}.{EXTENSION[sys.platform]}.gz", "sha256": "0" * 64}
        tiny_ear._native = lambda: entry
        lib = tiny_ear.ROOT / "lib" / tiny_ear.manifest()["commit"][:12] / entry["file"].removesuffix(".gz")
        lib.parent.mkdir(parents=True)
        lib.write_bytes(Path(a.lib).read_bytes())
    elif not tiny_ear.supported():
        print(f"no committed library for {key}")
        return 1

    def run(argv, env, cwd):
        out = subprocess.run(argv, env=env, cwd=cwd, stdout=subprocess.PIPE).stdout.decode("utf-8", "replace")
        return tiny_ear._last_json(out)

    argv, cwd, env, _limit, _error = tiny_ear.install_command()
    got = run(argv, env, cwd)
    if not got.get("ok"):
        print("install failed:", got)
        return 1
    known = tiny_ear.languages(tiny_ear._settings(), "")
    want = words(WORDS.read_text(encoding="utf-8"))
    for threads in (1, tiny_ear._threads()):
        got = run(tiny_ear._worker_args() + ["--languages", json.dumps(known), "--known", tiny_ear._all_codes(),
                                             "--threads", str(threads), str(CLIP)], tiny_ear._env(), cwd)
        heard = words(got.get("text") or "")
        speed = got["seconds"] / max(0.01, got["took"]) if got.get("ok") else 0
        print(f"{key}, {threads} thread(s): {got.get('seconds')} s of speech in {got.get('took')} s ({speed:.0f}x):", got)
        if heard != want:
            print("expected:", " ".join(want))
            return 1
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    sys.exit(main())
