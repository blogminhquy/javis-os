"""Opt-in, two-turn official CLI check in an approved, disposable GitHub sandbox."""
import argparse
import asyncio
import base64
import re
import secrets
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import cloud_claude as claude
import cloud_codex as codex
import cloud_policy as policy
import github_repos as repos
from cloud_process import process
from cloud_store import Conflict


def sandbox(gh, name, ref):
    sha = gh.branch_sha(name, ref)
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise Conflict("sha")
    tree = gh.get(f"/repos/{name}/git/trees/{sha}", params={"recursive": "1"})
    files = {item["path"]: item for item in tree["tree"]}
    if (tree.get("truncated") or any(p.lower().startswith(".github/workflows") for p in files)
            or any(files.get(p, {}).get("mode") != "100644" for p in ("JAVIS_SMOKE.txt", "test_smoke.py"))
            or files["JAVIS_SMOKE.txt"]["size"] > 128):
        raise Conflict("sandbox")
    blob = gh.get(f"/repos/{name}/git/blobs/" + files["JAVIS_SMOKE.txt"]["sha"])
    marker = base64.b64decode(blob["content"]).decode("ascii").strip()
    if not re.fullmatch("JAVIS_SMOKE_[A-Z0-9_]{1,80}", marker):
        raise Conflict("marker")
    return sha, marker


async def run(args):
    binary, version, flag, identity = policy.probe(args.provider, args.account)
    print("CLI", version, "profile fingerprint", identity, flush=True)
    if not args.repo:
        if args.submit:
            raise Conflict("sandbox")
        return
    name = repos.norm_full_name(args.repo)
    if name.lower() == "blogminhquy/javis-os" or not args.ref or not args.other_ref:
        raise Conflict("sandbox")
    ref = repos.norm_branch(args.ref)
    gh = repos.client()
    if gh.repo(name).get("full_name") != name:
        raise Conflict("sandbox")
    sha, marker = sandbox(gh, name, ref)
    other_sha, other_marker = sandbox(gh, name, repos.norm_branch(args.other_ref))
    if sha == other_sha or marker == other_marker:
        raise Conflict("distinct_refs")
    print("Verified sandbox refs", sha, other_sha)
    if not args.submit:
        return
    if (not policy.valid_environment(args.provider, args.env)
            or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_./:-]{0,159}", args.model) or args.submit != sha):
        raise Conflict("configuration")
    policy.check_environment(args.provider, args.account, args.env)
    # Neither value is a credential. The second request does not supply the first request's nonce.
    nonce = secrets.token_hex(6)
    prompts = (
        "Read JAVIS_SMOKE.txt and git rev-parse HEAD. Run python test_smoke.py. Do not edit or push. "
        "Return only the marker, full SHA, PASS if the test passed, and this nonce: " + nonce,
        "Without running any tools, repeat the previous four values verbatim.",
    )
    with tempfile.TemporaryDirectory(prefix="javis-smoke-") as cwd:
        env = policy.profile(args.provider, args.account)
        env.update(HOME=cwd, USERPROFILE=cwd, GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
        if args.provider == "anthropic-cli":
            if args.env.startswith("env_"):
                if not re.fullmatch(claude.SESSION, args.claude_session):
                    raise Conflict("missing_session")
                remote = args.claude_session
            else:
                if args.claude_session:
                    raise Conflict("configuration")
                claude.context(cwd, dict(full_name=name, base_ref=ref, base_sha=sha))
                code, out, _ = await process(claude.create(binary, args.env, args.model, ref), env, cwd)
                if code:
                    raise Conflict("unknown")
                remote, _ = claude.created(out, args.env)
            print("Review this session locally on claude.ai/code before approving the environment:", remote, flush=True)
            for prompt in prompts:
                code, out, _ = await process(claude.follow_up(binary, remote), env, cwd, prompt)
                if code or claude.receipt(out, remote)[0] != remote:
                    raise Conflict("unknown")
            print("Two ACKs only. Verify the same session, SHA, marker, nonce and test on claude.ai/code.")
            return
        await asyncio.to_thread(codex.context, cwd)
        remote = None
        for prompt in prompts:
            parser = codex.Codex(remote)

            async def consume(chunk, current=parser):
                current.feed(chunk)

            code, _, err = await process(codex.command(binary, flag, args.env, args.model, remote),
                                         env, cwd, prompt, consume)
            parser.feed(b"\n")
            parser.diagnostic(err)
            status, answer = parser.result(code)
            if status != "completed" or not all(v in answer.split() for v in (sha, marker, "PASS", nonce)):
                raise Conflict("inconclusive")
            remote = parser.remote
        print("Two responses matched the sandbox marker, SHA, test report and nonce on one thread.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("provider", choices=sorted(policy.PROVIDERS))
    cli.add_argument("--account", default="main")
    cli.add_argument("--claude-session", default="", help="Dedicated hosted sandbox session opened interactively")
    for field in ("repo", "ref", "other-ref", "env", "model"):
        cli.add_argument("--" + field, default="")
    cli.add_argument("--submit", metavar="APPROVED_SHA", help="Start one real session, using provider quota.")
    try:
        asyncio.run(run(cli.parse_args()))
    except Conflict as exc:
        sys.exit("Stopped: " + str(exc))
    except Exception as exc:  # noqa: BLE001 - never print raw provider diagnostics
        sys.exit("Check the sandbox and CLI. " + type(exc).__name__)
