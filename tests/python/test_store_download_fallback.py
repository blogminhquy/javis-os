"""Store downloads survive a stale saved token and a store home that is down.
Run: python tests/run.py store_download_fallback

Reports of 2026-12-02: installing from the store stopped at the download step with "Không tìm thấy tệp ở địa chỉ này
(404)" while every pack file answered 200. A saved token rides along on store downloads, and GitHub answers a stale or
revoked token with 404 as if the file did not exist. The store files are public, so the same address is asked once
more without the token. And the official store has two homes with the same files, git.javisos.com and GitHub: a
download that fails on one is asked from the other (the route still checks the published fingerprint).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import sys

import packs_fetch  # noqa: E402

FAIL = []


def check(label, ok, extra=""):
    print(("PASS" if ok else "FAIL") + ": " + label + (("  [" + str(extra) + "]") if extra and not ok else ""))
    if not ok:
        FAIL.append(label)


class _Resp:
    def __init__(self, status, body=b""):
        self.status_code, self.body, self.headers = status, body, {}

    async def aiter_bytes(self, n):
        yield self.body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class _Client:
    seen = []
    rule = None

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def stream(self, method, url, headers=None):
        _Client.seen.append((url, dict(headers or {})))
        return _Client.rule(url, headers or {})


packs_fetch.kiem_dia_chi = lambda url: "ok"          # no DNS in tests
packs_fetch.httpx = None
import httpx  # noqa: E402
httpx.AsyncClient = _Client
TOKENS = {}
packs_fetch.token_cho = lambda url: next((v for k, v in TOKENS.items() if k in url), "")


def fetch(url):
    _Client.seen = []
    try:
        return asyncio.run(packs_fetch.tai(url)), None
    except packs_fetch.LoiTai as e:
        return None, e


GH = "https://raw.githubusercontent.com/blogminhquy/javis-store/main/dist/javis-crm-1.1.0.zip"
GJ = "https://git.javisos.com/javis-store/raw/dist/javis-crm-1.1.0.zip"

# 1. A stale GitHub token: GitHub answers 404 while it rides along, 200 without it.
TOKENS.clear()
TOKENS["raw.githubusercontent.com"] = "ghp_stale"
_Client.rule = lambda url, h: _Resp(404) if "Authorization" in h else _Resp(200, b"ZIP")
body, err = fetch(GH)
check("a 404 with a saved token is asked again without it, and succeeds", body == b"ZIP" and err is None, err)
check("the first request carried the token, the second did not",
      len(_Client.seen) == 2 and "Authorization" in _Client.seen[0][1] and "Authorization" not in _Client.seen[1][1])

# 2. No token: a real 404 stays a 404, asked once.
TOKENS.clear()
_Client.rule = lambda url, h: _Resp(404)
body, err = fetch(GH)
check("a real 404 without a token is reported, and not asked twice",
      err is not None and getattr(err, "status", None) == 404 and len(_Client.seen) == 1, (err, _Client.seen))

# 3. A token that is right keeps working on the first request.
TOKENS["raw.githubusercontent.com"] = "ghp_good"
_Client.rule = lambda url, h: _Resp(200, b"OK")
body, err = fetch(GH)
check("a working token is used once and kept", body == b"OK" and len(_Client.seen) == 1 and "Authorization" in _Client.seen[0][1])

# 4. 403 with a GitLab token on a gitlab address is retried without it too.
TOKENS.clear()
TOKENS["gitlab.com"] = "glpat_stale"
_Client.rule = lambda url, h: _Resp(403) if "PRIVATE-TOKEN" in h else _Resp(200, b"GL")
body, err = fetch("https://gitlab.com/javisos/javis-store/-/raw/main/dist/x.zip")
check("a 403 with a GitLab token is asked again without it", body == b"GL", err)

# 5. The two homes of the official store map onto each other, and nothing else gets an alternate.
check("git.javisos.com -> GitHub", packs_fetch.store_alternates(GJ) == [GH])
check("GitHub -> git.javisos.com", packs_fetch.store_alternates(GH) == [GJ])
check("any other address has no alternate", packs_fetch.store_alternates("https://example.com/dist/x.zip") == []
      and packs_fetch.store_alternates("https://raw.githubusercontent.com/someone/javis-store/main/dist/x.zip") == [])

# 6. The install route tries the alternate home when the first one fails, and checks the fingerprint after it.
route_src = (SERVER / "routes" / "packs.py").read_text(encoding="utf-8")
check("the install route walks [url] + store_alternates(url) and keeps the fingerprint check",
      "for candidate in [url] + packs_fetch.store_alternates(url):" in route_src
      and route_src.index("store_alternates") < route_src.index("expect_sha256"))

if FAIL:
    print("\nFAILED:", ", ".join(FAIL))
    sys.exit(1)
print("\nOK - test_store_download_fallback: all passed")
