#!/bin/sh
# Builds the Linux the installers carry, from an Alpine minirootfs (x86_64), the payload
# (packaging/payload.sh) and the files in packaging/linux/root:
#     build-rootfs.sh ALPINE.tar.gz PAYLOAD.tar.gz OUT_DIR
# It writes OUT_DIR/hognose-rootfs.tar.gz, the Windows app's WSL distribution, and, for each of
# INIT_X86_64 and INIT_ARM64 that is set (a static /init built from init.c), the macOS app's
# initramfs, OUT_DIR/initramfs-x86_64.cpio.gz or initramfs-arm64.cpio.gz. Both use the same
# x86_64 userland: on Apple silicon, Rosetta runs it. The initramfs also needs PROBE (probe.c,
# built static for x86_64), and the arm64 one QEMU_ARM64, a static qemu-x86_64 built for arm64,
# for a Mac whose Rosetta lacks AVX2.
#
# Nothing is installed into the tree: the browsers are static, with TLS compiled in. EXTRA=DIR
# copies DIR's files over the tree too, for tests.
set -eu
alpine=$(realpath "$1") payload=$(realpath "$2")
mkdir -p "$3"
out=$(realpath "$3")
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
tree=$work/tree
mkdir "$tree"
tar -C "$tree" -xzf "$alpine"
tar -C "$tree" -xzf "$payload"
cp -R "$here/root/." "$tree/"
chmod 755 "$tree/usr/local/bin/"*

[ -n "${EXTRA:-}" ] && cp -R "$EXTRA/." "$tree/"
echo hognose > "$tree/etc/hostname"
rm -rf "$tree/var/cache/apk/"*

tar -C "$tree" --numeric-owner --owner=0 --group=0 -czf "$out/hognose-rootfs.tar.gz" .
ls -l "$out/hognose-rootfs.tar.gz"

for arch in x86_64 arm64; do
    if [ "$arch" = x86_64 ]; then init=${INIT_X86_64:-}; else init=${INIT_ARM64:-}; fi
    [ -n "$init" ] || continue
    install -m 755 "$init" "$tree/init"
    install -D -m 755 "$PROBE" "$tree/usr/local/libexec/hognose-probe"
    [ "$arch" = arm64 ] && install -D -m 755 "$QEMU_ARM64" "$tree/usr/local/libexec/qemu-x86_64"
    (cd "$tree" && find . | LC_ALL=C sort | cpio --quiet -o -H newc -R 0:0) | gzip -9 > "$out/initramfs-$arch.cpio.gz"
    rm -f "$tree/init" "$tree/usr/local/libexec/qemu-x86_64"
    ls -l "$out/initramfs-$arch.cpio.gz"
done
