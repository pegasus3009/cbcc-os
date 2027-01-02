#!/bin/bash
# Inspect the packaged application, including its resource seal, after DMG creation.
set -euo pipefail
shopt -s nullglob
images=(src-tauri/target/universal-apple-darwin/release/bundle/dmg/*.dmg)
[[ ${#images[@]} == 1 ]] || { echo "Expected one universal DMG" >&2; exit 1; }
mount=$(mktemp -d)
hdiutil attach -readonly -nobrowse -mountpoint "$mount" "${images[0]}"
trap 'hdiutil detach "$mount"' EXIT
app="$mount/CBCC OS.app"
name=$(plutil -extract CFBundleExecutable raw -o - "$app/Contents/Info.plist")
binary="$app/Contents/MacOS/$name"
test -x "$binary"
lipo -archs "$binary"
lipo "$binary" -verify_arch x86_64 arm64
codesign --verify --deep --strict --all-architectures --verbose=2 "$app"
if [[ "${MAC_SIGNED:-false}" == true ]]; then
  xcrun stapler validate "$app"
  spctl --assess --type execute --verbose=2 "$app"
fi
