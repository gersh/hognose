# Rattle notes (Phase 0)

Source: `github.com/anthropics/rattle`, commit `3237c1496` ("Initial release"), cloned to
`/home/user/rattle`. Rattle lives in `rattle/`, AnTT (the proof assistant) in `antt/`, and the x86/Linux
model in `x86-model/`.

**Status:** The toolchain is built and `tests/programs/cat` is proved and run. A probe crate of my own,
`probe/`, also proves, and planted bugs are refused (section 10). Everything else here comes from the
docs, unless the text marks it as checked.

Primary sources: `skills/rattle/SKILL.md`, `skills/antt/SKILL.md`, `rattle/docs/GUIDE.md`,
`rattle/docs/REFERENCE.md`, `rattle/docs/THREAT_MODEL.md`, `skills/rattle/references/{errors,large}.md`,
`rattle/tests/programs/cat`, `rattle/examples/zlib` (README, `cli/`, `format/`).

---

## 1. Mental model

- Rattle is a Rust dialect. It has ownership, `&`/`&mut`, structs, enums, `match`, generics, traits and
  closures. **It is not Rust semantically:**
  - `+ - * / %`, `<<`, `[i]`, slicing, `as` and float arithmetic are **not checked at run time**. Each
    one creates a *proof obligation* instead: no overflow, index in bounds, cast fits, result not NaN.
    Use `wrapping_add` and friends to get wrapping.
  - **Types are linear by default.** A struct, enum or type parameter that goes out of scope without being
    consumed is a compile error unless it is `Drop` or `Copy`. Use `#[derive(Drop)]`, `T: Drop`,
    `impl Fn(u8) + Drop`, `Box<dyn S + Drop>`.
  - A panic aborts with `SIGILL`. There is no unwinding.
  - `str`, `[T]` and `dyn` are not types. `&[T]` and `Box<dyn T>` are library structs.
  - Some features are missing: `static mut`, `union`, `asm!`, `include_bytes!`, proc macros, build
    scripts, and rarer std methods.
- **Contracts and proofs are written in AnTT**, a cubical dependent type theory with Agda-like syntax.
  It is not Lean or Agda. Tactics such as `omega`, `grind`, `simp` and `rw` are *terms* that stand where
  a proof is expected; there are no tactic scripts.
- Proofs are about **MIR**. A verified backend carries them down to the x86 binary for programs with no
  foreign code. The frontend (source to MIR) is **trusted, not proved**.

## 2. Crate layout

```
mycrate/
  BUILD.bazel        rattle_library / rattle_binary (load("@rattle//bazel:rules.bzl", ...))
  src/lib.rt | src/main.rt   code + contracts
  specs/Lib.antt     AnTT definitions that contracts use (the trusted, readable vocabulary)
  proofs/Lib.antt    answers to goals + the default tactic
  proofs/Invariants.antt   loop invariants, loop measures, recursion sizes
  lemmas/            proofs other crates may import
```

```
load("@rattle//bazel:rules.bzl", "rattle_binary")
rattle_binary(name = "program", deps = ["@rattle//library/std"])
```

Put `#![targets("x86_64-linux")]` first in the crate. Without it, every goal must also hold for a 32-bit
`usize`. An outside Bazel module uses `bazel_dep(name = "rattle")` plus `local_path_override(path = ...)`;
see `rattle/tests/outside`.

## 3. Contracts

| Syntax | Meaning |
|---|---|
| no contract | no UB, no IO except through arguments/statics; may panic or loop forever |
| `requires { P }` | caller must prove `P` (never checked at run time) |
| `ensures { Q }` / `ensures name { Q }` | `Q` holds if it returns; `result` names the return value |
| `#[never_panics]` | no panic |
| `#[total]` | no panic **and terminates** (no IO allowed, since syscalls may block) |
| `#[unconfined]` | may do any IO / exit (`println!` needs this; then `main` promises nothing) |
| `#![total]`, `#![never_panics]` | crate-wide default; `#[partial]` opts out |
| `requires io {..}` / `always io {..}` / `ensures io {..}` | contracts over the log of system calls (`io.old`, `io.new`, `io.log`) |
| `prove! { P };` in a body | a local lemma; later goals see `known.prove` |

How clause text sees Rattle values:

- `u8`..`u64`, `usize` become `ℕ`, where `-` stops at 0. `i32` becomes `ℤ`, with `<ℤ`, `+ℤ`, `pos 100`.
- `bool` becomes `Bool`, which is not a proposition: write `b ≡ true` or `result ≡ ltb a 3`.
- `Vec<T>`, `[T; N]`, `&[T]` become `List T`. `&str`, `String` and `char` become their bytes and `ℕ`.
- `x: &T` is `x.now`. `x: &mut T` is `x.old` / `x.new`. `Box<T>` is just `T`.
- Enums and constants are `types.Variant` and `types.K`.
- Bit operations: `a & b` is `bit_and a b`, and `x >> k` is `x / 2 ^ k`.
- **Put spaces around every operator.** `a+b` is one identifier.
- **Footgun:** a bare name in a clause's pattern binds a variable. `Some LIMIT ↦ …` matches any `Some`;
  write `result ≡ Some types.LIMIT`.
- Types can carry **invariants** (`ghost name: { P }` fields) and **models** (`impl Model for T`).

## 4. Proofs and the edit/verify loop

- The compiler discharges memory-safety goals from the borrow checker and turns the rest into named
  goals (`f-returns`, `f-loop-i-preserved`, `overflow_…`, …). It prints each open goal with its
  `known.*` facts.
- In `proofs/Lib.antt`, `pub ruleset default_tactic = (auto, …lemmas…)` tries every goal you haven't
  answered. `auto` is `Rattle.core.specs.Lemmas.Auto`. You answer the leftovers as
  `pub f {𝓁} : needs.f-needs {𝓁}` records, or as single `f-GOAL` definitions.
- Each proof file starts with the boilerplate
  `from RattleGenerated.Prelude use ThisTarget` / `mod proofs ⦃this_target : ThisTarget⦄ where`.
- AnTT files import nothing implicitly, not even `ℕ` or `≡`. SKILL.md has a standard import block to
  paste into every file.
- Definitions are opaque by default. Use `abbrev pub` in specs so that tactics and clauses can see
  through them.
- **Tactics do no induction.** You prove spec lemmas by clauses plus an explicit recursive call, then add
  them to the ruleset.
- The loop:
  1. `bazel run //pkg:name.dev [-- --only PREFIX]` gives an incremental check that prints open goals.
     It gives no verdict.
  2. `bazel build //pkg:name` exiting 0 is the verdict. A passing build prints nothing except the axioms
     it used.
  3. `rattle build --unproved …` or `proved = False` builds with **no guarantees**. Use these for testing
     and timing only.
- Use `?` for holes. Use `first_of`, `grind only (…)` and `steps n` to manage the tactic budget.
- **Step limit:** 50M AnTT steps per declaration, and it can't be raised in a crate. A function with a
  huge `match` can exceed it; use `return` in each arm, or split the function. Crates should stay around
  1k lines or less; a build reproves the whole edited crate.

## 5. Loops and termination

- The invariant goes in `proofs/Invariants.antt` as a record field named after the loop:
  - `loop-x` comes from `for x in …`, or from the first variable in a `while` condition.
  - A label `'scan: while …` gives the field `scan`.
- In `#[total]` code, a `while`/`loop` also needs a measure, `loop-i-measure = λ now. length now.xs - now.i`,
  a ℕ that must strictly decrease. A `for` over a slice usually needs none.
- `now.x-iterator` is the list that a `for` has left. `now.args.v` is an argument's value on entry. A
  loop keeps **only** what its invariant states, so restate bounds, lengths and type invariants there.
- A total recursive `f` needs `abbrev pub f-size`. Recursion is structural only in AnTT itself (use fuel
  or `WellFounded.fix`).
- Implication for a tokenizer: some spec states "reconsume" a byte without advancing, so the measure has
  to be something like `2 * remaining + (reconsume ? 1 : 0)`, or the code must be shaped so that every
  iteration consumes.

## 6. Bytes, buffers, and I/O in the standard library

- `Vec<T>`:
  - `push` ensures `self.new ≡ self.old ++ [ value ]`.
  - `len` ensures `result ≡ length self.now`.
  - `Vec::zeroed(n)`, `extend_from_slice`, `truncate` and `extend_zeroed` exist.
  - Many rarer methods have no functional contract yet.
- Slices: `split_at`, `&s[a..b]` (bounds goal), `for &b in s`. ASCII helpers like `u8::to_ascii_lowercase`
  have specs (`specs.char.to_ascii_lowercase`).
- Lemma sets for proofs about indices and lists: `with_elements`, `with_lists`, `elements`, `lengths`,
  `at_*`, `take_next`, `drop_next`.
- **I/O is verified, not foreign.** `std::io::read(fd, &mut [u8])` and `std::io::write(fd, &[u8])` are
  Rattle functions over raw Linux syscalls. Their contracts are over the syscall log
  (`specs.io.Reads/Writes/StartsWith`). `rattle/tests/programs/cat` and `rattle/examples/zlib/cli` prove
  facts like "the bytes written are f(bytes read)" down to the binary. **So the CLI's stdin/stdout code
  need not sit outside the proof boundary.** Only `argv` and file-open handling may be harder:
  `tests/programs/cp` and `save` do files, and I haven't read them yet.
