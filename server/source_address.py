"""One address for Javis's own code and files: git.javisos.com (0.685.0).

git.javisos.com answers from GitHub, then GitLab, then a Cloudflare R2 copy, so Javis keeps working when one provider
is down or locks the account. Connections saved before the move, and Store packs built before it, still carry the old
GitHub addresses of Javis's own repositories; `rewrite` turns those into git.javisos.com ones when a connector starts,
so nothing has to be reinstalled. Other people's GitHub addresses are left alone.
"""
import re

BASE = "https://git.javisos.com"
_PREFIXES = (
    ("https://raw.githubusercontent.com/blogminhquy/javis-os/main/", BASE + "/javis-os/raw/"),
    ("https://raw.githubusercontent.com/blogminhquy/javis-store/main/", BASE + "/javis-store/raw/"),
)
_TAG_ARCHIVE = re.compile(r"https://codeload\.github\.com/blogminhquy/(javis-[a-z0-9-]+)/tar\.gz/refs/tags/"
                          r"(v?[0-9A-Za-z._-]+)")


def rewrite(value):
    """`value` with every old GitHub address of a Javis repository replaced; anything else comes back unchanged."""
    if not isinstance(value, str) or "github" not in value:
        return value
    for old, new in _PREFIXES:
        value = value.replace(old, new)
    return _TAG_ARCHIVE.sub(lambda m: f"{BASE}/{m.group(1)}/archive/{m.group(2)}.tar.gz", value)
