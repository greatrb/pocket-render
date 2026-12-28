#!/usr/bin/env bash
set -euo pipefail

VERSION="4.5.18"
SHA256="1109ac2261edee8d1074283ddefc6f150a7590e1d6c73ac00144ce64cc81ffad"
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

URLS=(
  "https://mirrors.ocf.berkeley.edu/blender/release/Blender4.5/blender-$VERSION-linux-x64.tar.xz"
  "https://ftp.halifax.rwth-aachen.de/blender/release/Blender4.5/blender-$VERSION-linux-x64.tar.xz"
  "https://ftp.nluug.nl/pub/graphics/blender/release/Blender4.5/blender-$VERSION-linux-x64.tar.xz"
)

downloaded=0
for url in "${URLS[@]}"; do
  echo "Downloading $url"
  if curl -fL --retry 2 --retry-delay 2 --connect-timeout 20 --max-time 300 \
    --speed-limit 100000 --speed-time 30 -o "$TMP/blender.tar.xz" "$url"; then
    if echo "$SHA256  $TMP/blender.tar.xz" | sha256sum -c -; then
      downloaded=1
      break
    fi
  fi
  rm -f "$TMP/blender.tar.xz"
done

if [ "$downloaded" -ne 1 ]; then
  echo "Could not download a verified Blender $VERSION archive from any mirror." >&2
  exit 1
fi

rm -rf "$DEST"
tar -xJf "$TMP/blender.tar.xz" -C "$CACHE_ROOT"
test -x "$DEST/blender"
"$DEST/blender" --version | head -n 1
