"""The Docker image puts a gate in front of ffmpeg (docker/ffmpeg-gate.sh).

2026-12-04: one chat started five video renders at once while another chat ran its own encode. The 8 GB VPS had no
swap, memory ran out, and the Javis server and SSH stopped answering until a reboot. Agents call plain `ffmpeg` from
their shell, so the only place that sees every call is the binary on PATH.

Expected:
  - the image installs the gate as /usr/local/bin/ffmpeg, after the source is copied and before it drops to the
    unprivileged user, and /usr/local/bin comes first on PATH;
  - at most JAVIS_FFMPEG_MAX video encodes run at once; the next one waits and says so on stderr, then runs;
  - light calls (frame grab, audio, analysis) never wait, even while every slot is taken;
  - JAVIS_FFMPEG_MAX=0 turns the queue off, and the wait has a cap so a pipeline cannot block itself forever;
  - arguments reach the real binary unchanged, its exit code comes back, and it runs first in line for the OOM killer.

The behaviour checks need a POSIX shell with flock (Linux CI, the image); elsewhere they are skipped.

Run:
    python tests/run.py ffmpeg_gate
"""
from _paths import ROOT  # noqa: E402,F401  - also points the temp dir at a private folder
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


GATE = ROOT / "docker" / "ffmpeg-gate.sh"

