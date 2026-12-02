"""The R2 backup behind git.javisos.com follows GitHub by itself, and a clone from it works.
Run: python tests/run.py mirror_r2

2026-12-02: GitHub came back as the home of the code after the lock, and the backup on Cloudflare R2 had to stop
depending on GitLab copies nobody updates any more. .github/workflows/mirror-r2.yml now runs tools/mirror/sync_r2.py
after each push to main and every 10 minutes.

No network: three local repositories stand in for GitHub (file:// URLs), a dict stands in for R2 with the rules of
the javisos-registry Worker (archives and packs written once, a listed pack never deleted), and git clones the copy
over a local HTTP server, the same static ("dumb") protocol git.javisos.com uses when GitHub is down.
"""
from _paths import ROOT  # noqa: E402,F401
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

FAIL = []


def check(label, ok, extra=""):
    print(("PASS" if ok else "FAIL") + ": " + label + ("" if ok or not extra else "  [" + str(extra)[:500] + "]"))
    if not ok:
        FAIL.append(label)


TMP = Path(tempfile.mkdtemp(prefix="javis-mirror-test-"))
GH = TMP / "github"
os.environ["JAVIS_MIRROR_GITHUB"] = GH.as_uri() + "/"
os.environ["JAVIS_PUSH_TOKEN"] = "t" * 40
os.environ.setdefault("GIT_AUTHOR_NAME", "t")
os.environ.setdefault("GIT_AUTHOR_EMAIL", "t@example.com")
os.environ.setdefault("GIT_COMMITTER_NAME", "t")
os.environ.setdefault("GIT_COMMITTER_EMAIL", "t@example.com")
sys.path.insert(0, str(ROOT / "tools" / "mirror"))
import sync_r2  # noqa: E402

# The keys javisos-registry lets the backup workflow write (mirrorFile, MIRROR_KEY). Kept in step by hand: a key the
# Worker refuses would fail every run.
SEG = r"[A-Za-z0-9_@+][A-Za-z0-9._@+ -]*"
REL = SEG + "(?:/" + SEG + ")*"
REPOS = "javis-os|javis-store|javis-zalo"
ALLOWED = re.compile("^(?:" + "|".join([
    r"(?:" + REPOS + r")\.git/(?:HEAD|info/refs|objects/info/packs|objects/pack/pack-[0-9a-f]{40,64}\.(?:pack|idx))",
    "raw/javis-os/" + REL, "store/" + REL, "dl/mcp/" + SEG,
    *[f"dl/{r}/{r}-v?[0-9A-Za-z][0-9A-Za-z._-]*\\.tar\\.gz" for r in REPOS.split("|")],
    r"_sync/github\.json"]) + ")$")


class FakeR2(sync_r2.Mirror):
    """R2 behind the backup endpoint, in memory, with the Worker's rules."""

    def __init__(self):
        super().__init__("http://unused/", "t" * 40)
        self.data = {}
        self.refused = []

    def get(self, key):
        return self.data.get(key)

    def head(self, key):
        d = self.data.get(key)
        return None if d is None else (len(d), hashlib.sha256(d).hexdigest())

    def put(self, key, data):
        self.writes.append(key)
        if not ALLOWED.match(key):
            self.refused.append(key)
            raise SystemExit("the Worker would refuse " + key)
        once = key.startswith("dl/") or "/objects/pack/" in key
        if once and key in self.data:
            return self.data[key] == data
        self.data[key] = bytes(data)
        return True

    def delete(self, key):
        self.writes.append("-" + key)
        m = re.match(r"^([a-z-]+)\.git/objects/pack/(pack-[0-9a-f]+)\.", key)
        listed = self.data.get(m.group(1) + ".git/objects/info/packs", b"").decode()
        if m.group(2) + ".pack" in listed:
            raise AssertionError("deleted a listed pack " + key)
        self.data.pop(key, None)


