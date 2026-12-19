# hognose-tokenizer

An HTML5 tokenizer written in [Rattle](https://github.com/anthropics/rattle), Anthropic's formally verified,
Rust-like language. It implements the WHATWG tokenizer state machine
([§13.2.5](https://html.spec.whatwg.org/multipage/parsing.html#tokenization)) and includes a small CLI,
`html5tok`, that reads HTML from stdin and prints the token stream.

**In one sentence:** an HTML5 tokenizer whose build is a machine-checked proof that it has no undefined
behaviour and never panics on any input, and that its tokenizing core always terminates. It matches
**100.0%** of the html5lib-tests tokenizer suite on tokens, and **99.8%** on tokens and parse errors
together.

Read [the verified claims](#what-is-verified) for exactly what that covers, and
[what isn't verified](#what-is-not-verified) for what it doesn't. Spec conformance is tested, not proved.

**Who wrote it:** Claude, Anthropic's AI model, working as a coding agent. The repository owner set the
goals and the ground rules: no axioms or trusted shortcuts, and report every assumption. They approved
each phase. Claude wrote the code, contracts, proofs, harness and documents, learning Rattle from its
repository, since Rattle was released on 17 December 2026, after Claude's training.
[WRITEUP.md](WRITEUP.md) is its account of what that was like.

## Quick start

You need Rattle's compiler, built from source as Rattle's README describes; its bootstrap took about 4.5
hours here. Clone Rattle beside this repository, so that `../rattle/rattle` holds its Bazel module, then:

```bash
bazel build //tokenizer //html5tok
```

A successful build *is* the verdict: Bazel refuses to produce `html5tok` unless every proof checks.

```bash
printf '<p class=x>Hi &amp; bye</p>' | bazel-bin/html5tok/html5tok
```

The output has one line per token. Byte strings are hex-encoded, with `-` for an empty string:

```
S 70 0              start tag "p", not self-closing
A 636c617373 78     attribute class="x"
C 4869202620627965  characters "Hi & bye"
E 70                end tag "p"
```

The other line kinds are `M` (comment), `D` (DOCTYPE: name, public id, system id, force-quirks, with `~`
for a missing value), `P` (processing instruction) and `! CODE OFFSET` (a parse error at a byte offset into
the newline-normalized input).

An optional first argument picks the initial state (`plaintext`, `rcdata`, `rawtext`, `script` or
`cdata`). An optional second argument gives the last start tag, as html5lib-tests needs.

## What is verified

These hold for every input, assuming the [trusted base](#assumptions) is correct.

1. **No undefined behaviour in `html5tok`.** This covers out-of-bounds access, use after free, data races
   and arithmetic overflow. In Rattle every index, arithmetic operation and cast is a proof obligation, not
   a runtime check, and this crate discharges them all.
2. **`html5tok` never panics.** `main` is `#[never_panics]`. Its I/O contract says that it only reads
   stdin, writes stdout and exits: status 0 on success, or a failure status if a system call fails. It does
   this through the verified `read_input`/`write_output` of Rattle's own `cli` example crate.
3. **The tokenizing core always terminates, without panicking.** The `tokenizer` crate is `#![total]`, and
   so is `run`, the function in `html5tok` that does newline normalization, tokenizing and rendering.
   - The spec's state machine often "reconsumes": it switches state without consuming the current byte.
     Termination comes from the state machine itself, not from a fuel counter or a cap.
   - Each state has a **rank** (0–4, defined in `tokenizer/specs/Lib.antt`). Every state function proves
     in its contract that when it reconsumes a byte, it moves to a state of lower rank for that byte.
   - One rank depends on the byte as well as the state: the attribute name state and the after attribute
     name state reconsume into each other, but on disjoint sets of bytes.
   - The main loop's measure is `8 × (bytes left) + rank`, so for an n-byte input it runs at most
     8n + 7 times. And since no rank exceeds 4, no byte is dispatched more than 5 times.
   - Lookahead states, such as `<!DOCTYPE` and named character references, are proved to consume at most
     the bytes that are left.
   - A planted infinite loop (the comment end state reconsuming into itself) is refused at that line.
4. **Every tag name and attribute name in the output has no ASCII uppercase letter (A–Z).**
   - Names have their own type, `Name`, whose invariant (a ghost field, `NoUpper`) every way of making or
     changing a `Name` has to re-prove.
   - Its fields are private, so nothing outside the module can break the invariant.
   - `Name::as_slice` exports the fact in its contract.

There is no `assume`, no axiom, no `#[trusted]` and no foreign code anywhere in this repository.
Rattle writes `NAME.verdict.axioms` whenever a verified program depends on one, and the build of
`html5tok` writes none.

Verification takes about 10 s for the tokenizer crate after an edit. A clean build takes 8 min 49 s on a
4-core VM, because it also re-verifies Rattle's `core`, `alloc`, `os` and `std`.

## What is not verified

- **Spec conformance.** Nothing proves that the tokens are the ones the WHATWG spec gives; that is what
  the test suite is for. The state machine is a hand transcription of the spec, checked by
  html5lib-tests.
- **The output format.** Rendering is in the total, panic-free part, but there is no proof that the CLI's
  output decodes back to the tokens.
- **Byte provenance.** I planned to prove that every output byte is either an input byte, its ASCII
  lowercase, or part of an inserted U+FFFD or a decoded character reference. I deferred it: it needs
  every buffer, token and method to carry a reference to the input, and that is a large refactor.
- **Time and memory use.** Rattle makes no claims about them. Termination isn't speed: the first version
  passed verification with a quadratic duplicate-attribute check, which stress testing caught
  (see [RESULTS.md](RESULTS.md#robustness-and-scaling)).
- **Running out of resources.** A verified program can still abort on out-of-memory or stack overflow.
- **The named character reference table.** `tokenizer/src/entities.rt` is generated by
  `tools/gen_entities.py` from WHATWG's `entities.json`. The verified code only reads it as bytes, with
  every access proved in bounds, so a bad table could give wrong output but not unsafe behaviour. It is
  checked by `namedEntities.test` (4,210 runs, all passing).
- **Test, benchmark and tooling code** (`tests/`, `bench/`, `tools/`): this is ordinary Python and Rust.
- **Character encodings other than UTF-8**, and the tree builder. This is a tokenizer only, so
  `<![CDATA[` is always a bogus comment, as the html5lib tokenizer tests expect without a tree.

## Assumptions

The claims above hold only if Rattle's trusted base is correct. Rattle's
[threat model](https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md) gives the full
list; in short:

- **AnTT**, Rattle's proof checker: its kernel and elaborator are new.
- **Rattle's front end**, which lowers source to MIR. The proofs are about MIR, and Rattle documents
  known miscompilations in this stage.
- **The definitions**: the semantics of MIR, the program logic, and the standard library's contracts.
- **The models of x86-64 and Linux**, and the `rattle` executable's bootstrap.
- **Bazel** and its caches.

Two choices of this project add nothing to that list:

- No foreign code, so no foreign contracts become axioms.
- The vendored `cli` crate is Rattle's own verified example, unchanged apart from its `BUILD.bazel`.

Within those assumptions, one input is tested rather than proved: the generated entity table's
correctness.

## Test results

From [html5lib-tests](https://github.com/html5lib/html5lib-tests) `tokenizer/*.test` (commit `c5495c5`),
run by `tests/run_tests.py`. RESULTS.md has the per-file table and the reasons for each exclusion.

| | Runs | Tokens match | Tokens + errors match |
|---|---:|---:|---:|
| All files | 7,042 run, 4 skipped | 7,042 (100.0%) | 7,026 (99.8%) |

- All 16 failures are in `test3.test`, and their tokens match. They expect the end-of-input error in a
  processing instruction at column 4 whatever the input's length, which contradicts the spec's rule that
  the error comes at the end of input.
- The 4 skipped runs have lone-surrogate inputs, which can't be UTF-8.
- `xmlViolation.test` checks XML coercion, which is not a tokenizer's job, so it isn't run.

**Differential test against html5ever** (`tests/differential.py`): both tokenizers produce identical
tokens on every input tried that has no `<?`. "Identical" covers tags, attributes, comments, character
data and DOCTYPE names; parse errors aren't compared. The corpus:

- 6,646 html5lib tokenizer inputs;
- the 0.9 MB HTML spec page;
- 20,000 random mixes of HTML fragments.

Inputs with `<?` differ on purpose: the spec added processing-instruction states in 2025, after
html5ever's tokenizer was written.

A fuzz run of 20,000 random inputs across all initial states exited cleanly every time. Time grows
linearly with input size for every adversarial input tried, up to 8 MB.

## Benchmark

`html5tok` against [html5ever](https://github.com/servo/html5ever) 0.40.1's tokenizer, without its tree
builder.

- Both are whole programs: they read stdin, tokenize, and write one line per token to `/dev/null`.
- Each time is the median of 5 runs, on a 4-core cloud VM. `bench/bench.py` reproduces it.
- html5ever is shown two ways: with its default settings, and with `exact_errors`, which describes every
  parse error as `html5tok` does.

| Input | Size | html5tok | html5ever (default) | html5ever (`exact_errors`) |
|---|---:|---:|---:|---:|
| HTML spec, parsing chapter | 0.9 MB | 21 ms | 12 ms | 31 ms |
| same, ×10 | 8.8 MB | 187 ms | 110 ms | 297 ms |
| tag soup | 7.6 MB | 224 ms | 223 ms | 241 ms |
| plain text | 10.8 MB | 106 ms | 39 ms | 383 ms |

`html5tok` takes 1.0–2.7× html5ever's default time. It does more per byte in two ways:

- it hex-encodes its output;
- it records an offset for every parse error.

It does less in two others:

- it does no UTF-8 validation;
- it has no streaming input.

So read this as "the same order of magnitude", not as a precise ranking.

## Layout

| Path | What |
|---|---|
| `tokenizer/` | The verified tokenizer library: `src/` holds the code, `specs/` the definitions its contracts use, `proofs/` the loop invariants and two short hand proofs |
| `html5tok/` | The verified CLI |
| `cli/` | Verified stdin/stdout helpers, vendored from Rattle's `examples/zlib/cli` (Apache-2.0) |
| `tests/` | The html5lib harness and the stress test |
| `bench/` | The html5ever comparison |
| `tools/` | The entity-table generator |
| `RESULTS.md`, `WRITEUP.md` | Test results, and what writing the proofs was like |
| `notes/` | Working notes: learning Rattle (`RATTLE_NOTES.md`), the build log (`PROGRESS.md`), and the first learning crate (`probe/`) |

## License

Apache-2.0; see [LICENSE](LICENSE). The vendored `cli` crate is also Apache-2.0, and the
named-reference data is CC BY 4.0 (below).

## Credits

- The named-reference data comes from the WHATWG HTML Living Standard, © WHATWG (Apple, Google, Mozilla,
  Microsoft), CC BY 4.0.
- The `cli` crate is © 2026 Anthropic PBC, Apache-2.0.
