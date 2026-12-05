#!/bin/sh
# ffmpeg gate, installed in the image as /usr/local/bin/ffmpeg (ahead of the real /usr/bin/ffmpeg on PATH).
#
# Why: agents render video with plain `ffmpeg` from their shell, and nothing stopped one chat from starting five
# renders at once while another chat ran its own. On 2026-12-04 a 2 vCPU / 8 GB VPS with no swap ended with six
# encoders holding all of its memory: the Javis server stopped answering, and so did SSH, until a reboot.
#
# What it does, for every ffmpeg started inside the container:
#   - runs it at a lower CPU priority (nice 10), so the server and the chats stay responsive;
#   - marks it first in line for the kernel's out-of-memory killer, so a runaway encode dies, not the server;
#   - lets at most JAVIS_FFMPEG_MAX (2) video ENCODES run at once. The others wait for a free slot and say so on
#     stderr. Light calls (a frame grab, an image, audio, `-f null` analysis, -version) never wait: they are quick,
#     and agents run many of them while checking their work.
# A call counts as an encode when its last argument, the output, is a video file (.mp4, .mov, .mkv, .webm...).
#
# Settings (environment):
#   JAVIS_FFMPEG_MAX       encodes allowed at once (default 2; 0 turns the queue off)
#   JAVIS_FFMPEG_WAIT_SEC  longest wait for a slot before running anyway (default 1800). The cap keeps a pipeline
#                          of two encodes (ffmpeg | ffmpeg) from waiting on itself forever.
#   JAVIS_FFMPEG_REAL      the real binary (default /usr/bin/ffmpeg)
#   JAVIS_FFMPEG_SLOTS     folder for the slot lock files (default $TMPDIR or /tmp, plus /javis-ffmpeg-slots)

REAL="${JAVIS_FFMPEG_REAL:-/usr/bin/ffmpeg}"
MAX="${JAVIS_FFMPEG_MAX:-2}"
WAIT="${JAVIS_FFMPEG_WAIT_SEC:-1800}"
SLOTS="${JAVIS_FFMPEG_SLOTS:-${TMPDIR:-/tmp}/javis-ffmpeg-slots}"

case "$MAX" in ''|*[!0-9]*) MAX=2 ;; esac
case "$WAIT" in ''|*[!0-9]*) WAIT=1800 ;; esac

# Raising one's own score needs no privilege. The shell execs into ffmpeg below, so ffmpeg keeps the score.
echo 1000 > /proc/self/oom_score_adj 2>/dev/null || true

run() {
  if command -v nice >/dev/null 2>&1; then
    exec nice -n 10 "$REAL" "$@"
  fi
  exec "$REAL" "$@"
}

out=""
for arg in "$@"; do out="$arg"; done
encode=0
case "$(printf '%s' "$out" | tr '[:upper:]' '[:lower:]')" in
  *.mp4|*.m4v|*.mov|*.mkv|*.webm|*.avi|*.flv|*.ts|*.mts|*.mpg|*.mpeg|*.wmv|*.gif) encode=1 ;;
esac

if [ "$encode" = 0 ] || [ "$MAX" = 0 ] || ! command -v flock >/dev/null 2>&1; then
  run "$@"
fi
# A gate that cannot keep its lock files must never block ffmpeg: run without it.
mkdir -p "$SLOTS" 2>/dev/null
[ -d "$SLOTS" ] && [ -w "$SLOTS" ] || run "$@"

waited=0
while :; do
  i=1
  while [ "$i" -le "$MAX" ]; do
    slot="$SLOTS/slot$i"
    # A failed redirection on `exec` would end this shell, so a slot file it cannot write is skipped first.
    if [ ! -e "$slot" ] || [ -w "$slot" ]; then
      # fd 9 stays open through exec, so the slot is held exactly as long as ffmpeg lives, and the kernel frees it
      # when ffmpeg exits for any reason (even SIGKILL).
      exec 9>>"$slot"
      if flock -n 9; then
        if [ "$waited" -gt 0 ]; then echo "javis ffmpeg gate: slot free after ${waited}s, starting" >&2; fi
        run "$@"
      fi
      exec 9>&-
    fi
    i=$((i + 1))
  done
  if [ "$waited" = 0 ]; then
    echo "javis ffmpeg gate: $MAX video encodes are already running; this one waits for a free slot" \
         "(JAVIS_FFMPEG_MAX=$MAX)" >&2
  fi
  if [ "$waited" -ge "$WAIT" ]; then
    echo "javis ffmpeg gate: waited ${waited}s, starting anyway" >&2
    run "$@"
  fi
  sleep 2
  waited=$((waited + 2))
done
