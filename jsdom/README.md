# jsdom: the DOM for page scripts

W4 and W5 of [JS_PLAN.md](../JS_PLAN.md). Page scripts run in QuickJS-ng, compiled to WebAssembly, on the
verified interpreter ([`wasm`](../wasm/README.md), with [`wasi`](../wasi/README.md)'s calls). Most of
the engine runs as [Rattle code translated from it](../wasm/README.md#ahead-of-time-translation), if
`engine.wasm` is the file that the build translated; another engine runs on the interpreter alone. This
crate is the other side of the DOM bindings. The document stays in the browser, as the `html`
crate's `Dom`. The engine only ever holds node numbers. Each read or change of the page is one
call of the engine's import `dom.call`, which this crate answers.

```
bazel build -c opt //jspage
bazel-bin/jspage/jspage jsdom/engine/engine.wasm page.html     # the scripts' output, then the page
bazel-bin/jspage/jspage --do actions jsdom/engine/engine.wasm page.html   # clicks, typing, waits
bazel-bin/browse/browse --js --engine jsdom/engine/engine.wasm URL       # the live page in the pager
```

## The pieces

- **`engine/engine.c`** is a small C program over QuickJS-ng. It declares the import, offers it to
  JavaScript as `__dom`, `__doms` (string answers) and `__doml` (lists of nodes), and runs the page.
  It runs the prelude, says it is `READY`, then runs each script in document order, then
  `DOMContentLoaded` and `load`.
  Then the page lives. The engine runs the timers that are due, tells the browser when the next
  one is due, and waits, through the `WAIT` call. The browser answers with the time once something
  happens, and the engine takes the events that came meanwhile (clicks, typing, responses). Promise
  jobs run after each of these steps.
- **`engine/dom.js`** is the prelude, compiled into the engine as bytecode. It gives the numbers
  their DOM shape: `Node`, `Element` and the HTML element classes, `Document`, `Text`, `Comment`,
  `DocumentFragment`, live `NodeList` and `HTMLCollection`, `classList`, `dataset`, `style`, events
  with capture and bubbling, `MutationObserver`, `innerHTML`, `URL` and the rest of what pages
  expect from `window`. Every change to the document goes through it, so it can cache child lists
  and know when they go stale. For the live page it does what a click does by default: it follows
  links, submits forms (GET or POST, urlencoded), resets them, and toggles checkboxes and radio
  buttons. It also does what typing does. It has `fetch` (with `Headers`, `Response` and `FormData`)
  and `XMLHttpRequest`, and tells the browser which elements have click listeners and what each
  changed form control shows.
- **`engine/timers.js`** keeps the timers in a heap, by when they are due and then by which was set
  first; one nested more than five deep waits 4 ms at least (HTML §8.7).
- **`src/same.rt`** says when an attribute, a text or a control is set to what it is already: such a
  call leaves the page as unchanged, so nothing is laid out for it.
- **`src/find.rt`** finds nodes: `querySelector`, `matches`, `getElementById`, `textContent`. A
  selector that needs only the element itself and its ancestors (`css::alone`) is asked of each in
  turn; the others need the document's index, which is kept until a call changes the document.
- **`src/lib.rt`** answers the calls: about 40 operations, such as reading a node's kind, parent,
  children, name, attributes or text, creating nodes, inserting and removing them, cloning,
  serializing, parsing a fragment or a document, running selectors (the `css` crate's matcher), and
  parsing URLs (the `web` crate's parser). It also runs the engine:
  - `Live` keeps the engine's store and thread between steps;
  - `halt` ends a session where it is and frees its engine, for scripts that run too long;
  - `resume` runs it until it waits, ends, or uses up the fuel it was given;
  - a `Session` (`open`, `settle`, `close`) drives a page on a clock, with queues of events for
    the engine and of requests for the browser to send.

  `document.cookie` is op 43 (`COOKIE`). A read returns `cookie::cookie_string` and a write goes
  to `cookie::store`, both with the page's `cookie_context` (http false, so HttpOnly cookies are
  neither seen nor set) and the page's `jar`. `browse` moves its jar into the page while scripts
  run and takes it back afterwards. A page with no context (as in `jspage`) has no cookies, so
  the old in-memory stand-in is gone.
- **`src/edit.rt`** holds the DOM's pre-insertion validity checks: no node goes inside itself, no
  text goes directly in a document, there is at most one element and one doctype per document, and
  so on. It also copies subtrees and grafts in the result of another parse.
- **`src/markup.rt`** is HTML fragment serialization (§13.3), for `innerHTML` and `outerHTML`.
- **`jspage`** is a command that parses a page, runs its scripts, and prints the result. With
  `--do` it follows a list of actions, on a virtual clock (`click SELECTOR`, `type SELECTOR TEXT`,
  `wait MS`, `show`), and answers the scripts' requests from files.
- **`browse --js`** runs the page in the pager on the real clock. Links, buttons, fields and
  elements with click listeners get numbers: `N` clicks one, `N TEXT` types into a field, and
  `w MS` waits. When the scripts change the page, the pager lays it out again. A timer can redraw
  the screen while the pager waits for a command.

`engine/build.sh` builds `engine.wasm` from a QuickJS-ng checkout and a wasi-libc sysroot, as W0
describes. The built engine is checked in (1.2 MB), so the browser can run scripts without that
toolchain.

## What is proved

The crate is `#![total]`, with no assumptions. Whatever numbers and bytes a script's engine sends,
answering them never panics, never reads or writes outside the engine's memory, and always ends.
Every walk of the tree is bounded by the number of nodes, so even a document that somehow stopped
being a tree couldn't make the browser loop. A document can have at most 4M nodes, and one string
sent to the browser at most 64 MB. The loop invariants are in `proofs/Invariants.antt`.

The run of a live page is in the proof too. `resume` always returns within its fuel, whatever the
engine does: each host call costs a unit, so a script that keeps calling the browser still pauses.
`settle` takes at most `MAX_STEPS` steps, and every queue has a limit (1,024 events, 64 requests).

A snapshot (below) is read as untrusted bytes: whatever a snapshot file holds, reading and
restoring it never panics or reads out of bounds, and each count and index in it is checked
against what it counts (`small` is proved never to return more than its bound). A snapshot that
fails a check is not used, and the engine starts as it would without one.

Ten planted bugs in `tests/planted_bugs.py` check that the proofs notice:
- a serializer loop that pushes a child before the first;
- a subtree copy with no step budget;
- an attribute split one byte past its end;
- a host call that costs no fuel;
- a lookup of a form control's state that reads one past the list;
- an event code that can overflow for a large node number;
- a page's scripts making one canvas more than the cap, and a canvas with twice the pixels allowed;
- a snapshot's counts read without their bound, and a memory chunk read past the snapshot's end.

All ten are refused.

**Not proved:** that the bindings do what the DOM standard says, or that the document is still a
tree after a script runs. Every change goes through the standard's own checks, in Rattle (a node
can't go inside itself, for example). The tests below check that they do their job.

## Starting from a snapshot

Running the prelude is most of what an empty page costs: about 0.3 s on the interpreter. It is
the same work for every page, so it is done once and saved. Until the prelude says it is
`READY` (call 49), the engine may ask nothing about the page. Any other call before then stops
it ("the engine asked about the page before it was ready"), so what it has done by then can't
depend on the page. `jspage --snapshot engine.wasm` runs the engine to there, with no page, and
saves it in `engine.wasm.snap`: its memory (the 4 KB pieces that aren't all zero), globals,
tables, segments, stack and frames. Then a page's engine is restored from that file and answers
`READY` as if it had run the prelude itself. The page's address and storage come after that, in
`__bind`, and so does whether `eval` is allowed. The arguments are read afresh, and the start
time is set then too.

`jspage`, `browse` and `gui` use `ENGINE.snap` when it is beside the engine. The test runners
make it first (`tests/snapshot.py`), and the installers and the Docker image ship it. A
snapshot names its engine, and the compiled code that the interpreter's own frames run in, by a
digest. A snapshot of another engine, or one whose frames don't fit this build's code, is not
used, and neither is one that is damaged. `jspage` says so on standard error. The digest guards against stale files, not
forged ones: it is FNV-1a, not a cryptographic hash, and a snapshot is trusted as much as the
engine file beside it. Even so, it is only data to the interpreter, which checks every access
in a snapshot as it does in any engine.

It makes an empty page 7× faster to start (0.29 s → 0.04 s), and the page tests 1.5× faster
(6.4 s → 4.4 s; 7.5 s before the interpreter's tuning, so 1.7× in all). The tests have grown
since; building with Rattle's O3 preset took them from 10.6 s to 6.6 s.
`tests/run_page_tests.py` runs three pages both ways and compares what they print. It also
checks that a snapshot cut short, one with a byte more, one with a memory piece past the
memory's end, and one of another engine are refused. And it checks that an engine that asks
about the page before it is ready is stopped (`tests/engines`).

## Tests

**Pages that build themselves.** `python3 tests/run_page_tests.py` runs the pages in
`tests/pages` and compares what they print, and the document they leave, in html5lib-tests' tree
format, with reviewed `.expected` files. The libraries come from npm the first time (`npm pack`)
and aren't checked in.

| Page | What it does | Time |
|---|---|---|
| `hello.html` | builds a list, reads `document.title`, `readyState` across the load events | 0.2 s |
| `todo.html` | clones a `<template>`, `dataset`, a `CustomEvent`, a `MutationObserver` | 0.3 s |
| `jquery.html` | jQuery 4.1.0: building with `$()`, `.data`, `.css`, `.addClass`, `.trigger('click')` | 0.9 s |
| `preact.html` | Preact 10.29 with hooks and htm: renders a list, `useEffect` and `setTimeout` update state | 0.4 s |
| `frame.html` | frames from the parser and from scripts load a KOI8-R document from the page's origin, one on another origin stays blank, `onload` attributes, `new URL()` | 0.2 s |
| `framescripts.html` | a frame runs its scripts (one fetched, one inline in strict mode) and its body's `onload`; their top-level `var`, `let`, `const`, `function` and `class` are live on `contentWindow` both ways; an error goes to the frame's `onerror`, not the page's | 0.2 s |
| `messaging.html` | `postMessage` to the window (and not to another origin); a `MessageChannel`; a port transferred and used on the other side; `DataCloneError`, `SyntaxError` and the port's illegal constructor | 0.1 s |
| `filereader.html`, `textdecoder.html` | `FileReader` as text, `ArrayBuffer` and data URL, a second read refused, `abort()`; `TextDecoder` labels, byte order marks, windows-1252, UTF-16, `fatal` and streaming | 0.1 s |
| `timers.html` | `setTimeout`'s order, nested ones 4 ms apart from the sixth on, `setInterval`, clearing, 900 timers set backwards, 2,000 messages; 5,000 listeners added and removed. As in Chromium | 1.8 s |
| `fragments.html` | fragments put in first, in the middle and last; all children replaced, with a range and an observer on them; the scripts in what is put in, in order, one taken out by another, and those in `innerHTML`, which don't run. As in Chromium | 0.1 s |
| `eventpath.html` | the path of events that bubble and that don't, with listeners and handler attributes all along it; `composedPath()`; one stopped on the way, one outside the document; queries before and after the document changes, `:scope`, `document.baseURI`. As in Chromium | 0.1 s |
| `queries.html` | 85 selectors, asked with `querySelectorAll`, `querySelector`, `matches` and `closest` of the document, of an element and of a tree outside it: names, attributes, form states, places among siblings, lists, combinators, pseudo-elements and invalid ones. As in Chromium | 0.7 s |
| `microtasks.html` | promise jobs run after each listener of an event the browser fires, but not between the listeners of a script's `click()` | 0.1 s |
| `shadowtree.html` | the tree the browser lays out (`--composed`): a closed root in its host's place, named slots with their assigned nodes and fallbacks, an unassigned child left out, a declarative root, manual assignment, shadow `<style>`s left out | 0.1 s |
| `shadowstyle.html` | a shadow tree's sheet rewritten and scoped: `:host`, `:host(.x)`, `::slotted()`, `@media` inside, a change sent again; then the styles `cssdump` computes for the composed tree, where the page's `#card p` doesn't reach the shadow tree's `p`, nor the tree's own `body p` (whose `body` is outside it; scoping only a selector's last compound fails it, tried) (it does with `css::cascade::in_shadow` ignored: planted bug, tried and reverted) | 0.2 s |
| `shadowdom.html`, `shadowdecl.html` | `attachShadow` and its errors; slot assignment and `assignedSlot`; an event's path and targets through a slot, a shadow root and its host; a non-composed event stopping at its root; `composedPath()` outside a closed root; `getRootNode({composed})`; `slotchange` in a microtask; declarative shadow roots, `clonable`, `setHTMLUnsafe` | 0.2 s |
| `ranges.html`, `selection.html` | live ranges through data changes, `splitText`, removal and `normalize`; extract, clone, delete, `insertNode`, `surroundContents`; `StaticRange`; the selection's direction, `extend`, `containsNode`, `deleteFromDocument`; a range in an `Attr` | 0.2 s |
| `fetchapi.html` | `Headers` (checked names, trimmed values, sorted iteration, `getSetCookie`), `Request` guards and errors, `Response` and its statics, bodies read once, `Blob`, a multipart `FormData` round trip, a `ReadableStream` body, a `data:` URL, a fetch of the page's own file, an aborted fetch | 0.3 s |
| `history.html` | `pushState` and `replaceState` (with `location` following), a fragment entry, the origin and clone checks, `back` and `forward` with `popstate` and `hashchange`, `structuredClone` with cycles | 0.2 s |
| `keys.html` | focus moving with clicks (`focus`, `blur`, `focusin`, `focusout` with `relatedTarget`), key events as keys are pressed (`keydown`, `keypress`, `keyup`, trusted), a key refused by its `keydown`, `beforeinput` and `inputType`, Enter's `charCode` | 0.2 s |
| `canvas.html` | `<canvas>` 2D: filled and cleared rectangles read back by `getImageData` (an antialiased half pixel, blue at half opacity over red), a circle whose coverage adds up to its area, a stroke, a transform with `save`/`restore`, `putImageData`, one canvas drawn on another, `Path2D` and `isPointInPath`, a resize that clears | 0.7 s |
| `storage.html` | `localStorage` from a storage file: the page's origin's item and not another's, items as properties, the quota's `QuotaExceededError`, `sessionStorage` apart, and the file it leaves | 0.2 s |
| `activation.html` | what a click does: a label's checkbox, a cancelled click put back, radio groups, a button's form submitted with its submitter, reset, a summary's details, `window.event`, a fragment link's `hashchange`, a `javascript:` link, a body's `onload` | 0.2 s |

All eleven match. `browse --js` lays out the todo and Preact pages as their scripts leave them.

**WPT `dom/nodes`.** `python3 tests/run_wpt_dom.py WPT_CHECKOUT` runs each test file through
`jspage`, with a `testharnessreport.js` that prints the results. Out of 255 files (the `.xhtml`,
`.svg` and `.xml` test files themselves are skipped: the runner loads test files as HTML):

- **13,750 of 13,932 subtests pass (98.7%)**, and 165 files pass completely. (It was 13,727 before `:checked` followed the markup, 13,714 before Shadow DOM, 13,594 before a real `Range` and transient mutation observers, 13,535 before the attribute and namespace fixes, 13,490 before `:enabled` and `:disabled`, 12,649 before processing instructions in HTML and their attributes, 11,623 of
  13,937 before the XML parser, attribute namespaces and the selector additions, and 7,883 of
  10,627 before frames loaded their documents.)
- 233 files report normally. 3 more report a harness timeout, and 1 a harness error.
- 11 report nothing. Most are crash tests with no subtests, and some need Shadow DOM or a
  frame's own scripts.
- The 6 `NodeList-static-length-getter-tampered` tests loop over a list of thousands of nodes far
  too often for an interpreter running at about 100× native, and run out of fuel or out of the
  runner's ten minutes; so does `name-validation`, which makes elements and attributes with
  every code point.

The subtest total only counts files that reported, so the 18 silent or unfinished files count
for nothing either way.

Where the remaining failures are:

- **Processing-instruction attributes** pass but for one subtest, which wants the HTML parser to put U+FFFD for a NUL in a processing instruction, which the standard's
  tokenizer states do not say.
- Selectors: `:checked` and `:target` never match (they would need the
  page's state, which the host doesn't see), and `:not()` takes compound selectors only.
- **Attributes with the same qualified name** (9 subtests in `attributes.html`, 3 in
  `Element-setAttribute`/`removeAttribute`): the browser's tree keys an element's attributes by
  qualified name, so `setAttributeNS` with a second namespace replaces the first rather than
  adding one.
- Smaller gaps: `TouchEvent` and the named properties of `HTMLCollection`.

**WPT `dom/ranges`.** `python3 tests/run_wpt_dom.py WPT_CHECKOUT dom/ranges` runs its 53
files. Before `Range` was the standard's live range, nearly every file that reported got 0. With
live ranges, `Selection`, frames that run their own scripts and Shadow DOM, **4,114 of the 4,135
subtests that report pass (99.5%)** (3,997 of 4,060 before Shadow DOM), and 36 files pass completely. That includes every `Range-mutations` file that
finishes, `cloneContents`, `extractContents`, `deleteContents`, `selectNode`, `collapse`,
`cloneRange`, `commonAncestorContainer`, `attribute-nodes` and `StaticRange-constructor`.

The denominator is smaller than the 8,239 reported before frames ran scripts: `insertNode` and
`surroundContents` then failed their 1,840 cases each at setup, and `cloneContents`,
`extractContents` and `deleteContents` were counted twice. Now those two files get past setup but
do not finish, so they report nothing. Where the rest are:

- **Too slow** (8 files that never finish in ten minutes, so they count for nothing):
  `compareBoundaryPoints`, `comparePoint`, `intersectsNode`, `isPointInRange` and
  `mutations-dataChange` compare every pair of a long list of points; `insertNode` and
  `surroundContents` run about 900 cases each; and `Range-set` runs out of fuel.
  `mutations-replaceData` (1,146 of 1,146, counted above) finishes only when it runs alone.

**WPT `dom/events`.** `python3 tests/run_wpt_dom.py WPT_CHECKOUT dom/events` runs the 101 files
the same way. The baseline, before any work on events, was 345 of 679 subtests (50.8%), with 44
files passing completely. Now **588 of 687 pass (85.6%)**; 578 of 679 before Shadow DOM. What
changed:

- **Activation behavior** (DOM §2.9) is part of dispatch: a click, from `click()`, from
  `dispatchEvent` or from the browser, finds its activation target (the target, or the nearest
  in its path that has one), changes a checkbox or radio button before the listeners run and puts
  it back if the click is cancelled, then does what that element does: `input` and `change`; a
  form submitted with a `SubmitEvent` that names its submitter, or reset; a link followed; a
  label's control clicked; a summary's details opened, with `toggle` after.
- A link to a fragment of the same page sets `location.hash` and fires `hashchange`; a
  `javascript:` URL runs its script.
- Event handler attributes: `onclick` and the rest read back the compiled content attribute; a
  body's or frameset's `onload`, `onerror`, `onscroll` (and the other window handlers) are the
  window's; a namespaced `onclick` attribute is not a handler.
- `window.event`; touch and wheel listeners on the window, document, root and body are passive
  unless asked not to be; `WheelEvent`, `SubmitEvent`, `KeyboardEvent`'s `isComposing`,
  `keyCode` and `charCode`; event constructors take `null` as their dictionary.

What still fails: frames that are not fully active (a removed frame's window keeps working), the
CSS animation and transition events (there are no animations), and a click on a
submit button in a form nested inside another form's button.

**WPT `fetch/api`.** The `headers`, `request`, `response`, `body`, `basic` and `abort` folders of
`fetch/api` run the same way (`run_wpt_dom.py WPT_CHECKOUT fetch/api/headers …`). Before the work
below, 269 of 1,270 subtests passed (21.2%), and 5 of 117 files completely. Now **1,026 of 1,514
pass (67.8%)**, and 49 files completely. (More files report now, so the total is larger.) The
Fetch Standard's objects are in `engine/fetch.js`:

- `Headers` with its guards: names and values checked, values trimmed, the forbidden request
  and response headers dropped, `no-cors` requests keeping only CORS-safelisted headers, and
  iteration sorted and combined with `Set-Cookie` kept apart.
- `Request`, with every `RequestInit` member checked as the standard says; `Response`, with
  `error()`, `redirect()` and `json()`; their bodies (`text`, `json`, `arrayBuffer`, `bytes`,
  `blob`, `formData`) read once, through a `ReadableStream`; `clone()` tees the stream.
- `Blob` and `File`, `FormData` with files, sent as `multipart/form-data` and parsed back.
- A `ReadableStream` with a default reader (no BYOB readers, no `WritableStream`).
- `fetch()` of `data:` URLs, and abort signals that reject a fetch or error its body.

Many of the remaining failures ask wptserve's Python handlers, which the runner serves as plain
files: the cache-mode tests, the CORS and header-inspection tests, and most of `basic`. The others
need BYOB readers, `textStream()`, blob URLs, or a service worker.

**Web Storage.** `localStorage` is the browser's: the `STORAGE` call reads and changes the
page's own origin's area (`Page::local`, from the `storage` crate), which the browser lends the
page while its scripts run and takes back when they wait. With no area lent (`jspage` without
`--storage`, or a page with an opaque origin), it is kept in memory, like `sessionStorage`.
Items are also the object's properties, by WebIDL's rules: a property set is an item set, and
an item is hidden by a property of the same name on `Storage.prototype`. Past the 5 MB quota,
`setItem` throws a `QuotaExceededError`. WPT `webstorage`: 622 of 1,293 subtests (48.1%) before,
**1,259 of 1,297** (97.1%) now. The rest need a second window or a frame on the same origin (`storage` events,
`window.open`) or a `BroadcastChannel`.

**Shadow DOM.** `engine/shadowdom.js` has `attachShadow` (open and closed, `named` and `manual`
slot assignment, `clonable`, `delegatesFocus`, `serializable`), `ShadowRoot` and the slot
element's `assignedNodes`, `assignedElements` and `assign`. A shadow root is a document fragment
in the browser's tree, linked to its host by the prelude, which tells the browser (`SHADOW`, and
`ASSIGN` for what `assign()` gave a slot). The browser lays out the composed tree
(`src/composed.rt`): a copy of the document with the same node numbers, so clicks and form
controls still find their nodes, in which a host's children are its shadow root's and a slot's are
the nodes assigned to it, or its own as fallback. It works out named slots itself, ignores a
shadow root it is told about that is not a parentless fragment of an HTML element outside it,
and lays out the document as it is if the result would have a cycle (`jspage --composed` prints
this tree). Events follow DOM §2.9 across
the boundaries: the path goes through slots and hosts, targets and related targets are
retargeted, an event that isn't `composed` stops at its shadow root, and `composedPath()` hides
what is inside closed trees. Slots' assigned nodes are worked out after each change to the tree
they could depend on, and a slot whose list changed gets `slotchange` in a microtask.
`<template shadowrootmode>` becomes a declarative shadow root when the page is bound (after its
parse, not during it) and in `setHTMLUnsafe`. WPT `shadow-dom`: 298 of 775 subtests passed
before, **642 of 793 now**. Most of what fails needs layout (`elementFromPoint`, `offsetParent`
across shadow boundaries, `caretPositionFromPoint`), test-driver input, focus navigation, or
custom element upgrades.

Shadow trees' style sheets are scoped. The cascade knows no shadow trees, so the prelude
rewrites each `<style>` in one and sends it (`SHADOW_CSS`), and the composed tree marks its
elements: each one of shadow tree R gets `hognose-scope="R"`, R's host `hognose-host="R"`, and
the nodes R's slots were assigned `hognose-slot="R"`. In the sheet, `:host` and `:host(X)` match
the host's mark, `:host-context(X)` an `X` above it, `::slotted(X)` an assigned `X`, and every
other compound gets the tree's mark (so in `.a p` both must be in the tree); `@media`, `@supports`, `@layer` and `@container`
blocks are rewritten too. The document's own rules don't reach elements with a scope mark
(`css::cascade::in_shadow`), though inherited values still flow down from the host. What is not
right yet: `::part` and `:host-context` across several levels are not supported; shadow
and the inspector shows the marks as attributes. The browsers read the sheets again each time
they lay a live page out (`loader::refresh_sheets`), so a sheet added or changed later applies.

**Messaging, files and text.** `engine/messaging.js` has `window.postMessage` (a task firing a
trusted `message` at the window, dropped unless the target origin is `*`, `/` or the page's) and
`MessageChannel`, whose ports keep their messages until started and deliver each as a task.
Messages are copied by the structured clone, and a port in the transfer list moves to the other
side with the messages waiting in it; `structuredClone` takes a transfer list too.
`BroadcastChannel` sends a copy of each message to every other open channel of the same name in
the page, a task each, in the order the channels were made; a channel closed before its task
runs gets nothing. Channels reach the page's workers too, which run in the same engine, but not
another tab.
`engine/filereader.js` reads a `Blob` as text, a data URL, an `ArrayBuffer` or a binary string,
with `loadstart`, `progress`, `load` and `loadend` in their order and `abort()`. Text is decoded
by the browser's decoders (`web::encoding`, through the `DECODE_BYTES` call), so `TextDecoder`
knows every label of the Encoding Standard and decodes the single-byte encodings, UTF-8, UTF-16
and x-user-defined as the standard does, with `fatal`, `ignoreBOM` and streaming. The East Asian
multi-byte encodings (Big5, GBK, Shift_JIS and the rest) are decoded as UTF-8. A listener the
browser calls (an event from a task, not from a script's `dispatchEvent`) is followed by the
promise jobs it queued, as HTML's "clean up after running script" says.

WPT, before and now: `webmessaging` 10 of 36 subtests, now 32 of 37; `FileAPI` (with
`reading-data-section`, `FileReader` and `blob`) 271 of 415, now 359; `encoding` (the folder's
own files) 304 of 4,898, now 4,086 of 4,562; `webmessaging/broadcastchannel` 0 of 56, now 22 of
58 (23 with workers). What is left there: shared and service workers, frames on other
sites or detached, the multi-byte encodings, and `encodeInto`.

**Workers.** `engine/workers.js` has dedicated workers. Each runs in a realm of its own: the
engine makes a QuickJS context in the page's runtime (`__realm`, `__evalIn` in `engine.c`), with
its own built-ins and global object, and the prelude makes that global the worker's scope:
`postMessage`, `onmessage`, `close()`, timers, `importScripts`, `location`, `navigator`, and the
APIs a worker has (`fetch`, `XMLHttpRequest`, `TextDecoder`, `Blob`, `FileReader`, channels and
ports; no `document`). Messages are copied by the structured clone into the receiving realm, so
an array the page sends is the worker's own `Array`; ports in the transfer list move. Messages
sent before the script has run wait for it. An uncaught error goes to the worker's `onerror`,
then, unless that cancels it, to an `ErrorEvent` at the `Worker` (an error inside the worker's
own handler goes straight there); a script that doesn't parse, or fails to load, fires a plain
`error` event. `terminate()` drops the worker's timers and messages. A worker's script comes
from the page's origin or from a `blob:` or `data:` URL; `URL.createObjectURL` keeps a blob for
its URL (`fetch` reads it too). What is not real: the worker runs on the page's event loop,
between the page's tasks, not on a thread of its own, so a busy worker holds the page up; its
APIs are the page's (their objects come from the page's realm); `importScripts` takes `blob:` and
`data:` URLs only; and there are no module, shared or service workers. WPT `workers` and
`webmessaging/broadcastchannel` (their folders, without `modules`): 23 of 396 subtests before,
**150 of 414** now; most of the rest need `SharedWorker`, frames, modules or a second host.

**XMLHttpRequest.** `engine/xhr.js` follows the XMLHttpRequest Standard's states and send flag:
`open()` checks the method and URL, `setRequestHeader()` drops forbidden headers and combines
repeated ones, `readystatechange` fires for each state (`LOADING` only for a body that has
bytes), progress events fire on the request and on `upload`, and `timeout` and `abort()` run
the request error steps. The body comes from the browser byte for byte (`RAW`,
`frame_text::raw_body`), so the response types `arraybuffer` and `blob` keep it exact; text is
decoded by a byte order mark, else by the charset of the type `overrideMimeType()` gave or the
response's, else as UTF-8 (`json` always as UTF-8), and `responseXML` parses an XML type (or
HTML, for `responseType = "document"`). Not done: synchronous requests (they run as
asynchronous ones), response headers other than `Content-Type`, and `blob:` URLs. WPT `xhr`
57 of 475 subtests before, **92 of 474** now; most of the rest need wptserve's Python handlers,
a second host, workers or synchronous requests.

**Room for the document** (`src/room.rt`). The embedder says how many bytes of nodes, text and
attributes the scripts may keep in the page (`room::set`; no bound unless it does). Each call that
would add some is charged first, and one there is no room for changes nothing and throws
`InternalError: out of memory`, which scripts can catch. What is charged is proved never to pass
the room. Text and attributes written over are given back once they come to an eighth of it; nodes
never are, as in the rest of this crate. The page `full.html` runs with `jspage --room`.

**Canvas.** `engine/canvas.js` keeps a 2D context's state (styles, the transform, `save` and
`restore`, the path) and turns paths into polygons in device pixels: arcs, ellipses and curves
become lines about a pixel long, and a stroke becomes a rectangle along each segment and a disc
at each join, all wound one way so that they fill as their union. The host (`src/canvas.rt`, the
`CANVAS` call) keeps each canvas's pixels and fills the polygons with the font crate's
antialiasing rasterizer (`font::scan`, as FreeType's), blending source over. The GUI paints a
canvas's pixels as the element's picture. A page has at most 64 canvases, each at most 2²²
pixels, and that is proved (`resize`, `call`); together they hold at most 2²⁶ pixels, and with the
page's images no more bytes than the browser has room for (`Page::pixel_room`, 160 MiB at most in
`gui`), a canvas counted twice, since the window keeps the picture it last drew of it: `fits` is
proved, and `run_gui_light_tests` tests it. Their pixels are shared with what the
window draws until the page draws on them again.

**Text on canvases.** `fillText`, `strokeText` and `measureText` use the browser's fonts. The
page's `fonts` come from `gui`, and from `jspage --fonts DIR`. `canvas.js` reads the `font`
shorthand (style, weight, size in any unit, family) as one of the six DejaVu faces: sans, serif
or mono, each regular or bold. Generic and common family names are mapped to those faces. The
host (`CANVAS` 6, `text`) lays the string out: each character in the face, or else the first font
that has it, at its advance and the `kern` table's kerning. It answers the outlines' points, and
`canvas.js` places them for `textAlign`, `textBaseline` (with Chromium's em box for `top` and
`middle`), `maxWidth` and the transform. It fills them as one path, or strokes them. The answer
is proved bounded, at most 2²⁰ numbers, whatever the script asks.

**Gradients.** `createLinearGradient`, `createRadialGradient` (two circles, the cone past them
included) and `createConicGradient` paint fills, strokes and text. `canvas.js` sends the
gradient's kind and geometry, the inverse of the transform, and its stops as a ramp of 256
colours, which are interpolated without premultiplying and multiplied by `globalAlpha`. The host
(`src/gradient.rt`, `CANVAS` 7) takes each pixel's centre back to the gradient's space. In
floats, it finds the pixel's place on the ramp, padded at the ends. A degenerate gradient gives
a NaN, and that pixel is left unpainted. The code is total, and every ramp read is in bounds.

**Images.** `new Image()` and `<img>` load as they do in a browser. One loads when a script
sets its `src` or `crossOrigin`. One the parser made loads when a script first asks about it:
its size, `complete`, `decode()`, a `load` listener or handler attribute, or `drawImage`. Then
come `naturalWidth`, `naturalHeight`, `currentSrc`, and a `load` or `error` event. The script
asks with `FETCH`, flagged as an image. The embedder fetches it under the page's `img-src`,
from any origin without `crossOrigin`, or only as CORS allows with it. It hands the bytes to
`images::response`, which decodes and keeps them. Scripts never see an image's bytes: they get
its number and size only. A page keeps at most 256 images in 256 MiB, and that is proved
(`images::add`).

`drawImage` (every form, any transform, smoothed or not) and `createPattern` (`repeat`,
`repeat-x`, `repeat-y`, `no-repeat`, `setTransform`) fill the destination with another
picture's pixels (`src/sample.rt`, `CANVAS` 5). The source is a canvas or a kept image. Each
pixel's centre is taken to the source and sampled, bilinearly on premultiplied colours as Skia
does, or at the nearest pixel. Edges are clamped for `drawImage` and repeated or left clear for
a pattern.

An image from another origin, unless CORS allowed it, is tainted, and so is any canvas it is
drawn on. A canvas drawn from a tainted canvas is tainted too, and a resize doesn't clear the
taint. `getImageData`, `toDataURL` and `toBlob` then throw a `SecurityError`. The host refuses
the read itself (`canvas::read`, and `canvas::file` for the PNG): each is proved to give no
pixels of a tainted surface. That a
draw passes the taint on is code and tests (`images.html`, a live session across two origins),
not a proof.

**Files.** `toDataURL` and `toBlob` give a PNG, whatever type is asked for, as a browser
does for types it doesn't write. The host encodes it (`encode.rt`): 8-bit RGBA, no filters,
stored deflate blocks, so the file is about the size of the pixels. Its Adler-32 is the vendored
zlib's, proved against RFC 1950, and the CRC-32 is the PNG decoder's. That the file decodes to
the pixels is tested, not proved: Pillow decodes three of the Chromium drawings to exactly
`getImageData`'s bytes, and `images.html` reads one back through our decoder.

**Clipping.** `clip()` (of the path, or of a `Path2D`) keeps a coverage mask on the host's
surface (`CANVAS` 9). Each `clip()` multiplies the mask by the path's antialiased coverage, so
clips intersect. Every fill, stroke, text, image and `clearRect` is then weighed by the mask.
`save` keeps the list of clip paths, and `restore` makes the host's mask again from the paths it
brings back.

**Strokes.** A stroke is a rectangle along each segment, plus its joins and caps. A round join
or cap is a disc. A miter join is the corner past the outer edges, or a bevel past
`miterLimit`. `setLineDash` and `lineDashOffset` cut the path into dashes first, scaled with
the transform, and each dash gets its caps.

**Colors.** `fillStyle`, `strokeStyle`, `shadowColor` and a gradient's stops take every CSS color,
read by the host as the page's own are (`css/src/color.rt`). `currentcolor` is black, and the system
colors are those of a light page (those that Chromium refuses alone, such as `AccentColor`, are refused). A gradient with a color that isn't of the old kinds is blended in Oklab, as
in Chromium.

**Compositing.** `globalCompositeOperation` takes every Porter-Duff operator (`source-over`,
`-in`, `-out`, `-atop`, the `destination-` four, `lighter`, `copy`, `xor`) and the separable
blend modes (`multiply` to `exclusion`) and the non-separable ones (`hue`, `saturation`,
`color`, `luminosity`), in `composite.rt`. The arithmetic is premultiplied,
in whole numbers. For the operators that change what a shape doesn't cover (`source-in`,
`source-out`, `destination-in`, `destination-atop`, `copy`) the whole canvas within the clip
is drawn.

**Shadows.** A drawing with a shadow first puts its opacity in a mask around it (`shadow.rt`).
The mask is blurred by three box blurs on each axis, whose radii the script works out to come
near a Gaussian of deviation `shadowBlur / 2`. It is then composited in `shadowColor`, moved
by the offsets (in device pixels), and only then is the drawing drawn. The operators that
change what a shape doesn't cover draw no shadow.

**Fill rules.** `fill`, `clip` and `isPointInPath` take `'nonzero'` or `'evenodd'`; any other
string is a TypeError. Even-odd is FreeType's fold of the swept coverage
(`font::scan::render_even_odd`).

`tests/run_canvas_tests.py` draws 73 cases in Chromium (given the same DejaVu files and the same
picture) and compares every channel premultiplied: each colour times its opacity, as it shows.
A colour at opacity 1 to 4 out of 255 is mostly rounding, which browsers do in different orders.
Each case is at least 99% the same within 32 of 255. The
cases are faces, kerning, alignment, baselines, colour, strokes, rotation, scaling, `maxWidth`,
accents and Greek, eight gradients, and eleven `drawImage` and pattern drawings: at size, at
fractional positions, scaled up (smoothed or not) and down, rotated, part of the picture,
flipped, at half alpha, patterns of each repetition with a transform, and a canvas drawn on
another. There are also four clips: a circle, two intersected and then restored, a rotated
rectangle over an image and text, and `clearRect` in a clip. Six strokes cover miter joins,
bevel and round joins and a miter past its limit, square caps, dashes with offsets, dots from
zero-length dashes, and dashes under a scale. Each of the 24 other operators draws over a
fill and an image, and one more is clipped and restored. Five shadows are offset, blurred (as
far as 30), of text and strokes, of a rotated image, and at half `globalAlpha`. Two more fill and clip by even-odd. Eight `measureText` cases agree: the width within 0.1 px, and the bounding boxes
exactly.

**Content Security Policy.** The page's policy (`Page::csp`, set by the loader from its headers
and `<meta>` elements) is asked through the `POLICY` call before an inline script that a script
inserted runs, by its nonce, and before an event handler attribute is compiled or a
`javascript:` URL runs (`inlineAllowed` in `engine/dom.js`). With `b` 1 it answers whether code
may be made from strings; if not, the page's `eval`, `Function` and the async and generator
function constructors are replaced by ones that throw, and string timers don't run (the engine
keeps the real ones for its own page scripts and handlers). The loader checks the page's own
scripts, styles, images and requests (see `csp/README.md`).

