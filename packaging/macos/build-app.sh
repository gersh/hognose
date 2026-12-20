#!/bin/sh
# Builds Hognose.app (universal) and its DMG, on macOS with Xcode's command-line tools:
#     packaging/macos/build-app.sh RUNTIME_DIR VERSION OUT_DIR
# RUNTIME_DIR holds Image-arm64, initramfs-arm64.cpio.gz, bzImage-x86_64 and
# initramfs-x86_64.cpio.gz (the CI's runtime job makes them). The app is signed ad hoc, unless
# SIGN_IDENTITY names a Developer ID certificate in the keychain, which also turns on the
# hardened runtime that notarization needs.
set -eu
runtime=$(cd "$1" && pwd)
version=$2
mkdir -p "$3"
out=$(cd "$3" && pwd)
here=$(cd "$(dirname "$0")" && pwd)

swift build -c release --arch arm64 --arch x86_64 --package-path "$here"
bin=$(swift build -c release --arch arm64 --arch x86_64 --package-path "$here" --show-bin-path)/Hognose
lipo -info "$bin"

app=$out/Hognose.app
rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cp "$bin" "$app/Contents/MacOS/Hognose"
sed "s/@VERSION@/$version/g" "$here/Info.plist" > "$app/Contents/Info.plist"
for f in Image-arm64 initramfs-arm64.cpio.gz bzImage-x86_64 initramfs-x86_64.cpio.gz; do
    cp "$runtime/$f" "$app/Contents/Resources/"
done
cp "$here/../../LICENSE" "$app/Contents/Resources/LICENSE.txt"

# The icon, from the 1024-pixel PNG.
set_dir=$(mktemp -d)/Hognose.iconset
mkdir -p "$set_dir"
for s in 16 32 128 256 512; do
    sips -z $s $s "$here/../icon/icon.png" --out "$set_dir/icon_${s}x${s}.png" > /dev/null
    sips -z $((s * 2)) $((s * 2)) "$here/../icon/icon.png" --out "$set_dir/icon_${s}x${s}@2x.png" > /dev/null
done
iconutil -c icns "$set_dir" -o "$app/Contents/Resources/Hognose.icns"

identity=${SIGN_IDENTITY:--}
if [ "$identity" = - ]; then
    codesign --force --sign - --entitlements "$here/Hognose.entitlements" "$app"
else
    codesign --force --sign "$identity" --options runtime --timestamp --entitlements "$here/Hognose.entitlements" "$app"
fi
codesign --verify --verbose "$app"
"$app/Contents/MacOS/Hognose" --check

stage=$(mktemp -d)
cp -R "$app" "$stage/"
ln -s /Applications "$stage/Applications"
dmg=$out/Hognose-$version-macos.dmg
rm -f "$dmg"
hdiutil create -volname Hognose -srcfolder "$stage" -ov -format UDZO "$dmg"
echo "$dmg"
