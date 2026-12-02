"""Every version gets its Docker image on git.javisos.com and ghcr.io without a hand-run build.
Run: python tests/run.py publish_image

Reports of 2026-12-02:
- Docker installs on 0.671.1 showed "the Docker image is still being packaged" for hours. Before 0.686.0 the app asked
  ghcr.io/blogminhquy/javis-os for the new version, and their Watchtower pulls that ghcr.io image, while the official
  image had moved to git.javisos.com.
- 0.686.10 and 0.686.11 were numbered by the release bot after merges from other sessions and had no image at all until
  someone built them by hand.
.github/workflows/publish-image.yml builds the image on GitHub when git.javisos.com lacks it, publishes it there with a
GitHub OIDC token (no stored secret), and copies it to ghcr.io.
"""
from _paths import ROOT  # noqa: E402,F401
import io
import json
import os
import tempfile
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import yaml

FAIL = []


def check(label, ok):
    print(("PASS" if ok else "FAIL") + ": " + label)
    if not ok:
        FAIL.append(label)


text = (ROOT / ".github/workflows/publish-image.yml").read_text(encoding="utf-8")
wf = yaml.safe_load(text)
on = wf[True]   # PyYAML reads the key `on` as True
job = wf["jobs"]["publish"]
steps = {s.get("name") or s.get("uses"): s for s in job["steps"]}
runs = "\n".join(str(s.get("run", "")) for s in job["steps"])

check("runs when VERSION changes on main, and by hand",
      on["push"] == {"branches": ["main"], "paths": ["VERSION"]} and "workflow_dispatch" in on)
check("only from main; a newer version cancels a run still on an older one",
      job["if"] == "github.ref == 'refs/heads/main'" and wf["concurrency"]["cancel-in-progress"] is True)
check("may read code, write packages and ask for an OIDC token, nothing else",
      job["permissions"] == {"contents": "read", "packages": "write", "id-token": "write"})
check("asks git.javisos.com first and builds only when the version is missing",
      "https://git.javisos.com/v2/javis-os/manifests/$V" in runs
      and steps["Build and publish to git.javisos.com"]["if"] == "steps.have.outputs.found != 'yes'")
build = steps["Build and publish to git.javisos.com"]
check("builds with the same script as the cloud machine, publishing with an OIDC token (no stored secret)",
      "tools/image/build.sh" in build["run"] and build["env"] == {"JAVIS_PUSH_OIDC": "1"} and "secrets." not in str(build))
check("copies that image to the ghcr.io name old installs ask for, version and latest",
      "FROM git.javisos.com/javis-os:%s" in runs and '"ghcr.io/blogminhquy/javis-os:$V"' in runs
      and 'docker push -q "ghcr.io/blogminhquy/javis-os:latest"' in runs)
check("the ghcr.io copy says where it comes from, and is checked before it is pushed (2026-12-02)",
      "ENV JAVIS_IMAGE_SOURCE=ghcr.io/blogminhquy/javis-os" in runs
      and runs.index("ghcr.io/blogminhquy/javis-os\"") < runs.index('docker push -q "ghcr.io/blogminhquy/javis-os:$V"'))
# 0.686.16 (2026-12-02): the check compared "cat VERSION; echo source" with one line, but VERSION ends in a newline, so
# it never matched and the ghcr.io copy was not pushed. Run the very script the workflow gives the container.
m = re.search(r"-c '([^']*\$JAVIS_IMAGE_SOURCE[^']*)'", runs)
check("the ghcr.io check script is there", bool(m))
if m:
    tmp_v = Path(tempfile.mkdtemp()) / "VERSION"
    tmp_v.write_text("0.686.16\n", encoding="utf-8")
    out = subprocess.run(["sh", "-c", m.group(1).replace("/app/VERSION", str(tmp_v))], capture_output=True, text=True,
                         env=dict(os.environ, JAVIS_IMAGE_SOURCE="ghcr.io/blogminhquy/javis-os")).stdout
    check("it reads version and source on one line, as the comparison expects",
          out.strip("\n") == "0.686.16 ghcr.io/blogminhquy/javis-os")
check("the old copy-only workflow is gone", not (ROOT / ".github/workflows/mirror-ghcr.yml").exists())
check("no em dash / en dash", "—" not in text and "–" not in text)

# The name copied to must be the one the old app asks: before 0.686.0 deploy_info.OFFICIAL_IMAGE was
# ghcr.io/blogminhquy/javis-os. The newest commit touching that string is the one that moved it away, so its parent
# holds the old line. Checked when the checkout has that history.
moved = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%H", "-S", 'OFFICIAL_IMAGE = "ghcr.io/',
                        "--", "server/deploy_info.py"], capture_output=True, text=True)
if moved.returncode == 0 and moved.stdout.strip():
    src = subprocess.run(["git", "-C", str(ROOT), "show", moved.stdout.strip() + "^:server/deploy_info.py"],
                         capture_output=True, text=True).stdout
    check("old installs asked exactly this ghcr.io name", 'OFFICIAL_IMAGE = "ghcr.io/blogminhquy/javis-os"' in src)
else:
    print("SKIP: history without the ghcr.io commit (shallow checkout)")

# publish.py with JAVIS_PUSH_OIDC=1: asks GitHub's token endpoint for the git.javisos.com audience and renews the token.
sys.path.insert(0, str(ROOT / "tools" / "image"))
import publish  # noqa: E402

asked = []


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        asked.append((self.path, self.headers.get("Authorization")))
        body = json.dumps({"value": "tok%d" % len(asked)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), _Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] = "http://127.0.0.1:%d/token?api-version=2.0" % srv.server_port
os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"] = "runner-secret"
os.environ["JAVIS_PUSH_OIDC"] = "1"
tok = publish.push_token()
check("JAVIS_PUSH_OIDC=1 gives a renewable token, not a fixed string", callable(tok))
first = tok()
check("the token is asked for the git.javisos.com audience with the runner's bearer",
      first == "tok1" and asked[0][0].endswith("audience=git.javisos.com") and asked[0][1] == "bearer runner-secret")
check("it is reused while fresh", tok() == "tok1" and len(asked) == 1)
tok.at -= 1000
check("and fetched again once it ages", tok() == "tok2" and len(asked) == 2)


class _FakeRegistry(publish.Registry):
    def __init__(self, token):
        self.token = token


check("the Authorization header is read on every call", _FakeRegistry(tok).auth == {"Authorization": "Bearer tok2"})
check("a fixed token still works", _FakeRegistry("x" * 40).auth == {"Authorization": "Bearer " + "x" * 40})
srv.shutdown()

if FAIL:
    print("\nFAILED:", ", ".join(FAIL))
    sys.exit(1)
print("\nOK - test_publish_image: all passed")
