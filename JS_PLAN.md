# JavaScript for hognose, through a verified WebAssembly sandbox

The plan: write a **WebAssembly interpreter in Rattle**, proved never to crash and never to touch
memory outside a module's own sandbox. Then run an **existing JavaScript engine compiled to
Wasm** inside it (QuickJS-ng), and give that engine the page through **DOM bindings written in
Rattle**.

The engine isn't verified, but it doesn't need to be for the safety claim. A bug or an exploit in
it stays inside the Wasm instance: it can corrupt the engine's own heap, but not the browser.
Anything it does to the page goes through host functions that are themselves proved total.

The claim this aims at:

> Page scripts run in a WebAssembly sandbox whose interpreter is proved memory-safe and
> panic-free, and every run of a script returns to the browser within a fuel budget.

## Why not the other ways

| Option | Safety story | Cost | Verdict |
|---|---|---|---|
| A JS engine written in Rattle | the strongest: the engine itself is proved | years: ES2024 semantics, a GC, regexps, `Date`, `Intl`… | not now |
| A verified small subset of JS | strong, but only for the subset | months, and real pages use far more than any small subset | no: it wouldn't run real scripts |
| A native engine in a helper process, like the `https:` helper | process isolation only: a bug in a native engine is a native exploit | small to start | a fallback, outside the proof boundary |
| **An existing engine on a verified Wasm interpreter** | **the sandbox is proved; the engine is contained** | several phases, each testable on its own | **the plan** |

WebAssembly on its own doesn't run pages: pages ship JavaScript. Wasm is the sandbox, and the JS
engine runs inside it.

## What was checked before writing this

- **Floats work, with one wrinkle.** Rattle has `f32` and `f64` with `to_bits`/`from_bits`,
  `sqrt`, `floor`, `ceil`, `trunc`, `round_ties_even`, `copysign`, `min` and `max`. Plain float
  arithmetic must be *proved* never to make a NaN, which an interpreter can't do. The way out is
  `core::num::MaybeNan<f64>`: arithmetic with no precondition, where a NaN's sign and payload are
  unspecified. Wasm leaves NaN payloads open too (canonical and arithmetic NaNs), so this fits. Wasm's
  `min`/`max` (NaN-propagating, `-0 < +0`) differ from Rust's, so they are written by hand.
- **The toolchain is here.** Clang 18 and `wasm-ld` are installed and target `wasm32`. A C
  library for Wasm (wasi-libc) isn't packaged, but its repository is reachable over git and
  builds with this clang.
- **Sources are reachable.** QuickJS-ng (MIT) and the official Wasm spec test suite
  (`WebAssembly/testsuite`, Apache-2.0) can be fetched over git.
- **Speed should be acceptable.** Rattle's output runs within 1–3× of hand-written Rust
  (`html5tok` against html5ever). A Wasm interpreter running QuickJS, an interpreter running an
  interpreter, will still be slow: a guess is 50–200× slower than native QuickJS. That's fine for
  the small scripts that build menus or fill in content, and too slow for heavy single-page apps.
  W0 measured it (below).

## W0 results

- **QuickJS-ng builds for Wasm.**
  - wasi-libc and the clang builtins were built from source, and QuickJS-ng was cross-compiled
    with them. That makes a 1.2 MB `qjs` for `wasm32-wasip1`.
  - Under wasmtime it runs scripts with arrays, JSON, floats, `Date` and regexps.
  - It imports 25 WASI preview1 functions. W3 implements them. Most of them are file calls that
    can just fail; it needs only args, clocks, `fd_write`, `random_get` and `proc_exit`.
- **What W2 must implement.**
  - The engine uses 145 distinct opcodes: the Wasm MVP, sign extension, and `memory.copy` and
    `memory.fill`.
  - It uses no SIMD, no saturating float-to-int instructions, and no multi-value results.
  - It has a 592-entry function table (596 `call_indirect`s) and 1,568 functions, and starts with
    35 pages of memory.
  - Under 1% of its code is f64 or f32 instructions (a static count), so `MaybeNan` is needed but is rarely on the hot path.
