# wasmspike: W0 of the JavaScript plan

This is a throwaway WebAssembly interpreter. It measures what a verified interpreter costs before
anything else is built on one (see [JS_PLAN.md](../JS_PLAN.md)). W1 and W2 replace it.

```
bazel build -c opt //wasmspike
bazel-bin/wasmspike/wasmspike < module.wasm
```

It runs the module's exported function `run`, which must take no arguments and return an i32 or
nothing. It prints the result and the number of instructions it ran.

## What it covers

- **The module:** a single function, i32 values only, and one memory of up to 256 pages. Imports are
  refused.
- **Instructions:**
  - control: `block`, `loop`, `if`/`else`, `br`, `br_if`, `return`, `unreachable` and `nop`;
  - `drop` and `select`;
  - locals;
  - `i32.const` and `i32.eqz`;
  - every i32 comparison;
  - `add`, `sub`, `mul`, `and`, `or`, `xor`, the shifts and the rotates;
  - `i32.load` and `i32.store`.
- **Anything else** is refused when the module is decoded.

The decoder turns the body into three-word instructions. It resolves every branch to a target and a
stack height ahead of time, so running a branch is a jump plus a stack cut.

## What it proves

- `#![never_panics]`.
- Every function is `#[total]`, so none can crash on any input.
- Every loop has a measure, so each one ends. The interpreter's measure is its fuel: one unit per
  instruction.
- There are no assumptions. The loop invariants are in `proofs/Invariants.antt`.

What makes this safe is **run-time checks**. The interpreter checks that each stack, local and
memory access is in bounds, and traps if not. The real interpreter (W2) moves the stack checks into
the validator's proof, but the memory checks stay, as they do in every Wasm engine.

## Results

Run `python3 wasmspike/bench/run.py` (it needs wasmtime, from `tests/requirements.txt`).

The benchmarks were measured on a 4-core x86-64 cloud machine. With `-c opt`, the results and the
instruction counts agree exactly with wasmtime's fuel:

| benchmark | instructions | wasmspike | wasmtime (JIT) |
|---|---|---|---|
| `loop.wat`: arithmetic, locals, memory, branches | 339,224,146 | 1.3–1.7 s, **4–5 ns per instruction** | 0.05 s |
| `sieve.wat`: primes below 2,000,000 | 111,025,286 | 0.46–0.56 s, **4–5 ns per instruction** | 0.03 s |

Nothing has been tuned yet. Dispatch is a plain `if` chain, and every instruction checks its
bounds at run time.
