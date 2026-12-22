#!/bin/sh
# Collects what the installers ship from this checkout into a tarball: the browsers (built with
# `bazel build -c opt //gui //browse`), the page engine and the fonts.
#     packaging/payload.sh OUT.tar.gz
set -eu
out=$(realpath -m "$1")
root=$(cd "$(dirname "$0")/.." && pwd)
stage=$(mktemp -d)
mkdir -p "$stage/usr/local/bin" "$stage/usr/local/share/hognose/fonts"
cp "$root/bazel-bin/gui/gui" "$root/bazel-bin/browse/browse" "$stage/usr/local/bin/"
cp "$root/jsdom/engine/engine.wasm" "$stage/usr/local/share/hognose/"
cp "$root"/third_party/dejavu/*.ttf "$root/third_party/dejavu/LICENSE" "$stage/usr/local/share/hognose/fonts/"
cp "$root"/third_party/freefont/*.ttf "$stage/usr/local/share/hognose/fonts/"
cp "$root/third_party/freefont/LICENSE" "$stage/usr/local/share/hognose/fonts/LICENSE.freefont"
chmod 755 "$stage"/usr/local/bin/*
git -C "$root" rev-parse HEAD > "$stage/usr/local/share/hognose/commit"
tar -C "$stage" --owner=0 --group=0 -czf "$out" usr
rm -rf "$stage"
echo "$out"
