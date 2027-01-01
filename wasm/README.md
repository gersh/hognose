# wasm: a WebAssembly decoder, validator and interpreter

W1 and W2 of [JS_PLAN.md](../JS_PLAN.md). This crate reads a WebAssembly 2.0 module, checks that
it is valid, links and instantiates it, and runs it. It is the sandbox that will run JavaScript
(QuickJS-ng compiled to WebAssembly).

The interpreter is in [Running modules](#running-modules) below. First, decoding and validation.

```
bazel build //wasmcheck
bazel-bin/wasmcheck/wasmcheck < module.wasm
```

`wasmcheck` gives one of four verdicts:
- `valid: types 114, imports 25, functions 1593, exports 2` (QuickJS-ng);
- `malformed: …`: the bytes aren't the binary format;
- `invalid: …`: they are, but the module doesn't validate;
- `unsupported: …`: the module uses SIMD.

Each error gives a reason and a byte offset.

## What it covers

The crate covers all of WebAssembly 2.0 except SIMD:
- every section, LEB128 numbers, and UTF-8 names;
- multiple values, reference types, bulk memory and table instructions, sign extension, and
  saturating float-to-int;
- the validation algorithm from the specification's appendix, including unreachable code, block
  types given by type index, `br_table` and `select`;
- the module-level rules: one memory at most, memory and table limits, unique export names, a start
  function's type, data counts, and the functions `ref.func` may name.

SIMD (`v128` and the 0xfd opcodes) is left out because QuickJS-ng doesn't use it.

The decoder validates each section as it reads it, because each section only depends on the
sections before it. Its first validation error is kept, but decoding goes on to the end. That way a
module that is both malformed and invalid is called malformed, as the specification's own decoder
calls it.

## What is proved

The crate is `#![total]`: no input makes it panic, every index is in bounds, nothing overflows,
and every loop ends. The loop invariants and measures are in `proofs/Invariants.antt`. There are
no assumptions.

Three planted bugs in `tests/planted_bugs.py` check that the proofs notice:
- a stack pop that reads a frame past the top;
- a branch depth that may equal the number of frames;
- an instruction loop that may not move forward.

**Not proved:** that the verdicts match the specification. The tests below check that.

## Tests

- **The spec tests.** These are the binary modules in the WebAssembly spec repository's
  `test/core` at tag `wg-2.0` (commit fffc6e12fa454e475455a7b58d3b5dc343980c10), which is
  Apache-2.0. `tests/run_wasm_tests.py` explains how to make them.

  | expected | passed |
  |---|---|
  | valid (`module`, `assert_unlinkable`, `assert_uninstantiable`) | 1242/1242 |
  | malformed (`assert_malformed`, binary) | 719/719 |
  | invalid (`assert_invalid`) | 1477/1477 |

  The 581 `assert_malformed` cases written in the text format test a text parser, which this crate
  doesn't have, so they aren't run. Neither is the `simd` folder.
- **A differential fuzz.** `tests/run_wasm_fuzz.py` compares acceptance with
  `wasm-tools validate --features=wasm2,-simd` on two kinds of module:
  - spec modules and QuickJS with random byte mutations;
  - random modules from `wasm-tools smith`, limited to 2.0 features, half of them with invalid
    functions and some of them mutated too.

  The two agreed on all 83,500 cases, seeds 1–6 and 11–21; 14,593 of them were valid modules.

  The fuzz mostly tests decoding. A semantic bug planted as a test (`select` accepting reference
  types) was caught by the spec tests but not by 1,500 fuzz cases, so the spec tests are what
  check the validator's rules.
- **Speed.** QuickJS-ng's 1.2 MB module (1,593 functions) validates in 26 ms.

## Running modules

W2 adds four modules:

- `num`: the numeric instructions, on values as bits. Floats go through `MaybeNan`, Rattle's float
  type with no NaN preconditions. A NaN that arithmetic makes is always the canonical NaN, which
  the specification allows; the instructions that only move bits (`abs`, `neg`, `copysign`, the
  reinterprets) keep a NaN's payload, as they must.
- `compile`: turns each validated function body into a flat internal code, four 32-bit words per
  instruction. Every branch gets its target, the stack height there and its arity ahead of time,
  and every index becomes a store address. `block` and `loop` leave nothing behind, and code after
  a `br` or `return` isn't kept.
- `runtime`: the store (functions, tables, memories, globals, segments), import checks,
  instantiation, constant expressions, and the active segments.
- `exec`: the interpreter. One value stack holds all the frames' locals and operands, and an
  explicit frame list holds the callers, so the interpreter doesn't recurse. `run(store, thread,
  fuel)` runs until the call returns, traps, runs out of fuel, or calls a host function. A host
  call comes back to the embedder with its arguments on the stack; the embedder pushes the results
  and calls `run` again.

The limits of this implementation: memories up to 16,384 pages (1 GiB), tables up to 10 million
elements, a stack of 2^20 values (8 MiB), and 20,000 nested calls. Going past the stack or the
calls is the trap "call stack exhausted"; growing past the others fails as `memory.grow` and
`table.grow` may. A host function can't call back into WebAssembly yet.

`wasmspec` is a small runner for the spec tests. It reads a script of modules, registrations and
calls, and the module `spectest` is always there:

```
bazel build //wasmspec
python3 tests/run_wasm_spec.py OUT        # OUT as made for run_wasm_tests.py
```

### What is proved

All of it is `#![total]`, with no assumptions: whatever module and calls it is given, it never
panics, never reads or writes outside the stack, a memory, a table or a segment, nothing
overflows, and `run` returns within its fuel (every instruction costs one unit, a fused one too, so a unit is at most three WebAssembly instructions). This doesn't
rest on validation: the interpreter checks each access it makes, and code that validation would
have refused traps (as "bad code") rather than doing harm. The proof does not say that those
checks never fire on validated code; the tests below are what say the code it compiles is right.

