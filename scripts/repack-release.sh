#!/bin/bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
UPSTREAM_DIR="$ROOT/upstream"
OUT_DIR="$ROOT/dist"
DESKTOP_URL=${DSH_DESKTOP_URL:-https://download.deepseek.com/desktop/dsh-latest-macos-x64.dmg}
DMG="$UPSTREAM_DIR/dsh-latest-macos-x64.dmg"
E43_VERSION=${ELECTRON_VERSION:-43.9.1}
RUNTIME_DIR="${MACLATOR_REPACK_RUNTIME_DIR:-$HOME/.maclator/repack-runtimes}/${E43_VERSION}"
RUNTIME="$RUNTIME_DIR/Electron.app"
mkdir -p "$UPSTREAM_DIR" "$OUT_DIR" "$RUNTIME_DIR"
if [ ! -f "$DMG" ]; then
  echo "download $DESKTOP_URL"
  curl -fL --retry 3 --retry-delay 2 "$DESKTOP_URL" -o "$DMG"
fi
if [ ! -d "$RUNTIME" ]; then
  zip="$UPSTREAM_DIR/electron-v${E43_VERSION}-darwin-x64.zip"
  if [ ! -f "$zip" ]; then
    url="https://github.com/electron/electron/releases/download/v${E43_VERSION}/electron-v${E43_VERSION}-darwin-x64.zip"
    echo "download $url"
    curl -fL --retry 3 --retry-delay 2 "$url" -o "$zip"
  fi
  tmp="$UPSTREAM_DIR/.electron-${E43_VERSION}-x64"
  rm -rf "$tmp"; mkdir -p "$tmp"; ditto -x -k "$zip" "$tmp"
  found=$(find "$tmp" -maxdepth 2 -name 'Electron.app' -type d -print -quit)
  [ -n "$found" ] || { echo "Electron.app not found in $zip" >&2; exit 2; }
  rm -rf "$RUNTIME"; mv "$found" "$RUNTIME"
fi
"$ROOT/scripts/repack/repack-dsh-macos12.sh" --source "$DMG" --runtime "$RUNTIME" --out "$OUT_DIR/DeepSeek Harness.app" --stage all --signing ad-hoc --target-macos 12
"$ROOT/scripts/repack/verify.sh" "$OUT_DIR/DeepSeek Harness.app" --target 12
VERSION=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$OUT_DIR/DeepSeek Harness.app/Contents/Info.plist")
TAG="dsh-v${VERSION}-macos12"
ASSET="$OUT_DIR/DSH-${VERSION}-macos12-x64.zip"
rm -f "$ASSET"
ditto -c -k --sequesterRsrc --keepParent "$OUT_DIR/DeepSeek Harness.app" "$ASSET"
printf 'VERSION=%s\nTAG=%s\nASSET=%s\n' "$VERSION" "$TAG" "$ASSET" > "$OUT_DIR/release.env"
echo "built $OUT_DIR/DeepSeek Harness.app"
echo "artifact $ASSET"
echo "release tag $TAG"
