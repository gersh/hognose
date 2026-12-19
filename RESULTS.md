# Results

## html5lib-tests tokenizer suite

- Suite: [html5lib-tests](https://github.com/html5lib/html5lib-tests) `tokenizer/*.test`, commit
  `c5495c5` (2026-11-05).
- Harness: `tests/run_tests.py` (test code, outside the proof boundary). One run is one test in one of
  its initial states.
- A run's **tokens match** when the token stream equals the expected one, after merging adjacent
  character tokens as the suite's format requires.
- **Tokens + errors match** also requires the same parse errors with the same line and column. Errors are
  compared as a sorted list.

| File | Runs | Skipped | Tokens match | Tokens + errors match |
|---|---:|---:|---:|---:|
| contentModelFlags.test | 24 | 0 | 24 (100.0%) | 24 (100.0%) |
| domjs.test | 56 | 0 | 56 (100.0%) | 56 (100.0%) |
| entities.test | 80 | 0 | 80 (100.0%) | 80 (100.0%) |
| escapeFlag.test | 9 | 0 | 9 (100.0%) | 9 (100.0%) |
| namedEntities.test | 4210 | 0 | 4210 (100.0%) | 4210 (100.0%) |
| numericEntities.test | 336 | 0 | 336 (100.0%) | 336 (100.0%) |
| pendingSpecChanges.test | 1 | 0 | 1 (100.0%) | 1 (100.0%) |
| test1.test | 69 | 0 | 69 (100.0%) | 69 (100.0%) |
| test2.test | 46 | 0 | 46 (100.0%) | 46 (100.0%) |
| test3.test | 1802 | 0 | 1802 (100.0%) | 1786 (99.1%) |
| test4.test | 85 | 0 | 85 (100.0%) | 85 (100.0%) |
| unicodeChars.test | 323 | 0 | 323 (100.0%) | 323 (100.0%) |
| unicodeCharsProblematic.test | 5 | 4 | 1 (100.0%) | 1 (100.0%) |
| **all** | 7046 | 4 | 7042 (100.0%) | 7026 (99.8%) |

To reproduce:

```bash
bazel build //html5tok
```

```bash
python3 tests/run_tests.py bazel-bin/html5tok/html5tok path/to/html5lib-tests/tokenizer --failures failures.json
```

### What is left out, and why

- **`xmlViolation.test` (4 runs) is not run.** It tests the coercion of output to an XML infoset, a step
  after tokenizing that this project doesn't do.
- **4 runs in `unicodeCharsProblematic.test` are skipped.** Their inputs hold lone surrogates, which
  can't be encoded as UTF-8, and this tokenizer reads UTF-8 bytes. The harness counts them as skipped,
  not passed.

### The 16 failures

- All 16 are in `test3.test`, and their tokens match. Only the column of one error differs.
- The inputs are `<?X X`, `<?X X?` and similar, for X in a, b, y, z, A, B, Y and Z. Each run expects
  `eof-in-processing-instruction` at column 4. Their counterparts `<?a` … `<?Z` also expect column 4.
- The spec raises the error at the end of input, which is column 6 or 7 for the longer inputs. That is
  where this tokenizer puts it, and where it puts every other EOF error in the suite.
- The processing-instruction states are a recent addition to the spec, and these expectations look like
  an artefact of the generator that wrote them. I've left them failing rather than fit the code to them.

### History

Each of these steps was verified before it was tested.

| Step | Tokens | Tokens + errors |
|---|---:|---:|
| Data, tag and attribute states only | 45.3% | 42.1% |
| + comments, DOCTYPE | 60.7% | 56.6% |
| + processing instructions | 61.1% | 57.1% |
| + RCDATA, RAWTEXT, script data, PLAINTEXT, CDATA | 62.1% | 58.8% |
| + character references | 100.0% | 95.3% |
| + input-stream errors, error positions, UTF-16 columns in the harness | 100.0% | 99.8% |

## Differential test against html5ever

`tests/differential.py` (test code) runs html5tok and html5ever 0.40.1's tokenizer on the same input, in
the data state, and compares their tokens:

- start tags with attributes, end tags and DOCTYPE names;
- comments, and character data with adjacent character tokens merged.

Parse errors, the self-closing flag and DOCTYPE identifiers aren't compared.

| Inputs | Count | Identical tokens |
|---|---:|---:|
| html5lib tokenizer inputs (data state, valid UTF-8, no `<?`) | 6,646 | 6,646 (100.0%) |
| html5lib tokenizer inputs containing `<?` | 52 | 24 (46.2%) |
| HTML spec, parsing chapter (0.9 MB) | 1 | 1 (100.0%) |
| random mixes of HTML fragments | 20,000 | 20,000 (100.0%) |

The `<?` inputs differ on purpose: the WHATWG spec added processing-instruction states recently, and
html5ever 0.40.1 doesn't implement them yet. html5tok follows the current spec there, and html5lib-tests agrees with
it.

To reproduce:

```bash
python3 tests/differential.py bazel-bin/html5tok/html5tok bench/html5ever-tok/target/release/html5ever-tok path/to/html5lib-tests/tokenizer page.html
```

## Robustness and scaling

`tests/stress.py` is test code, outside the proof boundary. It checks empirically what the proofs
already claim, and measures what they don't: speed.

- **Fuzz:** 20,000 runs on random bytes and random mixes of HTML fragments, across all six initial
  states. Every run exited with status 0 and well-formed output.
- **Scaling:** large inputs built to stress one path each. The time is wall-clock for the whole CLI,
  including reading stdin and writing the output.

| Input | 1 MB | 8 MB | ratio |
|---|---:|---:|---:|
| plain text | 0.02 s | 0.16 s | 7.1× |
| many tags | 0.08 s | 0.48 s | 6.3× |
| many attributes, one tag | 0.05 s | 0.46 s | 9.0× |
| unclosed comment | 0.05 s | 0.40 s | 8.6× |
| ampersands | 0.04 s | 0.31 s | 7.4× |
| named references | 0.15 s | 1.19 s | 8.0× |
| numeric references | 0.04 s | 0.31 s | 8.4× |
| script escapes | 0.04 s | 0.31 s | 7.9× |
| random bytes | 0.06 s | 0.46 s | 8.3× |

### A bug that the proofs couldn't catch

- The first scaling run hung on "many attributes, one tag": one tag with about 130,000 attributes was
  still running after 11 minutes.
- The cause was the duplicate-attribute check, which compared each new name with every earlier one, so
  the cost was quadratic in the number of attributes.
- It had a proved loop measure, so it terminated, but termination is not speed.
- The first fix was a `std::collections::HashSet`. A review pointed out that std's hasher for total code
  has a fixed seed, so an attacker could choose colliding names. The fix now in place is a `BTreeSet` of
  the tag's attribute names: O(log n) per attribute in the worst case, with the same verdict under
  `#![total]`.
- Proving a cost bound would need a cost model, which Rattle doesn't offer. So linear time is a measured
  property here, not a proved one.
