# hognose: a verified web browser in Rattle

I'm building a web browser in [Rattle](https://github.com/anthropics/rattle), Anthropic's formally
verified, Rust-like language. The goal is a fully featured browser, with JavaScript and images,
where every part that reads untrusted bytes comes with a machine-checked proof that it can't
crash.

It is two browsers today, sharing one engine:

- **`gui`, a graphical browser.** It lays pages out in pixels with real fonts, draws images and
  form controls, runs the page's JavaScript, and takes clicks, typing and scrolling. On macOS and
  Windows it comes as an app: [download the installers](https://github.com/gersh/hognose/releases/latest).
  On Linux its window is any VNC viewer. See [The graphical browser](#the-graphical-browser).
- **`browse`, a text browser** for the terminal, like lynx, which came first.

The engine parses real pages with proved-safe code: HTML, CSS, layout, URLs (with international
domain names), HTTP, character decoding, cookies, images and fonts. The proofs rule out
out-of-bounds access, overflow and panics on every input, and for most crates they also prove
that every loop ends. JavaScript runs in QuickJS, compiled to WebAssembly and then translated to
Rattle code that is proved to stay within its own memory, with a WebAssembly interpreter, proved
safe too, for the rest. So a bug in the engine stays in its sandbox.

It isn't a full browser yet: large sites don't all look right, and the window
is basic. [ROADMAP.md](ROADMAP.md) says what is verified and what isn't, what is missing, and the
plan to get there.

There's a lot left to build, and **I need help: pull requests are welcome**. See
[What's next](#whats-next) and [Contributing](#contributing).

The code so far was written by Claude, Anthropic's AI model, working as a coding agent: I set the
goals and the ground rules, and reviewed each phase. [WRITEUP.md](WRITEUP.md) is its account of
learning Rattle, which came out after its training.

Here it is on Hacker News:

```
 1.     Expanding our safeguards on AI research[11] (anthropic.com[12])
        239 points by surprisetalk[13] 3 hours ago[14] | 191 comments[15]
 2.     Anna's Archive Torrent Swarm Triage[16] (project-elyx.github.io[17])
        983 points by rendx[18] 11 hours ago[19] | 291 comments[20]
-- Hacker News -- 8% -- ? help >
```

## Why a verified browser

When Anthropic released Rattle on 17 December 2026, a formally verified language you could
actually write programs in, my first thought was: what's the program that most needs this? A
web browser. It spends its whole life reading untrusted input from strangers, in some of the most
complicated formats there are. Browsers are where memory-safety bugs turn into exploits, and
they're held together by fuzzing, sandboxes and patches.

So I wanted to see how far proofs could go instead. I started with the first thing a browser does
to a page, tokenizing the HTML, and kept going. Each part that touches network bytes is a crate
whose build fails unless the proofs check.

## What works

| Part | Crate | Proved | Tested |
|---|---|---|---|
| HTML tokenizer (WHATWG §13.2.5) | `tokenizer` | total | html5lib-tests: 7,042/7,046 runs on tokens |
| HTML tree construction (§13.2.6), with quirks mode, adoption agency, foster parenting, templates, SVG/MathML | `html` | total | html5lib-tests tree construction: 1,777/1,784 |
| CSS: syntax, selectors (every combinator and attribute operator, structural pseudo-classes, `:is`/`:where`/`:not`, `:lang`, `:scope`, `*|` and `|` namespaces), cascade, `<style>`, `<link rel=stylesheet>`, `style=""`, media types | `css` | total | 1,861/1,861 selector cases against cssselect; 31 cascade cases |
| Layout for a terminal: blocks, inline wrapping, lists, tables (`colspan`, `rowspan`, CSS tables, captions), `white-space`, `display`, alignment, numbered links, `#fragment` anchors | `layout` | total | 37 render cases; property tests on 2,000 random documents |
| URLs (WHATWG URL Standard) with IDNA (UTS #46, NFC, bidi, Punycode) | `web` | total | WPT: 987/987 URL cases, 2,782/2,782 IDNA cases |
| HTTP/1.1 responses (chunked, redirects), encodings (BOM, `charset`, `<meta>` prescan; all 227 labels; UTF-8, UTF-16 and the 27 single-byte decoders) | `web` | total | 12,000 fuzzed responses against a Python model; 1,159/1,159 encoding checks against Chromium |
| Networking: `http:`, `file:`, and `https:` over TLS 1.3 in Rattle (`net::https` moves bytes; records, the handshake and every check are `tls`'s), with kept connections | `net` | never panics | 48 loopback cases |
| An HTTP cache (RFC 9111): freshness, `ETag` and `Last-Modified` revalidation, kept between runs with `--cache FILE` | `cache`, `net` | total; a stored response is reused unasked only for its own URL while fresh, and a 304 only refreshes the URL's entry; a cache file, whatever it holds, loads within the cache's bounds | 19 sessions against a logging server; 4 cases across runs with a cache file, damaged ones too |
| Content codings: `gzip` (RFC 1952: header fields, CRC-32, length) and `deflate` (zlib or raw) over the verified inflate | `gzip` | total; the decoding is the spec's, and the CRC-32 is the polynomial's | 52 cases and 2,000 fuzzed bodies against Python's zlib |
| Brotli decompression (RFC 7932), for `Content-Encoding: br` and WOFF2: prefix codes, context maps, block switches, the static dictionary and its transforms | `brotli` | total; what it decodes is tested, not proved | 1,067 cases and 2,000 fuzzed streams against the reference decoder |
| Cryptography for HTTPS ([TLS_PLAN.md](TLS_PLAN.md)): SHA-256, SHA-384, SHA-512, HMAC-SHA-256, HKDF, ChaCha20, Poly1305, ChaCha20-Poly1305, AES-128, AES-128-GCM, X25519, big-number arithmetic modulo n and RSASSA-PKCS1-v1_5, RSASSA-PSS and ECDSA (P-256, P-384) verification | `crypto` | total, and equal to specs written from FIPS 180-4, RFC 2104, RFC 5869, RFC 8439, FIPS 197, SP 800-38D, RFC 7748, RFC 8017 and FIPS 186-5; the AEADs' `open` gives a message only when its tag is right; `bignum::pow` gives x^e mod n; a signature `rsa::pkcs1_verify` or `rsa::pss_verify` accepts verifies by RFC 8017, and one `ecdsa::p256_verify` or `p384_verify` accepts by FIPS 186-5 | 445/445 digests of each hash agree with `hashlib`; 306/306 HMACs (RFC 4231) and 203/203 HKDF outputs (RFC 5869) with Python; ChaCha20 295/295, Poly1305 401/401 and AES-128 301/301 with the standards' vectors and `cryptography`; 1,005/1,005 seal and open checks for each AEAD, every changed message refused; Wycheproof 316/316 (ChaCha20-Poly1305), 67/67 (AES-GCM) and 518/518 (X25519); X25519 823/823 with RFC 7748, Wycheproof and `cryptography`, and RFC 7748's 1,000 iterations; 100,003/100,003 field products; x^e mod n 214/214 with Python's `pow`; RSA PKCS #1 554/554 (Wycheproof 518 and `cryptography`'s keys); RSA-PSS 799/799 (Wycheproof 763 and `cryptography`'s keys); ECDSA 622/622 (Wycheproof 542 and `cryptography`'s keys) |
| X.509 for HTTPS ([TLS_PLAN.md](TLS_PLAN.md)): DER, certificates and their extensions, host names, signatures, path validation up to Mozilla's roots | `x509` | total, and a path that `chain::check` or `chain::validate` accepts is valid by `specs/Valid.antt`, written from RFC 5280, RFC 6125 and the Baseline Requirements: the leaf names the host, every signature verifies by the proved `crypto`, validity periods, CA, path length, key usage and key sizes hold, and so do the limits that Mozilla puts on five of its roots (a last date of issue for four, names under `.tr` for one) | all 112 Mozilla roots and 82 generated certificates agree with `cryptography` field by field; host names 315/315 (RFC 6125); 93/93 generated chains, 38 of them around Mozilla's limits; x509-limbo: 4,845/5,316 agree, no case it expects to fail accepted beyond 35 lint-level rules left out on purpose, 404 of the 436 refused for nameConstraints; 2,000 mutated certificates, no crash |
| TLS 1.3 client ([tls/README.md](tls/README.md)): key schedule, records, CertificateVerify, the handshake | `tls` | total, and the protocol theorem: `handshake::accept` gives keys only if the server's chain is `Valid` for the host up to a root, the path's leaf signed the transcript, the server's Finished is right and the shared secret isn't zero, and the keys are RFC 8446's for that transcript; a `Session` holds only such keys, and every record it opens is authenticated under them | 24/24 cases against `openssl s_server` (both suites, P-256, P-384, RSA-PSS, chains, a 300 KB file, and 14 servers or proxies that must be refused) |
| The pager: paging, links, history, find, `#fragments` | `ui`, `browse` | total / never panics | 32 scripted sessions and a pseudo-terminal check |
| WebAssembly 2.0 decoder, validator and interpreter (no SIMD), the sandbox for JavaScript | `wasm` | total; the interpreter always returns within its fuel | spec tests: 3,438/3,438 binary modules, 25,241/25,241 run checks; 83,500 fuzz cases agree with wasm-tools, 7,483 random modules run the same as on wasmtime |
| WASI calls over an in-memory world, so QuickJS-ng runs on the interpreter (`jsrun`) | `wasi` | total | QuickJS-ng's tests: agrees with wasmtime on 112/113; test262 slice: 26,255/26,267 tests give the native result |
| XML 1.0 with namespaces: elements, attributes, references, CDATA, comments, processing instructions, the declaration, doctypes (the internal subset skipped); a document that isn't well-formed gives a `parsererror` document (for `DOMParser` and frames) | `xml` | total | 3,216 documents (hand-made and random, some broken) give the same tree as Chromium's `DOMParser` |
| DOM bindings for page scripts: scripts run in document order, then the load events, and the page is laid out as they leave it (`browse --js`, `jspage`) | `jsdom` | total | WPT `dom/nodes`: 13,750/13,932 subtests; `dom/ranges`: 4,114/4,135 of the subtests that report; `dom/events`: 588/687; `shadow-dom`: 642/793; `fetch/api`: 1,026/1,514; `encoding`: 4,086/4,562; `FileAPI`: 359/415; `webmessaging`: 32/37; jQuery and Preact pages build the expected tree |
| The live page: timers as time passes, clicks, typing into fields, forms, `fetch` and `XMLHttpRequest` | `jsdom`, `browse` | total (the engine's steps) / never panics (the loop) | 20 scripted sessions against a loopback site |
| Cookies (RFC 6265bis): `Set-Cookie`, the `Cookie` header, `document.cookie`, the Public Suffix List, SameSite, prefixes, `--cookies FILE` | `cookie` | total; what is sent and stored is proved to keep the policy (domain, path, Secure, HttpOnly, SameSite, expiry) | WPT cookies: 751/752 (7 skipped); PSL tests 78/78; dates 70/70; 11 loopback cases, including a login |
| Content Security Policy (CSP 3): the page's headers and `<meta>` policies, checked before each script, style sheet, image and script request (and again at each redirect), and each inline script, `<style>`, event handler, `javascript:` URL and `eval` | `csp`, `loader`, `jsdom` | total; `allows` is proved against a spec written from CSP §6.6 and §6.7: a load is let in only if every policy's governing directive (the fallback of §6.8.3) has a source that matches the URL by scheme, host (`*.` too), port and path, or the policy has no such directive; `'none'` allows nothing, `'self'` only the page's scheme (or `https:` for an `http:` page), `*` only `http:`, `https:` and the page's scheme, and keyword sources no URL | a live session whose page has two policies: an inline style, a script without its nonce, an inserted script, another origin's script and response, a fetch redirected to another origin, an event handler, `eval`, function constructors and a string timer are all stopped, the rest runs; and the same policy holds in `--dump` |
| What a page may load: no `http:` parts on an `https:` page (W3C Mixed Content) but from this machine, and no local files from a web page, checked at every redirect | `cors` (`mixed`), `net` | total; `allowed` is proved to refuse a `file:` URL to a page that isn't one, and an `http:` part of an `https:` page from any host but `localhost` and `127.0.0.1` | an https page's three style sheets over loopback: the two blocked ones are never asked for |
| CORS for scripts' requests (Fetch §4.10): `Origin`, credentials modes, preflights, the response check | `cors`, `loader` | total; a script is given a response only if it is from the page's own origin or its `Access-Control-Allow-Origin` allows the page (not `*` with credentials, and with `Access-Control-Allow-Credentials: true` when credentials went) | a live session against two origins on loopback: 15 cases, including a preflight, credentials, a redirect to another origin, and a same-origin request redirected away (refused in `same-origin` mode, and without its cookies otherwise) |
| Scripts in their box: page scripts run only in QuickJS compiled to WebAssembly, on the proved interpreter and in Rattle code translated from that module (proved safe, see [Assumptions](#assumptions)), over an in-memory WASI world; each hop of a script's request (redirects too) goes through `csp::gate` | `jsdom`, `wasm`, `wasi`, `csp` (`gate`), `cookie`, `storage`, `net` | the crates a script's reach goes through are total, so they make no system call: a script acts only on its own `Page`. Proved: a hop goes out only if every policy of the page allows its URL for the request's kind, a `same-origin` request only to the page's own origin, and cookies only with `include`, or with `same-origin` to the page's own origin; `document.cookie` reads only cookies that keep the sending policy and stores only ones that keep the storage policy, for the document's own host and never as HTTP, and no call of a script changes whose cookies those are; a page is lent only its own origin's `localStorage` | `tests/run_box_checks.py`: the crates stay total, the translated ones too, no C or C++ is built, the engine imports nothing but `dom.call`, every script request carries its gate (8 planted breaks, all caught) |
| `<canvas>` 2D drawing: paths (lines, arcs, curves), fills and strokes (miter, bevel and round joins, dashes), transforms, text (`fillText`, `strokeText`, `measureText`) in the browser's fonts, linear, radial and conic gradients, images (`new Image()`, `<img>` load events and sizes) drawn with `drawImage` and patterns, clipping, shadows, compositing operators and blend modes, `getImageData` and `putImageData`, `toDataURL` and `toBlob` (PNG), shown in the window | `jsdom` (`canvas.rt`, `composite.rt`, `images.rt`, `sample.rt`, `shadow.rt`), `font`, `image` | total; a page never has more than 64 canvases (none bigger than 2²² pixels) or 256 images; a text layout's answer is bounded; a tainted canvas never gives its pixels or its PNG to scripts (that another origin's image taints it is tested, not proved) | a page test that reads pixels back; text, gradients, images, clips, strokes, shadows and compositing against Chromium, 73 drawings each ≥ 99% of pixels, 8 `measureText`s; taint across two origins in a live session; a GUI session |
| `localStorage` (HTML's Web Storage), kept between pages and runs with `--storage FILE`: a page gets only its own origin's items, within a 5 MB quota | `storage` | total; each origin's area is proved to stay within its quota | WPT `webstorage`: 1,259/1,297 subtests; a page test (what a page sees, the quota, the file it leaves); a live test across runs and origins |
| Images: PNG (every type and depth, Adam7, `tRNS`), GIF (the first frame), JPEG (baseline, progressive, lossless; decoded as libjpeg-turbo does), WebP (lossy, lossless, alpha) | `image`, `webp` | total; every image returned is `width × height` RGBA under a pixel limit; inflate is Rattle's zlib, proved against RFC 1950/1951 | pixel for pixel against Pillow: PNG 335/335, GIF 37/37 (1 known difference), JPEG 62/62 (1 arithmetic-coded file refused), WebP files of every kind Pillow writes; 30,000 fuzzed files |
| Images in the pager with `--ansi`: half-block cells in 24-bit color, sized from `width`/`height` | `layout`, `browse` | total (scaling and drawing) | 16 loopback cases read back cell by cell |
| Fonts: TrueType `cmap`, `hmtx`, `kern`, `glyf` (composites too), CFF outlines (a Type 2 charstring interpreter, CID-keyed fonts too), WOFF 1.0 and WOFF2 files (WOFF2's Brotli decoding tested, not proved), and anti-aliased glyphs drawn by FreeType's unhinted arithmetic, with a glyph cache (for the graphical browser) | `font` | total | against FreeType and fontTools on 111 TrueType fonts: 637,460 bitmaps byte for byte identical, metrics of 182,999 code points, 198,610 kerning pairs; on 47 CFF fonts: 353,580 bitmaps identical; WOFF2 copies of 40 fonts read as the originals; 32,000 fuzzed fonts |
| Shaping: Devanagari with the font's own `GSUB` and `GPOS` (OpenType's Indic model, `dev2` and the old `deva`: syllables, the reph, half and below-base forms, conjuncts, the pre-base matra), over a lookup engine for `GSUB` types 1–7 with lookup flags and mark filtering sets | `shaping` | total | glyph for glyph as HarfBuzz on 40 words and 1,500 random sequences in FreeSerif and FreeSans, each with `dev2` and with only `deva`; `tests/boxes/devanagari.html` every box and 100.0% of pixels as Chromium |
| Painting: a framebuffer with clipped, alpha-blended fills, anti-aliased rounded rectangles, linear gradients, blurred shadows, glyphs, coverage blurred by three box blurs (for text shadows; checked against Chromium on a hand page, not the numpy model), bilinear-scaled images and text (for the GUI) | `raster` | total; every write is inside the canvas | 400 random scripts against a numpy model, every pixel identical |
| CSS colors (Color 4 and 5) and `color-scheme`: every function and space, `color-mix()`, relative colors, `light-dark()`, system colors in both schemes | `css` | total | `run_color_tests.py`: 13,882 values, gradients and pages against Chromium, computed value and pixel, none unexplained; 36 differ for a reason it gives. Two larger runs of 40,682 left 5 and 8 unexplained, nearly all gradients of colors far outside sRGB |
| CSS box properties: colors, fonts, `line-height`, margins, borders, padding, sizes and limits, `box-sizing`, `vertical-align`, their shorthands and HTML's presentational attributes (for the GUI) | `visual` | total | through `boxes` |
| Layout in pixels: the box model, margin collapsing, inline formatting with the fonts' metrics, line breaking, `letter-spacing`, `word-spacing` and synthesized small capitals, `text-align`, `line-height`, `vertical-align`, inline-blocks and images, lists, tables, floats, flexbox, grid, `calc()`, custom properties, cascade layers and `@property`, logical properties, multiple columns, `aspect-ratio`, container queries and units, `filter: blur()`, `@supports`, positioning (`relative`, `absolute`, `fixed`), `z-index`, `overflow` clipping, translations, `object-fit`, `text-overflow` (with an ellipsis or a string, right to left too), `visibility`, form controls, borders and backgrounds with rounded corners, background images, linear, radial and conic gradients in layers (and through text), in any color space and with color hints, light and dark color schemes, box and text shadows, dashed, dotted and double borders (rounded too) and outlines, Chromium's broken-image icon and video controls, generated content (`::before`, `::after`), CSS counters and quotes, inside list markers and `<summary>` triangles, inline SVG shapes (styled by their own `<style>`, and by the page's `fill`, `stroke`, `stroke-width` and `stop-color`; gradient fills and strokes, clipping paths; text placed per character, `textLength` and `textPath`) and SVG files as images, frames (`<iframe>`) drawn as pictures of their documents, mask images over background colors, `data:` URLs, partial opacity, painted on the canvas; media queries on the viewport; hit testing | `boxes` | total | every element's box against Chromium within 1 px: 504 hand-written pages at two widths 1,008/1,008, random documents (two seeds of 300) 588/600 page layouts (42,181/42,836 elements); property tests on 2,100 random and extreme documents; screenshot goldens, 99.9% of pixels as Chromium paints them; `elementFromPoint` at 3,190,205 points, 99.3% agree |
| VNC: the server side of RFB 3.3–3.8, VNC Authentication, Raw, CopyRect and ZRLE in any true-colour format | `vnc` | total, whatever a client sends | 901 scripted and random sessions against a Python client written from RFC 6143 |
| One account for the memory the pages take together (780 MiB, so that the browser stays under 1 GB) | `budget` | total; the grants and what is left always add up to the total, and each holder's accounted bytes (responses, pictures, canvases, nodes and text, the engine's memory) are at most its grant; that the process stays under 1 GB is only measured | `tools/light.py`: 185 pages, forty tabs among them, all under 1 GB |
| The graphical browser: the bar (back, forward, reload, address), clicking, typing into fields, a select's options, scrolling, history, live scripts and timers, pages loading in the background with a stop, updates of what changed | `shell`, `loader`, `gui` | total (keys, editing, the bar, frame differences) / never panics (the loop) | 66 sessions over a socket against a loopback site, every incremental frame checked against a full one; vncdotool |
| Developer tools: view source (Ctrl+U, `view-source:`), and an inspector (F12) that highlights an element's boxes and shows its box model, computed values and matching rules; `tools/pagecheck.py`, which compares any page's layout with Chromium's and says where they part | `devtools`, `gui` | total | view source shows 801/801 documents exactly; the inspector agrees with Chromium's `getComputedStyle` and boxes on 432,752/432,762 values (the ten left are known, each with its reason; 13 more, which it shows only as `calc(...)`, aren't compared) |

"Total" means no panic, no undefined behaviour and termination on every input. "Never panics"
drops termination, for the code that waits on the network or the keyboard. Each crate's
proofs check when it builds: if a proof fails, Bazel doesn't produce the binary. Some bugs were
planted on purpose to check that the proofs bite: the prover refused each of the 380 when it
was added.
[BROWSER_PLAN.md](BROWSER_PLAN.md) has the design, what each phase proved, and the proof
boundary. Each crate's README has its details and limits.

What's not proved: spec conformance (that's what the tests are for), the loop in `net::https`
that moves bytes between the socket and the proved `tls::stream` (which frames the records, runs
the handshake and opens each record), Rattle's socket calls, which have no contract, and Rattle's own trusted base (see [Assumptions](#assumptions)). For cookies, the policy is proved but these parts
are only tested: the public suffix rule and IP hosts, the cookie file (read without the storage
checks, as the user's own), and which page a request comes from (decided in `browse`). The
suffix list's data is under MPL-2.0. [cookie/README.md](cookie/README.md) has the details. For scripts' reach, the gate and the cookie and storage rules are proved, but the code that hands a script's requests to `net` with their gate (`loader::script_fetch` and `image_fetch`, which can't be total as they wait on the network) and `net`'s asking the gate at each hop are checked by `tests/run_box_checks.py` and the live tests, not proved; and that `jsdom`'s `document.cookie` uses the context it is lent is seen in its one place, not stated as a contract.

## Try it

**On macOS or Windows, the installers are the easy way.** Download them from
[Releases](https://github.com/gersh/hognose/releases/latest) (v0.2.0; [CHANGELOG.md](CHANGELOG.md)
says what's in it). Each one is an app that runs the graphical browser in a small Linux of its
own: a VM on macOS 13 or later, WSL on Windows 10 and 11. They're new and not signed yet. [packaging/README.md](packaging/README.md) says how they work,
how to open an unsigned app, and how to build them.

**To build it, you need x86-64 Linux.** Rattle only targets x86-64 Linux, and its compiler needs AVX2. It
won't build on macOS directly. On a Mac, use [Docker](#docker) or an x86-64 Linux machine (a
cloud VM is fine).

Building Rattle's compiler (once) needs 32 GiB of memory, about 10 GB of disk, gcc, Bash 4.4 or
later, GNU coreutils, and network access. Afterwards 16 GiB is enough.

**1. Install Bazelisk as `bazel`.** Bazelisk fetches the Bazel version each repository pins (both
pin 9.3.1):

```bash
mkdir -p ~/bin
```

```bash
curl -L -o ~/bin/bazel https://github.com/bazelbuild/bazelisk/releases/download/v1.27.0/bazelisk-linux-amd64
```

```bash
echo "e1508323f347ad1465a887bc5d2bfb91cffc232d11e8e997b623227c6b32fb76  $HOME/bin/bazel" | sha256sum -c
```

```bash
chmod +x ~/bin/bazel
```

Then make sure `~/bin` is on your `PATH`.

**2. Install [rustup](https://rustup.rs).** Rattle's bootstrap uses it to build AnTT, Rattle's
proof checker.

**3. Clone Rattle at the commit this project uses, and build its compiler.** This takes four to six
hours on 12 cores; see
[Rattle's README](https://github.com/anthropics/rattle/blob/main/rattle/README.md#building-from-source).

```bash
git clone https://github.com/anthropics/rattle ~/rattle
```

```bash
git -C ~/rattle checkout 3237c1496bb7566637d2bacf51c67d8c984d4e56
```

```bash
cd ~/rattle/antt && rustup target add x86_64-unknown-linux-musl
```

```bash
cd ~/rattle/rattle && ./bootstrap.sh
```

**4. Clone hognose beside it**, so that `../rattle/rattle` from hognose is Rattle's Bazel module
(this project's `MODULE.bazel` points there):

```bash
git clone https://github.com/gersh/hognose ~/hognose
```

```bash
cd ~/hognose && bazel build //browse
```

The first build checks Rattle's standard library and then every proof in this project, so it
takes a while. Later builds recheck only what changed. If a proof fails, there's no binary.

If Bazel says `The repository's path is "../rattle/rattle" ... does not exist`, Rattle isn't
cloned beside hognose: check that `~/rattle/rattle` exists.

```bash
bazel-bin/browse/browse http://example.com/
```

On a terminal it's a pager:
- Enter shows the next screen, and a number follows that link;
- `u` goes back, `g URL` goes to a URL, and `/text` finds text;
- `?` shows the rest, and `q` quits.

When its output goes to a pipe, or with `--dump`, it prints the page and its links. `https:`
goes over TLS 1.3 in Rattle, checked against Mozilla's roots:

```bash
bazel-bin/browse/browse https://news.ycombinator.com/
```

Both browsers go through the proxy that `https_proxy`, `http_proxy` and `no_proxy` name, as
curl does (`net/README.md`). On a network whose proxy inspects TLS, the proxy's CA has to be
trusted too: set `HOGNOSE_EXTRA_ROOTS` to a PEM file of extra roots.

Scripts are off by default. With `--js` the browser runs a page's scripts in the sandboxed
engine (checked in at `jsdom/engine/engine.wasm`), and then lays out the page as they leave it.
You can also give the engine's path in `HOGNOSE_ENGINE`.

The page stays live while you read it. Links, buttons, fields and anything with a click listener
get numbers: type `3` to click number 3, `5 hello` to type "hello" into field 5, and `w 2000` to
wait two seconds. Timers keep running while the pager waits for you, and it redraws when they
change the page. Scripts can send requests back to the page's own site.

```bash
bazel-bin/browse/browse --js --engine jsdom/engine/engine.wasm file://$PWD/jsdom/tests/pages/todo.html
```

### The graphical browser

`gui` lays pages out in pixels and shows them over VNC, so any VNC viewer is its window:

```bash
cd ~/hognose && bazel build -c opt //gui
bazel-bin/gui/gui https://example.com/
```

Then connect a viewer to `localhost:5900` (on a Mac, Finder's Go, Connect to Server,
`vnc://localhost:5900`; Screen Sharing asks for a password, so start `gui` with
`HOGNOSE_VNC_PASSWORD` set). Click links and buttons, type into fields, scroll with the wheel or
the keys; the bar has back, forward, reload and the address. Scripts run unless you say
`--no-js`. On Linux, `gui --x11` opens a window of its own on the X server instead.
[gui/README.md](gui/README.md) has the keys and options.

![The graphical browser showing a page of form controls](docs/gui.png)

When a page looks wrong, F12 opens the inspector: point at an element to see its boxes
highlighted and its box model, computed values and matching rules; Ctrl+U shows the source.
From a shell, `tools/pagecheck.py` lays a page out with hognose and with Chromium (Playwright's)
and lists the elements whose boxes differ, the likely causes first, with what the inspector
says of them:

```bash
bazel build -c opt //boxdump
python3 tools/pagecheck.py https://example.com/ --width 1280 --png /tmp/check
```

Whether real sites display correctly is tested by `tests/run_site_tests.py`. It keeps a copy of
each site in `tests/sites.json` (fetched once into `tests/sites/cache/`, which isn't committed),
lays it out with hognose and with Chromium, and scores two things: the share of elements whose
boxes are within 2 px of Chromium's, and the share of 8×8 tiles whose colour matches Chromium's
screenshot. A site fails when a score drops below its baseline; `--update` raises the baselines
after a fix, `--show DIR` saves both pictures side by side, and `--gui` also loads each site in
the running `gui` and scores its window. The scores today, at 1280×800 unless noted:

| Site | Boxes | Tiles | What's missing |
|---|---|---|---|
| Hacker News | 99.0% | 100.0% | |
| Hacker News at 390×844 | 98.8% | 100.0% | |
| Google | 98.2% | 100.0% | |
| Tuck School (Dartmouth) | 100% | 99.9% | |
| SF Public Works | 98.9% | 98.4% | |
| Wikipedia, an article | 99.9% | 99.8% | Chromium's loading spinner over the video |
| Wikipedia, the main page | 98.8% | 99.6% | the sidebar's table of contents is taller; masked icons aren't drawn |
| WHATWG HTML standard | 99.9% | 99.9% | |
| PyPI, a project page | 98.6% | 99.9% | the sidebar's closed `<details>` (Chromium lays their content out unseen) |
| Node.js | 100.0% | 99.5% | the hero's glow is a box shadow, not a blurred picture; SVG gradients aren't drawn |
| Ubuntu | 98.0% | 99.4% | the navigation list width, open-source logo rows |
| RubyGems | 98.2% | 98.9% | |
| Packagist | 98.8% | 99.4% | |
| pub.dev | 98.3% | 100.0% | |
| hex.pm | 100.0% | 100.0% | |
| Hackage | 99.0% | 99.9% | |
| CPAN | 100.0% | 99.8% | |
| JSR | 99.2% | 98.3% | the logo's squares fly in (Chromium's screenshot catches them anywhere from mid-flight to settled, so this score moves between runs) |

The hundred sites most linked to (the first of Moz's Top 500 whose page can be had) are kept to
more: at least 95% of each one's boxes within 1 px of Chromium's, at least 97% of its first
screen's pixels, and its main action (its search box, menu, sign-in link, first story) and its
scrolling working in the running window as they do in Chromium. **[TOP100.md](TOP100.md) has
every site's scores.** What is compared is each page as served, without its scripts, as it was
when its snapshot was taken.

**To check the top 100**, build the browser and run the two tools; no request leaves the machine.
The pages come from `tests/sites/top100.tar.xz`, which the tools unpack by themselves. It takes
Playwright's Chromium, and about a quarter of an hour:

```bash
bazel build -c opt //gui //boxdump
python3 tools/top100_actions.py     # writes TOP100_ACTIONS.md and TOP100_ACTIONS.json
python3 tools/top100.py             # writes TOP100.md, with what the first found
```

`-k DOMAIN` checks one site, and `tools/top100_actions.py --teeth` breaks pages on purpose and
sees that each check then fails. How the sites use memory and the CPU is `tools/light.py`'s to say.

In the first table, a box score near 0 means an early box differs and moves
everything after it; the tile score says how much of the picture still matches.

### Docker

The [Dockerfile](Dockerfile) does all of the above in a container: Ubuntu 24.04, Bazelisk, rustup,
Rattle at 3237c1496 and its compiler, then `bazel build //browse`. It keeps only the browsers,
which are static, with TLS compiled in:

```bash
docker build --platform linux/amd64 -t hognose .
```

```bash
docker run --rm -it hognose https://news.ycombinator.com/
```

With `-it` you get the pager. Add `--dump` to print the page instead.

The build still compiles Rattle, so it needs what step 3 needs: **32 GiB of memory for the
container** and hours of time. In Docker Desktop, the memory limit is under Settings, Resources.

**On a Mac:**
- **Intel:** it runs natively.
- **Apple Silicon:** the image is x86-64, so Docker emulates it. Turn on "Use Rosetta for x86_64/amd64
  emulation" in Docker Desktop's settings; the other emulator (QEMU) is far slower. Rattle's
  compiler needs AVX2, and I haven't been able to test whether Rosetta provides it. If the build
  stops with an illegal-instruction error, that's why, and a Linux cloud VM is the way out.
  Expect it to take much longer than on a native machine.

For the graphical browser, publish its port and give it a password (macOS's Screen Sharing asks
for one), then connect to `vnc://localhost:5900` (on a Mac: Finder, Go, Connect to Server):

```bash
docker run --rm -p 127.0.0.1:5900:5900 -e HOGNOSE_VNC_PASSWORD=pick-one hognose gui https://example.com/
```

What has been tested, on x86-64 Linux:
- every step before `./bootstrap.sh`;
- the `bazel build //browse` step, with a compiler built outside the container;
- the image fetching an https page.

The full build (with a 32 GiB bootstrap) has not been run in a container yet, nor has the
`gui` command in one (`gui` itself is tested outside Docker, with two VNC clients).

## What's next

[ROADMAP.md](ROADMAP.md) has the plan, in phases ordered by what users notice most:

1. **Pages look right:** rotation, shaping for the other Indic scripts, playing video
   and audio, and frames' scripts and clicks (frames show their documents now).
2. **Pages load quickly:** drawing as content arrives, and resources in parallel. (Pages already
   load in the background, connections are kept open, responses come compressed, and a cache
   reuses them, kept in a file between runs with `--cache FILE`.)
3. **Faster JavaScript:** the engine runs as native code now, 2–4× slower than QuickJS built with a
   C compiler on five small benchmarks (it was 50–70× on the interpreter). Left: prove more of that code
   equal to its WebAssembly (see [Assumptions](#assumptions)).
4. **More of the web platform for scripts:** done for now (CORS, key events and focus, a lasting
   `localStorage`, the History API, and canvas with text, gradients, images and patterns).
5. **A real window:** native X11, resizing, zoom, find, selection, tabs, signed installers.
6. **Security:** the same-origin policy proved, constant-time crypto
   (TLS is now in Rattle, inside the proofs).
7. **Deeper verification:** layout invariants, memory bounds, conformance against spec models.

The phases already done are in [BROWSER_PLAN.md](BROWSER_PLAN.md) (the text browser),
[JS_PLAN.md](JS_PLAN.md) (JavaScript through WebAssembly) and [GUI_PLAN.md](GUI_PLAN.md) (the
graphical browser). Each is a good place to help.

## Contributing

Issues and pull requests are welcome, from bug reports on pages that render badly to new crates.
Rattle is new, so expect to learn it from its repository: start with its `skills/rattle/SKILL.md`.
[notes/RATTLE_NOTES.md](notes/RATTLE_NOTES.md) has what this project learned the hard way.
[AGENTS.md](AGENTS.md) is the guide for contributors and the coding agents they use: how to
build, where proofs go, which tests to run, and the rules below in more detail.

The ground rules that keep the claims above true:

- **Proofs stay honest.** Don't weaken a contract, or add an `assume`, `admit`, axiom or trusted
  function, to make a proof pass. If one is truly needed, say so in the pull request and list it
  under [Assumptions](#assumptions).
- **Crates stay total.** The parsers and decoders stay `#![total]`. Code that does I/O can be
  `#![never_panics]`.
- **Packages are audited.** What isn't Anthropic's own Rattle is read thoroughly, and pinned, before
  it is used here ([AGENTS.md](AGENTS.md) has the rule).
- **The build is the check.** `bazel build` of every target must succeed. Run the test scripts in
  `tests/` that cover what you changed; each crate's README says which. A bug fix should come
  with a test case.

## The tokenizer

This project started as a verified HTML5 tokenizer, the first milestone. What follows is its
original write-up, which still holds.

An HTML5 tokenizer written in [Rattle](https://github.com/anthropics/rattle), Anthropic's formally verified,
Rust-like language. It implements the WHATWG tokenizer state machine
([§13.2.5](https://html.spec.whatwg.org/multipage/parsing.html#tokenization)) and includes a small CLI,
`html5tok`, that reads HTML from stdin and prints the token stream.

**In one sentence:** an HTML5 tokenizer whose build is a machine-checked proof that it has no undefined
behaviour and never panics on any input, and that its tokenizing core always terminates. On the
html5lib-tests tokenizer suite it matches **100.0%** of the 7,042 runs it executes on tokens, and
**99.8%** on tokens and parse errors together.

Read [the verified claims](#what-is-verified) for exactly what that covers, and
[what isn't verified](#what-is-not-verified) for what it doesn't. Spec conformance is tested, not proved.

**Who wrote it:** Claude, Anthropic's AI model, working as a coding agent. The repository owner set the
goals and the ground rules: no axioms or trusted shortcuts, and report every assumption. They approved
each phase. Claude wrote the code, contracts, proofs, harness and documents, learning Rattle from its
repository, since Rattle was released on 17 December 2026, after Claude's training.
[WRITEUP.md](WRITEUP.md) is its account of what that was like.

### Quick start

You need Rattle's compiler, built from source as Rattle's README describes; its bootstrap took 4 h 20 min
on a 4-core VM. This project was built against Rattle commit `3237c1496` (the initial release). Clone
Rattle beside this repository at that commit, so that `../rattle/rattle` holds its Bazel module, then:

```bash
bazel build //tokenizer //html5tok
```

A successful build *is* the verdict: Bazel refuses to produce `html5tok` unless every proof checks.

```bash
printf '<p class=x>Hi &amp; bye</p>' | bazel-bin/html5tok/html5tok
```

The output has one line per token. Byte strings are hex-encoded, with `-` for an empty string:

```
S 70 0              start tag "p", not self-closing
A 636c617373 78     attribute class="x"
C 4869202620627965  characters "Hi & bye"
E 70                end tag "p"
```

The other line kinds are `M` (comment), `D` (DOCTYPE: name, public id, system id, force-quirks, with `~`
for a missing value), `P` (processing instruction) and `! CODE OFFSET` (a parse error at a byte offset into
the newline-normalized input).

An optional first argument picks the initial state (`plaintext`, `rcdata`, `rawtext`, `script` or
`cdata`). An optional second argument gives the last start tag, as html5lib-tests needs.

### What is verified

These hold for every input, assuming the [trusted base](#assumptions) is correct.

1. **No undefined behaviour in `html5tok`.** This covers out-of-bounds access, use after free, data races
   and arithmetic overflow. In Rattle every index, arithmetic operation and cast is a proof obligation, not
   a runtime check, and this crate discharges them all.
2. **`html5tok` never panics.** `main` is `#[never_panics]`. Its I/O contract says that it only reads
   stdin, writes stdout and exits: status 0 on success, or a failure status if a system call fails. It does
   this through the verified `read_input`/`write_output` of Rattle's own `cli` example crate.
3. **The tokenizing core always terminates, without panicking.** The `tokenizer` crate is `#![total]`, and
   so is `run`, the function in `html5tok` that does newline normalization, tokenizing and rendering.
   - This is a theorem about those functions. It is not part of the executable's own theorem, which
     covers termination only for a total `main`. `main` reads and writes, and Rattle never counts I/O as
     total, since a system call can block.
   - The spec's state machine often "reconsumes": it switches state without consuming the current byte.
     Termination comes from the state machine itself, not from a fuel counter or a cap.
   - Each state has a **rank** (0–4, defined in `tokenizer/specs/Lib.antt`). Every state function proves
     in its contract that when it reconsumes a byte, it moves to a state of lower rank for that byte.
   - For example, the "before attribute name" state (rank 3) reconsumes `/` in "after attribute name"
     (rank 2), which consumes it.
   - One rank depends on the byte as well as the state: the attribute name state and the after attribute
     name state reconsume into each other, but on disjoint sets of bytes. So "attribute name" has rank 3
     on whitespace, `/` and `>`, the bytes it hands to "after attribute name", and 0 otherwise.
   - The main loop's measure is `8 × (bytes left) + rank`, so for an n-byte input it runs at most 8n + 4
     times, and no byte is dispatched more than 5 times.
   - Lookahead states (`<!`, the DOCTYPE keywords and named character references) are proved to consume
     at most the bytes that are left. When they consume nothing, they too lower the rank.
   - The rank table is part of the proof, not of the claim. A wrong rank fails to verify; it can't make a
     false claim verify. To trust termination, a reader only needs to check the `#![total]` and `#[total]`
     marks.
   - Planted bugs are refused at the right goal: two infinite reconsume loops, an un-lowercased name and
     an off-by-one read. `tests/planted_bugs.py` plants each in turn and checks.
4. **Every tag name and attribute name in every token that `tokenize` returns has no ASCII uppercase
   letter (A–Z).** This is a property of the `tokenizer` library. The CLI's contract says nothing about
   what it prints (see [what isn't verified](#what-is-not-verified)).
   - Names have their own type, `Name`, whose invariant (a ghost field, `NoUpper`) every way of making or
     changing a `Name` has to re-prove.
   - Its fields are private, so nothing outside the module can break the invariant.
   - `Name::as_slice` exports the fact in its contract.

There is no `assume`, no axiom, no `#[trusted]` and no foreign code in the verified crates.
Rattle writes `NAME.verdict.axioms` whenever a verified program depends on one, and the build of
`html5tok` writes none.

Verification takes about 10 s for the tokenizer crate after an edit. A clean build takes 8 min 49 s on a
4-core VM, because it also re-verifies Rattle's `core`, `alloc`, `os` and `std`.

### What is not verified

- **Spec conformance.** Nothing proves that the tokens are the ones the WHATWG spec gives. The state
  machine is a hand transcription of the spec, checked by html5lib-tests and by differential testing
  against html5ever.
  - Proving conformance would mean writing the spec's state machine a second time, as a model in AnTT,
    and proving the two agree byte for byte. That's possible in Rattle, but it would take weeks, not
    hours.
  - It would also prove only that two transcriptions of the spec agree. A third-party test suite and an
    independent implementation are stronger evidence for the cost.
- **What the CLI prints.** `main`'s contract constrains its system calls, not the content of its output
  (that part is `⊤`). Rendering is in the total, panic-free part, but there is no proof that the output
  decodes back to the tokens, or that it carries property 4.
- **Byte provenance.** I planned to prove that every output byte is either an input byte, its ASCII
  lowercase, or part of an inserted U+FFFD or a decoded character reference. I deferred it: it needs
  every buffer, token and method to carry a reference to the input, and that is a large refactor.
- **Time and memory use.** Rattle makes no claims about them. In the graphical browser, the bytes
  granted to pages are proved to stay within a total, and what the holders count against a grant to
  stay within it; the allocator's overhead, stacks, the program itself and how much a node or a
  layout really takes are only measured ([budget/README.md](budget/README.md)). Termination isn't speed: the first version
  passed verification with a quadratic duplicate-attribute check, which stress testing caught
  (see [RESULTS.md](RESULTS.md#robustness-and-scaling)).
- **Running out of resources.** A verified program can still abort on out-of-memory or stack overflow.
- **The named character reference table.** `tokenizer/src/entities.rt` is generated by
  `tools/gen_entities.py` from WHATWG's `entities.json`. The verified code only reads it as bytes, with
  every access proved in bounds, so a bad table could give wrong output but not unsafe behaviour. It is
  checked by `namedEntities.test` (4,210 runs, all passing).
- **Test, benchmark and tooling code** (`tests/`, `bench/`, `tools/`): this is ordinary Python and Rust.
- **Invalid UTF-8.** The tokenizer works on bytes and passes invalid sequences through unchanged, where
  the spec's decoder would turn them into U+FFFD. On such input its tokens differ from the spec's.
- **Character encodings other than UTF-8**, and the tree builder. This is a tokenizer only, so
  `<![CDATA[` is always a bogus comment, as the html5lib tokenizer tests expect without a tree.

### Assumptions

The claims above hold only if Rattle's trusted base is correct. Rattle's
[threat model](https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md) gives the full
list; in short:

- **AnTT**, Rattle's proof checker: its kernel and elaborator are new.
- **Rattle's front end**, which lowers source to MIR. The proofs are about MIR, and Rattle documents
  known miscompilations in this stage.
- **The definitions**: the semantics of MIR, the program logic, and the standard library's contracts.
- **The models of x86-64 and Linux**, and the `rattle` executable's bootstrap.
- **The driver** that runs AnTT and acts on its answer, and **AnTT's caches**. Rattle's threat model lists
  a known hole where stale caches have let false statements through. None is known under Bazel.
- **Bazel** and its caches.

Rattle's threat model also says that a contract can say less than it seems, and that you have to review
contracts yourself. The claims above rest on these lines:

| Claim | Where |
|---|---|
| No UB, no panics in the CLI | `#![never_panics]` (line 8) and `main`'s contract (lines 15–17), `html5tok/src/main.rt` |
| The core terminates | `#![total]` in `tokenizer/src/lib.rt` line 8; `#[total]` on `run`, `html5tok/src/main.rt` line 26 |
| Lowercase names | the ghost field `no_upper` in `tokenizer/src/name.rt` line 10, and `NoUpper` in `tokenizer/specs/Lib.antt` line 30 |

Two choices of this project add nothing to that list:

- No foreign code, so no foreign contracts become axioms.
- The vendored `cli` crate is Rattle's own verified example, unchanged apart from its `BUILD.bazel`.
- The vendored zlib (`third_party/zlib`) is Rattle's own verified example too, with its proofs.
  It was cut to decompression only, and its `BUILD` labels were changed; nothing in it is trusted.

Data taken on trust: **which roots `x509` trusts** (Mozilla's, from its NSS, compiled in by
`tools/gen_roots.py`, and any the user adds with `HOGNOSE_EXTRA_ROOTS`) and the Public Suffix
List for cookies. The proofs treat both as plain
bytes: a wrong entry can't break memory safety or the checks, but a bad root would be trusted.
Mozilla limits five of its roots, four by date and one to `.tr` names. Those limits are part of what a
valid chain is in the specification, and proved to be kept. That they and the list are
still Mozilla's is taken on trust: both are as of 16 December 2026, and change only with a new build.

**Code and data from others** are listed in [THIRD_PARTY.md](THIRD_PARTY.md), with what was read of each.
Much hasn't been: QuickJS-ng and its C library, which run scripts inside the WebAssembly box, are
unread C.

The macOS and Windows installers add parts that aren't proved: a Linux kernel, Alpine's
userland, the VM's startup code, Rosetta or QEMU on Apple silicon, and the apps
themselves. [packaging/README.md](packaging/README.md#what-is-and-isnt-proved) lists them.

One claim leans on Rattle's front end beyond MIR: that a script reads only responses `cors::admit`
allowed rests on proofs (`cors::readable`, `jsdom::push_event`) and on two private fields
(`cors::Readable`'s and `jsdom::Page`'s `events`; `document.cookie`'s likewise rests on
`jsdom::Page`'s `cookie_context`, and requests' `Cookie` headers on `cookie::Sending`'s),
which the type checker, not a proof, keeps
other crates from touching. The build was checked to refuse both. It also takes the loader's
word that it passes `readable` the response's own URL and headers (`cors/README.md`).

**Scripts run in translated code.** For speed, most of the script engine doesn't run in the proved
interpreter: `wasm/aot/translate.py`, which is not verified, translates the engine's WebAssembly
to Rattle when the browser is built. What that
rests on:

- **Proved, of all the translated code:** it never panics, always ends, reads and writes only the
  engine's own memory, and makes no system call. The prover checks the translator's output, so this
  doesn't rest on the translator being right.
- **Proved, of 81 of the engine's 1,329 functions** (small ones, 0.4% of its code): a call that ends
  gives the result, memory and globals that the function's instructions give, or traps where they do.
  That rests on a small specification of those instructions (`wasm/aot/exact/specs/Lib.antt`) and on
  the script that writes a function's instructions down for the prover (`wasm/aot/exact.py`).
- **Not proved, of all the other functions:** that the translated code computes the same as the
  module. That rests on the translator being right and on the tests, which compare it with the
  interpreter and wasmtime ([wasm/README.md](wasm/README.md#ahead-of-time-translation)). If the
  translator had a bug there, a script could compute a wrong result, or do what the engine
  wouldn't have let it do; it still couldn't leave the engine's memory, or do more than ask the
  browser for what any script may ask.
- That the interpreter computes what WebAssembly says isn't proved either; that is tested too.

The translated code is used only for the module it was made from, which the browser tells by a
sum of the file's bytes (64 bits, not a cryptographic hash). Any other module runs on the
interpreter alone. `bazel build --define=native=off` builds a browser without translated code.

**Pages side by side in the graphical browser.** Each page's scripts, layout and loads run in
threads of their own, and the functions that take locks, read clocks or start threads are
`#[partial] #[unconfined]`: it is proved that they have no undefined behaviour and don't panic, not
that they end or what they do. So these are tested, not proved:

- which picture and which page a tab shows, and that the window answers;
- how what two pages did to the cookies, `localStorage` and the cache at the same time is put
  together (`loader/src/shared.rt`). What a script may read or set of them is decided before that,
  by the proved code;
- that scripts, layouts and drawings that don't end are stopped, and how much of the processor a
  page gets;
- that the process stays under 1 GB. What pages are granted is proved to stay within a total, but
  what a page says it takes is an estimate.

Within those assumptions, one input is tested rather than proved: the correctness of the generated entity
table.

### Test results

From [html5lib-tests](https://github.com/html5lib/html5lib-tests) `tokenizer/*.test` (commit `c5495c5`),
run by `tests/run_tests.py`. RESULTS.md has the per-file table and the reasons for each exclusion.

| | Runs | Tokens match | Tokens + errors match |
|---|---:|---:|---:|
| All files | 7,042 run, 4 skipped | 7,042 (100.0%) | 7,026 (99.8%) |

- All 16 failures are in `test3.test`, and their tokens match. Inputs such as `<?a a` expect the
  end-of-input error in a processing instruction at column 4, whatever the input's length. That
  contradicts the spec, which raises it at the end of input.
- The 4 skipped runs have lone-surrogate inputs, which can't be UTF-8.
- `xmlViolation.test` checks XML coercion, which is not a tokenizer's job, so it isn't run.

**Differential test against html5ever** (`tests/differential.py`): both tokenizers produce identical
tokens on every input tried that has no `<?`, starting in the data state.

- "Identical" covers tags, attributes, comments, character data and DOCTYPE names.
- It does not cover parse errors, the self-closing flag, or DOCTYPE identifiers and force-quirks. The corpus:

- 6,646 html5lib tokenizer inputs;
- the 0.9 MB HTML spec page;
- 20,000 random mixes of HTML fragments.

Inputs with `<?` differ on purpose: the spec added processing-instruction states recently, and html5ever
0.40.1 doesn't implement them yet.

A fuzz run of 20,000 random inputs across all initial states exited cleanly every time. Time grows
linearly with input size for every adversarial input tried, up to 8 MB.

### Benchmark

`html5tok` against [html5ever](https://github.com/servo/html5ever) 0.40.1's tokenizer, without its tree
builder.

- Both are whole programs: they read stdin, tokenize, and write one line per token to `/dev/null`.
- Each time is the median of 5 runs, on a 4-core cloud VM. `bench/bench.py` reproduces it.
- html5ever is shown two ways: with its default settings, and with `exact_errors`, which describes every
  parse error as `html5tok` does.

| Input | Size | html5tok | html5ever (default) | html5ever (`exact_errors`) |
|---|---:|---:|---:|---:|
| HTML spec, parsing chapter | 0.9 MB | 21 ms | 12 ms | 31 ms |
| same, ×10 | 8.8 MB | 187 ms | 110 ms | 297 ms |
| tag soup | 7.6 MB | 224 ms | 223 ms | 241 ms |
| plain text | 10.8 MB | 106 ms | 39 ms | 383 ms |

`html5tok` takes 1.0–2.7× html5ever's default time. It does more per byte in two ways:

- it hex-encodes its output;
- it records an offset for every parse error.

It does less in two others:

- it does no UTF-8 validation;
- it has no streaming input.

So read this as "the same order of magnitude", not as a precise ranking.

### Layout

| Path | What |
|---|---|
| `tokenizer/` | The verified tokenizer library: `src/` holds the code, `specs/` the definitions its contracts use, `proofs/` the loop invariants and two short hand proofs |
| `html5tok/` | The verified CLI |
| `cli/` | Verified stdin/stdout helpers, vendored from Rattle's `examples/zlib/cli` (Apache-2.0) |
| `cache/` | The HTTP cache's rules and store, with its reuse proved safe |
| `storage/` | `localStorage`: each origin's items and quota, and the storage file |
| `cors/` | The same-origin rule and the CORS check for scripts' responses |
| `csp/` | Content Security Policy: parsing a page's policies, and whether one allows a load or inline code |
| `gzip/` | The `gzip` and `deflate` content codings, proved against RFC 1952 and 1950; `zdump` is its test CLI |
| `brotli/` | Brotli decompression (RFC 7932), total and tested against the reference decoder; its static dictionary and transforms are generated from the reference (MIT) |
| `third_party/zlib/` | Rattle's verified zlib, decompression only (Apache-2.0; its `NOTICE` and `licenses/` cover the code it derives from) |
| `image/`, `webp/`, `imgdump/` | The image decoders (WebP's a crate of its own), and a CLI that prints an image's RGBA pixels |
| `font/`, `glyphdump/` | The TrueType and CFF reader and rasterizer, and a CLI that prints metrics and glyph bitmaps |
| `raster/`, `paint/` | The framebuffer and painting, and a CLI that runs a drawing script and prints a PPM |
| `visual/`, `boxes/`, `boxdump/` | CSS box properties, pixel layout and its display list, form controls and hit testing, and a CLI that prints every element's box, paints the page or says what is under a point |
| `vnc/`, `vncdump/` | The RFB (VNC) server protocol, and a CLI that plays a session from a script |
| `crypto/`, `cryptodump/` | Hashes, MACs, AEADs, X25519 and signature verification, and a CLI that runs each on standard input |
| `x509/`, `certcheck/` | Certificates and path validation with Mozilla's roots, and a CLI that prints what it reads and validates chains |
| `loader/` | Loading a page, its scripts, sheets and images: shared by both browsers |
| `shell/`, `gui/` | The graphical browser's bar, keys and frame differences, and the browser itself |
| `devtools/` | View source and the inspector, for the GUI and `boxdump` |
| `third_party/dejavu/` | The DejaVu fonts, the GUI's defaults (Bitstream Vera license; DejaVu's changes are public domain) |
| `third_party/freefont/` | GNU FreeFont's FreeSans and FreeSerif, the fallbacks for characters DejaVu lacks (GPL 3 or later, with the font exception). WenQuanYi Zen Hei (Chinese, Japanese and Korean), Loma (Thai), Unifont (Khmer, Myanmar, Telugu and more) and Noto Color Emoji aren't vendored: they are used where they are installed (`fonts-wqy-zenhei`, `fonts-tlwg-loma-otf`, `fonts-unifont`, each GPL 2 with a font exception, and `fonts-noto-color-emoji`, OFL 1.1), and the Docker image and installers include them |
| `docs/` | The README's screenshot |
| `tests/` | The html5lib harness, the stress test, the html5ever differential test, and the planted-bug check |
| `bench/` | The html5ever comparison |
| `tools/` | The table generators, `pagecheck.py`, which compares a page's layout with Chromium's, and `top100.py` and `top100_actions.py`, which check the top sites' looks and main actions on the snapshots `top100_snapshots.py` packs and unpacks |
| `RESULTS.md`, `WRITEUP.md` | Test results, and what writing the proofs was like |
| `notes/` | Working notes: learning Rattle (`RATTLE_NOTES.md`), the build log (`PROGRESS.md`), and the first learning crate (`probe/`) |

## License

Apache-2.0; see [LICENSE](LICENSE). [THIRD_PARTY.md](THIRD_PARTY.md) lists everything from others, and the
notices that are still missing. The vendored `cli` crate and zlib are also Apache-2.0 (zlib's
`checksum` crate is also 0BSD and MIT, and its notices are in `third_party/zlib`), the
named-reference data is CC BY 4.0 (below), and the DejaVu fonts in `third_party/dejavu` are under
the Bitstream Vera license, with DejaVu's changes in the public domain (its `LICENSE`). Brotli's
static dictionary and transforms (`brotli/src/dict.rt`, `brotli/src/tables.rt`) are © the
Brotli Authors, MIT (`brotli/LICENSE.brotli`), and QuickJS-ng, compiled in `jsrun/engine/qjs.wasm`
and `jsdom/engine/engine.wasm`, is MIT too (`jsrun/engine/LICENSE`). GNU
FreeFont's FreeSans and FreeSerif in `third_party/freefont` are separate files under the GPL,
version 3 or later, with the Special Font Exception (its `LICENSE`). Two
generated data files are under the Mozilla Public License 2.0: the Public Suffix List
(`cookie/src/psl_data.rt`) and Mozilla's root certificates from NSS (`x509/src/roots_data.rt`).
The broken-image icon's pixels (`boxes/src/broken.rt`) and the video controls' button masks
(`boxes/src/media.rt`) are Chromium's, © The Chromium Authors, under Chromium's BSD-style
licence.

## Credits

- The named-reference data comes from the WHATWG HTML Living Standard, © WHATWG (Apple, Google, Mozilla,
  Microsoft), CC BY 4.0.
- The `cli` crate and `third_party/zlib` are © 2026 Anthropic PBC, Apache-2.0. See `third_party/zlib/NOTICE`
  for the work they derive from.
- The DejaVu fonts are © 2003 Bitstream, Inc. (Bitstream Vera), with changes by the DejaVu
  authors in the public domain. See `third_party/dejavu/LICENSE`.
- GNU FreeFont is © 2002–2012 the GNU FreeFont contributors. See `third_party/freefont/LICENSE`.
- The font tests compare against FreeType (through freetype-py) and fontTools, and run on the
  fonts installed on the test machine; none are vendored apart from DejaVu and FreeFont.
- The image tests use test files from libpng, image-png, Pillow and libjpeg-turbo. They aren't
  vendored, and each is under its project's license.
- The IDNA tables in `web/src/idna_data.rt` are derived from the Unicode Character Database
  (Unicode License v3), through the `idna` package (BSD-3-Clause, © Kim Davies and contributors)
  and Python's `unicodedata`.
