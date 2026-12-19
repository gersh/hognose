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
  W0 measures it before anything else depends on it.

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
  either can make a script misbehave, but not break out.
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
