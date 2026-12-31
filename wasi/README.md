# wasi: the WASI calls, for running QuickJS

W3 of [JS_PLAN.md](../JS_PLAN.md). A C program built for `wasm32-wasip1` talks to the outside
world only through WASI calls (snapshot preview 1), imported by name. This crate answers the 25
that QuickJS-ng imports, and `run` runs such a program on the [`wasm`](../wasm/README.md)
interpreter:

```
bazel build //jsrun
bazel-bin/jsrun/jsrun qjs.wasm hello.js -- hello.js
```

`jsrun/engine/qjs.wasm` is QuickJS-ng's `qjs` (© its authors, MIT: `jsrun/engine/LICENSE`), built as
the head of `jsdom/engine/build.sh` says. `jsrun` runs that file, or a copy of it, mostly as
[Rattle code translated from it](../wasm/README.md#ahead-of-time-translation), and any other
on the interpreter alone. `--slice N` stops the program after every N units of fuel and goes on, for tests.

`jsrun` (in [`jsrun/`](../jsrun/src/main.rt)) reads the files it is given and writes what the
program wrote; everything between is this crate.

## The world a program sees

There is no way out of it. The program sees:
- **its arguments** and an **environment** (empty, from `jsrun`);
- **a read-only file system**: the files the embedder put there, under a root preopened as `/`.
  Opening, reading, seeking and `stat` work. Creating, writing, renaming or deleting fails with
  `EROFS`, and directories list nothing;
- **standard input** as a byte string (empty unless `jsrun --stdin`);
- **standard output and error**, collected, up to 64 MiB together;
- **a virtual clock**, starting where the embedder says (`jsrun --time`, 2026-01-01 by default),
  moving on 1 µs at each reading. A sleep (`poll_oneoff` on a clock) moves it to the time asked
  for at once, so a program never waits;
- **random bytes** from a seeded xorshift generator (`jsrun --seed`). Fine for `Math.random`, not
  for secrets.

The clock and the generator make each run repeat exactly.

`proc_exit` ends the run with the program's exit code. A call the program makes that isn't one of
the 25 makes the module fail to link.

## What is proved

The crate is `#![total]`, with no assumptions. Whatever a program passes (pointers past the end
of its memory, lengths that overflow, bad file descriptors, `..` in paths), no call panics or
touches anything outside the program's memory and the `Wasi` state; bad arguments get `EFAULT`,
`EBADF`, `EINVAL` and the like. `run` returns within its fuel: each instruction costs one unit,
and so does each WASI call.

**Not proved:** that the calls do what WASI says. The tests below check that.

## Tests

- **QuickJS-ng's own tests** (its `tests/*.js`, less what its `tests.conf` leaves out):
  `tests/run_quickjs_tests.py` runs each natively, on `jsrun`, and on wasmtime (the reference for
  the same `.wasm`). Of 113 tests, 101 pass on all three. 11 fail on
  the WebAssembly build exactly as they do under wasmtime: it has no threads, atomics, workers or
  host files, and 6 of them also fail natively. The last, `bug904.js` (infinite recursion must throw
  `RangeError`), passes on `jsrun` and natively but not under wasmtime, whose WebAssembly stack
  runs out before QuickJS's own stack check fires.
- **A slice of test262**, at the commit QuickJS-ng pins: `tests/run_test262.py` runs each test,
  with its harness files, on `jsrun` and natively. In 26,267 tests from `built-ins/{Array,JSON,Map,Math,Promise,RegExp/prototype,String}` and
  `language/{expressions,statements}` (89 module tests skipped):

  | | tests | jsrun passes | native passes | same result |
  |---|---|---|---|---|
  | built-ins | 5,801 | 5,628 | 5,628 | 5,801 |
  | language | 20,466 | 19,567 | 19,555 | 20,454 |
  | all | 26,267 | 25,195 | 25,183 | 26,255 |

  The 12 that differ are all `import('')`, which the WebAssembly build treats differently from
  the native one (wasmtime gives the same answer as `jsrun`). The failures shared by both are
  QuickJS-ng's own.
  `RegExp/property-escapes` (442 generated tests) is left out of the slice: each takes about 17
  seconds on `jsrun`.
- **Speed**: `jsrun/bench/run.py` (`--baseline` compares with `tests/bench_baseline.json`). With `-c opt`, against a native build of the same QuickJS-ng:

  | script | Wasm instructions | jsrun | native | |
  |---|---|---|---|---|
  | start up, run nothing | 2.8 M | 0.029 s | 0.002 s | 18× |
  | 2,000 element-like objects, filtered, joined as HTML | 49 M | 0.18 s | 0.004 s | 51× |
  | regex replace over 40 KB | 63 M | 0.19 s | 0.004 s | 52× |
  | JSON round trip of 5,000 records | 429 M | 1.66 s | 0.020 s | 84–89× |
  | `fib(25)`, recursive | 210 M | 0.47 s | 0.007 s | 67× |

  That is with the tuning in `wasm/README.md`: Rattle's O3 preset and inlined helpers, which made
  these 1.6–1.9× faster (JSON 2.6 s, `fib` 0.90 s before them), and fused instructions and dispatch by class,
  1.05–1.33× before that, when it was 5.9–6.5 ns per WebAssembly instruction. The native times are
  small enough that the ratios are rough, and the machine's timings vary by 10–20% from run to
  run. Since then QuickJS is built with bulk memory, which took the element objects 12–15%
  and JSON 6–11% further (`wasm/README.md`, Tuning).
