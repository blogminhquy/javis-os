"""Publish a built Javis image to git.javisos.com (the javisos-registry Worker on Cloudflare R2).

    docker save <image> -o image.tar && mkdir oci && tar -xf image.tar -C oci
    python tools/image/publish.py <oci dir> <tag> [<tag>...]

Reads the OCI layout `docker save` writes, picks the linux/amd64 image, and sends its config and layers (layers the
registry already holds are skipped), then the manifest and the tags. A blob over PART bytes goes up as R2 multipart
parts, because Cloudflare takes at most 100 MB per request. Every blob is read back and its sha256 compared before
any tag moves, so a tag never points at missing or damaged bytes.

The push token comes from $JAVIS_PUSH_TOKEN, or the file named by $JAVIS_PUSH_TOKEN_FILE, and is never printed. The
registry keeps only sha256 hashes of accepted tokens. In GitHub Actions, JAVIS_PUSH_OIDC=1 uses the run's OIDC token
instead (no stored secret): the registry accepts it from .github/workflows/publish-image.yml on main only, and it is
fetched again every few minutes because GitHub's tokens are short-lived. $JAVIS_REGISTRY (default
https://git.javisos.com) and $JAVIS_IMAGE_REPO (default javis-os) pick the target.
"""
import concurrent.futures as cf
import hashlib
import json
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = os.environ.get("JAVIS_REGISTRY", "https://git.javisos.com").rstrip("/")
REPO = os.environ.get("JAVIS_IMAGE_REPO", "javis-os")
PART = 64 * 1024 * 1024
MANIFEST_TYPES = ("application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json")


OIDC_AUDIENCE = "git.javisos.com"


class GithubOidcToken:
    """A GitHub Actions OIDC token for git.javisos.com, fetched again before it runs out (GitHub's last minutes)."""

    def __init__(self, every=120):
        self.every, self.value, self.at = every, "", 0.0
        self.lock = threading.Lock()

    def __call__(self):
        with self.lock:
            if not self.value or time.time() - self.at > self.every:
                url = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL", "")
                bearer = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "")
                if not url or not bearer:
                    raise SystemExit("JAVIS_PUSH_OIDC=1 needs a GitHub Actions job with `permissions: id-token: write`")
                sep = "&" if "?" in url else "?"
                req = urllib.request.Request(url + sep + "audience=" + urllib.parse.quote(OIDC_AUDIENCE),
                                             headers={"Authorization": "bearer " + bearer})
                with urllib.request.urlopen(req, timeout=30) as r:
                    self.value = json.load(r)["value"]
                self.at = time.time()
            return self.value


def push_token():
    """The push credential: a fixed token string, or a GithubOidcToken that hands out a fresh token on each call."""
    if os.environ.get("JAVIS_PUSH_OIDC") == "1":
        return GithubOidcToken()
    token = os.environ.get("JAVIS_PUSH_TOKEN", "").strip()
    path = os.environ.get("JAVIS_PUSH_TOKEN_FILE", "")
    if not token and path:
        token = Path(path).read_text(encoding="utf-8").strip()
    if len(token) < 32:
        raise SystemExit("no push token: set JAVIS_PUSH_TOKEN or JAVIS_PUSH_TOKEN_FILE")
    return token


def pick_manifest(oci):
    """(digest, media type, manifest) of the linux/amd64 image in an OCI layout, following nested indexes."""
    blobs = Path(oci) / "blobs" / "sha256"
    entry = json.loads((Path(oci) / "index.json").read_text(encoding="utf-8"))["manifests"][0]
    doc = json.loads((blobs / entry["digest"][7:]).read_bytes())
    while "manifests" in doc:
        images = [m for m in doc["manifests"] if m.get("mediaType") in MANIFEST_TYPES
                  and (m.get("platform") or {}).get("architecture") == "amd64"]
        nested = [m for m in doc["manifests"] if m.get("mediaType", "").endswith(("index.v1+json", "list.v2+json"))]
        if not images and not nested:
            raise SystemExit("no linux/amd64 image in this layout")
        entry = (images or nested)[0]
        doc = json.loads((blobs / entry["digest"][7:]).read_bytes())
    return entry["digest"], entry.get("mediaType") or doc.get("mediaType"), doc


