# wasm: the WebAssembly decoder and validator

W1 of [JS_PLAN.md](../JS_PLAN.md). This crate reads a WebAssembly 2.0 module and checks that it is
valid. That is the first half of the sandbox that will run JavaScript. W2's interpreter only
runs modules that this crate has accepted.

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
