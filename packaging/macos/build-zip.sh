#!/usr/bin/env bash
# ============================================================
# JAVIS OS - build dist/JavisOS-macOS.zip: the JAVIS OS.app of build-dmg.sh, zipped with its
# Unix permissions. Runs on Linux as well as on a Mac (no hdiutil), so a release needs no Mac.
# macOS opens the .zip by itself, and get-javis.sh unpacks it with ditto.
#
#   bash packaging/macos/build-zip.sh
#   python tools/image/publish_download.py dist/JavisOS-macOS.zip desktop/JavisOS-macOS.zip
# ============================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST="${ROOT}/dist"
NO_DMG=1 bash "${ROOT}/packaging/macos/build-dmg.sh"
cd "${DIST}/dmg-stage"
# Fixed dates: the same app gives the same .zip, so a rebuild changes nothing for nobody.
find "JAVIS OS.app" -exec touch -h -t 200001010000 {} +
rm -f "${DIST}/JavisOS-macOS.zip"
zip -q -r -X -y "${DIST}/JavisOS-macOS.zip" "JAVIS OS.app"
cd "${DIST}"
rm -rf "${DIST}/dmg-stage"
echo "Built ${DIST}/JavisOS-macOS.zip"
