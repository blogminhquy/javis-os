"""Publish a release download (desktop installer...) at git.javisos.com/dl/<path>, on Cloudflare R2.

    python tools/image/publish_download.py <file> <path under dl/, e.g. desktop/JavisOS-Setup.exe>

The file's sha256 goes along with it and R2 refuses the write when the bytes do not match; the file is then read back
from git.javisos.com and compared again. Same token as publish.py ($JAVIS_PUSH_TOKEN or $JAVIS_PUSH_TOKEN_FILE).
"""
import hashlib
import mimetypes
import sys
from pathlib import Path

import publish

TYPES = {".exe": "application/vnd.microsoft.portable-executable", ".zip": "application/zip",
         ".dmg": "application/x-apple-diskimage"}


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    src, dest = Path(sys.argv[1]), sys.argv[2].strip("/")
    data = src.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    ctype = TYPES.get(src.suffix.lower()) or mimetypes.guess_type(src.name)[0] or "application/octet-stream"
    reg = publish.Registry(publish.push_token())
    r = reg.call("PUT", f"/_push/files/dl/{dest}", data=data,
                 headers={**reg.auth, "X-Content-SHA256": sha, "Content-Type": ctype})
    if r.status_code != 201:
        raise SystemExit(f"upload {dest}: HTTP {r.status_code} {r.text[:300]}")
    back = reg.session.get(f"{publish.BASE}/dl/{dest}", timeout=600)
    if back.status_code != 200 or hashlib.sha256(back.content).hexdigest() != sha:
        raise SystemExit(f"read-back of {dest} does not match (HTTP {back.status_code})")
    print(f"published {publish.BASE}/dl/{dest}  {len(data):,} bytes  sha256 {sha}")


if __name__ == "__main__":
    main()