- **The interpreter's speed.**
  - [wasmspike](wasmspike/README.md) is a verified spike: `#![never_panics]`, every loop with a
    measure, and fuel. It covers one function of i32 code.
  - It runs **4–5 ns per Wasm instruction**, untuned, with `-c opt`, and agrees exactly with
    wasmtime on results and instruction counts.
- **What that means for JavaScript.** wasmtime's fuel counts how many Wasm instructions QuickJS
  executes, so the time for each workload can be projected at 5 ns per instruction:

  | script | Wasm instructions | projected | native QuickJS |
  |---|---|---|---|
  | start up, run nothing | 2.1 M | 10 ms | 3 ms |
  | build 2,000 element-like objects, filter, join HTML | 51 M | 0.25 s | |
  | JSON round trip of 5,000 records | 152 M | 0.76 s | 13 ms (~60×) |
  | regex replace over 40 KB | 159 M | 0.8 s | |
  | `fib(25)`, recursive | 209 M | 1.0 s | 16 ms (~65×) |

  Calls, `br_table` and i64 values were not in the spike, so the real per-instruction cost can be
  higher. Tuning can bring it down: a `match` dispatch, fused instruction pairs such as
  `local.get` with `i32.add`, and dropping stack checks the validator has already proved.
- **Verdict.** Use the plan as written. That's about 60× native QuickJS, at the fast end of the
  guess. A page's menu or content script runs in well under a second; heavy apps will be slow, as
  the plan expected. Startup is cheap enough to run QuickJS fresh on each page.

## W1 results

- **The [`wasm`](wasm/README.md) crate decodes and validates WebAssembly 2.0 without SIMD.**
  - It is `#![total]`, with no assumptions.
  - It passes every binary module in the spec tests at `wg-2.0`: 1,242 valid, 719 malformed and
    1,477 invalid.
  - In 83,500 fuzz cases (mutated spec modules, QuickJS, and random `wasm-tools smith` modules),
    it agrees with `wasm-tools validate --features=wasm2,-simd`.
  - QuickJS-ng's module validates in 26 ms.
- **What W2 gets from it.** A `Module` with:
  - every section decoded;
  - the function bodies and constant expressions as byte ranges;
  - each function's locals, grouped.

  The interpreter can lean on validation: once a body has validated, its stack heights and types
  are known. The proof that W2's stack accesses are in bounds still has to be written there,
  though, because the validator's verdict isn't yet stated as a theorem that W2 can use.

## W2 results

