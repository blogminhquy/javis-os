"""Follow tinyasr: is there a newer version, is it at least as good for Vietnamese, and if so propose it.

    python tools/tinyasr_update.py look [--force] [--out DIR]     # DIR/manifest.json + DIR/news.json when there is one
    python tools/tinyasr_update.py pack BUILT_DIR                 # libraries of tinyasr-native.yml -> third_party/tinyasr
    python tools/tinyasr_update.py exam --before DIR --out FILE   # third_party/tinyasr against an older copy of it
    python tools/tinyasr_update.py write --news F --exam F --new DIR --body F   # the files of the pull request

Run once a week by .github/workflows/tinyasr-update.yml. Every machine downloads what third_party/tinyasr/manifest.json
names (server/tiny_ear.py), so a new version is never taken straight from tinyasr's repository: one bad commit there would
take away the mic of everybody at once. It is built and scored here, and a person merges the pull request.
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = ROOT / "third_party" / "tinyasr"
UPSTREAM = "https://github.com/dkaraush/tinyasr"
RAW = "https://raw.githubusercontent.com/dkaraush/tinyasr/{}/models/"
BRANCH = "tinyasr/"             # + the first 12 characters of the commit
CODE = ("src/", "include/", "Cargo.toml")       # what the libraries are built from; the rest of the repository is not shipped
SYSTEMS = ("linux-arm64", "linux-x86_64", "macos-arm64", "macos-x86_64", "windows-x86_64")

# FLEURS (Google, CC BY 4.0): sentences read by Vietnamese speakers. The dev set is the start of the archive.
FLEURS = "https://storage.googleapis.com/xtreme_translations/FLEURS102/vi_vn.tar.gz"
CLIPS = 300
WER_MARGIN = 0.005              # about 30 words of the 7,000 in those clips: below that two versions are the same
SLOWER = 1.5                    # a sentence may take this many times as long as before


class Stop(Exception):
    """A person has to look; the text says at what."""


def git(repo, *args, raw=False):
    done = subprocess.run(["git", "-C", str(repo), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if done.returncode:
        raise Stop(f"git {args[0]}: {done.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    return done.stdout if raw else done.stdout.decode("utf-8", "replace").strip()


def save(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- look

def tree(repo, commit):
    """{path: blob id} of one version. Only the lists are downloaded, not the files."""
    git(repo, "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit)
    lines = git(repo, "-c", "core.quotepath=off", "ls-tree", "-r", commit).splitlines()
    return {line.split("\t", 1)[1]: line.split()[2] for line in lines}


def look(force=False):
    """(new manifest, news) of the newest version, or None when nothing Javis ships changed."""
    old = load(HOME / "manifest.json")
    with tempfile.TemporaryDirectory() as repo:
        git(repo, "init", "-q")
        git(repo, "remote", "add", "origin", UPSTREAM)
        commit = git(repo, "ls-remote", "origin", "HEAD").split()[0]
        if commit == old["commit"] and not force:
            print("nothing new:", commit)
            return None
        new = tree(repo, commit)
        try:
            before = tree(repo, old["commit"])
        except Stop as e:       # history rewritten: every file counts as changed
            print(f"::warning::the pinned commit {old['commit']} cannot be read any more ({e})")
            before = {}

        def ours(path):
            return path.startswith(CODE) or path.removeprefix("models/").removesuffix(".gz") in old["files"]
        changed = sorted(p for p in set(new) | set(before) if ours(p) and new.get(p) != before.get(p))
        if not changed and not force:
            print("nothing Javis ships changed between", old["commit"], "and", commit)
            return None
        if git(repo, "show", f"{commit}:LICENSE", raw=True).split() != (HOME / "LICENSE").read_bytes().split():
            raise Stop("tinyasr changed its licence. Read it before taking anything from this version.")
        gone = [n for n in old["files"] if f"models/{n}.gz" not in new]
        if gone:
            raise Stop("files Javis downloads are gone from tinyasr: " + ", ".join(gone)
                       + ". Look at its README and change `files` and `languages` in manifest.json.")
        manifest = dict(old, commit=commit, base_url=RAW.format(commit), files=dict(old["files"]))
        for name in old["files"]:
            path = f"models/{name}.gz"
            if path in changed:
                packed = git(repo, "cat-file", "blob", new[path], raw=True)
                manifest["files"][name] = {"gz_sha256": hashlib.sha256(packed).hexdigest(),
                                           "sha256": hashlib.sha256(gzip.decompress(packed)).hexdigest(),
                                           "gz_bytes": len(packed)}
                print("new file:", name)
    return manifest, {"before": old["commit"], "commit": commit, "changed": changed,
                      "unknown": sorted(p for p in new if p.startswith("models/") and p.endswith(".tzf.gz") and p not in before)
                      if before else []}


def proposed(commit):
    """A pull request for this version exists already, open or closed: a "no" is not asked again."""
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not repo:
        return False
    done = subprocess.run(["gh", "api", f"repos/{repo}/pulls?state=all&head={repo.split('/')[0]}:{BRANCH}{commit[:12]}",
                           "--jq", "length"], stdout=subprocess.PIPE, check=True)
    return int(done.stdout or 0) > 0


# ---------------------------------------------------------------- pack

def pack(built):
    """The five libraries just built go beside the manifest, which gets their checksums."""
    manifest = load(HOME / "manifest.json")
    files = {f.name.split(".")[0]: f for f in Path(built).glob("*.gz")}
    if tuple(sorted(files)) != SYSTEMS:
        raise Stop(f"expected one library for each of {SYSTEMS}, got {sorted(files)}")
    manifest["native"] = {key: {"file": f.name, "sha256": hashlib.sha256(gzip.decompress(f.read_bytes())).hexdigest()}
                          for key, f in sorted(files.items())}
    for f in files.values():
        shutil.copy(f, HOME / "native" / f.name)
    save(HOME / "manifest.json", manifest)


# ---------------------------------------------------------------- exam

def real_clips(folder, count=CLIPS):
    """[{"text", "terms", "path"}]: the first `count` recordings of FLEURS; the download stops there."""
    texts, out = {}, []
    with urllib.request.urlopen(FLEURS, timeout=120) as answer, tarfile.open(fileobj=answer, mode="r|gz") as archive:
        for member in archive:
            name = member.name.rsplit("/", 1)[-1]
            if name == "dev.tsv":
                for line in archive.extractfile(member).read().decode("utf-8").splitlines():
                    cols = line.split("\t")
                    texts[cols[1]] = cols[2]
            elif name in texts and member.isfile():
                path = Path(folder) / f"real-{len(out)}.wav"
                path.write_bytes(archive.extractfile(member).read())
                out.append({"text": texts[name], "terms": (), "path": path})
                if len(out) == count:
                    break
    return out


def mixed_clips(folder):
    """Vietnamese commands with English words, the set Javis scores its other ears with. [] when the voices that read
    them cannot be reached: the pull request then says that it was not measured."""
    import stt_gate
    out = []
    for clip in asyncio.run(stt_gate.clips()):
        path = Path(folder) / f"mixed-{clip['name']}"
        path.write_bytes(clip["data"])
        out.append({"text": clip["text"], "terms": clip["terms"], "path": path})
    return out


def silent_clips(folder):
    """Ten seconds of nothing and ten of noise: whatever comes back is made up."""
    import random
    import wave
    dice, out = random.Random(1), []
    for name, loud in (("silence", 0), ("noise", 1500)):
        path = Path(folder) / f"{name}.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes(b"".join(dice.randint(-loud, loud).to_bytes(2, "little", signed=True) for _ in range(160000)))
        out.append(path)
    return out


def hear(home, sets, quiet):
    """One version, installed the way a user's machine installs it, listens to everything."""
    import stt_gate
    import tiny_ear
    tiny_ear.HOME = Path(home)
    tiny_ear.manifest.cache_clear(), tiny_ear._native.cache_clear()

    def run(argv):
        out = subprocess.run(argv, env=tiny_ear._env(), cwd=str(tiny_ear.ROOT), stdout=subprocess.PIPE).stdout
        return tiny_ear._last_json(out.decode("utf-8", "replace"))

    got = run(tiny_ear.install_command()[0])
    if not got.get("ok") or not tiny_ear.up_to_date({}):
        raise Stop(f"version {tiny_ear.manifest()['commit']} does not install: {got}")
    known, took, report = tiny_ear.languages({}, "vi"), 0.0, {"commit": tiny_ear.manifest()["commit"]}
    for name, clips in sets.items():
        rows = []
        for clip in clips:
            got = run(tiny_ear.hear_command(known, tiny_ear._threads(), "", clip["path"]))
            took += got.get("took") or 0.0
            rows.append({"ref": clip["text"], "terms": clip["terms"], "hyp": got["text"] if got.get("ok") else None})
        report[name] = stt_gate.score(rows) if rows else None
    report["seconds"] = round(took / max(1, sum(map(len, sets.values()))), 2)
    report["made_up"] = " ".join(filter(None, (run(tiny_ear.hear_command(known, 1, "", p)).get("text") for p in quiet)))
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return report


