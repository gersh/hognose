#!/bin/sh
# Builds the VM's kernel for ARCH (x86_64 or arm64) from a Linux source tree:
#     build-kernel.sh LINUX_SRC ARCH OUT_FILE
# x86_64 gives a bzImage; arm64 an uncompressed Image, which Apple's Virtualization framework needs.
set -eu
src=$1 arch=$2 out=$3
here=$(cd "$(dirname "$0")" && pwd)
build=$(mktemp -d)
cross=
[ "$arch" = arm64 ] && [ "$(uname -m)" != aarch64 ] && cross=aarch64-linux-gnu-
make -s -C "$src" O="$build" ARCH="$arch" CROSS_COMPILE="$cross" allnoconfig
"$src/scripts/kconfig/merge_config.sh" -m -O "$build" "$build/.config" "$here/kernel.config" > /dev/null
make -s -C "$src" O="$build" ARCH="$arch" CROSS_COMPILE="$cross" olddefconfig
# Every option asked for must have stuck (a missing dependency drops one quietly).
missing=0
for o in $(grep -E '^CONFIG_[A-Z0-9_]+=y' "$here/kernel.config" | cut -d= -f1); do
    case "$arch:$o" in
        arm64:CONFIG_HYPERVISOR_GUEST|arm64:CONFIG_PARAVIRT|arm64:CONFIG_KVM_GUEST|arm64:CONFIG_X86_X2APIC|arm64:CONFIG_ACPI) continue ;;
        arm64:CONFIG_RTC_DRV_CMOS|arm64:CONFIG_EARLY_PRINTK|x86_64:CONFIG_SERIAL_AMBA_PL011*|x86_64:CONFIG_RTC_DRV_PL031|x86_64:CONFIG_PCI_HOST_GENERIC) continue ;;
    esac
    grep -q "^$o=y" "$build/.config" || { echo "build-kernel: $o did not stick for $arch" >&2; missing=1; }
done
[ $missing = 0 ]
make -s -C "$src" O="$build" ARCH="$arch" CROSS_COMPILE="$cross" -j"$(nproc)"
if [ "$arch" = arm64 ]; then cp "$build/arch/arm64/boot/Image" "$out"; else cp "$build/arch/x86/boot/bzImage" "$out"; fi
rm -rf "$build"
