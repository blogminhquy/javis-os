"""A connector that keeps failing to start is not started again on every retry (npx_cache.START_WAITS, 2026-12-21).

On 2026-12-21 one machine downloaded the pinned javis-zalo archive from git.javisos.com 2,424 times in 14 hours: its
Zalo connector failed to start, and the read loop started `npx` again every 20 seconds. This file checks that a failed
start makes the next ones wait (1 minute, 5 minutes, 30 minutes, then 6 hours), that no process is spawned while
waiting, and that a successful start or a person's action clears the wait.

Run: python tests/run.py npx_start_backoff
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio

import mcp_client  # noqa: E402
import npx_cache  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


# ── 1. The waits themselves ──────────────────────────────────────────────────────────────────
npx_cache.start_reset()
waits = [npx_cache.start_failed("conn-a", now=1000.0) for _ in range(6)]
check("waits grow: 1 min, 5 min, 30 min, then 6 hours", waits == [60, 300, 1800, 21600, 21600, 21600], str(waits))
check("the wait counts down", npx_cache.start_wait("conn-a", now=1000.0 + 600) == 21600 - 600)
check("another connection is not held back", npx_cache.start_wait("conn-b", now=1000.0) == 0)
npx_cache.start_reset("conn-a")
check("a reset lets it start at once", npx_cache.start_wait("conn-a", now=1000.0) == 0)
check("the first failure after a reset waits one minute again", npx_cache.start_failed("conn-a", now=5.0) == 60)
npx_cache.start_reset()

# ── 2. The session: a failed npx handshake is not followed by a new spawn ────────────────────
SPAWNS = {"n": 0}


class Session(mcp_client.McpStdioSession):
    answer = False

    def alive(self):
        return False

    async def _check_npx_folder(self):
        self.npx_check = {"state": "ok"}
        self._cold_start = False

    async def start(self):
        SPAWNS["n"] += 1

    async def _rpc(self, method, params=None, notify=False, timeout=120):
        if not self.answer:
            raise RuntimeError("npm error code E503")
        return {}

    async def _discard_process(self):
        pass


async def attempt(sess):
    try:
        await sess._initialize()
        return ""
    except Exception as e:  # noqa: BLE001
        return str(e)


async def scenario():
    z = Session("npx", ["-y", "--prefer-offline", "https://git.javisos.com/javis-zalo/archive/v1.16.0.tar.gz",
                        "mcp", "start"], key="zalo-1")
    first = await attempt(z)
    check("the first start runs npx and fails", SPAWNS["n"] == 1 and "E503" in first, first)
    errors = [await attempt(z) for _ in range(50)]
    check("50 retries right after spawn nothing", SPAWNS["n"] == 1, str(SPAWNS["n"]))
    said = lambda e: "next automatic try" in e or "tự thử lại" in e     # the machine's language decides which
    check("the retry says when the next automatic try is", all(said(e) for e in errors), errors[0])
    check("the page can read why", said(z.last_init_error))

    npx_cache.start_reset("zalo-1")     # what Test, saving the connection and signing in again do
    Session.answer = True
    ok = await attempt(z)
    check("after a person's action it starts at once", SPAWNS["n"] == 2 and ok == "", ok)
    check("a start that went through leaves no wait", npx_cache.start_wait("zalo-1") == 0)

    # A connector that is not npx (a local binary, uvx) keeps today's behaviour.
    Session.answer = False
    before = SPAWNS["n"]
    other = Session("/usr/bin/some-mcp", ["serve"], key="local-1")
    for _ in range(3):
        await attempt(other)
    check("a non-npx connector is not held back", SPAWNS["n"] == before + 3, str(SPAWNS["n"] - before))


asyncio.run(scenario())

import zalo_cli  # noqa: E402
check("a failed background install of the Zalo CLI waits six hours", zalo_cli.INSTALL_RETRY == 6 * 3600)

if fails:
    print("\nFAIL:", len(fails), fails)
    raise SystemExit(1)
print("\nall ok")