Three more planted bugs in `tests/planted_bugs.py` check that the proofs notice: `local.get`
pushing one past the end of the stack, a run loop that burns no fuel, and a call that doesn't
check its frame fits the stack. A fourth try, letting `local.get` read the slot just past a
frame's locals, was accepted, and rightly: that slot is still inside the stack, so it is a
semantic bug for the tests to catch, not a safety one.

**Not proved:** that it implements WebAssembly's semantics. The tests check that.

### Tests

- **The spec tests**, all of `test/core` at `wg-2.0` that runs code (not `simd`):

  | command | passed |
  |---|---|
  | `module` | 1126/1126 |
  | `assert_return` | 21453/21453 |
  | `assert_trap` | 2354/2354 |
  | `assert_exhaustion` | 15/15 |
  | `assert_unlinkable` | 83/83 |
  | `assert_uninstantiable` | 34/34 |
  | `action`, `register` | 176/176 |

  Results are compared bit for bit, except where the test allows any canonical or arithmetic NaN.
  Trap messages must match.
- **Differential runs against wasmtime.** `tests/run_wasm_diff.py` makes random modules with
  `wasm-tools smith` (2.0 without SIMD, every item exported, loops bounded, NaNs canonicalized),
  runs them on both, calls each exported function and reads each exported global after every
  call. In 7,500 modules (seeds 1–5, 1,500 each), 7,483 ran the same on both, none differed, and 17 asked for memory past the 1 GiB cap. A planted semantic bug (`memory.copy` copying the wrong way round over overlapping regions) failed 34 spec checks but no fuzz cases, so, as for validation, the spec tests are the sharper check.
- **Speed.** `wasm/bench.py` runs the W0 spike's two benchmarks. Built with `-c opt`, and since R3 with Rattle's O3 preset (Tuning, below), it takes 1.8–1.9 ns per instruction; at the dev preset it took 3.2–3.5 ns, and before the tuning 5.2–6.3 ns.

### Tuning

Counting what QuickJS runs showed `local.get` at about 23% of instructions, `i32.const` 15%,
`i32.add` 9%, and the pairs `i32.const`→`add` and `local.get`→`i32.const` at about 8% each. So:

- **Fused instructions.** The compiler turns seven common sequences into one instruction each
  (`compile::BINI` and the rest): a constant and an i32 operation, a local and a constant (and an
  operation), two locals (and an operation), a local and `i32.load`, `local.set` then
  `local.get`. It never fuses across a point a branch can land on (a loop's start, an `else`, a
  block's end): without that check 96 spec tests fail.
- **Dispatch by class.** Each instruction carries a small class number above its opcode, so the
  interpreter's `match` is a jump table rather than a chain of comparisons.

Against the code before, on CPU time (best of five, interleaved): `fib(25)` 1.33× faster, regex
1.11×, JSON and the element objects 1.05×. A loop of only the hottest instructions, small
enough to keep its state in registers, gained nothing and was taken out: the backend keeps the
code pointer, its length and the frame in memory even there. Getting much further needs fewer
values per instruction (a register-based code) or compiled code; the roadmap has both.

- **Rattle's O3 preset.** Every binary is built with `o3 = True`. Rattle's dev preset, the
  default, keeps most of a big loop's values in memory: in `go` only the stack pointer, the
  fuel and the stack had registers, and each instruction cost about 45 machine instructions
  before its own work. O3 optimizes in rounds and places spills by need. Rattle's backend
  theorem holds for O3 as for dev (`specs/Build.antt` in Rattle), so nothing proved changes
  and no assumption is added. It made the interpreter 1.6× faster (3.4 → 2.1 ns per
  instruction), QuickJS 1.5–1.8×, and the page tests 1.6× (10.6 s → 6.6 s); the full test
  suites took 16 minutes, where they had taken 17–20.
- **Inlined helpers and whole-word memory access.** At O3 the i32 operation of the fused
  instructions (`bin32`) is inlined, and loads and stores of 1, 4 and 8 bytes read and write
  their bytes in one expression rather than a loop. Each keeps its bounds check (a planted
  bug, `four` without it, is refused). 1.8 ns per instruction, not 2.1; `fib(25)` 13% faster,
  JSON 5%. Two planted byte-order bugs in them failed 30 and 123 spec checks.
  What is left is mostly the dispatch itself: the checks at the head of the loop and the jump
  through the table, which only fewer, bigger instructions or compiled code would cut.
- **Bulk memory in QuickJS, and native `memory.copy` and `memory.fill`.** QuickJS-ng and the
  page engine are built with `-mbulk-memory` (`jsdom/engine/build.sh`), so memcpy and memset
  are one instruction rather than a loop of interpreted loads and stores. `memory.copy` of
  ranges that don't overlap is one `copy_from_slice` between the halves of a split, and
  `memory.fill` one `fill`; overlapping copies keep the byte loop. Against the build before
  (`jsrun/bench/run.py`, two runs interleaved): the element objects 12–15% faster, JSON 6–11%,
  regex 5–7%, `fib` unchanged; a page running the JSON and element benchmarks in `jspage` 7%
  (1.80 s → 1.68 s). The page tests didn't move beyond their noise. `-O3` in place of `-O2`
  for the engine changed nothing measurable. Planted bugs: the halves swapped and overlapping
  ranges taken as apart are refused by the prover; a fill one byte short failed 43 spec
  checks.
- **Tried and set aside: a lazy operand stack.** The compiler kept `local.get` and
  `i32.const` pending and compiled an i32 operation on them as one instruction on frame
  slots, writing straight into a local when `local.set` or `local.tee` followed. QuickJS ran
  6% fewer instructions, but each was heavier: at O3, `fib(25)` was 6% faster and the rest
  within 3% either way, which was not worth the code.

## Ahead-of-time translation

A module that is known when the program is built, such as the script engine, runs as native code.
`wasm/aot/translate.py` writes its functions as Rattle crates, which are proved and compiled like
any others, and the interpreter calls them. The browser uses it for `jsdom/engine/engine.wasm`, and
`jsrun` for `jsrun/engine/qjs.wasm`.

**The build.** `wasm/aot/defs.bzl` is a module extension. `native.module(name = "engine", wasm =
"//jsdom:engine/engine.wasm")` in `MODULE.bazel` makes a repository of the crates, written anew
when the module or the translator changes, and `//wasm/aot:engine` is its top crate. Proving the
engine's takes long (below). `--define=native=off` builds everything with the interpreter alone
instead, for work on other parts of the browser.

**The translated code.** Each function becomes a Rattle function on the memory and a small context
(`native::Ctx`, with the helpers of `wasm/aot/ops`). A trap is a value. When fuel or depth runs
out, or a call needs the host, each running function writes its frame down, and answers `None`.

**The interpreter's side.** `native::Native` is the trait that the top crate implements, and
`native::run(&n, store, thread, fuel)` is `exec::run` with native code; `exec::run` is
`native::run` with none (`Alone`). The interpreter's loop is the same for both, and knows nothing
of the trait: it stops at a call to a native function, at a loop that native code can enter, and
at a function that isn't compiled yet, and `native::run` does that and goes on.

- A pause: `rebuild` makes the interpreter's frames of those that were written down.
- A host call is made by the interpreter only, from a frame that was written down before the call.
- `lazy::instantiate` leaves function bodies to be validated and compiled when the interpreter
  first runs them, since with native code it runs few. A body that isn't valid is a trap then;
  `module::outline` has checked the rest of the module. One module in a store can be lazy.
- Native code runs only for the module it was made from, which a sum of its bytes tells. Any other
  runs on the interpreter alone.
- What is called from outside starts in the interpreter; the functions it calls run natively.
- **Memory.** Translated code is given the memory as a slice, so it can't make it larger: only the
  interpreter does (`runtime::grow`), up to the limit that the embedder last set.
- **Fuel** means the same on both. A call and a loop's turn cost about what the interpreter's
  instructions for them would (`wasm/aot/cost.py`), so a time slice or a script's limit is about
  as many instructions either way.
- **Snapshots.** A frame that native code wrote down is at a place in the module, which is right with
  native code and without. One of the interpreter's is at a place in its compiled code, which differs a
  little between the two; a snapshot's digest takes that code in, so one that wouldn't fit is refused.
- **Stack.** Native code goes 600 calls deep, and the interpreter goes on with its frames on the
  heap. `tests/run_aot_stack.py` adds up the largest frames in the programs' machine code: at most
  0.8 MB in the browser and 2.5 MB in `jsrun`, of the 8 MB that a thread has. A page that recurses without
  end in ten ways is among the browser's tests (`run_gui_light_tests.py`).

**What is proved**, of the translated code, with the default tactic and nothing by hand: it ends,
never panics and stays within its memory. That holds whatever the translator writes, since the
proof is of its output. Of the interpreter's side: the same, and that `run` still ends within its
fuel, whatever a `Native` answers. The frames that native code writes down are taken as unchecked
data. `rebuild` checks every index and length, and answers a trap if one doesn't fit; so there is
no claim that they always fit, which the tests check. **Neither can reach the host**: translated
code and `run` are confined, so neither can make a system call, and a host call is still an answer
to the embedder.

**Proved to compute what the module does: 81 of the engine's 1,329 functions**, 0.4% of its code, and
105 of the 1,567 of `qjs.wasm`. `wasm/aot/exact/specs/Lib.antt` says what integer instructions, loads and
stores, blocks, branches and calls do. For a function that has only those, `exact.py` writes its
instructions as a term, and the translated function's contract says that a call that ends gives the
result, memory and globals that the term gives, and that a trap is one of the term's. A pause makes
no claim. The default tactic proves them all. Loops, floats, divisions, indirect calls, jump tables,
bit counts and rotations aren't covered, nor is a function that calls one that isn't: most functions
of the engine do, which is why the share is small.

**Not proved:** that the other functions do what the module does. These tests compare:

- `tests/run_aot_tests.py`: a module with each instruction, calls of all kinds around the depth limit,
  host calls, and random structured code, one function of it split in parts (`make_small.py` writes
  it), on the interpreter alone, with functions compiled lazily, and with native code on
  much fuel and on as little as one unit at a time. `--planted` puts eleven bugs in the translator: six that the
  proofs accept, each caught by these tests (a wrong comparison, an operand not copied before
  its local is set, a local missing from a saved frame, a call made twice and two at the entry of loops),
  and five in functions with an equality proof, each refused by the prover.
- `tests/run_native_wasm.py spec`: the spec tests' own modules through the translator, 909 of 1,126
  with native code, 7,483 functions with the small callers that the test adds. All 1,337,910 answers were
  right, on much fuel and little.
- `tests/run_native_wasm.py fuzz`: 1,500 random modules from `wasm-tools smith`, 739 with native code: the
  same as wasmtime on all 734 that ran on both, and 49,046 calls the same as on the interpreter alone.
- `tests/run_native_tests.py`: QuickJS-ng's own tests, the benches and the page tests on translated engines
  against the interpreter alone, with random slices of fuel.

The first two found bugs in the translator before any browser used it: a pause at the entry of an inner
loop made its outer loop's part before it run twice, and globals that aren't i32 were cut to 32 bits.

**Not translated:** `memory.grow` (it replaces the memory; the function that has it stays with the
interpreter), references, SIMD, more than one result, globals but the first two i32s, and `call_indirect`
through a table that the module's code can change.

**What the proofs cost.** The engine is nine crates of at most 110,000 bytes of Wasm and `engine0`, the
functions with an equality proof; one after another, they took 16 minutes on four cores. Each crate's theorem took
3.7 to 6.0 GB of memory at its peak, and `engine0`'s 1.1 GB; `qjs.wasm`'s ten took 3.0 to 6.2 GB. Then a
program's verdict takes up to 6.9 GB (`gui`), so those programs' rules ask Bazel for that much. The prover's
caches take 0.55 to 0.7 GB of disk for each crate. No other step reads them.

**What it gives.** `jsrun/bench/run.py`, in seconds, the best of nine runs, the program before and after in turns, at a
load of 1.3 on four cores of a 2.3 GHz Xeon. Native is QuickJS-ng built with a C compiler:

| script | interpreter alone (before) | native code | faster | QuickJS-ng built natively |
|---|---|---|---|---|
| startup | 0.0295 | 0.0047 | 6.2x | 0.002 |
| dom | 0.165 | 0.0107 | 15x | 0.003 |
| json | 1.60 | 0.044 | 36x | 0.020 |
| regex | 0.186 | 0.0113 | 16x | 0.004 |
| fib | 0.497 | 0.0277 | 18x | 0.007 |

`tests/bench_native.json` has three runs with native code, and `tests/bench_baseline.json` still those before it, for
`run.py --baseline`. Startup gains least: much of it is reading and preparing the 1.2 MB module.