def sh(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def make_repo(name, files, tags=()):
    work = TMP / "src" / name
    work.mkdir(parents=True)
    sh("git", "init", "-q", "-b", "main", cwd=work)
    commit(work, files, "first")
    for tag, annotated in tags:
        sh("git", "tag", *(["-a", "-m", tag] if annotated else []), tag, cwd=work)
    bare = GH / "blogminhquy" / (name + ".git")
    bare.parent.mkdir(parents=True, exist_ok=True)
    sh("git", "clone", "-q", "--bare", str(work), str(bare))
    sh("git", "remote", "add", "gh", str(bare), cwd=work)
    return work


def commit(work, files, msg):
    for path, data in files.items():
        p = work / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
    sh("git", "add", "-A", cwd=work)
    sh("git", "commit", "-q", "-m", msg, cwd=work)


def push(work):
    sh("git", "push", "-q", "--follow-tags", "gh", "main", cwd=work)
    sh("git", "push", "-q", "--tags", "gh", cwd=work)


def gh_main(name):
    return sh("git", "--git-dir", str(GH / "blogminhquy" / (name + ".git")), "rev-parse", "refs/heads/main")


archive_calls = []


def fake_archive(slug, tag):
    archive_calls.append(tag)
    return ("tarball of " + slug + " " + tag).encode()


sync_r2.fetch_archive = fake_archive


def run(r2):
    r2.writes = []
    report = []
    work = tempfile.mkdtemp(dir=TMP)
    state = sync_r2.run(r2, work, report)
    shutil.rmtree(work, ignore_errors=True)
    return state, report


class Serve(BaseHTTPRequestHandler):
    r2 = None

    def do_GET(self):
        key = self.path.split("?")[0].lstrip("/")
        data = Serve.r2.data.get(key)
        if data is None:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain" if not key.endswith((".pack", ".idx")) else "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Serve)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{server.server_address[1]}/"


def clone(r2, name):
    """Clone <name>.git from the fake R2 over static HTTP; (main sha, tags, fsck ok)."""
    Serve.r2 = r2
    dest = Path(tempfile.mkdtemp(dir=TMP)) / name
    r = subprocess.run(["git", "clone", "-q", "--mirror", BASE + name + ".git", str(dest)], capture_output=True, text=True)
    if r.returncode:
        return "", [], False, r.stderr
    main = sh("git", "--git-dir", str(dest), "rev-parse", "refs/heads/main")
    tags = sh("git", "--git-dir", str(dest), "tag").split()
    ok = subprocess.run(["git", "--git-dir", str(dest), "fsck", "--full"], capture_output=True).returncode == 0
    return main, tags, ok, ""


os_work = make_repo("javis-os", {"VERSION": "0.1.0\n", "install.sh": "echo hi\n",
                                 "packaging/windows/get-javis.ps1": "Write-Host hi\n", "server/app.py": "x = 1\n"})
store_index = {"packs": [{"id": "a", "icon": "packs/a/icon.png", "download": {"url": "dist/a-1.0.0.zip"}},
                         {"id": "b", "download": {"url": "https://elsewhere.example/b.zip"}}]}
store_work = make_repo("javis-store", {"index.json": json.dumps(store_index), "packs/a/icon.png": b"\x89PNG icon",
                                       "dist/a-1.0.0.zip": b"PK zip a 1.0.0", "mcp/x-mcp-1.0.0.tgz": b"tgz x",
                                       "README.md": "store\n"})
zalo_work = make_repo("javis-zalo", {"package.json": "{}\n"}, tags=[("v1.0.0", True), ("v1.1.0", False)])

# 1. An empty backup: everything is copied, and each repository clones from R2 alone.
r2 = FakeR2()
state, report = run(r2)
check("nothing the Worker would refuse", not r2.refused, r2.refused)
for name in ("javis-os", "javis-store", "javis-zalo"):
    main, tags, ok, err = clone(r2, name)
    check(f"{name} clones from the backup, at GitHub's main, objects complete", main == gh_main(name) and ok, err)