- **The interpreter is in [`wasm`](wasm/README.md#running-modules)**: `num`, `compile`, `runtime`
  and `exec`.
  - Function bodies are compiled once to a flat code of four-word instructions, with branch
    targets, stack heights and store addresses worked out ahead of time.
  - `run(store, thread, fuel)` has no recursion. It stops when the call returns, traps, runs out of
    fuel, or calls a host function; host calls go back to the embedder, which is how W3's WASI
    calls will work.
  - All of it is `#![total]`, with no assumptions: no module and no call makes it panic, reach
    outside the stack, a memory or a table, or run past its fuel. That doesn't depend on
    validation; the interpreter checks every access, and code that validation would have refused
    traps.
- **Tests.**
  - The spec tests at `wg-2.0`: all 25,241 checks pass (21,453 `assert_return`, 2,354
    `assert_trap`, 15 `assert_exhaustion`, 83 `assert_unlinkable`, 34 `assert_uninstantiable`,
    1,126 modules, 176 actions and registrations).
  - 7,483 random `wasm-tools smith` modules run the same as on wasmtime: the same results, traps
    and globals. 17 more ask for memory past this implementation's 1 GiB cap. One early
    difference was legal but worth matching: `f64.promote_f32` of a NaN now keeps its payload, as
    hardware does, rather than returning the canonical NaN.
  - A planted semantic bug (`memory.copy` copying the wrong way round when regions overlap) failed
    34 spec checks and no fuzz cases, as in W1. Three planted proof bugs were refused.
- **Speed.** On the W0 spike's benchmarks (`wasm/bench.py`, `-c opt`), 5.2–6.3 ns per instruction, against the spike's 4.9–5.1 ns on the same machine: about 20% slower, for 64-bit values and the whole instruction set. The W0 projections hold at roughly 6 ns: fib(25) about 1.3 s, JSON about 0.9 s. Tuning (fusing common instruction pairs, caching locals) is left for when QuickJS runs and can be profiled.
- **Not done yet:** a host function can't call back into WebAssembly, and QuickJS can't run until
  W3 gives it its WASI imports.

## W3 results

- **QuickJS-ng runs on the verified interpreter.** `jsrun qjs.wasm hello.js -- hello.js` prints
  what it should, in 56 ms for startup.
- **The [`wasi`](wasi/README.md) crate** answers the 25 WASI calls QuickJS imports, over an
  in-memory world: arguments, a read-only file system, standard input as bytes, collected output,
  a virtual clock and a seeded random generator. There is no way out of it. It is `#![total]`,
  with no assumptions; two planted bugs (a write past the program's memory, a path loop that
  doesn't move on) were refused.
- **Tests.**
  - QuickJS-ng's own tests: 101 of 113 pass on `jsrun`, natively and on wasmtime. `jsrun` agrees
    with wasmtime on 112. The 11 that fail fail the same way under wasmtime (the WebAssembly
    build has no threads, workers or host files). The odd one out passes on `jsrun` and natively,
    and fails under wasmtime because its stack is smaller.
  - test262 (26,267 tests of built-ins and language): 25,195 pass on `jsrun` and 25,183 natively,
    and 26,255 give the same result on both. The 12 others are one case, `import('')`, where the
    WebAssembly build itself differs.
- **Speed.** 5.9–6.5 ns per WebAssembly instruction, close to W2, which comes to 81–173× native
  QuickJS-ng on real work: worse than W0's ~60× estimate. Startup is 56 ms. A menu script is fine; a heavy app is slow.
  Tuning the interpreter is the next lever (fusing common instruction pairs, a faster path for
  locals, dropping checks that validation makes redundant once that can be proved).
- **Not done yet:** a host function can't call back into WebAssembly, which the DOM bindings of W4
  will need, and nothing yet ties QuickJS to the browser.

## W4 results

- **Page scripts change the page.** The [`jsdom`](jsdom/README.md) crate answers one import,
  `dom.call`, of about 35 operations over the `html` crate's `Dom`. The engine only holds node
  numbers. A DOM prelude in JavaScript, compiled into `engine.wasm` as bytecode, gives them their
  standard shape: nodes, elements, events, live collections, `MutationObserver`, `innerHTML`,
  selectors, `URL`. Scripts run in document order, then `DOMContentLoaded` and `load` fire, then
  the timers run on a virtual clock. `jspage` prints the result, and `browse --js` lays it out.
- **Proved:** the crate is `#![total]`, with no assumptions. Whatever a script sends, answering it
  never panics, never touches memory outside the engine's, and always ends, because every walk of
  the tree is bounded by the node count. Three planted bugs were refused. The DOM's pre-insertion
  checks are in Rattle, so a script can't, for example, put a node inside itself. That the checks
  are the standard's is tested, not proved.
- **Tests.**
  - jQuery 4.1, Preact 10.29 with hooks and htm, and two hand-written pages build the expected
    documents, in 0.2–0.9 s each.
  - WPT `dom/nodes`: 7,875 of 10,627 subtests pass (74.1%), and 114 of 255 files pass
    completely. Most of the rest are processing-instruction pseudo-attributes (a tentative part of
    the standard), frames that would need XML or legacy encodings, and attribute namespaces.
- **Not done yet:** timers follow a virtual clock that jumps ahead, not real time. There is no
  `fetch` and no input. There is no XML parser, Shadow DOM or module scripts. All of that is W5
  or later.

## W5 results

- **The page lives.** The engine no longer exits after the load event. It runs the timers that
  are due, tells the browser when the next is due, and waits (`WAIT`). The browser answers with
  the time, and the engine then takes the events that came meanwhile: clicks, typed values, and
  responses to its requests. A `Session` in `jsdom` drives this on a clock: `jspage --do` uses a
  virtual one for scripted tests, and `browse --js` uses the real one.
- **What a user can do:** click links, buttons and anything with a click listener (the default
  actions too: following links, submitting and resetting forms, checking boxes and radio buttons);
  type a value into a field or pick an option; wait. Scripts get `fetch`, `XMLHttpRequest`,
  `FormData`, `location` changes and form submission, GET or POST. The browser sends the
  requests through `net`, to the page's own origin only.
- **Proved:** `resume` always returns within the fuel it was given, and `settle` within a bounded
  number of steps, with every queue bounded. The pager's loop is `#![never_panics]`: it waits on
  the keyboard and the network, so it isn't total. Three more planted bugs were refused (27 in
  all). No assumptions were added. One new goal, that `poll`'s buffer is well formed, is answered
  with a proof in `browse/proofs/Lib.antt`.
- **Tests.** A loopback site with 8 pages: 16 scripted pager sessions (counters, timers, forms by
  GET and POST, `fetch` and XHR, navigation, a busy script, a broken one) and a pseudo-terminal
  check that a timer redraws the screen while the pager is idle. WPT `dom/nodes`: 7,877 of 10,627 subtests (74.1%), 116 files completely, up from 7,875 and 114.
- **Not done yet:** requests to other origins, `POST` over https (the helper only sends
  `GET`), key events, focus, layout APIs (`getBoundingClientRect` and the like), and showing the
  scripts' console output in the pager.

## Cookies results

Not one of the W phases, but what W5 left for logging in. The new crate is
[`cookie`](cookie/README.md), and it is `#![total]`.

- **Proved:**
  - Every cookie written into a `Cookie` header, or returned by `document.cookie`, keeps the
    sending policy: it domain-matches and path-matches the request, Secure only goes to a secure
    request, HttpOnly never goes to a script, Strict is never sent cross-site, Lax is sent
    cross-site only on a top-level safe navigation, and the cookie hasn't expired.
  - Every cookie stored domain-matches its setter, and a Secure or HttpOnly cookie only comes
    from where it may.
  - Five more planted bugs are refused, 32 in all. No assumptions were added.
  - `matches_at`, `domain_match` and `path_match` are answered with hand proofs in
    `cookie/proofs/Lib.antt`.
- **Plumbing.**
  - `net::send` takes the jar and the request's origin. It sends `Cookie` on every hop of a
    redirect, and stores every `Set-Cookie`.
  - The https helper gets the cookie after a tab on its request line.
  - `document.cookie` is op 43 in `jsdom`.
  - `browse` keeps one jar per run, and `--cookies FILE` keeps the persistent cookies between
    runs.
- **Tests.**
  - WPT `cookies/`: 751 of 752. 7 are skipped as HTTP framing, and the one failure looks like a
    wrong expectation (see the crate's README).
  - The Public Suffix List's tests: 78 of 78. http-state's dates: 70 of 70.
  - `run_cookie_live_tests.py`: 11 of 11, including a login flow through a POST form and a
    redirect.
- **Not done yet:** partitioned cookies, and cookies for requests to other origins (there are
  none until CORS).

## Phases

Each phase ends with a check-in, as the browser phases did.

| Phase | What | Proved | Tested by |
|---|---|---|---|
| **W0** | Spike: decode and run a tiny module (`add`, a loop); build wasi-libc and QuickJS-ng for `wasm32-wasi`; run QuickJS under an off-the-shelf runtime (the `wasmtime` package from PyPI) to check the build; measure the interpreter's speed on a loop | nothing new | it runs, and the numbers |
| **W1** | **Binary decoder and validator** (Wasm 2.0 core: all sections, LEB128, types, the validation algorithm) | `#![total]`: no input crashes it | the spec test suite's `assert_malformed` and `assert_invalid` cases; a fuzz of mutated modules |
| **W2** | **Interpreter**: integer, float (`MaybeNan`), memory, control, calls, tables, bulk memory, reference types. An explicit frame stack, so there's no recursion, and **fuel**: `run(instance, fuel)` always returns, done, trapped or out of fuel | `#![total]`, so every memory access is in bounds of the instance's linear memory, and every call returns | the spec suite's `assert_return`, `assert_trap` and `assert_exhaustion`; differential runs against `wasmtime` |
| **W3** | **WASI subset and QuickJS**: the host calls QuickJS needs (`fd_write` for `console.log`, clocks, `random_get`, `proc_exit`); no files, no sockets | host functions total | QuickJS-ng's own test scripts; a slice of test262 for the engine as built |
| **W4** | **DOM bindings**: a small C shim compiled into the engine turns `document`, `Element`, `Node` and friends into calls to imported host functions, written in Rattle over the `html` crate's DOM. Scripts run in document order, then `DOMContentLoaded` and `load` fire, then the page is laid out again | the bindings are total: a script can only change the page the way the DOM API allows | pages that build their content with scripts, and the WPT DOM tests that need no layout (`dom/nodes`) |
| **W5** | **The live page**: `setTimeout`, run in fuel slices from the pager's loop; `click` when you follow a link or a button; `fetch`/`XMLHttpRequest` through `net`; forms (inputs filled from the pager, `submit`) | the event loop never panics | scripted pager sessions against a local site |

## What's proved, and what isn't

- **Proved:** the decoder, validator and interpreter never panic, never read or write outside
  the instance's memory and tables, and always return within their fuel. The WASI and DOM host
  functions are total. Together, whatever bytes a page's engine produces, the browser stays
  intact.
- **Not proved:** that the interpreter implements Wasm's semantics exactly (the spec test suite
  checks that), and the JS engine's correctness (QuickJS-ng's own tests check that). A bug in
  either can make a script misbehave, but not break out. The same goes for the DOM prelude
  (`jsdom/engine/dom.js`): it runs inside the sandbox, so a bug in it can only change the page
  through the operations the host checks.
- **Denial of service** is bounded rather than prevented: memory is capped per instance, and
  fuel limits how long a script runs before the pager gets control back.
- Rattle's trusted base, as for the rest of the browser.

A possible later step: prove that validation implies the interpreter's stack checks never
fail (Wasm's type safety), so the checks can be removed. That would be faster, and a real result.

## Decisions for you

1. **Engine:** QuickJS-ng (ES2023, MIT, maintained) is the recommendation. Duktape (ES5.1, much
   smaller) would be easier to embed but runs far less of today's web.
2. **Scripts on by default?** The suggestion is opt-in (`--js`) until W4 is solid, then on by
   default.
3. **DOM scope for W4:** the core DOM, events and `innerHTML`; no CSSOM and no layout APIs
   (`getBoundingClientRect` and the like get fixed answers), since this is a text browser.

## Not in scope

- A JIT. It would defeat the point: the generated code would be outside the proofs.
- `document.write` during parsing, which needs a re-entrant parser. It's deferred; scripts run
  after the parse.
- Workers, WebGL, WebRTC, service workers, and running WebAssembly modules from pages themselves.
  The last one comes nearly free later, since the interpreter is already there.