def judge(before, after):
    """"" when the new version may be proposed, otherwise why not."""
    import stt_gate
    if after["real"]["answered"] < before["real"]["answered"]:
        return "it gives no answer to more recordings"
    if after["real"]["wer"] > before["real"]["wer"] + WER_MARGIN:
        return "it gets more words wrong in Vietnamese"
    if after["mixed"] and before["mixed"] and not stt_gate.verdict(before["mixed"], after["mixed"])[0]:
        return "it hears English words inside a Vietnamese sentence worse"
    if after["made_up"] and not before["made_up"]:
        return "it writes words where nobody spoke"
    if after["seconds"] > before["seconds"] * SLOWER:
        return "it is much slower"
    return ""


def exam(before_home, count=CLIPS):
    os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-tinyasr-exam-")
    sys.path.insert(0, str(ROOT / "server"))
    with tempfile.TemporaryDirectory() as folder:
        sets = {"real": real_clips(folder, count), "mixed": mixed_clips(folder)}
        if len(sets["real"]) < count:
            raise Stop(f"only {len(sets['real'])} of {count} recordings could be read")
        quiet = silent_clips(folder)
        before, after = (hear(home, sets, quiet) for home in (before_home, HOME))     # the update path of a real machine
    return {"before": before, "after": after, "why_not": judge(before, after)}


