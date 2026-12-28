#!/bin/sh
# Collects what the installers ship from this checkout into a tarball: the browsers (built with
# `bazel build -c opt //gui //browse //jspage`), the page engine, saved after its prelude, and
# the fonts.
#     packaging/payload.sh OUT.tar.gz
set -eu
out=$(realpath -m "$1")
root=$(cd "$(dirname "$0")/.." && pwd)
stage=$(mktemp -d)
mkdir -p "$stage/usr/local/bin" "$stage/usr/local/share/hognose/fonts"
cp "$root/bazel-bin/gui/gui" "$root/bazel-bin/browse/browse" "$stage/usr/local/bin/"
cp "$root/jsdom/engine/engine.wasm" "$stage/usr/local/share/hognose/"
"$root/bazel-bin/jspage/jspage" --snapshot "$stage/usr/local/share/hognose/engine.wasm"
cp "$root"/third_party/dejavu/*.ttf "$root/third_party/dejavu/LICENSE" "$stage/usr/local/share/hognose/fonts/"
cp "$root"/third_party/freefont/*.ttf "$stage/usr/local/share/hognose/fonts/"
cp "$root/third_party/freefont/LICENSE" "$stage/usr/local/share/hognose/fonts/LICENSE.freefont"
# WenQuanYi Zen Hei (CJK) where it is installed (Debian and Ubuntu: fonts-wqy-zenhei).
wqy=/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc
if [ -f "$wqy" ]; then
  cp "$wqy" "$stage/usr/local/share/hognose/fonts/"
  cp /usr/share/doc/fonts-wqy-zenhei/copyright "$stage/usr/local/share/hognose/fonts/LICENSE.wqy-zenhei"
fi
# Loma (Thai; fonts-tlwg-loma-otf), Unifont (fonts-unifont) and Noto Color Emoji
# (fonts-noto-color-emoji) where they are installed.
for f in opentype/tlwg/Loma.otf:fonts-tlwg-loma-otf opentype/unifont/unifont.otf:fonts-unifont \
    truetype/noto/NotoColorEmoji.ttf:fonts-noto-color-emoji; do
  path=/usr/share/fonts/${f%%:*}
  package=${f##*:}
  if [ -f "$path" ]; then
    cp "$path" "$stage/usr/local/share/hognose/fonts/"
    cp "/usr/share/doc/$package/copyright" "$stage/usr/local/share/hognose/fonts/LICENSE.$package"
  fi
done
chmod 755 "$stage"/usr/local/bin/*
git -C "$root" rev-parse HEAD > "$stage/usr/local/share/hognose/commit"
tar -C "$stage" --owner=0 --group=0 -czf "$out" usr
rm -rf "$stage"
echo "$out"
