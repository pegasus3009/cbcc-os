#!/bin/bash
# ============================================================
# CBCC OS - one-line install for macOS, no "cannot be opened" block
#
#   curl -fsSL https://git.javisos.com/javis-os/raw/packaging/macos/get-javis.sh | bash
#
# Downloads the same JavisOS-macOS.zip the website links to, copies JAVIS OS.app into
# Applications, then runs its first-time install right here in this Terminal window.
# A .zip since 0.686.2: it is built on any machine (packaging/macos/build-zip.sh), where a .dmg
# needed a Mac.
# Why no Gatekeeper prompt: macOS only checks files a browser saved (they carry a quarantine
# flag), and the app is not signed with an Apple Developer ID yet. A file curl downloads
# carries no such flag.
# ============================================================
set -euo pipefail

<<<<<<< ours
URL="https://github.com/pegasus3009/cbcc-os/releases/download/desktop/JavisOS-macOS.dmg"
=======
URL="https://git.javisos.com/dl/desktop/JavisOS-macOS.zip"
>>>>>>> theirs
[ "$(uname -s)" = "Darwin" ] || { echo "This installer is for macOS. On Linux run ./install.sh from the repo."; exit 1; }

TMP="$(mktemp -d)"
cleanup() { rm -rf "${TMP}"; }
trap cleanup EXIT

echo ""
<<<<<<< ours
echo "  CBCC OS: dang tai bo cai... (downloading)"
curl -fL --progress-bar -o "${TMP}/JavisOS-macOS.dmg" "${URL}"
MNT="$(hdiutil attach -nobrowse -readonly "${TMP}/JavisOS-macOS.dmg" | awk -F'\t' '/\/Volumes\//{print $NF}')"
[ -d "${MNT}/JAVIS OS.app" ] || { echo "The disk image has no JAVIS OS.app"; exit 1; }
=======
echo "  JAVIS OS: dang tai bo cai... (downloading)"
curl -fL --progress-bar -o "${TMP}/JavisOS-macOS.zip" "${URL}"
# ditto keeps each file's permissions, so the app's launcher stays executable.
ditto -x -k "${TMP}/JavisOS-macOS.zip" "${TMP}/app"
[ -d "${TMP}/app/JAVIS OS.app" ] || { echo "The download has no JAVIS OS.app"; exit 1; }
>>>>>>> theirs

# /Applications when it is writable (an admin account), else ~/Applications.
DEST="/Applications"
[ -w "${DEST}" ] || { DEST="${HOME}/Applications"; mkdir -p "${DEST}"; }
# Replace only the app bundle; the brain lives in ~/JavisOS and is never touched here.
rm -rf "${DEST}/JAVIS OS.app"
cp -R "${TMP}/app/JAVIS OS.app" "${DEST}/"
xattr -dr com.apple.quarantine "${DEST}/JAVIS OS.app" 2>/dev/null || true
echo "  Da chep CBCC OS vao ${DEST} (copied to ${DEST})"

APP="${DEST}/JAVIS OS.app"
if [ -d "${HOME}/JavisOS/.git" ] && [ -x "${HOME}/JavisOS/.venv/bin/python" ]; then
  echo "  Civi da cai san, dang mo... (already installed, opening)"
  open "${APP}"
  exit 0
fi
# First install in THIS window. stdin is the curl pipe, so give the installer the keyboard
# back: install.sh asks for the Civi admin account and may ask for the Mac password.
bash "${APP}/Contents/Resources/bootstrap.sh" < /dev/tty
