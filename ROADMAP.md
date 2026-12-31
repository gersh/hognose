# Roadmap: from here to a full browser

Hognose is two browsers today:

- **`gui`, the graphical browser.** It lays pages out in pixels with real fonts, draws images and
  form controls, runs the page's JavaScript, and takes clicks, typing and scrolling. Its window
  is a VNC connection. On macOS and Windows the [installers](packaging/README.md) wrap that up as
  an ordinary app: it boots a small Linux in the background and shows the browser in its own
  window. On Linux you run `gui` and point any VNC viewer at it.
- **`browse`, the text browser**, for the terminal, like lynx. It came first and is still the
  quickest way to read a page.

Both share one engine: the HTML parser, CSS, networking, cookies, images and the JavaScript
sandbox. This page says what is verified, what isn't, what is missing, and the order the
missing parts should come in. Each phase is a good place to help; [AGENTS.md](AGENTS.md) says
how to contribute.

## What is verified

Every crate that reads bytes from the network or the page has a machine-checked proof, and its
build fails if the proof doesn't check. There is no `assume`, axiom or `#[trusted]` function in
the repository, and no foreign code in the verified crates.

| Proof | Meaning | Crates |
|---|---|---|
| **total** | On every input: no panic, no out-of-bounds access, no overflow, no undefined behaviour, and every loop ends | `tokenizer`, `html`, `css`, `layout`, `web` (URLs, HTTP messages, encodings), `cookie`, `image` (PNG, GIF, JPEG), `font`, `raster`, `visual`, `boxes`, `vnc`, `wasm` (decoder, validator, interpreter), `wasi`, `brotli`, `jsdom`, `shell`, `ui`, `devtools` |
| **never panics** | The same, except termination: the code waits on the network, the keyboard or the viewer | `net`, `loader`, `gui`, `browse`, and the command-line tools |

A few crates prove more than safety:

- **Cookies:** what is stored and sent keeps the policy (domain, path, `Secure`, `HttpOnly`,
  `SameSite`, expiry).
- **JavaScript:** every run of a script returns to the browser within its fuel. A script can't
  hang the browser, and a bug in the JavaScript engine can't reach outside the Wasm sandbox.
- **Images:** every decoded image is `width × height` RGBA under a pixel limit.
- **Painting:** every write is inside the canvas.
- **The tokenizer:** tag and attribute names have no uppercase letters, and termination comes
  from the state machine itself, not from a cap.
- **VNC:** whatever a client sends, the server neither crashes nor reads out of bounds.

264 bugs were planted on purpose across the crates, and the prover refused every one.
`tests/planted_bugs.py` plants them again.

## What is not verified

- **Behaving like other browsers.** The proofs are about safety, not about matching the specs.
  Conformance is tested: html5lib-tests, WPT, layout against Chromium element by element, and
  real sites scored against Chromium's screenshots.
- **The JavaScript engine.** QuickJS-ng is C compiled to WebAssembly. It isn't proved, but it
  runs inside the verified interpreter, so its bugs stay in the sandbox. The same holds for the
  DOM glue written in C and JavaScript (`jsdom/engine`).
- **TLS, the parts around the theorem.** `https:` goes over TLS 1.3 in Rattle (`tls`), whose
  protocol theorem is proved. Outside it are the ClientHello's contents, the socket loop in
  `net::https`, that the key comes from `getrandom`, and side channels (nothing is constant time
  yet).
- **What the installers add:** a Linux kernel, Alpine's userland, the VM's startup code, Rosetta
  or QEMU on Apple silicon, and the macOS and Windows apps with their VNC viewers.
- **Time and memory.** "Total" means a loop ends, not that it ends quickly. Running out of
  memory or stack can still stop the program.
- **The trusted base:** Rattle's proof checker, compiler front end, standard library contracts,
  and its models of x86-64 and Linux. The README's [Assumptions](README.md#assumptions) has the
  list.

## What could be verified next