lines = [ln for ln in (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("#")]
body = "\n".join(lines)
step = re.search(r"^RUN\s+install\s+-m\s+0755\s+docker/ffmpeg-gate\.sh\s+/usr/local/bin/ffmpeg\b", body, re.M)
copy = re.search(r"^COPY \. \.$", body, re.M)
user = re.search(r"^USER\s+javis\b", body, re.M)
check("the Dockerfile installs docker/ffmpeg-gate.sh as /usr/local/bin/ffmpeg", bool(step))
check("the step runs after the source is copied in", bool(step and copy and copy.start() < step.start()))
check("the step runs before the image drops to the unprivileged user", bool(step and user and step.start() < user.start()))
check("/usr/local/bin comes first on PATH, ahead of the real /usr/bin/ffmpeg", "PATH=/usr/local/bin:$PATH" in body)
check("the apt layer still installs the real ffmpeg", bool(re.search(r"apt-get install[^\n]*\\\n[^\n]*\bffmpeg\b", body)))

raw = GATE.read_bytes()
check("the gate exists", bool(raw))
check("the gate starts with #!/bin/sh", raw.startswith(b"#!/bin/sh\n"))
check("the gate has LF line endings (CRLF breaks the shebang)", b"\r\n" not in raw)
check("the gate execs the real binary (no wrapper process left behind)", b'exec nice -n 10 "$REAL" "$@"' in raw)

sh = shutil.which("sh")
flock = shutil.which("flock")
linux = sys.platform.startswith("linux")
if not (sh and flock and linux):
    print("skip behaviour checks: needs Linux with sh and flock")
else:
    tmp = Path(tempfile.mkdtemp(prefix="javis-ffmpeg-gate-"))
    log = tmp / "log"
    real = tmp / "real-ffmpeg"
    # The fake binary records start and end, the oom score it inherited, and its arguments; exit code 7 checks that
    # the gate hands the real exit code back.
    real.write_text(
        "#!/bin/sh\n"
        f'echo "start $$ $(date +%s.%N)" >> "{log}"\n'
        f'echo "oom $(cat /proc/self/oom_score_adj)" >> "{log}"\n'
        f'printf "args" >> "{log}"; for a in "$@"; do printf " [%s]" "$a" >> "{log}"; done; echo >> "{log}"\n'
        'sleep "${FAKE_SLEEP:-0}"\n'
        f'echo "end $$ $(date +%s.%N)" >> "{log}"\n'
        "exit 7\n",
        encoding="utf-8",
    )
    real.chmod(0o755)

    def env(**extra):
        e = dict(os.environ, JAVIS_FFMPEG_REAL=str(real), JAVIS_FFMPEG_SLOTS=str(tmp / "slots"))
        e.update({k: str(v) for k, v in extra.items()})
        return e

    def start(args, **extra):
        return subprocess.Popen([sh, str(GATE), *args], env=env(**extra), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)

    def max_running():
        events = []
        for ln in log.read_text().splitlines():
            kind, _pid, ts = (ln.split() + ["", ""])[:3]
            if kind in ("start", "end"):
                events.append((float(ts), 1 if kind == "start" else -1))
        cur = peak = 0
        for _ts, d in sorted(events):
            cur += d
            peak = max(peak, cur)
        return peak

    # Arguments and exit code pass through untouched.
    done = subprocess.run([sh, str(GATE), "-i", "a b.mp4", "-vf", "scale=1:-2", "out file.MP4"], env=env(),
                          capture_output=True, text=True)
    text = log.read_text()
    check("the exit code of the real binary comes back", done.returncode == 7)
    check("arguments reach the real binary unchanged, spaces included",
          "args [-i] [a b.mp4] [-vf] [scale=1:-2] [out file.MP4]" in text)
    check("the real binary runs first in line for the OOM killer", "oom 1000" in text)

    # Three encodes at once with two slots: two run, the third waits, all three finish.
    log.write_text("")
    t0 = time.time()
    procs = [start(["-y", "-i", "in.mp4", f"out{i}.mp4"], JAVIS_FFMPEG_MAX=2, FAKE_SLEEP=3) for i in range(3)]
    time.sleep(1)
    # A light call while both slots are taken must not wait.
    light_t0 = time.time()
    light = subprocess.run([sh, str(GATE), "-ss", "1", "-i", "in.mp4", "-frames:v", "1", "frame.jpg"],
                           env=env(JAVIS_FFMPEG_MAX=2), capture_output=True, text=True)
    light_took = time.time() - light_t0
    outs = [p.communicate(timeout=60) for p in procs]
    took = time.time() - t0
    check("all three encodes finish", all(p.returncode == 7 for p in procs))
    check(f"no more than two encodes ran at once (peak {max_running() - 1} besides the light call)",
          max_running() - 1 <= 2)
    check(f"the third encode waited for a slot (took {took:.1f}s, two rounds of 3s)", took >= 5.5)
    check("the waiting encode said so on stderr", any("waits for a free slot" in err for _out, err in outs))
    check(f"a frame grab does not wait while every slot is taken ({light_took:.1f}s)",
          light_took < 2 and light.returncode == 7 and "slot" not in light.stderr)

    # JAVIS_FFMPEG_MAX=0 turns the queue off.
    log.write_text("")
    t0 = time.time()
    procs = [start(["-i", "in.mp4", f"o{i}.mkv"], JAVIS_FFMPEG_MAX=0, FAKE_SLEEP=2) for i in range(3)]
    for p in procs:
        p.communicate(timeout=60)
    check("JAVIS_FFMPEG_MAX=0 lets every encode run at once", max_running() == 3 and time.time() - t0 < 4)

    # The wait has a cap: with one slot held, a second encode starts anyway once the cap passes.
    log.write_text("")
    holder = start(["-i", "in.mp4", "hold.mp4"], JAVIS_FFMPEG_MAX=1, FAKE_SLEEP=8)
    time.sleep(1)
    capped = subprocess.run([sh, str(GATE), "-i", "in.mp4", "late.webm"],
                            env=env(JAVIS_FFMPEG_MAX=1, JAVIS_FFMPEG_WAIT_SEC=2), capture_output=True, text=True,
                            timeout=30)
    holder.communicate(timeout=60)
    check("past JAVIS_FFMPEG_WAIT_SEC an encode starts anyway and says so",
          capped.returncode == 7 and "starting anyway" in capped.stderr)

    # A slot folder that cannot be created never blocks ffmpeg.
    blocker = tmp / "not-a-dir"
    blocker.write_text("x")
    odd = subprocess.run([sh, str(GATE), "-i", "in.mp4", "x.mp4"],
                         env=dict(env(), JAVIS_FFMPEG_SLOTS=str(blocker / "slots")), capture_output=True, text=True,
                         timeout=30)
    check("an unusable slot folder runs ffmpeg without the queue", odd.returncode == 7)

print()
if fails:
    print(f"FAIL {len(fails)}: " + ", ".join(fails))
    sys.exit(1)
print("ALL PASS")