- `println!` requires `#[unconfined]`, which kills `main`'s contract. Use raw `io::write` instead.

## 7. Foreign code (FFI)

- `unsafe extern "C" { fn f(...); }` and `extern "Rust" { … }` (`#[rust_path]`, `#[rust_name]`) are
  available. Bazel adds `cc_deps` / `rust_deps`.
- **Each foreign function's contract becomes an axiom**, printed in `NAME.verdict.axioms`. Verification
  then stops at MIR: no backend theorem covers the executable, and libc and the linker are trusted. A
  crate that foreign code calls into needs `proved = False`.
- Conclusion: avoid FFI entirely. It isn't needed for stdin/stdout.

## 8. Known limitations and things to watch

From the README, GUIDE and THREAT_MODEL:

- **x86-64 Linux only.** No `mmap`.
- **Stack and heap exhaustion are not ruled out.** A verified program may abort with OOM or stack
  overflow at any call. "Never crashes" must be stated as "never panics or hits UB; may abort on
  resource exhaustion".
- **Trusted base:**
  - the AnTT kernel and elaborator (new and unaudited), the frontend, the MIR semantics, and the std
    contracts;
  - the x86/Linux model (tested, not proved), the `rattle` binary itself (unverified; links AnTT and
    musl), and Bazel and its caches.
- **Misleading contracts** are possible: pattern-binding, ℕ subtraction saturating, impossible
  `requires`. Plant bugs to check that each contract has teeth.
- Library functional contracts are incomplete. Iterator adapters, `.filter().count()` and closures that
  capture `&mut` are hard to prove; use plain `for`/`while` loops.
- Known front-end miscompilation bugs exist (THREAT_MODEL_DETAILS).

## 9. Build and verify commands (documented)

Requirements: x86-64 Linux with AVX2, gcc, Bazelisk as `bazel` (Bazel 9.3.1), and rustup with
`nightly-2026-08-15` plus the musl target. **The bootstrap wants 12 cores and 32 GiB of RAM and takes
4–6 h.** It also needs ~10 GB of disk and network access.

```sh
cd rattle/antt && rustup target add x86_64-unknown-linux-musl
cd ../rattle && ./bootstrap.sh                  # -> rattle/build/rattle
echo hello | bazel run //tests/programs/cat     # prove + run an example
bazel run //pkg:name.dev -- --only PREFIX       # incremental goals
bazel build //pkg:name                          # verdict
```

## 10. Build status in this session (checked)

- **Bootstrap:** `./bootstrap.sh` succeeded in about **4h20m** on 4 cores, 15 GiB RAM, no swap. Peak use
  was ≈4 GiB. Stage 0 (AnTT, cargo) took 15 min. Stage 1 (the AnTT-hosted compiler, 76 crates) took
  ≈3h10m. Stages 2–5 took ≈55 min. Stages 4 and 5 matched byte for byte. The result is
  `rattle/build/rattle` (112 MB).
- **Network:** I added these hosts to the environment: `static.rust-lang.org`, `bcr.bazel.build`,
  `releases.bazel.build`, `objects.githubusercontent.com` and `release-assets.githubusercontent.com`,
  and turned on package registries. **Workaround:** this session's `NO_PROXY` lists `index.crates.io`
  (bypass the proxy), which fails DNS, so builds run with it removed from `NO_PROXY`/`no_proxy`.
  Bazelisk lives at `/root/bin/bazel`.
- **`echo hello | bazel run //tests/programs/cat`:** proved and printed `hello`. It took 7m20s cold;
  most of that is checking `core`/`os`/`alloc`/`std` once.
- **This repo (`/home/user/html5-rattle`):** a Bazel module with
  `local_path_override(path = "../rattle/rattle")`.
  - Don't copy Rattle's `--@rules_rust…channel` flag into `.bazelrc`; it fails, because `@rules_rust`
    isn't visible from an outside module.
  - `bazel build //probe:probe` took ≈7 min cold (it re-checks std in this workspace), then **≈3 s per
    incremental rebuild**.
- **The probe** (`#![total]`) has two parts:
  - a spec'd `lower(b: u8)`, which `auto` proved with no answers;
  - a `while` loop with an invariant and measure, also proved with no answers.
- **Planted bugs:**
  - `b + 31` was refused with a concrete counterexample: `b = 66` gave `97`, where the spec says `98`.
  - Replacing `i += 1` with `i += 0` was refused at `loop-i-preserved` and `loop-i-smaller` (the
    termination measure).
- **Error output is excellent.** It prints the goal, every known fact, counterexample values, and a
  ready-to-paste answer skeleton.