Roughly from cheapest to hardest:

1. **The same-origin policy.** Prove in `jsdom` and `net` that a script's requests and cookie
   reads follow it, as `cookie` already proves its own policy. (Done for script responses:
   `cors::admit` is proved, and every response reaches a script through it, by a sealed
   `cors::Readable` and a proved `jsdom::push_event`; see `cors/README.md`. `document.cookie`
   is proved to use the document's own host and never HTTP, so its reads follow the proved
   cookie policy (`cookie/README.md`). A request's `Cookie` header is proved to hold only cookies chosen
   for its own host, by a sealed `cookie::Sending`. And `net` no longer chooses the same-site
   and top-level flags: `cookie::request_context` and `for_request` work them out from the
   request, proved lax-safe only for a top-level `GET` or `HEAD` and same-site only within a
   scheme. Left to the code: that `site` compares registrable domains, which the SameSite live
   test checks.)
2. **Layout invariants.** Turn what `tests/run_box_props.py` checks on random pages into
   theorems: boxes are finite, children stay inside a clipping parent, hit testing returns a
   box under the point.
3. **Memory bounds.** Prove caps on what one page can allocate (DOM size, image pixels, style
   data), so a hostile page can't exhaust memory. (Done: no document holds more than 2²² nodes,
   proved in `html::Dom` for the parser, scripts and generated content alike; each image is at
   most 2²⁴ pixels; a page keeps at most 32 images (proved, `loader::pictures`) with 256 MiB of
   pixels together (held by its code, and tested), and its scripts' images and canvases were
   bounded already. Not yet: style data, text sizes.)
4. **Conformance against spec models.** Write a spec algorithm a second time as a model, for
   example the URL parser or the tokenizer's state machine, and prove the code agrees with it.
   This takes weeks per component.

## What is still missing

**Pages don't all look right.** Simple sites are close: Hacker News, Google and the Tuck School
site match Chromium on 99.7% or more of the picture, and so do Wikipedia's first screens; the
WHATWG spec matches on 99%. Further down the pages, and on sites not in the suite, missing CSS
shows (the README's site table lists what the suite's sites miss):

- `:hover` and the other user-action classes inside frames, and `:hover` after the keyboard
  scrolls (they work on the page under the pointer; generated content and background images
  are done);
- opacity on inline elements, scaling and rotation, and masks over more than a background
  color;
- shaping for the Indic scripts other than Devanagari (Devanagari is shaped as HarfBuzz
  shapes it; `@font-face` with WOFF2, WOFF, TrueType and OpenType is done) (Arabic letters join now; color emoji and their sequences are drawn);
