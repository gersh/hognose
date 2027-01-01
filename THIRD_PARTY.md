# What Hognose takes from others

Every outside thing that Hognose ships, builds with or tests with: where it comes from, its licence,
how it is pinned, what was read of it, what it can reach, and what nobody here has read. The rule is in
[AGENTS.md](AGENTS.md#the-rules): audit a third party's package before it is trusted. **Much of what
is listed here doesn't meet that rule yet**, and the lists below say which.

Last gone through on 1 January 2027. When you add, move or drop something, change its entry here in the same
pull request.

Three words are used strictly:

- **Read**: a person or an agent read the source, as far as the entry says.
- **Compared**: the copy used here is the one its publisher offers, by hash or byte for byte. That
  shows where it comes from. It says nothing about whether it is safe.
- **Pinned**: another version can't come in without a commit here.

Nothing malicious was found in what was read. That is not the same as "nothing is there".

## What matters most

1. **The installers' browser is a prebuilt binary that nobody has checked against its source.**
   `gui` and `browse` are built on a developer's machine and pushed to the branch `installer-payload`.
   CI now takes only the commit and SHA-256 in `packaging/payload.pin`, but no one has
   rebuilt them to compare.
2. **That payload is out of date, and https doesn't work in installers built from it now.** It is from
   21 December 2026 (commit `71269f60`, v0.2.0), when https went through a helper script that the
   start scripts no longer run. Started the way `hognose-run` starts it today, its `gui` shows "Can't open
   this page: https needs the helper" for `https://example.com/`. The released v0.2.0 was built from the same
   commit as its payload, so this mismatch isn't in it. **Push a new payload before tagging a
   release.**
3. **The installers' https tests pass on that error page.** `packaging/test/boot_test.py` only waits
   for one pixel to stop being blue, and the Windows selftest for three colours.
4. **The script engine is C that hasn't been read.** QuickJS-ng and its C library run inside the WebAssembly box,
   in every page with scripts on.
5. **The installers' kernel lacks 71 stable releases of fixes,** and their Alpine release is out of support.
6. **Licence texts are missing from what is shipped** (see [Licences](#licences-still-to-put-right)).

## In the browser

Everything here runs or is read on the user's machine.

### Code

| What | Origin and licence | Pin | Read | Can reach |
|---|---|---|---|---|
| **Rattle's standard library** and compiler | github.com/anthropics/rattle, Apache-2.0. Anthropic's own, so outside the audit rule | commit `3237c1496bb7566637d2bacf51c67d8c984d4e56` | Not audited here. What the proofs take on trust is in the README's [Assumptions](README.md#assumptions) | everything |
| `cli`, `third_party/zlib` | copied from Rattle's `examples/zlib` and `third_party/adler2` at that commit. Apache-2.0; `checksum` also 0BSD and MIT | in git | Compared file by file. Only build files and licence files differ, and zlib's `zip` crate, where compression was taken out; that change was read | PNG, gzip and deflate data from any site. Proved as it builds |
| **QuickJS-ng** (in `jsdom/engine/engine.wasm`; also `jsrun/engine/qjs.wasm`, a test tool) | github.com/quickjs-ng/quickjs at `39a6f2e4de51be053328c2b54faf710b7f49ca79`, an unreleased commit after v0.18.0. MIT (`jsrun/engine/LICENSE`) | the `.wasm` files by git; hashes below | **Not read**: about 66,000 lines in `quickjs.c` alone. A search of its main files found no calls that open files, sockets or processes | all of a page with scripts on, typed passwords included, and the requests the page's policy allows. Files and the machine only through a fault in `wasm`, `wasi`, `jsdom` or the translator |
| **wasi-libc** and LLVM's wasm32 builtins (linked into both) | github.com/WebAssembly/wasi-libc at `bd443061336374f44a27e6330ebd07ef2cce2df1` (Apache-2.0 with LLVM exception, MIT; parts from musl, cloudlibc, dlmalloc); llvm-project `llvmorg-18.1.3` (Apache-2.0 with LLVM exception) | hashes below | **Not read.** The libraries weren't rebuilt from those checkouts either | as the engine |
| The DOM prelude and `engine.c` (in `engine.wasm`) | Hognose's own, Apache-2.0 | in git | `engine.c` and `build.sh` read in full. The prelude wasn't read through for this audit | as the engine |

`engine.wasm` asks its host for 18 functions: `dom.call` and 17 of WASI's.

**`engine.wasm` can be rebuilt byte for byte.** `jsdom/engine/build.sh`, run on a copy without
network, with Ubuntu's clang 18.1.3 and the files below, gave the committed file exactly. So its
bytecode is that of `dom.js` and the files it includes. `build.sh` doesn't check what it is given
yet, and `wasm-ld` puts the output's name in the file, so the name has to stay `engine.wasm`.

| File | SHA-256 |
|---|---|
| `jsdom/engine/engine.wasm` | `06f3ae5af612e75db602bcbf30489b9a0a63e7a152d24730ef25fe7cfe5cd844` |
| `jsrun/engine/qjs.wasm` | `07d64f0750c335a14d7df26a13a7b5bb0c9866d833f05d133455d913f085803a` |
| QuickJS-ng's `build-wasi/libqjs.a` | `8c00266d99a808a82af62b0bf3399637043f4c19068a18d8a492f96bc8dd8b71` |
| wasi-libc's `libc.a` | `305ad247f64c0b80fe56f658ccc5b756725de7fb6bf9709c33552fb588f7f168` |
| `libclang_rt.builtins-wasm32.a` | `59d7d6d26e32e0934b664375f297bfc42b2e7df667087f166819c7cf2e78d566` |

`qjs.wasm` is the file the local checkout had built; it wasn't rebuilt. Upstream has since fixed bugs
that may matter here (memory in greedy regular expressions, `a317482`; a reference count in
`JS_NewObjectFrom`, `f09fae9`; `DOMException` with several contexts, `43a38d1`). Only those commits'
titles were read.

**The engine file isn't checked when it is loaded.** Without `--engine` or `HOGNOSE_ENGINE`, `gui` opens
`jsdom/engine/engine.wasm` under the current folder. In a folder someone else prepared, that is
their engine: boxed, but it sees the pages.

### Fonts

Data, read at run time by the proved `font` crate. Nobody looked at the glyphs or the hinting programs.

| What | Origin and licence | Pin | Compared |
|---|---|---|---|
| DejaVu, 6 files | Ubuntu's fonts-dejavu-core and -mono 2.37-8. Bitstream Vera licence, changes in the public domain | in git; hashes in [its README](third_party/dejavu/README.md) | the same as in Ubuntu's packages. **Not** the same as DejaVu's own 2.37 release: a distribution's build |
| FreeSans, FreeSerif | Ubuntu's fonts-freefont-ttf 20211204+svn4273-2. GPL 3 or later with the font exception | in git; hashes in [its README](third_party/freefont/README.md) | the same as in Ubuntu's package |
| WenQuanYi Zen Hei, Loma, Unifont, Noto Color Emoji | Ubuntu's fonts-wqy-zenhei, fonts-tlwg-loma-otf, fonts-unifont (GPL 2 with font exceptions), fonts-noto-color-emoji (OFL 1.1) | **No.** The Docker image takes Ubuntu's current ones, signed. `payload.sh` takes those installed, and leaves out the missing ones without a word | not compared |

### Data compiled in

Each table is written by a script in `tools/`, which was read. Each was made again from its
source and came out the same, except where the table says otherwise.

| What | Origin and licence | Pin | What was found |
|---|---|---|---|
| **Root certificates** (`x509/src/roots_data.rt`) | Mozilla's NSS, hg.mozilla.org/projects/nss, `lib/ckfw/builtins/certdata.txt` and the built-in limits in `lib/certdb/genname.c`. MPL 2.0 | changeset `019b24a872d10bb0cb7b0a7fd38b1b76b31390fc` (16 December 2026); `certdata.txt` is `7feb7e5999cbe4a2d528ecfcc851f4e21f39ed86ea3f93bc1b0c149093944b3a`, `genname.c` is `1fd0bff1c9cfd59a3ebadbcf5bd60fa5555e29ba68a0190eda0bcf401b80e75d` | The 112 roots are exactly those that it trusts for websites. Mozilla's limits on five of them are kept; see below. Goes out of date when Mozilla changes its list |
| Public Suffix List (`cookie/src/psl_data.rt`) | github.com/publicsuffix/list at `12c041cdee5e`. MPL 2.0 | commit | Goes out of date: today's list differs in 30 rules. A wrong rule could let sites share cookies |
| IDNA tables (`web/src/idna_data.rt`) | the `idna` package 3.22 (BSD-3-Clause), from Unicode 18.0.0, and Python's `unicodedata`, Unicode 15.1.0 (Unicode License v3) | version; the archive read was the wheel, `31a31af1332d71003834bba75d6ace36b5c68932a27e803d745d3fb0e78988e4` | **Two Unicode versions.** Names are mapped with 18.0 and checked with 15.1, so the rules for marks, direction and normalisation miss newer characters. 130 of those are marks |
| Named characters (`tokenizer/src/entities.rt`) | html.spec.whatwg.org/entities.json, CC BY 4.0 | URL only | the same as from today's file |
| Encodings (`web/src/encoding_labels.rt`, `single_byte.rt`) | npm's text-encoding 0.7.0 (Unlicense or Apache-2.0) and whatwg-encoding 3.1.1 (MIT), both no longer maintained | versions, in `tools/gen_encodings.py` | The tables match the Encoding Standard's own. One label is missing, `replacement`, which guards against attacks through old encodings |
| Brotli's dictionary and tables (`brotli/src/dict.rt`, `tables.rt`) | github.com/google/brotli, `c/common`, tag v1.1.0. MIT (`brotli/LICENSE.brotli`) | the dictionary by SHA-256, the rest no | the same |
| Arabic forms, emoji (`boxes/src/arabic_data.rt`, `emoji.rt`) | Unicode 15.1.0 and 17.0.0. Unicode License v3 | versions | the same. `emoji.rt` has no script; it matches Unicode's file |
| HTML's names (`html/src/tags.rt`) | typed in from the HTML Standard, CC BY 4.0 | no | made again from its script; the names weren't compared with the standard |
| Broken-image icon, video buttons (`boxes/src/broken.rt`, `media.rt`) | Chromium, BSD-style licence | no version named | not compared |

What Mozilla does about roots, and Hognose:

- **It removed NetLock Arany (Class Gold) Főtanúsítvány** from NSS on 16 December 2026 (its bug 2101640).
  Hognose doesn't have it any more. On 1 January 2027 the copy of NSS in Firefox's own main branch still
  had it, and so did certifi 2026.11.20, the newest, where Hognose's list came from before.
- **It refuses certificates issued after a date under four roots:** Izenpe.com (15 April 2026), Autoridad de
  Certificacion Firmaprofesional CIF A62634068 (6 August 2026), DigiCert Trusted Root G4 (14 September 2026)
  and emSign Root CA - G1 (16 November 2026). So does Hognose.
- **It accepts TUBITAK Kamu SM SSL Kok Sertifikasi - Surum 1 only for names under `.tr`.** So does Hognose.
- These limits are in the specification of a valid chain, and the path check is proved to keep them
  ([x509/README.md](x509/README.md#where-the-limits-come-from), which also has the small differences from
  Firefox). `tools/gen_roots.py` refuses a newer list whose limits aren't those.
- **Not done:** Mozilla's revocation lists (OneCRL, CRLite) and Certificate Transparency.

The installers' payload is older than this: its browser doesn't have these limits.

`css/src/supports_names.rt`, `css/src/ua.rt` and `shaping/src/deva.rt` say they follow Chromium, the HTML
Standard and HarfBuzz. Whether any text was copied wasn't checked.

## In the installers and the Docker image

| What | Origin and licence | Pin | Read or compared | Can reach |
|---|---|---|---|---|
| **Payload**: `gui`, `browse`, engine, fonts | Hognose's own, on the branch `installer-payload` | commit and SHA-256, `packaging/payload.pin` | The engine and the DejaVu fonts are those of the commit it names. **The two programs weren't rebuilt** | the whole browser, as root in the VM or WSL |
| **Linux 6.18** | github.com/torvalds/linux, tag v6.18. GPL 2 with the syscall note | commit `7d0a66e4bb9081d75c82ec4957c50034cb0ea449`, checked after the clone | **Not read**, and the tag's signature wasn't checked. Our configuration was read. kernel.org has 6.18.71 | the macOS app's VM, and all its network traffic |
| **Alpine's minirootfs 3.21.10** | dl-cdn.alpinelinux.org. GPL 2 (busybox, apk-tools), MIT, Apache-2.0, MPL 2.0, Zlib | SHA-256 | Its signature was checked. **Programs not read.** Alpine 3.21's support ended on 1 November 2026. It also carries apk and OpenSSL, which nothing here uses | the userland of both apps, as root |
| **QEMU's user-mode emulator for arm64** | Ubuntu's qemu-user-static 1:8.2.2+ds-0ubuntu1.20, ports.ubuntu.com. GPL 2 and others | URL and SHA-256 | **Not read.** Compared with Ubuntu's index, whose signature wasn't checked | the macOS app runs the whole browser through it where Rosetta can't |
| glibc, in `init` and the probe, linked statically | Ubuntu's libc6-dev and its arm64 cross package. LGPL 2.1 or later | no; signed by Ubuntu | not read | the VM's first process |
| Ubuntu 24.04 (Docker) | Docker Hub. Many licences | digest `sha256:541f4bc6...`; the packages added to it aren't pinned, but signed | not read | the container |
| Rosetta, macOS's and Windows' own frameworks, WSL | Apple, Microsoft | the user's system | not read | the apps |

The macOS app has no third-party Swift packages, and the Windows app has none that is shipped. On Windows, WSL's
`[interop]` is left on, so programs in the distribution can start Windows programs. A browser
that was taken over might get out that way. That is how WSL is documented, and it wasn't tried here.
The installers aren't signed, and a release has no list of checksums.

## What it is built with

These run on the machine that builds, so a bad one could change what ships. A bad one on the machine that
checks the proofs could also fake the verdict.

| What | Origin and licence | Pin | Read or compared |
|---|---|---|---|
| Bazelisk 1.27.0 | github.com/bazelbuild/bazelisk, Apache-2.0 | version and SHA-256 (README, Dockerfile) | compared; not read |
| Bazel 9.3.1 | Google, Apache-2.0 | `.bazelversion`; in Docker also SHA-256 | compared; not read |
| Bazel modules (rules_rust, rules_cc, rules_shell, bazel_skylib, platforms and what they need) | bcr.bazel.build, mostly Apache-2.0; they come with Rattle | `MODULE.bazel.lock`, by hash. Nothing makes a build fail when the lock changes | all 198 hashes compared with the registry; not read |
| rustup 1.29.4 | rust-lang.org, MIT or Apache-2.0 | version and SHA-256 in Docker; the README leaves the choice to you | compared; not read. The Rust it fetches is the one Rattle names |
| GitHub's actions: checkout v4.4.0, cache v4.3.0, upload-artifact v4.6.2, download-artifact v4.3.0 | github.com/actions, MIT | commit | **Partly read**: most of the source of the last three. What runs is a bundled script of 1 to 5 MB each, which wasn't read. In the release job, download-artifact runs with a token that can write |
| Inno Setup 6.7.1 | jrsoftware.org, its own free licence | The runner's copy is used as it is. Where there is none, the author's release by SHA-256 | **Not read.** It writes the Windows installer |
| .NET reference assemblies 1.0.3 | Microsoft, NuGet | `packaging/windows/packages.lock.json`, by hash | the build file was read; signatures not checked |
| GitHub's runners, their .NET SDK, Xcode, PowerShell | GitHub, Microsoft, Apple | `ubuntu-24.04`, `windows-2022`, `macos-26`; the images change weekly | not read |
| gcc, flex, bison and others; clang 18.1.3 for the engine | Ubuntu | no; signed by Ubuntu | not read |

`checks.yml`, which judges pull requests, uses no action and installs nothing.

## Tests and tools only

None of this ships. But the Python packages, Playwright and Cargo's build scripts run as the user who runs the
tests, often on the machine that builds the payload.

| What | Origin and licence | Pin | Read or compared |
|---|---|---|---|
| **Python packages**: brotli, cffi, cryptography, cssselect, fonttools, freetype-py, lxml, mpmath, numpy, pillow, pycparser, python-xlib, six, sympy, uharfbuzz, wasmtime | PyPI. Permissive, but python-xlib is LGPL 2.1 or later and freetype-py names no licence in its metadata | version and SHA-256: [tests/requirements.txt](tests/requirements.txt), and [packaging/test/requirements.txt](packaging/test/requirements.txt) for CI | **Not read**: about 220,000 lines and compiled libraries. Compared with PyPI, and some with their source repositories. Some were searched for processes, sockets and `eval`, and nothing out of place was seen. Pillow 13.0.0, the newest, has an open advisory (CVE-2026-137940: a division in `ImageMath` can crash it), and nothing here uses `ImageMath`. In CI, cryptography and pillow still run in the job that makes the shipped images |
| vncdotool | PyPI, MIT; optional, for one case | no (2.0.0 was compared) | not read |
| Playwright 1.63.0 and its Chromium | npm, Apache-2.0; Chromium from Google, BSD-style and others | **No**: the scripts take what is installed | not read. Another Chromium can give other box and pixel scores |
| jQuery 4.1.0, Preact 10.29.8, htm 3.1.1 | npm. MIT, MIT, Apache-2.0 | version and SHA-512, `tests/run_page_tests.py` | not read; run only in Hognose's box |
| wasm-tools 1.264.0 | crates.io, Bytecode Alliance, Apache-2.0 or MIT | version, in `tests/run_wasm_diff.py` | not read |
| html5ever 0.40.1 (`bench/html5ever-tok`) | crates.io, Servo, MIT or Apache-2.0 | `Cargo.lock` | not read |
| `tests/sites/top100.tar.xz` | copies of the pages of about 100 companies, © each of them | in git | not read. **It republishes others' pages without a licence** |
| Wycheproof's vectors (`tests/wycheproof`) | github.com/C2SP/wycheproof, Apache-2.0 | in git; the commit isn't noted | not compared |
| Cut-down DejaVu, FreeFont and Inter (`tests/boxes/fonts`) | as above; Inter is OFL 1.1 | in git | not compared |

Test suites, fetched by hand. None was read. WPT and test262 are scripts, and run in Hognose's box; test262's
and QuickJS's own tests also run in a native QuickJS. The commits are those of the checkouts on the
machine where this was written; where a results file names a commit, that one counts.

| Suite | Commit |
|---|---|
| github.com/html5lib/html5lib-tests | `c5495c539ca8a79c3c5107f5f14010bcff9a35d5` |
| github.com/web-platform-tests/wpt | `60e751bd0d2ccc2098c130a9da9ad525079f0758` |
| github.com/tc39/test262 | `e4fbf57745c6aae3d1f12f181ecef78b1665d812` |
| github.com/abarth/http-state | `155e45c6168e6de2eb727193010fd12e3c789185` |
| github.com/image-rs/image-png | `6f79aaacd121e63c31290917a93052df807c29ac` |
| github.com/libjpeg-turbo/libjpeg-turbo | `a09e1684e478f24a7d37b2413e4e4367b0157541` |
| github.com/pnggroup/libpng | `cd08bc1a156bbea2a981977936c7405d985a06f6` |
| github.com/python-pillow/Pillow | `417f06ad2cbc2cdfa3abd9ef13f858de70ad3c6d` |
| WebAssembly/spec, C2SP/x509-limbo, the Public Suffix List's tests | not noted here |

## Licences still to put right

This is a reading by people who aren't lawyers.

- **The installers and the Docker image ship GPL programs and fonts without their source, or an offer of it:**
  the kernel, busybox, apk-tools, QEMU, FreeFont, and the GPL 2 fonts where they are added.
- **Notices that should go with what is shipped and don't:** QuickJS-ng, wasi-libc (with musl's and
  cloudlibc's), Brotli, zlib's `NOTICE`, `idna`, Unicode, Chromium, and where to get the MPL data's source.
- **Texts that aren't in the repository at all:** wasi-libc's, musl's and cloudlibc's, Chromium's, Unicode's,
  `idna`'s, and the OFL for Inter.
- **The top sites' snapshots** have no licence to be republished.

## Still to do

In this order:

1. Build and push a new payload, and make the two https tests fail on an error page. Then refuse a
   release whose payload isn't the tag's.
2. Have a second person rebuild `gui` and `browse` and compare them with the payload.
3. Move to Linux 6.18.71 or later, and to a supported Alpine.
4. Make the IDNA tables from one version of Unicode.
5. Ship the licence texts, and the sources of the GPL parts.
6. Move to a QuickJS-ng with the fixes above, and make `build.sh` check what it is given.
7. Run the boot tests in a job of their own, away from the one that makes the images.
8. Decide, for each thing not read, whether to read it, drop it, or accept its publisher with a pin,
   and write the decision here.