main, tags, ok, _ = clone(r2, "javis-zalo")
check("tags come along, annotated and lightweight", tags == ["v1.0.0", "v1.1.0"], tags)
check("HEAD names main", r2.data["javis-os.git/HEAD"] == b"ref: refs/heads/main\n")
check("raw files installs read are copied", r2.data.get("raw/javis-os/VERSION") == b"0.1.0\n"
      and r2.data.get("raw/javis-os/packaging/windows/get-javis.ps1") == b"Write-Host hi\n"
      and "raw/javis-os/server/app.py" not in r2.data)
check("the store index, its zip, its icon and the MCP bundles are copied; links elsewhere are left alone",
      r2.data.get("store/index.json") == json.dumps(store_index).encode()
      and r2.data.get("store/dist/a-1.0.0.zip") == b"PK zip a 1.0.0" and "store/packs/a/icon.png" in r2.data
      and r2.data.get("store/mcp/x-mcp-1.0.0.tgz") == b"tgz x" and "store/README.md" not in r2.data
      and not any("elsewhere" in k for k in r2.data), sorted(r2.data))
check("every javis-zalo tag gets its archive", r2.data.get("dl/javis-zalo/javis-zalo-v1.0.0.tar.gz")
      == b"tarball of blogminhquy/javis-zalo v1.0.0" and "dl/javis-zalo/javis-zalo-v1.1.0.tar.gz" in r2.data)
check("packs and their index go up before the refs that need them",
      max(i for i, k in enumerate(r2.writes) if k.startswith("javis-os.git/objects/pack/"))
      < r2.writes.index("javis-os.git/info/refs"), r2.writes)
check("the store index goes up after the files it names",
      r2.writes.index("store/index.json") > r2.writes.index("store/dist/a-1.0.0.zip"))
check("the notes are saved last", r2.writes[-1] == "_sync/github.json" and json.loads(r2.data["_sync/github.json"])["raw_head"]
      == gh_main("javis-os"))

# 2. Nothing moved on GitHub: no write at all.
archive_calls.clear()
state, report = run(r2)
check("an unchanged run writes nothing and downloads no archive", r2.writes == [] and archive_calls == [], r2.writes)

# 3. A release on javis-os: one small pack on top, only the changed raw file.
commit(os_work, {"VERSION": "0.2.0\n", "server/app.py": "x = 2\n"}, "release 0.2.0")
push(os_work)
old_pack = r2.data["javis-os.git/objects/pack/" + sync_r2.parse_packs(r2.data["javis-os.git/objects/info/packs"])[0][:-5] + ".pack"]
state, report = run(r2)
packs = sync_r2.parse_packs(r2.data["javis-os.git/objects/info/packs"])
new_pack = r2.data["javis-os.git/objects/pack/" + packs[-1][:-5] + ".pack"]
check("a new commit adds one pack next to the old one", len(packs) == 2 and len(new_pack) < len(old_pack), packs)
main, tags, ok, err = clone(r2, "javis-os")
check("and the copy clones at the new main", main == gh_main("javis-os") and ok, err)
check("only the changed raw file is written again",
      [k for k in r2.writes if k.startswith("raw/")] == ["raw/javis-os/VERSION"] and r2.data["raw/javis-os/VERSION"] == b"0.2.0\n",
      r2.writes)
check("the other repositories are not touched", not any(k.startswith(("javis-store", "javis-zalo", "store/", "dl/"))
                                                       for k in r2.writes), r2.writes)

# 4. A new store pack: its zip first, then the index.
store_index["packs"].append({"id": "c", "download": {"url": "dist/c-2.0.0.zip"}})
commit(store_work, {"index.json": json.dumps(store_index), "dist/c-2.0.0.zip": b"PK zip c"}, "add c")
push(store_work)
state, report = run(r2)
store_writes = [k for k in r2.writes if k.startswith("store/")]
check("a store change copies the new zip, then the index, nothing else", store_writes == ["store/dist/c-2.0.0.zip", "store/index.json"],
      store_writes)

