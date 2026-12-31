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

## Ahead-of-time translation (no browser uses it yet)

A module that is known when the program is built, such as the script engine, can run as native code.
`wasm/aot/translate.py` writes its functions as Rattle crates, which are proved and compiled like
any others, and the interpreter calls them.

**The build.** `wasm/aot/defs.bzl` is a module extension. `native.module(name = "engine", wasm =
"//jsdom:engine/engine.wasm")` in `MODULE.bazel` makes a repository of the crates, written anew
when the module or the translator changes, and `//wasm/aot:engine` is its top crate. A build that
doesn't name it neither writes nor proves it.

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
- Native code runs only for the module it was made from, which a sum of its bytes tells.
- What is called from outside starts in the interpreter; the functions it calls run natively.

**What is proved**, of the translated code, with the default tactic and nothing by hand: it ends,
never panics and stays within its memory. That holds whatever the translator writes, since the
proof is of its output. Of the interpreter's side: the same, and that `run` still ends within its
fuel, whatever a `Native` answers. The frames that native code writes down are taken as unchecked
data. `rebuild` checks every index and length, and answers a trap if one doesn't fit; so there is
no claim that they always fit, which the tests check. **Neither can reach the host**: translated
code and `run` are confined, so neither can make a system call, and a host call is still an answer
to the embedder.

**Not proved:** that the translated code does what the module does. `tests/run_aot_tests.py`
compares the two on a module with each instruction, calls of all kinds around the depth limit,
host calls, and random structured code, one function of it split in parts. It runs `aotcheck`
with the interpreter alone, with functions compiled lazily, and with native code on much fuel and
on as little as 23 units at a time. `wasm/aot/tests/make_small.py` writes that module.

**Not translated:** `memory.grow` (it replaces the memory; the function that has it stays with the
interpreter), references, SIMD, more than one result, globals but the first two, and `call_indirect`
through a table that the module's code can change.

**The script engine**, `jsdom/engine/engine.wasm`, was built and proved whole this way: nine crates
of at most 110,000 bytes of Wasm, all functions but `sbrk`, in about 22 minutes, on a machine that
was doing other work. The prover's caches take 0.55 to 0.7 GB of disk for each crate. No target of
the browser names it yet. To try it, `jspage` was linked with it for a while (that change isn't
here): 30 of 30 of `jsdom/tests/pages` print what they print on the interpreter alone, and so did
four pages of plain scripts, in less time (user time, the best of 3, with other work running, so
only the ratio says something):

| script | interpreter | native |
|---|---|---|
| `fib(27)` | 1.48 s | 0.07 s |
| arithmetic and an array, 1.5 million turns | 5.5 s | 0.21 s |
| `JSON` and a regular expression on 20,000 objects, ten times | 29.2 s | 0.58 s |
| recursion 3,000 deep, and without end | 0.28 s | 0.02 s |

What is left for whoever links it with the browser:

- **Snapshots.** `jsdom/src/snapshot.rt` takes the interpreter's compiled code of the running
  functions into its digest, and lazily compiled code isn't there yet at that point, so a snapshot
  was refused and the engine started without it.
- **Fuel.** Native code takes one unit for a call or a loop's turn, the interpreter one for an
  instruction, so a budget lasts longer.
- **Stack.** Native code goes 600 calls deep before the interpreter goes on. The recursion above ran
  on a stack of 512 KB, and not on one of 256 KB.
