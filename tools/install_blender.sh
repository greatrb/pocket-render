#!/usr/bin/env bash
set -euo pipefail

VERSION="4.5.18"
SHA256="1109ac2261ee8d1074283ddefc6f150a7590e1d6c73ac00144ce64cc81ffad"
CACHE_ROOT="$HOME/.cache/pocket-render"
DEST="$CACHE_ROOT/blender-$VERSION-linux-x64"

if [ -x "$DEST/blender" ]; then
  echo "Using cached Blender $VERSION at $DEST"
  "$DEST/blender" --version | head -n 1
  exit 0
fi

mkdir -p "$CACHE_ROOT"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

URL="https://download.blender.org/release/Blender4.5/blender-$VERSION-linux-x64.tar.xz"
echo "Downloading $URL"
curl -fL --retry 3 --retry-delay 2 -o "$TMP/blender.tar.xz" "$URL"
echo "$SHA256  $TMP/blender.tar.xz" | sha256sum -c -

rm -rf "$DEST"
tar -xJf "$TMP/blender.tar.xz" -C "$CACHE_ROOT"
test -x "$DEST/blender"
"$DEST/blender" --version | head -n 1
