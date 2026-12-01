"""The Docker image is published to git.javisos.com by tools/image (0.686.0).

    python tests/run.py image_tools

No network, no Docker. Guards: every place that names the official image agrees with deploy_info.OFFICIAL_IMAGE, the
proxy copy of the Dockerfile changes nothing but its RUN steps, the publisher picks the linux/amd64 image out of the
layout `docker save` writes and never runs without a token, and the Python packages stay below the daily-changing CLIs.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(ROOT / "tools" / "image"))
import deploy_info  # noqa: E402
import proxy_dockerfile  # noqa: E402
import publish  # noqa: E402
import publish_download  # noqa: E402

fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        fails.append(name)


OFFICIAL = deploy_info.OFFICIAL_IMAGE
check("the official image lives on git.javisos.com", OFFICIAL == "git.javisos.com/javis-os")
for f in ("docker-compose.yml", "docker-compose.hostinger.yml", "docker-compose.build.yml"):
    images = re.findall(r"^\s*image:\s*(\S+)", (ROOT / f).read_text(encoding="utf-8"), re.M)
    check(f"{f} runs the official image", f"{OFFICIAL}:latest" in images, images)
check("build.sh publishes to the official image by default",
      "${JAVIS_IMAGE:-" + OFFICIAL + "}" in (ROOT / "tools/image/build.sh").read_text(encoding="utf-8"))
leftover = subprocess.run(["git", "-C", str(ROOT), "grep", "-l", "ghcr.io/blogminhquy", "--", "server", "dashboard",
                           "docker-compose*.yml", "Dockerfile", "README.md", "DEPLOY.md", "DEPLOY.en.md"],
                          capture_output=True, text=True).stdout.split()
check("nothing users run or read still names the old ghcr.io image", leftover == [], leftover)

# Layer order: the CLIs change almost daily, so they must come after the slow Python layer.
dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
pip_at = dockerfile.index("RUN pip install --no-cache-dir -r requirements.txt")
check("Python packages are installed before Claude Code and Codex",
      pip_at < dockerfile.index("@anthropic-ai/claude-code@") and pip_at < dockerfile.index("@openai/codex@"))

# The proxy copy of the Dockerfile.
text, n = proxy_dockerfile.route_through_proxy(dockerfile)
runs = len(re.findall(r"^\s*RUN\s", dockerfile, re.M))
check("every shell RUN step is routed through the proxy", n == runs and n > 0, (n, runs))
strip = lambda t: [ln for ln in t.splitlines() if not re.match(r"^\s*RUN\s", ln)]
check("every other line is unchanged", strip(text) == strip(dockerfile))
check("the proxy and its CA never reach ENV or ARG",
      not any(re.match(r"^\s*(ENV|ARG)\b.*(PROXY|ca\.pem)", ln, re.I) for ln in text.splitlines()))
check("the CA is a secret mount that apt's own user can read", "id=proxyca,target=/run/proxy/ca.pem,mode=0444" in text)
check("the proxy address is a secret file, never in the RUN text (it changes each session and would reset the cache)",
      "id=proxyurl,target=/run/proxy/url" in text and 'HTTPS_PROXY="$(cat /run/proxy/url)"' in text
      and "HTTPS_PROXY=http" not in text)

# The publisher picks linux/amd64 out of docker save's nested index and skips the attestation manifest.
with tempfile.TemporaryDirectory() as tmp:
    blobs = Path(tmp, "blobs", "sha256")
    blobs.mkdir(parents=True)

    def put(doc):
        import hashlib
        raw = json.dumps(doc).encode()
        d = hashlib.sha256(raw).hexdigest()
        (blobs / d).write_bytes(raw)
        return "sha256:" + d, len(raw)

    amd, amd_size = put({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
                         "config": {"digest": "sha256:" + "c" * 64, "size": 1}, "layers": []})
    att, att_size = put({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
                         "config": {"digest": "sha256:" + "d" * 64, "size": 1}, "layers": []})
    inner, inner_size = put({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json", "manifests": [
        {"mediaType": "application/vnd.oci.image.manifest.v1+json", "digest": att, "size": att_size,
         "platform": {"architecture": "unknown", "os": "unknown"}},
        {"mediaType": "application/vnd.oci.image.manifest.v1+json", "digest": amd, "size": amd_size,
         "platform": {"architecture": "amd64", "os": "linux"}}]})
    Path(tmp, "index.json").write_text(json.dumps({"schemaVersion": 2, "manifests": [
        {"mediaType": "application/vnd.oci.image.index.v1+json", "digest": inner, "size": inner_size}]}))
    digest, mtype, _doc = publish.pick_manifest(tmp)
    check("the publisher picks the linux/amd64 image", digest == amd and mtype.endswith("manifest.v1+json"), digest)

for k in ("JAVIS_PUSH_TOKEN", "JAVIS_PUSH_TOKEN_FILE"):
    os.environ.pop(k, None)
try:
    publish.push_token()
    check("no token, no publish", False)
except SystemExit:
    check("no token, no publish", True)
os.environ["JAVIS_PUSH_TOKEN"] = "t" * 64
check("the token comes from the environment", publish.push_token() == "t" * 64)
os.environ.pop("JAVIS_PUSH_TOKEN")

# Desktop installers go to git.javisos.com/dl/ with publish_download.py (0.686.2).
check("installers are published with the type a browser expects",
      publish_download.TYPES[".exe"] == "application/vnd.microsoft.portable-executable"
      and publish_download.TYPES[".zip"] == "application/zip")
check("the installer links point at git.javisos.com/dl/desktop/",
      'URL="https://git.javisos.com/dl/desktop/JavisOS-macOS.zip"' in (ROOT / "packaging/macos/get-javis.sh").read_text(encoding="utf-8")
      and '"https://git.javisos.com/dl/desktop/JavisOS-Setup.exe"' in (ROOT / "packaging/windows/get-javis.ps1").read_text(encoding="utf-8"))

if fails:
    print(f"\nFAIL - test_image_tools: {len(fails)} failed: {fails}")
    raise SystemExit(1)
print("\nOK - test_image_tools")
