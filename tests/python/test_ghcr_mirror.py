"""Every version is copied to ghcr.io for Docker installs from before 0.686.0.
Run: python tests/run.py ghcr_mirror

Reports of 2026-12-02: Docker installs on 0.671.1 showed "v0.686.7 is out, the Docker image is still
being packaged" for hours. Before 0.686.0 the app asked ghcr.io/blogminhquy/javis-os for the new
version, and their Watchtower pulls the image their compose file names, also on ghcr.io. The official
image moved to git.javisos.com in 0.686.0, so those installs could never update.
.github/workflows/mirror-ghcr.yml copies each published image to ghcr.io without building it again.
"""
from _paths import ROOT  # noqa: E402,F401
import subprocess
import sys

import yaml

FAIL = []


def check(label, ok):
    print(("PASS" if ok else "FAIL") + ": " + label)
    if not ok:
        FAIL.append(label)


text = (ROOT / ".github/workflows/mirror-ghcr.yml").read_text(encoding="utf-8")
wf = yaml.safe_load(text)
on = wf[True]   # PyYAML reads the key `on` as True
job = wf["jobs"]["mirror"]
steps = "\n".join(str(s.get("run", "")) + str(s.get("uses", "")) for s in job["steps"])

check("runs when VERSION changes on main, and by hand",
      on["push"] == {"branches": ["main"], "paths": ["VERSION"]} and "workflow_dispatch" in on)
check("only from main, one copy at a time in order",
      job["if"] == "github.ref == 'refs/heads/main'" and wf["concurrency"]["cancel-in-progress"] is False)
check("may write packages, nothing else",
      job["permissions"] == {"contents": "read", "packages": "write"})
check("waits until git.javisos.com serves the version",
      "https://git.javisos.com/v2/javis-os/manifests/$V" in steps and "sleep 30" in steps)
check("copies that exact image to the ghcr.io name old installs ask for, without building",
      'docker buildx imagetools create' in steps and '"ghcr.io/blogminhquy/javis-os:$V"' in steps
      and '"git.javisos.com/javis-os:$V"' in steps and "build-push-action" not in text)
check("moves latest only for the version on main",
      'if [ "$v" = "$main" ]; then echo "LATEST=--tag ghcr.io/blogminhquy/javis-os:latest"' in steps
      and "$LATEST" in steps)
check("no em dash / en dash", "\u2014" not in text and "\u2013" not in text)

# The name copied to must be the one the old app asks: before 0.686.0 deploy_info.OFFICIAL_IMAGE was
# ghcr.io/blogminhquy/javis-os. The newest commit touching that string is the one that moved it away, so
# its parent holds the old line. Checked when the checkout has that history.
moved = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%H", "-S", 'OFFICIAL_IMAGE = "ghcr.io/',
                        "--", "server/deploy_info.py"], capture_output=True, text=True)
if moved.returncode == 0 and moved.stdout.strip():
    src = subprocess.run(["git", "-C", str(ROOT), "show", moved.stdout.strip() + "^:server/deploy_info.py"],
                         capture_output=True, text=True).stdout
    check("old installs asked exactly this ghcr.io name", 'OFFICIAL_IMAGE = "ghcr.io/blogminhquy/javis-os"' in src)
else:
    print("SKIP: history without the ghcr.io commit (shallow checkout)")

if FAIL:
    print("\nFAILED:", ", ".join(FAIL))
    sys.exit(1)
print("\nOK - test_ghcr_mirror: all passed")
