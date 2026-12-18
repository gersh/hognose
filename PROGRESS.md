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
     - the "control/noncharacter in input stream" errors, which need decoding (⏳).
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
     - (a) every StartTag/EndTag name and attribute name has no ASCII uppercase byte;
     - (b) each output byte comes from the input, or is the ASCII lowercase of an input byte, or is part
       of an inserted U+FFFD (or of a decoded character reference, once those exist).
   - The user's original "tokens only contain bytes from the input" is **false under the spec** because
     of lowercasing and U+FFFD, so (b) is its honest restatement.

## html5lib-tests tokenizer suite (runs = tests × initial states)

| File | Runs | Needs |
|---|---|---|
| test1–4, domjs, unicodeChars, … | 2,424 | core states (+ some entity cases) |
| entities, namedEntities, numericEntities | 4,626 | character references |
| total | 7,050 | |

## States

| State | Status | Notes |
|---|---|---|
| Data | ✅ | `&` treated as text until char refs exist |
| RCDATA | ⏳ | |
| RAWTEXT | ⏳ | |
| Script data (+ escape states, ~14) | ⏳ | |
| PLAINTEXT | ⏳ | |
| Tag open | ✅ | `!` (markup declaration) ⏳ |
| End tag open | ✅ | |
| Tag name | ✅ | ASCII-lowercased |
| RCDATA/RAWTEXT/script less-than, end tag open, end tag name | ⏳ | need "appropriate end tag" |
| Before attribute name | ✅ | |
| Attribute name | ✅ | duplicate attributes dropped with error |
| After attribute name | ✅ | |
| Before attribute value | ✅ | |
| Attribute value (double/single/unquoted) | ✅ | `&` ⏳ |
| After attribute value (quoted) | ✅ | |
| Self-closing start tag | ✅ | |
| Bogus comment | ✅ | |
| Markup declaration open | ⏳ | lookahead |
| Comment start … comment end bang (10 states) | ⏳ | |
| DOCTYPE … bogus DOCTYPE (~19 states) | ⏳ | |
| CDATA section (+ bracket, end) | ⏳ | tokenizer tests: no foreign content, so `[CDATA[` is a bogus comment |
| Character reference states (~10) | ⏳ | named table of 2,231 entries |
| Input preprocessing (newlines) | ✅ | |

## Log

- **Phase 1 spike:** 14 states + preprocessing + main loop verify under `#![total]`.
  - Sizes: 553 lines of Rattle, ~10 lines of invariants, no hand proofs. Full-crate verify takes ≈3.7 s.
  - Planted bug: removing the reconsume cap fails `loop-pos-smaller`, as it should.
  - Not yet run against any test.