**CORS.** A script's request to another origin goes by the Fetch Standard's CORS protocol
(`loader::script_fetch`): `Origin` is sent, cookies go only with the `include` credentials mode,
and a request that isn't simple (a method other than `GET`, `HEAD` and `POST`, or a content type
a form can't send) waits for an `OPTIONS` preflight that allows its method and content type. Its
response reaches the script only as a `cors::Readable` (by `respond`, the only way a response
is queued: `push_event` is proved to drop one), which only `cors::readable` makes, if
`cors::admit` says so, and that is proved to be only for the
page's own origin, or for a response whose `Access-Control-Allow-Origin` is not empty, is not `*`
with credentials, and comes with `Access-Control-Allow-Credentials: true` when credentials went.
This also closes a hole: a request to the page's own origin that redirected to another one used
to give the script that origin's response. `fetch`'s `mode: 'same-origin'` refuses other
origins. Tested by a live session against two origins on loopback (`run_live_tests.py`).

**Session history.** `engine/history.js` keeps the document's own entries: `pushState` and
`replaceState` (their URL resolved and kept to the document's origin, their state copied by a
real `structuredClone`), fragment navigations, and `back`, `forward` and `go`, which fire
`popstate` (and `hashchange` when only the fragment differs) in a task. `location` and
`document.URL` follow the entry. WPT `html/browsers/history/the-history-interface`: 31 of 137
subtests before, **78 of 137** now. Most of the rest load documents into frames, which (when
this was measured) did not run their scripts. `the-location-interface` is 33 of 211 (31 before),
for the same reason. The entries
are the page's: the pager's and the window's back go to the previous page they loaded, and a
URL pushed is not shown as the page's address.

