# jsdom: the DOM for page scripts

W4 and W5 of [JS_PLAN.md](../JS_PLAN.md). Page scripts run in QuickJS-ng, compiled to WebAssembly, on the
verified interpreter ([`wasm`](../wasm/README.md), with [`wasi`](../wasi/README.md)'s calls). This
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
  It runs the prelude, then each script in document order, then `DOMContentLoaded` and `load`.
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
- **`src/lib.rt`** answers the calls: about 40 operations, such as reading a node's kind, parent,
  children, name, attributes or text, creating nodes, inserting and removing them, cloning,
  serializing, parsing a fragment or a document, running selectors (the `css` crate's matcher), and
  parsing URLs (the `web` crate's parser). It also runs the engine:
  - `Live` keeps the engine's store and thread between steps;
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

Six planted bugs in `tests/planted_bugs.py` check that the proofs notice:
- a serializer loop that pushes a child before the first;
- a subtree copy with no step budget;
- an attribute split one byte past its end;
- a host call that costs no fuel;
- a lookup of a form control's state that reads one past the list;
- an event code that can overflow for a large node number.

All six are refused.

**Not proved:** that the bindings do what the DOM standard says, or that the document is still a
tree after a script runs. Every change goes through the standard's own checks, in Rattle (a node
can't go inside itself, for example). The tests below check that they do their job.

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

All five match. `browse --js` lays out the todo and Preact pages as their scripts leave them.

**WPT `dom/nodes`.** `python3 tests/run_wpt_dom.py WPT_CHECKOUT` runs each test file through
`jspage`, with a `testharnessreport.js` that prints the results. Out of 255 files (the `.xhtml`,
`.svg` and `.xml` ones are skipped, since there is no XML parser):

- **11,623 of 13,937 subtests pass (83.4%)**, and 124 files pass completely. (Before frames
  loaded their documents it was 7,883 of 10,627: tests that wait for a frame's `load` with its
  document now report subtests they never reached.)
- 232 files report normally. 5 more report a harness timeout, and 1 a harness error.
- 11 report nothing. Most are crash tests with no subtests, and some need Shadow DOM or a
  frame's own scripts.
- The 6 `NodeList-static-length-getter-tampered` tests loop over a list of thousands of nodes far
  too often for an interpreter running at about 100× native: they run out of fuel, or out of
  the runner's ten minutes.

The subtest total only counts files that reported, so the 17 silent or unfinished files count
for nothing either way.

Where the remaining failures are:

- **Processing-instruction pseudo-attributes** (about 870 subtests): a new, tentative part of the
  DOM standard, not done.
- **XML documents loaded into iframes** (about 500 in `Document-createElement` and
  `Document-createElementNS`): with no XML parser, those frames are parsed as HTML.
- **Attribute namespaces and prefixes** (`case.html`, `attributes.html`, about 230): attributes
  keep only their qualified name.
- Smaller gaps: `createEvent` for rare interfaces, `Range` editing (`deleteContents` and its
  friends are stubs), Shadow DOM, the named properties of `HTMLCollection`, and `:disabled`.

## What's missing

- **Requests go only to the page's own origin.** A request to another one fails, as if no
  server allowed it by CORS. The browser sends requests when the scripts wait,
  one at a time.
- **Input is coarse**: a click, or a whole value typed into a field, then `input` and `change`.
  There are no key events, no focus moves, and no mouse movement. Enter at the end of `N TEXT`
  submits a form only when it has one text field and no submit button.
- **A busy script** runs for a slice of fuel (about six seconds) each time something happens, and
  goes on at the next. The pager never waits for it longer than that.
- **Named access** (`myId.onclick = ...` for an element with `id="myId"`): before each script,
  every id in the document becomes a window property. Ids that appear later are seen only by later
  scripts.
- In a dump, and in `jspage`, timers run on a virtual clock that jumps to each timer in turn, up to
  60 seconds after the last action.
- **No layout APIs**: `getBoundingClientRect` and friends give zeros, and `getComputedStyle` gives
  the inline style.
- **No XML parser.** `new Document()`, `createDocument` and `DOMParser` for XML give XML
  documents that scripts can build, but nothing parses XML text.
- **Frames load documents but don't run them.** An `iframe` or `frame` whose `src` is on the
  page's origin, when it is connected or its `src` changes, asks the browser for it; the body is
  decoded by the host as a page is (`DECODE`: `web::encoding`'s sniffing, so `characterSet` is
  the document's encoding), parsed as HTML (an XML document too), and put in the frame before its
  `load`. The frame's scripts don't run, and it has no `location` of its own beyond its URL. A
  frame with no `src`, or one on another origin, keeps a blank document.
- **Elements in other namespaces** are kept in the `html` crate's `Ns::Other`, with the namespace
  URI and qualified name in the element's name. **Processing instructions** and **CDATA sections**
  are comment and text nodes in the browser's tree, which the prelude marks. Serializing writes them
  back as comments and text.
- No Shadow DOM, no custom element upgrades, no module scripts, and no `document.write` while the
  page is parsing (it appends instead).
- Attribute namespaces are only partly kept (`setAttributeNS` stores the qualified name).
