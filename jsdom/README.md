# jsdom: the DOM for page scripts

W4 of [JS_PLAN.md](../JS_PLAN.md). Page scripts run in QuickJS-ng, compiled to WebAssembly, on the
verified interpreter ([`wasm`](../wasm/README.md), with [`wasi`](../wasi/README.md)'s calls). This
crate is the other side of the DOM bindings. The document stays in the browser, as the `html`
crate's `Dom`. The engine only ever holds node numbers. Each read or change of the page is one
call of the engine's import `dom.call`, which this crate answers.

```
bazel build -c opt //jspage
bazel-bin/jspage/jspage jsdom/engine/engine.wasm page.html     # the scripts' output, then the page
bazel-bin/browse/browse --js --engine jsdom/engine/engine.wasm URL
```

## The pieces

- **`engine/engine.c`** is a small C program over QuickJS-ng. It declares the import, offers it to
  JavaScript as `__dom`, `__doms` (string answers) and `__doml` (lists of nodes), and runs the page.
  It runs the prelude, then each script in document order, then `DOMContentLoaded` and `load`, then
  the timers. Promise jobs run after each of these steps.
- **`engine/dom.js`** is the prelude, compiled into the engine as bytecode. It gives the numbers
  their DOM shape: `Node`, `Element` and the HTML element classes, `Document`, `Text`, `Comment`,
  `DocumentFragment`, live `NodeList` and `HTMLCollection`, `classList`, `dataset`, `style`, events
  with capture and bubbling, `MutationObserver`, `innerHTML`, `URL` and the rest of what pages
  expect from `window`. Every change to the document goes through it, so it can cache child lists
  and know when they go stale.
- **`src/lib.rt`** answers the calls: about 35 operations, such as reading a node's kind, parent,
  children, name, attributes or text, creating nodes, inserting and removing them, cloning,
  serializing, parsing a fragment or a document, running selectors (the `css` crate's matcher), and
  parsing URLs (the `web` crate's parser).
- **`src/edit.rt`** holds the DOM's pre-insertion validity checks: no node goes inside itself, no
  text goes directly in a document, there is at most one element and one doctype per document, and
  so on. It also copies subtrees and grafts in the result of another parse.
- **`src/markup.rt`** is HTML fragment serialization (§13.3), for `innerHTML` and `outerHTML`.
- **`jspage`** is a command that parses a page, runs its scripts, and prints the result.
  `browse --js` does the same inside the browser and lays out the page as the scripts leave it.

`engine/build.sh` builds `engine.wasm` from a QuickJS-ng checkout and a wasi-libc sysroot, as W0
describes. The built engine is checked in (1.2 MB), so the browser can run scripts without that
toolchain.

## What is proved

The crate is `#![total]`, with no assumptions. Whatever numbers and bytes a script's engine sends,
answering them never panics, never reads or writes outside the engine's memory, and always ends.
Every walk of the tree is bounded by the number of nodes, so even a document that somehow stopped
being a tree couldn't make the browser loop. A document can have at most 4M nodes, and one string
sent to the browser at most 64 MB. The loop invariants are in `proofs/Invariants.antt`.

Three planted bugs in `tests/planted_bugs.py` check that the proofs notice:
- a serializer loop that pushes a child before the first;
- a subtree copy with no step budget;
- an attribute split one byte past its end.

All three are refused.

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

All four match. `browse --js` lays out the todo and Preact pages as their scripts leave them.

**WPT `dom/nodes`.** `python3 tests/run_wpt_dom.py WPT_CHECKOUT` runs each test file through
`jspage`, with a `testharnessreport.js` that prints the results. Out of 255 files (the `.xhtml`,
`.svg` and `.xml` ones are skipped, since there is no XML parser):

- **7,875 of 10,627 subtests pass (74.1%)**, and 114 files pass completely.
- 231 files report normally. 6 more report a harness timeout, and 1 a harness error.
- 11 report nothing. Most are crash tests with no subtests, and some need iframes or Shadow DOM.
- 6 run out of fuel: the `NodeList-static-length-getter-tampered` tests, which loop over a list
  of thousands of nodes far too often for an interpreter running at about 100× native.

The subtest total only counts files that reported, so the 17 silent or out-of-fuel files count
for nothing either way.

Where the remaining failures are:

- **Processing-instruction pseudo-attributes** (about 870 subtests): a new, tentative part of the
  DOM standard, not done.
- **Encodings in frames** (`Document-characterSet-normalization`, about 640): each test loads a
  frame in one of the Encoding Standard's encodings and reads `characterSet`. Frames are blank,
  and `characterSet` is always UTF-8.
- **XML documents loaded into iframes** (about 500 in `Document-createElement` and
  `Document-createElementNS`): with no XML parser, those frames stay blank.
- **Attribute namespaces and prefixes** (`case.html`, `attributes.html`, about 230): attributes
  keep only their qualified name.
- Smaller gaps: `createEvent` for rare interfaces, `Range` editing (`deleteContents` and its
  friends are stubs), Shadow DOM, the named properties of `HTMLCollection`, and `:disabled`.

## What's missing

- **Timers** run after the load event on a virtual clock, which jumps to each timer in turn, up to
  60 virtual seconds or 10,000 callbacks. W5 will run them from the pager's loop as time passes.
- **No network for scripts**: `fetch` and `XMLHttpRequest` fail (W5).
- **No input events yet**: nothing clicks or types into the page (W5).
- **No layout APIs**: `getBoundingClientRect` and friends give zeros, and `getComputedStyle` gives
  the inline style.
- **No XML parser.** `new Document()`, `createDocument` and `DOMParser` for XML give XML
  documents that scripts can build, but nothing parses XML text. An `iframe` gets a blank HTML
  document and fires `load`.
- **Elements in other namespaces** are kept in the `html` crate's `Ns::Other`, with the namespace
  URI and qualified name in the element's name. **Processing instructions** and **CDATA sections**
  are comment and text nodes in the browser's tree, which the prelude marks. Serializing writes them
  back as comments and text.
- No Shadow DOM, no custom element upgrades, no module scripts, and no `document.write` while the
  page is parsing (it appends instead).
- Attribute namespaces are only partly kept (`setAttributeNS` stores the qualified name).