# ---------------------------------------------------------------- write

FRAGMENT = """---
bump: patch
title: The offline ear moves to a newer tinyasr
---
## vi
### Cải thiện
- **Bộ nghe offline lên bản tinyasr mới.** Máy đang dùng bộ này tự tải phần thay đổi ở nền, trong lúc tải vẫn nghe bằng bản cũ.

## en
### Improved
- **The offline ear moves to a newer tinyasr.** A machine that uses it fetches what changed in the background and keeps hearing with the old version meanwhile.
"""


def body(news, scores):
    """The pull request, in Vietnamese: the person who decides reads it on a phone."""
    old, new = scores["before"], scores["after"]

    def percent(r):
        return f"{r['wer'] * 100:.1f}%".replace(".", ",")
    rows = [("Câu tiếng Việt, số từ sai", percent(old["real"]), percent(new["real"]))]
    if old["mixed"] and new["mixed"]:
        rows += [("Câu xen tiếng Anh, số từ sai", percent(old["mixed"]), percent(new["mixed"])),
                 ("Từ tiếng Anh nghe đúng", *(f"{r['mixed']['terms']}/{r['mixed']['terms_total']}" for r in (old, new)))]
    rows.append(("Thời gian chép một câu", *(f"{r['seconds']} giây".replace(".", ",") for r in (old, new))))
    code = [p for p in news["changed"] if p.startswith(CODE)]
    models = [p.removeprefix("models/").removesuffix(".gz") for p in news["changed"] if p not in code]
    lines = ["tinyasr có bản mới. Bản này đã được dựng cho cả năm loại máy và chấm điểm với bản đang dùng, kết quả không kém hơn.", "",
             "| | Bản đang dùng | Bản mới |", "|---|---|---|", *(f"| {a} | {b} | {c} |" for a, b, c in rows), "",
             f"- Chấm trên {new['real']['clips']} câu đọc của người Việt (FLEURS). Các thứ tiếng khác không chấm."]
    if not (old["mixed"] and new["mixed"]):
        lines.append("- Lần này không đo được câu xen tiếng Anh, vì không gọi được giọng đọc mẫu.")
    lines += [f"- Thay đổi: {len(code)} tệp mã nguồn, {len(models)} tệp model"
              + (f" ({', '.join(models[:8])}{'...' if len(models) > 8 else ''})." if models else "."),
              f"- Xem thay đổi: {UPSTREAM}/compare/{news['before']}...{news['commit']}"]
    if news["unknown"]:
        lines.append("- Có model mới Javis chưa dùng: " + ", ".join(p.removeprefix("models/") for p in news["unknown"]) + ".")
    lines += ["", "Merge là phát hành cho tất cả mọi người ở bản Javis kế tiếp. Không muốn lấy bản này thì đóng PR, lần sau không hỏi lại "
              "đúng bản này nữa."]
    return "\n".join(lines) + "\n"