## What's missing

- **CORS is partial.** A request to another origin carries `Origin`, cookies only with
  `credentials: 'include'` (or `withCredentials`), and a preflight when it isn't simple; its
  response reaches the script only if `cors::admit` allows it. The scripts' own request headers
  are still not sent (only `Content-Type`), so a preflight asks only for the method and the
  content type. There is no preflight cache, `no-cors` is treated like `cors` (a refused
  response is a network error, not an opaque one), the redirects on the way are not checked one
  by one (only the last response, against `null` if a redirect tainted it), and scripts see no
  response headers but `Content-Type`. The browser sends requests when the scripts wait, one at
  a time.
- **Canvas is partial.** Text is drawn in the six DejaVu faces only: other families map to them,
  there is no `@font-face`, no shaping (Arabic letters stand alone), no `letterSpacing`, and in
  `jspage` without `--fonts` none is drawn (`measureText` guesses from the size). `drawImage`
  takes canvases and images, not videos or `ImageBitmap`s. A pattern from a canvas reads that
  canvas when it is drawn with, not when it was made. Scaling down samples bilinearly with no
  mipmaps. The operators that change what a shape
  doesn't cover draw no shadow, a stroke under a skewing transform has one width,
  `toDataURL` writes only PNG, and uncompressed. The text browser doesn't show canvases.
