"""Keep only the newest images on git.javisos.com; the registry deletes the older ones by itself.

    python tools/image/cleanup.py --keep 10            # drop versions past the 10 newest
    python tools/image/cleanup.py --keep 10 --dry-run  # only say what would go

.github/workflows/publish-image.yml runs this after each release. It sends one request; which files may go is decided
next to the bucket, by tools/image/registry_cleanup.mjs inside the javisos-registry Worker, so nothing here can name a
file to delete. Same token and settings as publish.py. A registry whose Worker does not have the cleanup yet answers
404: that is said and is not an error.
"""
import argparse
import json
import os
import urllib.error
import urllib.request

import publish


def request_cleanup(keep, dry_run, token):
    """(HTTP status, answer as a dict) of the registry's cleanup call; status 0 when it can not be reached."""
    url = f"{publish.BASE}/_push/cleanup/{publish.REPO}?keep={keep}" + ("&dry_run=1" if dry_run else "")
    bearer = token() if callable(token) else token
    req = urllib.request.Request(url, data=b"", method="POST",
                                 headers={"Authorization": "Bearer " + bearer, "User-Agent": "javis-image-cleanup"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            status, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read()
    except OSError as e:
        status, body = 0, str(e).encode()
    try:
        answer = json.loads(body)
    except ValueError:
        answer = None
    return status, answer if isinstance(answer, dict) else {"body": body[:300].decode(errors="replace")}


def mb(size):
    return f"{size / 1e6:,.0f} MB"


def describe(answer):
    """The answer in a few lines, for the log and the run's summary page."""
    verb = "would remove" if answer["dry_run"] else "removed"
    lines = [f"{publish.REPO}: {len(answer['kept'])} tags kept, {verb} {len(answer['removed_tags'])}"
             + (f" ({', '.join(answer['removed_tags'])})" if answer["removed_tags"] else ""),
             f"{verb} {answer['removed_manifests']} manifests and {answer['removed_blobs']} files, "
             f"{mb(answer['removed_bytes'])}; {mb(answer['left_bytes'])} left"]
    if answer["waiting_blobs"]:
        lines.append(f"{answer['waiting_blobs']} unused files are less than a day old and wait for a later run")
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description="Keep only the newest images on git.javisos.com.")
    parser.add_argument("--keep", type=int, required=True, help="how many version tags stay")
    parser.add_argument("--dry-run", action="store_true", help="only say what would go")
    args = parser.parse_args(argv)
    status, answer = request_cleanup(args.keep, args.dry_run, publish.push_token())
    if status == 404 and "unknown push call" in json.dumps(answer):
        print("::notice::git.javisos.com does not have the image cleanup yet, so nothing was removed. "
              "It starts once the javisos-registry Worker is deployed with tools/image/registry_cleanup.mjs.")
        return 0
    if status != 200 or "removed_tags" not in answer:
        print(f"::warning::Image cleanup failed, old images stay until the next release: HTTP {status} "
              f"{json.dumps(answer)[:500]}")
        return 1
    lines = describe(answer)
    print("\n".join(lines))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("### Image cleanup\n" + "".join(f"- {line}\n" for line in lines))
    if answer["missing_blobs"]:
        print(f"::error::{len(answer['missing_blobs'])} files that a kept image needs are not in the registry: "
              + ", ".join(answer["missing_blobs"][:10]))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