def write(news, scores, new, body_file):
    """Only the manifest, the five libraries it names and the changelog fragment: nothing else of what the build left."""
    manifest = load(Path(new) / "manifest.json")
    if tuple(sorted(manifest["native"])) != SYSTEMS or manifest["commit"] != news["commit"]:
        raise Stop("the manifest that was scored is not the one of this version")
    for key, entry in manifest["native"].items():
        raw = (Path(new) / "native" / entry["file"]).read_bytes()
        if not re.fullmatch(re.escape(key) + r"\.(so|dylib|dll)\.gz", entry["file"]) \
                or hashlib.sha256(gzip.decompress(raw)).hexdigest() != entry["sha256"]:
            raise Stop(f"{key}: the library is not the one that was scored")
        (HOME / "native" / entry["file"]).write_bytes(raw)
    save(HOME / "manifest.json", manifest)
    (ROOT / "changelog.d" / f"tinyasr-{news['commit'][:12]}.md").write_text(FRAGMENT, encoding="utf-8")
    Path(body_file).write_text(body(news, scores), encoding="utf-8")


def output(**values):
    """For the next jobs of the workflow."""
    print(values)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.writelines(f"{k}={v}\n" for k, v in values.items())


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="step", required=True)
    s = sub.add_parser("look")
    s.add_argument("--force", action="store_true", help="also when nothing changed: build and score the pinned version again")
    s.add_argument("--out", default="new")
    sub.add_parser("pack").add_argument("built")
    s = sub.add_parser("exam")
    s.add_argument("--before", required=True)
    s.add_argument("--out", default="exam.json")
    s.add_argument("--clips", type=int, default=CLIPS)
    s = sub.add_parser("write")
    for name in ("--news", "--exam", "--new", "--body"):
        s.add_argument(name, required=True)
    a = p.parse_args(argv)
    try:
        if a.step == "look":
            found = look(a.force)
            if found and not a.force and proposed(found[1]["commit"]):
                print("proposed before:", found[1]["commit"])
                found = None
            if found:
                Path(a.out).mkdir(parents=True, exist_ok=True)
                save(Path(a.out) / "manifest.json", found[0])
                save(Path(a.out) / "news.json", found[1])
            output(commit=found[1]["commit"] if found else "")
        elif a.step == "pack":
            pack(a.built)
        elif a.step == "exam":
            scores = exam(a.before, a.clips)
            save(a.out, scores)
            if scores["why_not"]:
                print(f"::warning::the new tinyasr is not proposed: {scores['why_not']}")
            output(good="" if scores["why_not"] else "yes")
        else:
            write(load(a.news), load(a.exam), a.new, a.body)
    except Stop as e:
        print(f"::error::{e}")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    sys.exit(main())
