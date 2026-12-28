#!/bin/sh
# Builds engine.wasm for wasm32-wasip1: QuickJS-ng with the DOM prelude (dom.js, with
# fetch.js, history.js, input.js and storage.js put in).
#
#     jsdom/engine/build.sh QUICKJS SYSROOT RESOURCE_DIR
#
# QUICKJS is a QuickJS-ng checkout with build-wasi/libqjs.a (cross-compiled as JS_PLAN.md's W0
# describes) and build-native/qjsc (an ordinary build); SYSROOT is a wasi-libc sysroot and
# RESOURCE_DIR clang's resource directory with the wasm32 builtins. Clang 18 or later.
#
# Both are built with bulk memory (`-mbulk-memory`), so that memcpy and memset are one
# `memory.copy` or `memory.fill`, which the interpreter runs natively, not a loop of
# interpreted loads and stores. libqjs.a, from the QuickJS-ng checkout:
#
#     cmake -G Ninja -S . -B build-wasi -DCMAKE_TOOLCHAIN_FILE=WASI_TOOLCHAIN \
#       -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS="-resource-dir=RESOURCE_DIR -mbulk-memory"
#     ninja -C build-wasi qjs
#
# where WASI_TOOLCHAIN names clang, wasm32-wasip1 and the sysroot.
set -e
here=$(cd "$(dirname "$0")" && pwd)
q=$1; sysroot=$2; res=$3
out=$(mktemp -d)
# dom.js with the files it includes (a line `// @include NAME.js`) put in place.
awk -v dir="$here" '/^ *\/\/ @include [a-z]+\.js$/ { f = dir "/" $3; while ((getline l < f) > 0) print l; close(f); next } { print }' \
  "$here/dom.js" > "$out/dom.js"
(cd "$out" && "$q/build-native/qjsc" -C -s -N qjsc_dom -n dom.js -o "$out/dom.c" dom.js)
clang --target=wasm32-wasip1 --sysroot="$sysroot" -resource-dir="$res" -O2 -mbulk-memory \
  -D_WASI_EMULATED_PROCESS_CLOCKS -D_WASI_EMULATED_SIGNAL -I"$q" \
  "$here/engine.c" "$out/dom.c" "$q/build-wasi/libqjs.a" \
  -Wl,-z,stack-size=2097152 -lwasi-emulated-process-clocks -lwasi-emulated-signal -lm \
  -o "$here/engine.wasm"
rm -rf "$out"
ls -l "$here/engine.wasm"