- **Input is partly coarse.** In the window, a key typed into a field fires `keydown`,
  `keypress`, `beforeinput`, `input` and `keyup`, and a click moves the focus; the pager types a
  whole value at once, with `input` and `change` only. There is no mouse movement (no
  `mouseover`, no `:hover`), no Tab between fields, and no IME composition. Enter submits a form
  only when it has a submit button, or one text field.
- **`localStorage` is kept** in the browser's store, one area an origin (scheme, host and port;
  every `file:` page shares one), and in a file with `--storage FILE`. There is no `storage`
  event, since one page runs at a time. `sessionStorage` lasts as long as the page.
- **A busy script** runs for a slice of fuel (about six seconds) each time something happens, and
  goes on at the next. The pager never waits for it longer than that.
- **Named access** (`myId.onclick = ...` for an element with `id="myId"`): before each script,
  every id in the document becomes a window property. Ids that appear later are seen only by later
  scripts.
- In a dump, and in `jspage`, timers run on a virtual clock that jumps to each timer in turn, up to
  60 seconds after the last action.
- **No layout APIs**: `getBoundingClientRect` and friends give zeros, and `getComputedStyle` gives
  the inline style.
- **XML** is parsed by the `xml` crate (`PARSE_XML`), for `DOMParser` with an XML type and for a
  frame whose response is `text/xml`, `application/xml` or `+xml`. Its documents are
  `XMLDocument`s (an XHTML one is a `Document`) with the type as `contentType`.
