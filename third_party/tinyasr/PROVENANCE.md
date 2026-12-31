# tinyasr in Javis

The engine of the offline ear (`server/tiny_ear.py`): speech to text on the machine Javis runs on.

- Source: https://github.com/dkaraush/tinyasr, commit in `manifest.json` (`commit`).
- Licence: Apache License 2.0, code and model files (`LICENSE` here is the upstream file). The project was under GPL-3.0 until
  2026-12-29, so never pin a commit older than c2e03f26442ab2e4b9e14c3919a85eede2f86d84.
- The models were trained mostly on YODAS v3 (ESPnet, CC BY 3.0). Voice activity detection is Silero VAD (MIT).

## What is here

- `manifest.json`: the pinned commit, the sha256 of every file Javis downloads from it (models, voice detector, language
  detector), which model hears which language, and the sha256 of each native library (unpacked).
- `native/<system>-<processor>.<ext>.gz`: tinyasr's C API as one shared library per system, nothing added or changed.
- `build/`: the crate those libraries are built from. `upstream/` (not in git) is the pinned source.

The models are not in this repository: about 40 MB per language group, downloaded when the owner presses Install.

## Moving to a newer tinyasr

1. Set `commit` and `base_url` in `manifest.json`, and the sha256 values of the model files at that commit (`gz_sha256` of the
   `.gz`, `sha256` of the unpacked file).
2. Open a pull request. The workflow `tinyasr native` builds the five libraries on their own systems and lets each write
   down a real recording. Its last step stays red until step 3 is done.
3. Copy the artifacts of that run into `native/` and their sha256 (unpacked, printed by the Build step) into `manifest.json`.
