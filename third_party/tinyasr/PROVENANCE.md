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

The models are not in this repository: about 40 MB per language group, downloaded when the owner presses Install.

## Moving to a newer tinyasr

1. Set `commit` and `base_url` in `manifest.json`, and the sha256 values of the model files at that commit (`gz_sha256` of the
   `.gz`, `sha256` of the unpacked file).
2. Push a branch and run the workflow `tinyasr native` on it by hand (Actions, Run workflow, that branch). It builds the five
   libraries on their own systems, lets each write down a real recording, then commits them and their sha256 to the branch.
3. Open the pull request (or push the next commit): the same workflow then hears again with the committed files.

A machine that has the ear keeps the model files it downloaded. Where the new manifest wants another sha256 for one of them, that
machine stops using the ear until its owner presses Install again (the card says there is a newer version) and the other ears
hear in the meantime. So move the models only when they are worth a new download.