# 5. A new javis-zalo tag: its archive once; an archive already there is never replaced.
commit(zalo_work, {"package.json": '{"v": 2}\n'}, "1.2.0")
sh("git", "tag", "-a", "-m", "v1.2.0", "v1.2.0", cwd=zalo_work)
push(zalo_work)
r2.data["dl/javis-zalo/javis-zalo-v1.2.0.tar.gz"] = b"bytes npm already has"
state, report = run(r2)
check("an archive already in the backup keeps its bytes (npm remembers them)",
      r2.data["dl/javis-zalo/javis-zalo-v1.2.0.tar.gz"] == b"bytes npm already has" and "v1.2.0" not in archive_calls)
main, tags, ok, err = clone(r2, "javis-zalo")
check("the new tag clones", "v1.2.0" in tags and main == gh_main("javis-zalo") and ok, err)

# 6. An old copy from another history (javis-zalo came from GitLab with unrelated commits): one full pack replaces it.
zr = r2.data
stale = "pack-" + "9" * 40
zr["javis-zalo.git/objects/pack/" + stale + ".pack"] = b"old pack"
zr["javis-zalo.git/objects/pack/" + stale + ".idx"] = b"old idx"
zr["javis-zalo.git/objects/info/packs"] = ("P " + stale + ".pack\n\n").encode()
zr["javis-zalo.git/info/refs"] = ("1" * 40 + "\trefs/heads/main\n").encode()
state, report = run(r2)
packs = sync_r2.parse_packs(r2.data["javis-zalo.git/objects/info/packs"])
check("another history gets one full pack and the stale pack is no longer listed",
      len(packs) == 1 and stale + ".pack" not in packs, packs)
main, tags, ok, err = clone(r2, "javis-zalo")
check("the copy clones GitHub's history", main == gh_main("javis-zalo") and ok, err)
check("the stale pack stays a while for clones that read the old list",
      "javis-zalo.git/objects/pack/" + stale + ".pack" in r2.data and stale + ".pack" in state["dropped"]["javis-zalo"])
notes = json.loads(r2.data["_sync/github.json"])
notes["dropped"]["javis-zalo"][stale + ".pack"] -= sync_r2.DROP_AFTER + 1
r2.data["_sync/github.json"] = json.dumps(notes).encode()
state, report = run(r2)
check("then it is deleted", "javis-zalo.git/objects/pack/" + stale + ".pack" not in r2.data
      and "javis-zalo.git/objects/pack/" + stale + ".idx" not in r2.data and not state.get("dropped"), r2.writes)

# 7. Past MAX_PACKS the packs are folded into one, and the copy still clones.
sync_r2.MAX_PACKS = 3
reports = []
for i in range(3):
    commit(os_work, {"server/app.py": f"x = {10 + i}\n"}, f"change {i}")
    push(os_work)
    state, report = run(r2)
    reports += report
packs = sync_r2.parse_packs(r2.data["javis-os.git/objects/info/packs"])
check("too many packs become one", len(packs) <= 2 and any("full repack" in line for line in reports), (packs, reports))
main, tags, ok, err = clone(r2, "javis-os")
check("and the folded copy clones at main", main == gh_main("javis-os") and ok, err)

# 8. The workflow: after each push to main and on a timer, with an OIDC token and no stored secret.
text = (ROOT / ".github/workflows/mirror-r2.yml").read_text(encoding="utf-8")
wf = yaml.safe_load(text)
on, job = wf[True], wf["jobs"]["mirror"]
check("runs after pushes to main and every 10 minutes", on["push"]["branches"] == ["main"]
      and on["schedule"][0]["cron"] == "*/10 * * * *")
check("asks for an OIDC token and nothing more", job["permissions"] == {"contents": "read", "id-token": "write"})
check("uses the OIDC token, no secret", "JAVIS_PUSH_OIDC" in text and "secrets." not in text)
check("only on main of this repository (the Worker trusts only that)", "refs/heads/main" in job["if"]
      and "blogminhquy/javis-os" in job["if"])
check("runs never overlap", wf["concurrency"]["cancel-in-progress"] is False)

server.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
if FAIL:
    print(f"\nFAIL - test_mirror_r2: {len(FAIL)}")
    sys.exit(1)
print("\nOK - test_mirror_r2: all pass")
