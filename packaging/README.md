# Installers for macOS and Windows

Rattle compiles only for x86-64 Linux, so Hognose can't be a native Mac or Windows program. The
installers carry a small Linux and run the graphical browser (`gui`) in it. The app's own window
shows the browser and passes it the keyboard, mouse and clipboard over VNC on a private
connection with a random password.

| | macOS | Windows |
|---|---|---|
| Download ([Releases](https://github.com/gersh/hognose/releases/latest)) | `Hognose-VERSION-macos.dmg` (one universal app) | `Hognose-VERSION-windows-x64-setup.exe` |
| Needs | macOS 13 or later | Windows 10 2004 or later, or Windows 11, on x64, with WSL |
| The Linux runs in | a VM made with Apple's Virtualization framework | WSL 2 (WSL 1 also works) |
| x86-64 code on Apple silicon | Rosetta, or QEMU's emulator if Rosetta can't (see below) | — |
| The app | Swift and AppKit, [`macos/`](macos) | C# and WinForms on .NET Framework 4.8, [`windows/`](windows) |
| Cookies are kept in | `~/Library/Application Support/Hognose` (shared into the VM) | the WSL distribution `Hognose` |
| Logs | `~/Library/Logs/Hognose/console.log` | `%LOCALAPPDATA%\Hognose\hognose.log` |

The browser needs an x86-64-v3 processor (AVX2, BMI1, BMI2, LZCNT): Rattle's compiler targets
nothing older, and its proofs assume one. Intel's processors have had these since Haswell (2013)
and AMD's since Zen. On Apple silicon, the VM checks at boot whether Rosetta can run such code.
Recent versions of Rosetta are reported to handle AVX2 and older ones don't. This hasn't been
checked on a Mac yet. If Rosetta can't, the VM falls back to QEMU's user-mode emulator, which it
carries. That works, but slowly. Windows on Arm isn't supported, because WSL there runs Arm Linux.

## What is and isn't proved

None of this directory is proved. Proofs cover the browser's own code, and its
[Assumptions](../README.md#assumptions) still apply. These parts sit outside the proofs, as the
VNC viewer and the operating system did before:

- **The Linux:** the kernel (Linux 6.18, the version Rattle's proofs assume, built from
  [`linux/kernel.config`](linux/kernel.config)), and Alpine's userland. The browsers are static; TLS is compiled in, and proved.
- **Startup:** [`linux/init.c`](linux/init.c) (the VM's first process),
  [`linux/probe.c`](linux/probe.c), and the shell scripts in [`linux/root`](linux/root).
- **The translators:** Rosetta or QEMU, on Apple silicon.
- **The apps:** the macOS and Windows apps, including their VNC clients.

The apps talk to `gui` only through the RFB protocol, which the [`vnc`](../vnc) crate parses
with proofs. A wrong or hostile client can't make `gui` crash or read out of bounds.

## How it works

**macOS.** The app boots the kernel and an initramfs from its Resources: 1 GiB of memory, NAT
networking, a virtio console, and two shared folders, one for cookies and one for Rosetta. `init`
mounts the usual filesystems. It sets the clock from the kernel command line and registers a
translator for x86-64 programs. Then it runs `hognose-boot`, which gets an address by DHCP and
starts `gui`. When `gui` listens, `hognose-boot` prints
`HOGNOSE-READY ADDRESS:5900` on the console. The app connects to that address, which only the
Mac can reach, with the password it put on the kernel command line. Closing the window stops the
VM. Startup takes a few seconds.

**Windows.** On first run, the app imports `hognose-rootfs.tar.gz` as the WSL distribution
`Hognose`. It runs `hognose-run` there, listening on 127.0.0.1, which WSL forwards to Windows,
and it passes the password through `WSLENV`. When an update brings a new image, the app imports
it again and keeps the cookies. Closing the window terminates the distribution. The installer
needs no administrator rights. If WSL is off, it offers to turn it on, which needs them and a
restart. Uninstalling removes the distribution.

## Building

CI builds everything except the browser itself ([`.github/workflows/installers.yml`](../.github/workflows/installers.yml)).
Building the browser takes Rattle: hours and 32 GB of memory. So after changing the browser, build
it and push the result to the branch `installer-payload`:

```bash
bazel build -c opt //gui //browse //jspage && packaging/upload-payload.sh
```

That also writes the commit and the SHA-256 of what it pushed to [`payload.pin`](payload.pin).
Commit that file: CI takes the payload it names and no other. Do this before tagging a release, or
the release carries the browser of the last payload, not the tag's. Nothing checks that.

Then run the workflow from the Actions tab, or push a tag `vX.Y.Z` to get a draft release with both
installers. A run from the Actions tab skips the release job; its installers are the run's
artifacts. Add the version to [CHANGELOG.md](../CHANGELOG.md) before tagging. The workflow's jobs:

- **runtime** (Linux) builds the kernels for x86-64 and arm64, `init`, the probe and the images.
  It boots each image in QEMU with [`test/boot_test.py`](test/boot_test.py) and drives `gui` over
  VNC: a page loads over the VM's network, its script runs, and a typed address loads. The x86-64
  run also loads an https page and checks its background, which the browser's error page doesn't have. The arm64 run has no Rosetta, so it tests the fallback to QEMU.
- **macos** builds the universal app and the DMG with [`macos/build-app.sh`](macos/build-app.sh),
  and checks that the VM's configuration is valid. Hosted Macs can't run VMs.
- **windows** builds the app and the Inno Setup installer. It then runs the app's selftest under
  WSL 1, the only WSL hosted runners have: import, start, connect, and check that an https page
  draws, by its background too.

To build only the pieces on Linux: [`linux/build-kernel.sh`](linux/build-kernel.sh),
[`linux/build-rootfs.sh`](linux/build-rootfs.sh) (as root) and [`payload.sh`](payload.sh). Each
script's header says what it takes. The Windows app builds with any .NET SDK
(`dotnet build packaging/windows/Hognose.csproj`). Its VNC client has a test that runs against
`gui` on Linux (signing in, drawing, typing, scrolling, pasting, and resizing the frame):

```bash
dotnet run --project packaging/windows/test -- bazel-bin/gui/gui third_party/dejavu
```

The Windows app's window can be resized and maximized: the browser is asked for the new size
(RFB SetDesktopSize) and lays the page out for it. The macOS app's window is still a fixed size.

## Signing

The installers aren't signed yet. On macOS, the first launch is refused. Open the app with
Control-click and **Open**, or use **Open Anyway** in System Settings › Privacy & Security, or run
`xattr -dr com.apple.quarantine /Applications/Hognose.app`. On Windows, SmartScreen warns. Choose
**More info** › **Run anyway**.

When there are certificates, set `SIGN_IDENTITY` to a Developer ID Application identity for
`build-app.sh`. It then signs with the hardened runtime, which notarization needs. Add
`notarytool submit` and `stapler staple` after it. On Windows, sign `Hognose.exe` and the
installer with `signtool`, or use Inno Setup's `SignTool` directive.

## Tested so far

- **CI, every job passing:**
  - The boot test passes on x86-64 under KVM (ready in 1 s) and loads an https page. It also
    passes on arm64 with the QEMU fallback, ready in 55 s under full emulation.
  - The macOS app builds as a universal binary, signs ad hoc, passes `--check` and makes the DMG
    (28 MB). Hosted Macs can't run VMs, so `--check` builds the VM's configuration there without
    validating it.
  - The Windows app and installer (10 MB) build. The app's selftest under WSL 1 imports the Linux,
    starts `gui`, and draws https://example.com/.
- **On Linux:** the Windows app's VNC client passes its 8 checks against `gui`.
- **Not yet:** the macOS app running a VM on a Mac (with Rosetta), WSL 2, and either installer on a
  person's machine.
