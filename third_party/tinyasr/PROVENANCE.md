# tinyasr in Javis

The engine of the offline ear (`server/tiny_ear.py`): speech to text on the machine Javis runs on.

- Source: https://github.com/dkaraush/tinyasr, commit in `manifest.json` (`commit`).
- Licence: Apache License 2.0, code and model files (`LICENSE` here is the upstream file). The project was under GPL-3.0 until
  2026-12-29, so never pin a commit older than c2e03f26442ab2e4b9e14c3919a85eede2f86d84.
- The models were trained mostly on YODAS v3 (ESPnet, CC BY 3.0). Voice activity detection is Silero VAD (MIT).

## What is here

- `manifest.json`: the pinned commit, the sha256 of every file Javis downloads from it (models, voice detector, language
  detector), which model hears which language, and the sha256 of each native library (unpacked).
- `native/<system>-<processor>.<ext>.gz`: tinyasr's C API as one shared library per system, nothing added or changed. The
  toolchain is pinned in the workflow, so a later run gives the same file: its Build step prints both sha256 values and
  warns when they differ. Look at that warning before merging a change of these files.
- `build/`: the crate those libraries are built from. `upstream/` (not in git) is the pinned source.

The models are not in this repository: about 40 MB per language group, downloaded by each machine
(`auto_install_ear` in `server/optional_tools.py`).

## Moving to a newer tinyasr

`.github/workflows/tinyasr-update.yml` does it once a week, on Monday morning (Vietnam). When something Javis ships changed in
tinyasr's repository, it builds the five libraries, lets the new version and the one in use write down the same recordings, and
opens a pull request if the new one is not worse. A person merges it: every machine downloads what this folder names, so no
version goes out unread. Closing the pull request means no to that version, and it is not proposed again.

It stops with a red run, and somebody has to look, when tinyasr changed its licence, when a model Javis downloads is gone or
renamed (change `files` and `languages` in `manifest.json` on a branch, then run the workflow on that branch), or when the new
version does not build or load. A version that hears worse only leaves a warning in the run.

To build again without a new version, for a newer Rust or zig: change `tinyasr-native.yml`, then run `tinyasr update` by hand on
that branch with `force`.

A machine that has the ear downloads only the files whose sha256 changed, beside the old ones, and hears with the old version
until the new one is complete and every model of it loaded once.
