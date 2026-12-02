"""Copy GitHub, the reference copy of the code, into the R2 backup behind git.javisos.com.

    python tools/mirror/sync_r2.py            # copy what changed
    python tools/mirror/sync_r2.py --dry-run  # only say what would be copied

git.javisos.com answers from GitHub first. When GitHub does not answer (the account locked in late 2026, an outage),
it answers from Cloudflare R2, so installs keep updating and Zalo keeps installing. This script keeps that copy fresh:
.github/workflows/mirror-r2.yml runs it after each push to main and every 10 minutes. It writes through
git.javisos.com/_push/mirror/, which accepts the workflow's GitHub OIDC token (JAVIS_PUSH_OIDC=1, no stored secret)
or a push token (JAVIS_PUSH_TOKEN / JAVIS_PUSH_TOKEN_FILE), and only for the keys below.

What it copies, each only when its source moved:
- javis-os, javis-store, javis-zalo as static ("dumb") git copies: <repo>.git/info/refs, HEAD, objects/info/packs and
  packs. A change adds one pack with only the new objects, written before the refs that need it, so a clone never
  sees a ref whose objects are missing. Past MAX_PACKS, or when the old copy shares nothing with GitHub, one full pack
  replaces them; the old packs are deleted on a later run, once no clone can still be reading them.
- raw/javis-os/<path>: the files installs and installers read one by one (RAW_OS).
- store/<path>: the store index, the pack zips and icons it names, and the MCP bundles under mcp/. index.json goes
  last, so it never names a file that is not there yet.
- dl/javis-zalo/javis-zalo-<tag>.tar.gz: every tag, once. npm remembers the bytes of a tarball, so a copy is never
  replaced; git.javisos.com serves these before asking GitHub.
Notes on what was copied live in _sync/github.json, so an unchanged run makes no write at all.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "image"))
from publish import push_token  # noqa: E402  (the same token rules as the image publisher)

API = os.environ.get("JAVIS_MIRROR_API", "https://git.javisos.com/_push/mirror/")
GITHUB = os.environ.get("JAVIS_MIRROR_GITHUB", "https://github.com/")
CODELOAD = os.environ.get("JAVIS_MIRROR_CODELOAD", "https://codeload.github.com/")
REPOS = {"javis-os": "blogminhquy/javis-os", "javis-store": "blogminhquy/javis-store",
         "javis-zalo": "blogminhquy/javis-zalo"}
ARCHIVES = ("javis-zalo",)
RAW_OS = ["VERSION", "CHANGELOG.md", "CHANGELOG.en.md", "ANNOUNCEMENTS.json", "install.sh", "install.ps1", "update.sh",
          "env.example", "docker-compose.yml", "docker-compose.hostinger.yml", "docker-compose.multi.yml",
          "docker-compose.proxy.yml", "docker-compose.google.yml", "docker-compose.https.yml",
          "packaging/windows/get-javis.ps1", "packaging/macos/get-javis.sh", "tools/javis-sync/javis_sync.py"]
STATE = "_sync/github.json"
MAX_PACKS = 24
PACK_SIZE = "90m"              # a Worker takes at most 100 MB per request
DROP_AFTER = 3600              # seconds an unlisted pack stays for clones that already read the old list
TAG = re.compile(r"^v?[0-9A-Za-z][0-9A-Za-z._-]*$")
EMPTY_PACK = 32                # header and trailer of a pack with no object


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class Mirror:
    """The backup endpoint: get, head, put, delete one key. Retries a dropped connection or a 5xx three times."""

    def __init__(self, api, token, dry_run=False):
        self.api, self.token, self.dry_run = api, token, dry_run
        self.writes = []

    def _call(self, method, key, data=None, headers=None):
        tok = self.token() if callable(self.token) else self.token
        h = {"Authorization": "Bearer " + tok, "User-Agent": "javis-mirror-r2"}
        h.update(headers or {})
        url = self.api + urllib.parse.quote(key, safe="/")
        for attempt in range(4):
            req = urllib.request.Request(url, data=data, method=method, headers=h)
            try:
                with urllib.request.urlopen(req, timeout=600) as r:
                    return r.status, r.read(), dict(r.headers)
            except urllib.error.HTTPError as e:
                body = e.read()
                if e.code < 500 or attempt == 3:
                    return e.code, body, dict(e.headers)
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if attempt == 3:
                    raise
            time.sleep(2 * (attempt + 1))
        raise RuntimeError("unreachable")

    def get(self, key):
        status, body, _ = self._call("GET", key)
        if status == 404:
            return None
        if status != 200:
            raise SystemExit(f"GET {key}: HTTP {status} {body[:300]!r}")
        return body

    def head(self, key):
        """(size, sha256 or '') of a stored key, None when it is missing."""
        status, body, h = self._call("HEAD", key)
        if status == 404:
            return None
        if status != 200:
            raise SystemExit(f"HEAD {key}: HTTP {status}")
        low = {k.lower(): v for k, v in h.items()}
        return int(low.get("content-length", "0") or 0), low.get("x-content-sha256", "")

    def put(self, key, data):
        self.writes.append(key)
        if self.dry_run:
            return True
        status, body, _ = self._call("PUT", key, data=data, headers={
            "X-Content-SHA256": sha256(data), "Content-Type": "application/octet-stream"})
        if status == 409:
            print(f"  kept {key}: the backup already has other bytes under this name")
            return False
        if status not in (200, 201):
            raise SystemExit(f"PUT {key}: HTTP {status} {body[:300]!r}")
        return True

    def delete(self, key):
        self.writes.append("-" + key)
        if self.dry_run:
            return
        status, body, _ = self._call("DELETE", key)
        if status not in (204, 404):
            print(f"  could not delete {key}: HTTP {status} {body[:200]!r}")


def git(*args, cwd=None, data=None):
    r = subprocess.run(["git", *args], cwd=cwd, input=data, capture_output=True, check=False)
    if r.returncode != 0:
        raise SystemExit(f"git {' '.join(args[:3])}: {r.stderr.decode(errors='replace')[:500]}")
    return r.stdout


def remote_refs(slug):
    """{ref: sha} of the branches and tags on GitHub, peeled entries included (like info/refs)."""
    out = git("ls-remote", "--heads", "--tags", GITHUB + slug + ".git").decode()
    refs = {}
    for line in out.splitlines():
        sha, _, ref = line.partition("\t")
        if ref.startswith(("refs/heads/", "refs/tags/")):
            refs[ref] = sha
    return refs


def parse_refs(text):
    refs = {}
    for line in (text or b"").decode().splitlines():
        sha, _, ref = line.partition("\t")
        if ref:
            refs[ref] = sha
    return refs


def plain(refs):
    return {k: v for k, v in refs.items() if not k.endswith("^{}")}


def parse_packs(text):
    return [line[2:] for line in (text or b"").decode().splitlines() if line.startswith("P pack-")]


class Repo:
    """A bare copy of one GitHub repository, fetched only when something in it is needed."""

    def __init__(self, name, slug, work):
        self.name, self.slug, self.dir = name, slug, Path(work) / (name + ".git")
        self.ready = False

    def fetch(self):
        if not self.ready:
            git("init", "--quiet", "--bare", str(self.dir))
            git("fetch", "--quiet", "--no-tags", GITHUB + self.slug + ".git",
                "+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*", cwd=self.dir)
            git("symbolic-ref", "HEAD", "refs/heads/main", cwd=self.dir)
            git("update-server-info", cwd=self.dir)
            self.ready = True
        return self

    def show(self, rev, path):
        r = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=self.dir, capture_output=True, check=False)
        return r.stdout if r.returncode == 0 else None

    def ls(self, rev, path):
        out = git("ls-tree", "--name-only", rev, path.rstrip("/") + "/", cwd=self.dir).decode()
        return [line for line in out.splitlines() if line]

    def present(self, shas):
        if not shas:
            return []
        out = git("cat-file", "--batch-check", cwd=self.dir, data=("\n".join(shas) + "\n").encode()).decode()
        return [line.split()[0] for line in out.splitlines() if not line.endswith(" missing")]

    def pack(self, revs):
        """Write packs holding the objects of revs (lines like <sha> or ^<sha>); [(name, pack bytes, idx bytes)]."""
        out = Path(tempfile.mkdtemp(prefix="pack-", dir=self.dir.parent))
        names = git("pack-objects", "--quiet", "--revs", "--delta-base-offset", "--max-pack-size=" + PACK_SIZE,
                    str(out / "pack"), cwd=self.dir, data=("\n".join(revs) + "\n").encode()).decode().split()
        packs = []
        for h in names:
            p, i = (out / f"pack-{h}.pack").read_bytes(), (out / f"pack-{h}.idx").read_bytes()
            if len(p) > EMPTY_PACK:
                packs.append((f"pack-{h}", p, i))
        shutil.rmtree(out, ignore_errors=True)
        return packs


def sync_git(m, repo, remote, state, report):
    """Bring <repo>.git on R2 to the refs GitHub has. Returns True when anything was written."""
    key = repo.name + ".git/"
    old_refs = parse_refs(m.get(key + "info/refs"))
    has_head = m.head(key + "HEAD") is not None
    if plain(old_refs) == plain(remote) and has_head:
        return False
    repo.fetch()
    info = (repo.dir / "info" / "refs").read_bytes()
    old_packs = parse_packs(m.get(key + "objects/info/packs"))
    tips = sorted(set(plain(parse_refs(info)).values()))
    base = repo.present(sorted(set(plain(old_refs).values())))
    full = not base or not old_packs or len(old_packs) >= MAX_PACKS
    new = repo.pack(tips + ([] if full else ["^" + s for s in base]))
    for name, pack, idx in new:
        m.put(key + f"objects/pack/{name}.pack", pack)
        m.put(key + f"objects/pack/{name}.idx", idx)
    keep = [] if full else old_packs
    listed = keep + [n + ".pack" for n, _, _ in new if n + ".pack" not in keep]
    m.put(key + "objects/info/packs", "".join(f"P {p}\n" for p in listed).encode() + b"\n")
    m.put(key + "info/refs", info)
    m.put(key + "HEAD", b"ref: refs/heads/main\n")
    dropped = [p for p in old_packs if p not in listed]
    if dropped:
        state.setdefault("dropped", {}).setdefault(repo.name, {}).update({p: int(time.time()) for p in dropped})
    report.append(f"{repo.name}.git: {len(new)} new pack(s), {len(listed)} listed"
                  + (", full repack" if full else "") + f", main {plain(remote).get('refs/heads/main', '')[:8]}")
    return True


def drop_old_packs(m, state, now, report):
    for name, packs in (state.get("dropped") or {}).items():
        for pack, at in list(packs.items()):
            if now - at < DROP_AFTER:
                continue
            for ext in (".pack", ".idx"):
                m.delete(f"{name}.git/objects/pack/{pack[:-5]}{ext}")
            del packs[pack]
            report.append(f"{name}.git: deleted unlisted {pack}")
    state["dropped"] = {k: v for k, v in (state.get("dropped") or {}).items() if v}


def put_file(m, key, data, files):
    """Upload one file unless the backup already has these bytes (from the notes, else asked once)."""
    want = sha256(data)
    if files.get(key) == want:
        return False
    if key not in files:
        got = m.head(key)
        if got and got[1] == want:
            files[key] = want
            return False
    if m.put(key, data):
        files[key] = want
        return True
    return False


def sync_raw(m, repo, main, state, report):
    if state.get("raw_head") == main:
        return
    repo.fetch()
    files = state.setdefault("files", {})
    n = 0
    for path in RAW_OS:
        data = repo.show(main, path)
        if data is not None:
            n += put_file(m, "raw/javis-os/" + path, data, files)
    state["raw_head"] = main
    report.append(f"raw/javis-os: {n} file(s) changed at {main[:8]}")


def store_paths(index, repo, main):
    paths = []
    for p in index.get("packs") or []:
        for path in (p.get("icon"), (p.get("download") or {}).get("url")):
            if path and "://" not in path and not path.startswith("/"):
                paths.append(path)
    paths += repo.ls(main, "mcp")
    return list(dict.fromkeys(paths))


def sync_store(m, repo, main, state, report):
    if state.get("store_head") == main:
        return
    repo.fetch()
    raw = repo.show(main, "index.json")
    if raw is None:
        report.append("store: no index.json on main, nothing copied")
        return
    files = state.setdefault("files", {})
    n, missing = 0, []
    for path in store_paths(json.loads(raw), repo, main):
        data = repo.show(main, path)
        if data is None:
            missing.append(path)
            continue
        n += put_file(m, "store/" + path, data, files)
    n += put_file(m, "store/index.json", raw, files)
    state["store_head"] = main
    report.append(f"store: {n} file(s) changed at {main[:8]}"
                  + (f", {len(missing)} named but missing: {', '.join(missing[:5])}" if missing else ""))


def fetch_archive(slug, tag):
    req = urllib.request.Request(CODELOAD + slug + "/tar.gz/refs/tags/" + tag, headers={"User-Agent": "javis-mirror-r2"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def sync_archives(m, name, slug, remote, state, report):
    done = state.setdefault("archives", {}).setdefault(name, [])
    for ref in sorted(plain(remote)):
        tag = ref[len("refs/tags/"):] if ref.startswith("refs/tags/") else ""
        if not tag or not TAG.match(tag) or tag in done:
            continue
        key = f"dl/{name}/{name}-{tag}.tar.gz"
        if m.head(key) is None:
            if not m.put(key, fetch_archive(slug, tag)):
                continue
            report.append(f"{key}: stored")
        done.append(tag)


def run(m, work, report):
    raw_state = m.get(STATE)
    state = json.loads(raw_state) if raw_state else {}
    before = json.dumps(state, sort_keys=True)
    drop_old_packs(m, state, int(time.time()), report)
    for name, slug in REPOS.items():
        remote = remote_refs(slug)
        main = remote.get("refs/heads/main")
        if not main:
            report.append(f"{name}: GitHub has no main, skipped")
            continue
        repo = Repo(name, slug, work)
        sync_git(m, repo, remote, state, report)
        if name == "javis-os":
            sync_raw(m, repo, main, state, report)
        if name == "javis-store":
            sync_store(m, repo, main, state, report)
        if name in ARCHIVES:
            sync_archives(m, name, slug, remote, state, report)
    if json.dumps(state, sort_keys=True) != before:
        state["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        m.put(STATE, json.dumps(state, indent=1, sort_keys=True).encode())
    return state


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="say what would be copied, write nothing")
    args = ap.parse_args()
    m = Mirror(API, push_token(), dry_run=args.dry_run)
    report = []
    work = tempfile.mkdtemp(prefix="javis-mirror-")
    try:
        run(m, work, report)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    lines = report or ["nothing changed on GitHub since the last copy"]
    print("\n".join(lines))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("### R2 backup\n\n" + "\n".join("- " + line for line in lines) + "\n")


if __name__ == "__main__":
    main()
