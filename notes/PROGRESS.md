# Progress

Target: the WHATWG tokenizer state machine
(https://html.spec.whatwg.org/multipage/parsing.html#tokenization). Input is UTF-8 bytes, preprocessed:
CR LF and lone CR become LF. Output is tokens plus parse errors.

Legend:
- ✅ implemented and verified (crate builds with proofs under `#![total]`)
- 🧪 also checked against html5lib-tests
- ⏳ deferred
- — out of scope

## Scope decisions (Phase 1)

1. **States, in order of work.**
   - Core: data, tags, attributes, comments, DOCTYPE.
   - Then the text states that html5lib tests start in: RCDATA, RAWTEXT, script data with its escape
     states, PLAINTEXT, CDATA.
   - **Character references are in scope, but last.** They cover 4,626 of the 7,050 test runs, so without
     them the overall pass rate is capped near 34%. Results will be reported per file and overall, with
     and without the entity files.
2. **Bytes, not code points.** Every branch in the spec that names a character names an ASCII one. A
   non-ASCII code point always takes "anything else", which appends or emits it unchanged. So running on
   UTF-8 bytes gives the same tokens as running on code points.
   - Exceptions, handled specially or deferred:
     - NUL → U+FFFD, emitted as the bytes `EF BF BD`;
     - numeric character references, which encode a code point as UTF-8;
     - the "control/noncharacter in input stream" errors, found by a separate verified pass that matches
       UTF-8 byte patterns (✅).
   - Invalid UTF-8 passes through as bytes. html5lib tests are valid Unicode, except the lone-surrogate
     tests (`doubleEscaped`), which can't be UTF-8; the harness reports them as skipped.
3. **Errors.** Each error records a byte offset into the preprocessed input. The harness (trusted test
   code) turns offsets into the 1-based line/column that html5lib uses. RESULTS.md will report two pass
   rates: tokens only, and tokens + errors.
4. **Termination design.** The main loop dispatches one byte at a time. A state returns `false` for the
   spec's "reconsume", and the same byte is dispatched again, at most `MAX_RECONSUME = 8` times. The
   measure is `9 * remaining + (8 - spins)`.
   - The cap is a belt: I claim no reachable chain in the spec reaches it.
   - If one ever did, the byte would be consumed anyway, so the cost would be a wrong token, never a hang.
   - Lookahead states (markup declaration open, DOCTYPE PUBLIC/SYSTEM, named references) will consume
     `n ≥ 1` bytes with `pos + n ≤ len`, which keeps the same measure.
5. **One function per state, plus a dispatcher with `return` in each arm.** This keeps every declaration
   far under AnTT's 50M-step limit.
6. **CLI.**
   - It reads all of stdin (a file goes in via `< file`), tokenizes, and writes a line-based, hex-escaped
     token format to stdout.
   - The harness passes the initial state and `lastStartTag` as arguments; `std::env::args` makes no
     syscall and has a contract.
   - All I/O uses std's verified `io::read`/`io::write`, so **there is no foreign code**.
7. **Properties to prove.**
   - Must: memory safety, no panics, termination (all from `#![total]`).
   - Planned functional properties:
     - (a) every StartTag/EndTag name and attribute name has no ASCII uppercase byte — **✅ proved**, as
       the invariant of the `Name` type (see below);
     - (b) each output byte comes from the input, or is the ASCII lowercase of an input byte, or is part
       of an inserted U+FFFD or of a decoded character reference — **not attempted yet** (see the log).
   - The user's original "tokens only contain bytes from the input" is **false under the spec** because
     of lowercasing and U+FFFD, so (b) is its honest restatement.

## html5lib-tests tokenizer suite (runs = tests × initial states)

| File | Runs | Needs |
|---|---|---|
| test1–4, domjs, unicodeChars, … | 2,424 | core states (+ some entity cases) |
| entities, namedEntities, numericEntities | 4,626 | character references |
| total | 7,050 | |

## States

Every state of §13.2.5 is implemented and verified (✅🧪), except the CDATA-in-foreign-content case,
which needs a tree builder: with no tree, `<![CDATA[` is always a bogus comment, as html5lib-tests
expects of a tokenizer on its own.

| Group | States | Status |
|---|---|---|
| Data, RCDATA, RAWTEXT, script data, PLAINTEXT | 5 | ✅🧪 |
| Tag open, end tag open, tag name | 3 | ✅🧪 |
| RCDATA/RAWTEXT/script less-than, end tag open, end tag name | 9 | ✅🧪 |
| Script data escape and double-escape states | 11 | ✅🧪 |
| Attribute states, self-closing start tag | 8 | ✅🧪 |
| Bogus comment, markup declaration open (lookahead) | 2 | ✅🧪 |
| Comment states | 10 | ✅🧪 |
| DOCTYPE states | 19 | ✅🧪 |
| CDATA section, bracket, end | 3 | ✅🧪 |
| Processing instruction states (current spec §13.2.5.72–76) | 5 | ✅🧪 |
| Character reference states (named via a generated 2,231-entry table, ambiguous ampersand, numeric, hex, decimal, numeric end with the C1 remap table) | 8 | ✅🧪 |
| Input preprocessing (newlines) and input-stream errors | — | ✅🧪 |

## Log

- **Phase 1 spike:** 14 states + preprocessing + main loop verify under `#![total]`.
  - Sizes: 553 lines of Rattle, ~10 lines of invariants, no hand proofs. Full-crate verify takes ≈3.7 s.
  - Planted bug: removing the reconsume cap fails `loop-pos-smaller`, as it should.
  - Not yet run against any test.
- **Phase 2:**
  - Added the comment, DOCTYPE, PI, text and CDATA states, then character references. Each step was
    checked against the suite before the next one.
  - Results, tokens / tokens + errors: 60.7% / 56.6% after comments and DOCTYPE; 62.1% / 58.8% after the
    text states; **100.0% / 99.8%** (7,042 / 7,026 of 7,046 runs) after character references and
    input-stream errors.
  - The 16 remaining runs (test3.test) expect `eof-in-processing-instruction` at column 4 for any input
    from `<?a a` to `<?Z Z?`, which is not where the end of input is. I've left them failing rather than
    fitting the code to them.
  - Harness fix: html5lib-tests counts columns in UTF-16 code units, so a character outside the BMP
    counts twice.
  - Property (a) is proved with a type invariant: `Name` is a byte vector with a ghost field
    `NoUpper bytes`. Its fields are private, so every way of making or growing a `Name` has to re-prove
    it. One 20-line hand proof (`proofs/Names.antt`) covers `push`; the rest is automatic.
    `Name::as_slice` exports the fact in its `ensures`. Planted bug: pushing `c` instead of `lower(c)` is
    refused at `push-requires`.
  - No `assume`, axiom or `#[trusted]` anywhere. The named-reference table is generated by
    `tools/gen_entities.py` (unverified tooling), but it is plain data the verified code only reads,
    with bounds checks proved.
  - Sizes: about 2,100 non-blank lines of Rattle in `tokenizer/src` (including the 57-line generated
    table), 122 lines of AnTT (specs, invariants, one proof). A full re-verification of the tokenizer
    crate takes about 6 s.
- **Pre-launch:** the reconsume cap (decision 4 above) is gone.
  - Termination is now proved from the state machine: a rank per state (and per byte, for the attribute
    name state), a contract on each state function that reconsuming lowers the rank, and the measure
    `8 × (bytes left) + rank`.
  - It needed a ghost invariant on `Tokenizer` (the character reference return state never reconsumes)
    and one 3-line hand proof (`proofs/Step.antt`).
  - Results are unchanged: 99.8%, fuzz clean, linear scaling.