- table cells spanning rows (inline SVG shapes, text, arcs and SVG files are drawn);
- playing video and audio: they take their room and a video shows its poster, but nothing
  plays. Frames (`<iframe>`) show their documents (`srcdoc`, or `src` over http and https
  when the page's `frame-src` and the document's `frame-ancestors` or `X-Frame-Options`
  allow it) in the window, drawn as pictures with their style sheets, images, background
  images, web fonts and their own frames, three levels deep (fetched as their own policy
  allows, and only where every document above them may frame them): their own scripts
  aren't loaded, a click in one follows only its links (by their target or `<base target>`:
  the frame itself, the frame it is in for `_parent`, or the window), the wheel scrolls one
  (and the page once it can't go further), a frame in a frame takes clicks but not the wheel,
  and the text browser doesn't show them.

**JavaScript is slow.** The interpreter takes about 1.8 ns per WebAssembly instruction. That
makes QuickJS 50–90× slower than native, and a JIT browser is faster again. Menus and content
scripts are fine; frameworks start in under half a second on small pages; heavy single-page apps
are unusable. A busy script gets a slice of fuel (about six seconds) each time something
happens.

**Pages don't stream.** The loader fetches a page's resources six at a time (over kept
connections, compressed, through a cache), in the background, and shows the page as parsed once
its HTML and style sheets are in; the HTML itself isn't drawn as it arrives.

**The window is plain.** It has tabs, zoom, find, text selection and copying, bookmarks and
downloads, in an X11 window on Linux or a viewer elsewhere; the macOS app's window doesn't
resize, and the installers aren't signed.

**Scripts are partly confined.** CORS works only in part (no scripts' own request headers, no
preflight cache), and the History API's entries
stay inside the page. In WPT, `dom/nodes` passes 91%, `dom/events` 84%,
the `fetch/api` folders 68% and `webstorage` 97%.

## The plan

Phases are ordered by what users notice most. Each one ends with numbers that can be checked:
a test suite, site scores, or a benchmark.

### R1. Pages look right

The engine of most visible progress. For each feature: the property in `visual`, the layout or
painting in `boxes`, a hand page checked against Chromium, a planted bug, and the site scores.

- Backgrounds: more than one `url()` image among the layers, and more than eight gradients.
  (Done: up to eight gradient layers, 99.8% of the hand page; `background-clip: text`, the background
  drawn through the glyphs of the box and the boxes in it, 100.0% of the hand page's pixels;
  `background-clip` and `-origin`, gradients tiled into the border area, 99.0% of the hand
  page; `radial-gradient`, repeating gradients and layers, the hand page 99.7%;
  `border-radius`, anti-aliased in `raster`, 99.8% of the hand page's pixels as
  Chromium paints them; `linear-gradient`, 100%; `box-shadow`, outer and inset, 100.0%;
  `url()` images with their repeat, position and size, 99.9%; the site scores didn't move;
  `text-shadow`, blurred as Skia blurs, several and inherited, 100% of the hand page;
  `conic-gradient` and its repeating form, angles by CORDIC, 100% of the hand page.)
- Text overflow: a right-to-left word cut inside itself. (Done: `text-overflow: ellipsis`,
  100% of the hand page's pixels; a string, and right-to-left lines, which now overflow past
  the left as Chromium's do, 100%.)
- Borders and outlines: Blink's own corner joins where a rounded border's sides differ in
  color (one side covers the other). (Done: `double` sides, Chromium's stripes, 100% of the
  hand page's pixels; `dashed` and `dotted` sides with Chromium's
  dash lengths and fitted gaps, round dots from 3 px, 99.7% of the hand page's pixels;
  `outline` and `outline-offset`, 99.9%; dashed and dotted borders on rounded boxes, the
  dashes running round the corners as Chromium strokes them, 99.7%; dashed and dotted
  outlines around rounded corners, 99.9%; rounded borders whose dashed sides differ in
  style, width or color, 99.9%.)
- `:hover`/`:focus` once the window tracks the pointer. (Done: generated content, `::before`
  and `::after` with strings, `attr()` and quotes, every box within 1 px of Chromium's on the
  hand page and 99.9% of its pixels; Wikipedia's main page went from 4.2% to 6.2% of boxes in
  place, and sfpw from 86.5% to 86.7%. Since: counters, nested quotes with `quotes` and
  `<q>`'s own. Not yet: images in `content`, quotes by language, and the text browser.)
- Masks over more than a background color, and turned edges anti-aliased. (Done: `rotate`, by
  `transform` and the property, about `transform-origin`, 99.7% of the hand page's pixels; text
  drawn at a `scale`, 100.0%.)
  (`scale` sizes boxes; done: `mask-image` over a background color, as icons use it, and
  partial opacity on boxes, drawn as groups.)
- Text: (done: `@font-face` with WOFF2, through the `brotli` crate, which is total and tested
  against the reference decoder but not proved against a spec, every box within 1 px of
  Chromium's on `webfonts-woff2.html`; TrueType, OpenType and WOFF 1.0, every box within 1 px
  on `webfonts.html`; and GPOS pair kerning), GSUB/GPOS
  shaping for Indic scripts besides Devanagari (bidi, right-to-left paragraphs, flex, grid, tables and logical properties
  are done). (Done: `text-decoration-skip-ink`, 99.9% of its hand page's pixels; color emoji from Noto Color Emoji, with
  skin tones, flags and sequences joined by U+200D, 99.7% of both hand pages' pixels. Fallback to
  FreeSans and FreeSerif, Arabic joining, and marks on ligatures (`GPOS` mark-to-ligature), are done; `text-decoration` lines in the color
  of the element that sets them, its styles, thickness and `text-underline-offset`, 99.8% of
  the hand page's pixels. JSR's tile score, once put down to this, moves between 98.3% and
  100% with its logo's animation.)
- Multi-column layout: content split into balanced columns. (Done: a multicol container is a
  new formatting context, which keeps its last child's margin inside it; Wikipedia's article
  went from 54.9% to 96.3% of boxes, as everything after its reference list had moved 7 px.)
- (Done: `rowspan`, in the window, 100% of the hand page's boxes and pixels as Chromium lays
  them out, and in the text browser. Done: images that fail to load keep their `width` and
  `height`, framed with Chromium's broken-image icon (no frame under 18 px, nor for alternative
  text in standards mode), with their alternative text wrapped inside, or show the icon before
  it inline; the hand page's boxes are all Chromium's, 99.6% of its pixels. Done: a video's
  controls before it plays, Chromium's buttons and the ones that fit each size, 99.8% of the
  hand page's pixels (the rest is Chromium's loading spinner); Wikipedia's article went from
  96.4% to 99.9% of tiles.)
  (Done: inline SVG shapes and arcs, drawn and measured as Chromium does; SVG files as images;
  SVG text placed character by character from `x`, `y`, `dx`, `dy` and `rotate` lists, 100%;
  `textLength` with both `lengthAdjust` values, 100%; `textPath` with `startOffset`, 100%.)
  (Done: images kept in proportion by `min-`/`max-` sizes; `:nth-child()` and its family,
  which took sfpw from 90.9% to 96.1% of boxes, its hero overlays now on the right side.)
- More sites in `tests/run_site_tests.py`, so progress is measured on what people visit.
  (Done: ten more, PyPI, Node.js, Ubuntu, RubyGems, Packagist, pub.dev, hex.pm, Hackage, CPAN
  and JSR, with their baselines. Their Tailwind v4 style sheets brought cascade layers,
  `@property`, `:host`, logical properties, `aspect-ratio`, `filter: blur()` and `var()` in
  the text cascade's properties; their SVG logos brought `<style>` inside SVG and masks.)

**Done when** Wikipedia and the WHATWG spec reach 95% of tiles, and ten more popular sites are
in the suite with their baselines. (Reached: Wikipedia's article 99.8% and main page 99.6%,
the WHATWG spec 99.9%, and ten more sites in the suite. The items above stay open as the
breadth still to cover.)

### R2. Pages load quickly, without freezing the window

- Done: load in the background (the GUI's window answers input meanwhile), with a strip moving
  under the bar and a way to stop (the reload button, or Escape).
- Done (for scripts and pictures): draw as content arrives. A page is shown as parsed once its
  HTML and style sheets are in, then as its scripts leave it, and its pictures are added as they
  come. Until then its scripts wait for input, because the loading thread has the fetcher. Not
  yet: the HTML itself drawn as it streams in.
- Done: several resources at once. `net::send_all` sends up to six exchanges together, keeping the
  cache and cookies in order; a page's images and style sheets use it. A saved sfpublicworks.org,
  served with 100 ms per response, loads its 18 resources in 0.78 s, not 9.5 s. (The window
  had also been fetching a scripted page's images twice.)
- Done: `gzip` and `deflate` (the `gzip` crate, proved against RFC 1952 and 1950 over the verified
  inflate), and `br` (the `brotli` crate, total and tested, not proved). Requests say
  `Accept-Encoding: gzip, deflate, br`; Wikipedia's article page loads in 0.39 s,
  not 0.55 s.
- Done: keep-alive. `net` keeps up to 8 connections open (TCP, or TLS with its session) and sends
  the next request to the same origin over one of them; `web::http::message_end` says where a
  response ends. sfpublicworks.org, with its style sheets and images, loads in 1.7 s, not 6.4 s.
- Done: an HTTP cache in memory (`cache`), with freshness and revalidation (RFC 9111); a stored
  response is reused without asking only for its own URL while fresh, which is proved.
  Visiting sfpublicworks.org again in a session costs almost nothing (the first visit, 1.9 s);
  Hacker News, 0.04 s; Wikipedia, which asks for revalidation every time, 0.38 s, not 0.48 s.
- Done: the cache in a file (`--cache FILE`), read back within the cache's bounds whatever it
  holds, which is proved. A second run's visit to sfpublicworks.org takes 0.28 s, not 1.8 s.

**Done when** the window answers input while a page loads, and a cached revisit of a site in the
suite is twice as fast as today.

### R3. Faster JavaScript

- Tune the interpreter: a register-based internal code, fused common instruction pairs, and no
  stack checks the validator has already proved unnecessary. The aim is 2–3× faster. Started:
  fused instructions and dispatch by class give 1.05–1.33× (`wasm/README.md`, Tuning). Done:
  building with Rattle's O3 preset, whose theorem is the dev preset's, which keeps the loop's
  state in registers, and inlined helpers: 1.8 ns per instruction, not 3.4, so QuickJS is
  1.6–1.9× faster (51–89× native) and the page tests 1.6× (10.6 s → 6.6 s). A lazy operand stack (6% fewer
  instructions, heavier ones) gained too little and was set aside.
- Snapshot QuickJS after it starts, so each page skips the start-up work. Done: the engine is
  saved after its prelude (`jsdom/README.md`, Starting from a snapshot). An empty page starts 7×
  faster, and the page tests run 1.7× faster than before R3 (7.5 s → 4.4 s). What is left of
  them is mostly the pages' own work: a 5 MB `localStorage` value, jQuery, and decoding and
  compiling the engine (about 25 ms).
- Bulk memory: QuickJS built with `-mbulk-memory`, and the interpreter's `memory.copy` and
  `memory.fill` one slice operation each. Done: 5–15% on the benchmarks that copy, 7% on a
  script-heavy page, `fib` unchanged (`wasm/README.md`, Tuning).
- Research: a verified compiler from WebAssembly to x86-64, so that compiled code inherits the
  sandbox proof. This is a big project and what it would take for heavy apps.
  Done another way: the engine's WebAssembly is translated to Rattle, whose compiler is verified,
  and each build proves the result safe. The five QuickJS benchmarks run 6–36× faster, 2–4× slower
  than native. The translator itself isn't verified; 80 of the engine's 1,328 functions are proved to
  compute what their WebAssembly does (`wasm/README.md`, Ahead-of-time translation).

**Done when** the W0 benchmarks run within 20× of native QuickJS, and the page tests run twice as
fast.

### R4. More of the web platform for scripts

- Cross-origin `fetch` and XHR with CORS; keyboard events and focus; `localStorage`; the History
  API; `requestAnimationFrame`; `MutationObserver`.
- Canvas 2D on top of `raster`.

**Done when** WPT `dom/nodes` passes 90%, and the same suites in `dom/events` and `fetch` have a
runner and a baseline.

*Status:* the measures are met: `dom/nodes` 98.5%; `dom/events` 50.8% at its baseline, now
85.6%; `fetch/api` 21.2% at its baseline, now 67.8%. Clicks follow activation behavior, and the
Fetch API's objects follow the standard, the History API works within a page, keys typed in the
window fire key and input events with focus following clicks, and `localStorage` lasts (the
`storage` crate, with the quota proved; WPT `webstorage` 48.1% before, 97.1% now). Requests to
other origins follow CORS, with a preflight and credentials modes, and `cors::admit` is proved to
give scripts only same-origin responses or ones that allow the page. Scripts draw on canvases
(paths, fills, strokes, transforms, pixels in and out), filled by the font rasterizer and shown
in the window, with the number and size of canvases proved bounded. Text is drawn in the
browser's fonts, and gradients (linear, radial, conic) are painted. Each of twenty drawings is
at least 99% of Chromium's pixels (`jsdom/README.md`). Images load for scripts (`new Image()`,
`<img>` events), and are drawn with `drawImage` and patterns. Another origin's image taints a
canvas, and a tainted canvas's pixels are proved never to be read back. Clipping, dashes and
miter joins, shadows and every compositing operator work. Each of 73 drawings is at least 99% of Chromium's pixels. Pages post messages to their window and over `MessageChannel` ports, read blobs with `FileReader`, and decode text with `TextDecoder` in every single-byte encoding and UTF-16, run dedicated workers, each in its own realm on the page's event loop (WPT `workers` 150/414, from 23), talk over `BroadcastChannel`, use `XMLHttpRequest` as the standard has it (WPT `xhr` 92/474, from 57; binary responses and `overrideMimeType`), and build shadow trees with slots and retargeted events, which are laid out with their style sheets scoped (WPT `shadow-dom` 642/793) (WPT `webmessaging` 32/37, `FileAPI` 359/415, `encoding` 4,086/4,562).

### R5. A real window and the everyday features

- A native X11 window on Linux (G4 in [GUI_PLAN.md](GUI_PLAN.md)); a window that resizes.
- Zoom, find in page, text selection and copying (G5); tabs; bookmarks; downloads.
- Signed and notarized installers, and updates.

**Done when** someone can use it for a day of ordinary reading without reaching for another
browser.

*Status:* on Linux, `gui --x11` shows the browser in a window of its own on the X server (the
`x11` crate, proved total, tested on Xvfb: drawing, typing, links, the wheel, resizing, closing,
Xauthority cookies, the clipboard both ways); the window resizes with a viewer that sends SetDesktopSize, the Windows app's included (not yet the macOS app's); downloads work in the window (saved in `--downloads DIR`), bookmarks (Ctrl+D, `about:bookmarks`, a file), tabs (a strip under the bar, Ctrl+T, Ctrl+W, Ctrl+Tab, links opened
behind), text selection and copying (drag, Ctrl+A, Ctrl+C), zoom (Ctrl+plus and Ctrl+minus, laid out at the window's size
divided by the zoom and drawn scaled), and find in page (Ctrl+F; `boxes::find`, its matches and boxes the
same as Chromium's on the test pages).

### R6. The security model, and TLS inside the proofs

- Prove the same-origin policy (see "What could be verified next").
- TLS 1.3 in Rattle, replacing the curl helper: done ([TLS_PLAN.md](TLS_PLAN.md), T5 and T6: the
  helper and curl are gone, and ECDSA is fast enough).
- Mixed content blocking: done. An `https:` page loads no `http:` parts and a web page no local
  files, checked at every redirect (`cors::mixed`, proved).
- Content Security Policy: done for loads, inline code, `eval`, `style` attributes
  (`style-src-attr`, with changes through the CSSOM still applied, as in Chromium) and event
  handler attributes (`script-src-attr`) (`csp`, with its source matching proved); not for
  reports.
- One process per site.

**Done when** no unverified code sits between the network and the page except the Wasm-sandboxed
JavaScript engine.

### R7. Deeper verification, alongside the rest

Each phase above adds proofs for the code it writes. This phase is for the properties that cut
across: layout invariants as theorems, memory bounds for a page, and conformance against spec
models for the parsers.

## How to help

Pick an item, open an issue saying you're on it, and send a pull request with its tests and
proofs. The quickest ways in are R1 items, since each is contained, and pages that render
badly: `tools/pagecheck.py URL` shows where hognose and Chromium part.
