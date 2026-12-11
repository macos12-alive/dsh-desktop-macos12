#!/bin/bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
UPSTREAM_DIR="$ROOT/upstream"
OUT_DIR="$ROOT/dist"
URL=${DSH_DESKTOP_URL:-https://download.deepseek.com/desktop/dsh-latest-macos-x64.dmg}
DMG="$UPSTREAM_DIR/dsh-latest-macos-x64.dmg"
mkdir -p "$UPSTREAM_DIR" "$OUT_DIR"
[ -f "$DMG" ] || curl -fL --retry 3 --retry-delay 2 "$URL" -o "$DMG"
MNT=$(mktemp -d "${TMPDIR:-/tmp}/dsh-dmg.XXXXXX")
trap 'hdiutil detach "$MNT" -force >/dev/null 2>&1 || true; rm -rf "$MNT"' EXIT
hdiutil attach -nobrowse -readonly -mountpoint "$MNT" "$DMG" >/dev/null
APP=$(find "$MNT" -maxdepth 2 -name '*.app' -type d -print -quit)
[ -n "$APP" ] || { echo 'no .app in DMG' >&2; exit 2; }
VERSION=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$APP/Contents/Info.plist")
MIN=$(/usr/libexec/PlistBuddy -c 'Print :LSMinimumSystemVersion' "$APP/Contents/Info.plist")
SHA=$(shasum -a 256 "$DMG" | awk '{print $1}')
ASSET="$OUT_DIR/DSH-${VERSION}-mac-x64.dmg"
cp "$DMG" "$ASSET"
TAG="dsh-v${VERSION}-x64"
printf 'VERSION=%s\nTAG=%s\nASSET=%s\nMIN_MACOS=%s\nSHA256=%s\n' "$VERSION" "$TAG" "$ASSET" "$MIN" "$SHA" > "$OUT_DIR/release.env"
echo "desktop version=$VERSION minOS=$MIN sha256=$SHA"
echo "artifact $ASSET"
echo "release tag $TAG"