- **Frames load documents and run their scripts.** An `iframe` or `frame` whose `src` is on the
  page's origin, when it is connected or its `src` changes, asks the browser for it; the body is
  decoded by the host as a page is (`DECODE`: `web::encoding`'s sniffing, so `characterSet` is
  the document's encoding), parsed as HTML or as XML by its type, and put in the frame before
  its `load`, and the window's `load` waits for the frames. Before that `load`, the document's
  scripts run in order (those with a `src` fetched from the page's origin), then its body's
  `onload`. They run in the page's engine with the frame's window as their global scope, and
  what each declares at its top level is a live property of that window (a scanner finds the
  names, `frames.js`), so `contentWindow.f()` and `contentWindow.x = 1` reach them. It is not a
  realm of its own: the frame has the page's built-ins (`Array`, `Node`), and it has no
  `location` of its own beyond its URL. Its uncaught errors go to its own `onerror`. A
  frame with no `src`, or one on another origin, keeps a blank document.
- **Elements in other namespaces** are kept in the `html` crate's `Ns::Other`, with the namespace
  URI and qualified name in the element's name. **Processing instructions**, from the HTML
  parser, the XML parser or a script, are comments in the browser's tree whose data is NUL, the
  target, NUL and the data. The prelude takes the mark off for scripts, and `innerHTML` writes one
  as `<?target data>`. Their pseudo-attributes (`getAttribute`, `setAttribute`, `toggleAttribute`
  and the rest, DOM §4.13) are parsed from the data as xml-stylesheet's rules say, in `pi.js`.
  **CDATA sections** are text nodes in the browser's tree, which the prelude marks; serializing
  writes them back as text.
- Shadow trees are laid out but not styled on their own (see **Shadow DOM**); no custom element upgrades, no module scripts, and no `document.write` while the
  page is parsing (it appends instead).
- **Attribute namespaces**: the browser's tree keeps only an attribute's qualified name, so the
  prelude keeps the namespace and prefix of those that have one (from `setAttributeNS`,
  `createAttributeNS` and the XML parser's declarations) in a side table.