class Registry:
    def __init__(self, token):
        import requests
        self.requests = requests
        self.session = requests.Session()
        self.token = token

    @property
    def auth(self):
        """The Authorization header, read on every call so a short-lived token is renewed during a long upload."""
        return {"Authorization": "Bearer " + (self.token() if callable(self.token) else self.token)}

    def call(self, method, path, **kw):
        for attempt in range(5):
            try:
                r = self.session.request(method, BASE + path, timeout=600, **kw)
                if r.status_code < 500 and r.status_code != 429:
                    return r
                why = f"HTTP {r.status_code} {r.text[:200]}"
            except self.requests.RequestException as e:
                why = type(e).__name__
            wait = 5 * 2 ** attempt
            print(f"  retry {method} {path[:60]} in {wait}s ({why})", flush=True)
            time.sleep(wait)
        raise SystemExit(f"{method} {path}: gave up")

    def push_blob(self, oci, digest, size):
        path = Path(oci) / "blobs" / "sha256" / digest[7:]
        if self.call("HEAD", f"/_push/blobs/{digest}", headers=self.auth).status_code == 200:
            return f"have   {digest[7:19]} {size:>11,}"
        if size <= PART:
            r = self.call("PUT", f"/_push/blobs/{digest}", headers=self.auth, data=path.read_bytes())
            if r.status_code != 201:
                raise SystemExit(f"blob {digest}: HTTP {r.status_code} {r.text[:300]}")
            return f"sent   {digest[7:19]} {size:>11,}"
        upload = self.call("POST", f"/_push/uploads/{digest}", headers=self.auth).json()["uploadId"]
        base = f"/_push/uploads/{digest}/{self.requests.utils.quote(upload, safe='')}"
        parts = []
        with open(path, "rb") as f:
            while True:
                chunk = f.read(PART)
                if not chunk:
                    break
                r = self.call("PUT", f"{base}/{len(parts) + 1}", headers=self.auth, data=chunk)
                if r.status_code != 200:
                    raise SystemExit(f"part {len(parts) + 1} of {digest}: HTTP {r.status_code} {r.text[:300]}")
                parts.append(r.json())
        r = self.call("POST", f"{base}/complete", headers=self.auth, json=parts)
        if r.status_code != 200 or r.json().get("size") != size:
            raise SystemExit(f"complete {digest}: HTTP {r.status_code} {r.text[:300]}")
        return f"sent   {digest[7:19]} {size:>11,} in {len(parts)} parts"

    def read_back(self, digest, size):
        h, got = hashlib.sha256(), 0
        with self.session.get(f"{BASE}/v2/{REPO}/blobs/{digest}", stream=True, timeout=600) as r:
            r.raise_for_status()
            for chunk in r.iter_content(1 << 20):
                h.update(chunk)
                got += len(chunk)
        return "sha256:" + h.hexdigest() == digest and got == size


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    oci, tags = sys.argv[1], sys.argv[2:]
    reg = Registry(push_token())
    mdigest, mtype, man = pick_manifest(oci)
    blobs = [man["config"]] + man["layers"]
    print(f"{REPO}: manifest {mdigest[7:19]}, {len(blobs)} blobs, {sum(b['size'] for b in blobs):,} bytes", flush=True)
    with cf.ThreadPoolExecutor(2) as ex:
        for line in ex.map(lambda b: reg.push_blob(oci, b["digest"], b["size"]), blobs):
            print(" ", line, flush=True)
    with cf.ThreadPoolExecutor(3) as ex:
        checks = list(ex.map(lambda b: reg.read_back(b["digest"], b["size"]), blobs))
    bad = [b["digest"] for b, ok in zip(blobs, checks) if not ok]
    if bad:
        raise SystemExit(f"read-back mismatch: {bad}")
    print(f"  read back all {len(blobs)} blobs: sha256 match", flush=True)
    body = (Path(oci) / "blobs" / "sha256" / mdigest[7:]).read_bytes()
    for ref in [mdigest] + tags:
        r = reg.call("PUT", f"/_push/manifests/{REPO}/{ref}", headers={**reg.auth, "Content-Type": mtype}, data=body)
        if r.status_code != 201 or r.headers.get("Docker-Content-Digest") != mdigest:
            raise SystemExit(f"manifest {ref}: HTTP {r.status_code} {r.text[:300]}")
    print(f"published {BASE.split('//')[1]}/{REPO}@{mdigest} as {', '.join(tags)}")


if __name__ == "__main__":
    main()
