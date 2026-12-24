# A text-mode web browser in Rattle: the plan

This branch (`browser`) extends the verified tokenizer into a lynx/w3m-style terminal browser. Scope,
as agreed:

- **Rendering:** text mode. Block and inline layout, wrapping, headings, lists, `pre`, simple tables,
  numbered links you can follow, `alt` text.
- **Networking:** a verified HTTP/1.1 client over the standard library's TCP for `http://`, plus
  `file://`. For `https://`, `curl`, labelled as an unverified helper outside the proof boundary.
  (Changed in B4: Rattle can't start a process, so curl runs in a helper beside the browser, not
  as its subprocess. See below.)
- **CSS:** parsing, selectors, the cascade and specificity, for the properties a text browser uses
  (`display`, `visibility`, `white-space`, `list-style-type`, …). **No JavaScript**, so `noscript`
  content is shown.

## Using it

```bash
bazel build //browse
```

```bash
bazel-bin/browse/browse http://example.com/
```

On a terminal it is a pager: Enter for the next screen, a number to follow a link, `u` to go
back, `g URL`, `/text`, `?` for the rest, `q` to quit. With output to a pipe, or `--dump`, it
prints the page and its links. `https:` goes over the proved TLS 1.3 client (see `net/README.md`):

```bash
bazel-bin/browse/browse https://en.wikipedia.org/wiki/Rattlesnake
```

## Phases

| Phase | What | Status |
|---|---|---|
| B1 | HTML tree construction (§13.2.6): DOM arena, insertion modes, adoption agency, foster parenting, templates, foreign content, fragments | **done**: 1777/1784 tree-construction tests, crate proved total |
| B2 | CSS: syntax, selectors, cascade, UA stylesheet, `style` attributes | **done**: crate proved total; selector matching agrees with cssselect on 5590/5590 random cases; 29/29 cascade tests |
| B3 | Layout to text: wrapping, blocks, lists, tables, links | **done**: crate proved total; 27/27 golden tests (30/30 after B4's fixes); 6000/6000 random documents on every layout property |
| B4 | Networking: URLs, HTTP/1.1 (chunked, redirects), `file://`, `https://` via `curl` | **done**: `web` proved total, `net` and `browse` never panic; 987/987 WPT URL tests, 2,782/2,782 WPT IDNA tests; 12,000/12,000 fuzzed responses agree with a model; 34/34 end-to-end HTTP tests |
| B5 | Terminal UI: pager, follow numbered links, back | **done**: `ui` proved total, `browse` never panics; 28/28 pager tests, including one in a pseudo-terminal; 400 random sessions clean |

## The proof boundary

| Part | Verified? | What is proved |
|---|---|---|
| `tokenizer` | yes | total: no panic, no out-of-bounds access, terminates on every input |
| `html` (tree builder, DOM) | yes | total, as above |
| `css` (B2) | yes | total |
| `layout` (B3) | yes | total |
| `web` (B4): URLs, HTTP messages, encodings | yes | total |
| `net` (B4): `file:`, `http:` over TCP, redirects | yes | `never_panics`: no panic. I/O can't be total, since a socket can block; timeouts and a 32 MiB cap bound it |
| `browse` (B4) | yes | `never_panics` |
| `https://` helper: `tools/https-helper.sh` and `curl` (B4; replaced by `tls` in [TLS_PLAN.md](TLS_PLAN.md) T6) | **no** | a separate process; what it sent back was untrusted bytes to the verified parser |
| `ui` (B5): the pager | yes | total |
| Terminal I/O in `browse` (B5) | yes | `never_panics` |

"Total" is about crashes and termination, not about matching the spec. Conformance comes from the
tests (html5lib-tests for HTML).

## Design decisions in B1

- **Streaming.** The tokenizer drives the tree builder through a `Sink` trait (`tokenize_into`).
  After each token the sink can switch the tokenizer to RCDATA, RAWTEXT, script data or PLAINTEXT.
  All four have rank 0 in the tokenizer's termination measure, so the measure still falls, and the
  tokenizer's proof carries over. The sink also reports whether the adjusted current node is foreign,
  which makes `<![CDATA[` open a CDATA section.
- **An arena DOM, with every access checked.** Nodes live in a `Vec` and refer to each other by
  index. Each access checks its index, and an index out of range reads as "no node". So memory
  safety needs no global invariant about the indices. The cost is that a bug in the builder would
  give a wrong tree, not a crash. The tests check the tree.
- **A reprocessing cap.** "Reprocess the token" chains are bounded by a fuel of 64 per token, which
  makes termination easy to prove. A token that ran out of fuel would be dropped and flagged
  (`out_of_fuel`). This never happens in the test suite, nor in 20,000 runs of tag-soup fuzzing; the
  longest real chains are a handful of steps. This is a behavioural cap, not an assumption: the proof
  doesn't depend on it never being hit.
- **Scripting disabled.** The browser runs no script, so `<noscript>` is parsed as ordinary content.
- **No `Vec::insert`.** It is not total (it can panic if allocation fails; `push` aborts instead),
  so insertion rebuilds the vector with pushes.

## Design decisions in B2

- **Matching by sets, not by backtracking.** A selector is matched for all elements at once, with one
  pass in tree order per compound. The pass marks the elements whose parent (`>`), an ancestor
  (descendant), the previous sibling (`+`) or an earlier sibling (`~`) is already marked. This gives
  the same answer as right-to-left backtracking, with no search, and its termination proof is loop
  counting. See `css/README.md`.
- **Only the properties a text browser renders** are parsed into values. Every other declaration is
  parsed and then ignored. Values outside the supported keywords are invalid, which keeps the
  earlier value, as in CSS.
- **Contracts at the joints.** Callers see only contracts, so the scanning helpers carry small
  ones, which the prover checks like everything else: "returns a position after its input"
  (`i < result`), "`add` never decreases", and "a hex digit is below 16". They are what the loop
  measures need.
- **`cssdump`**, a test binary (proved, like `html5tree`), prints computed styles or selector matches
  for the test scripts.

## Design decisions in B3

- **No recursion, so tables go innermost first.** A table met inside a cell has already been laid
  out (in reverse tree order, a nested table comes before its ancestors), and is copied in as
  lines. Each block subtree is laid out by one loop over enter and leave events.
- **Cells are laid out three times**: in one column, which gives the minimum width; in the full
  width, which gives the natural width; and in the column's final width. The measuring runs skip
  alignment and don't break long words, so they measure content, not padding.
- **Sanitize before layout.** C0/C1 controls and DEL are removed from text and attribute values
  as they enter layout. A hostile page can't send the terminal an escape sequence, and the
  random tests check this.
- **`htmlrender`**, a proved binary, prints a page at a given width, plain or with ANSI
  attributes, followed by its references. It is the renderer the browser in B5 will use.

## Design decisions in B4

- **The parsers are total, the I/O never panics.** The URL parser, the HTTP response parser and
  the decoders (`web`) read every untrusted byte, and are proved total. `net` only moves bytes:
  it resolves, connects, sends, reads with timeouts and a size cap, and loops over redirects. It
  is proved never to panic. Its functions are `#[partial] #[unconfined]`, as any that use the
  network must be.
- **curl beside the browser, not under it.** Rattle's standard library can't start a process.
  It has no `Command`, and its Linux layer has no `fork`, `clone` or `execve`. So
  `tools/https-helper.sh` runs on its own and serves requests over two named pipes (see
  `net/README.md`). It runs curl with `--raw --include` and no `-L`. TLS is all that stays
  outside the boundary: status, headers, chunking and redirects are parsed by the verified code.
- **Read until close.** Every request says `Connection: close`, so a response is whole when the
  connection ends. (Since replaced by keep-alive: see `net/README.md`.) Framing still matters: chunked bodies are decoded, `Content-Length` cuts the
  body, and conflicting lengths are an error rather than a guess.
- **Encoding sniffing, simplified.** BOM, then `charset`, then `<meta>`, then "valid UTF-8 or
  windows-1252". There were only two decoders at first; now every single-byte encoding and
  UTF-16 are decoded, and the multi-byte East Asian ones are not. See `web/README.md`.
- **Style sheets in document order.** `css::sheet_sources` lists `<style>` text and
  `<link rel=stylesheet>` hrefs in tree order. `browse` fetches the links (at most 32) and passes
  the sheets to `layout::layout_all`, so a later sheet wins over an earlier one, as in a browser.
- **`browse`**, a proved binary: `browse [--width N] [--ansi] [--helper DIR] URL` fetches,
  decodes, parses, fetches style sheets, lays out, and prints the page and its links as absolute
  URLs, resolved against `<base href>`. Text that is not HTML is shown as preformatted text;
  other types say what they are. A path starting with `/` means `file:`, and a bare host name
  means `http:`.
- **Real pages found layout bugs.** Wikipedia over the helper showed two, now fixed and in the
  golden tests: a `nowrap` run overflowing the line, and `figure { display: table }` losing its
  content and wrapping its caption one letter per line.
- **Test binaries:** `urltest` (the WPT URL cases) and `httpdump` (prints a parsed response), both
  proved.

## Design decisions in B5

- **The pager is a pure state machine.** `ui` has no I/O. `step(session, command)` updates the
  history, position, search and message, and returns what to do; `screen` draws. So the whole of
  the interactive behaviour is proved total, and can be tested by feeding command lines. Only the
  loop in `browse`, which reads lines, fetches and writes, is `never_panics`.
- **Line mode, not raw mode.** Rattle's Linux layer offers `TCGETS` and `TIOCGWINSZ`, but not
  `TCSETS`, so the browser can't put the terminal in raw mode. Commands are lines ended by
  Enter, and an empty line is "next screen", which keeps paging to one key. This is the second
  deviation from the plan caused by the standard library, after curl in B4.
- **The terminal is found by asking it.** Standard input answering `TCGETS` means interactive
  (or `--interactive` forces it). Standard output answering means clearing between screens. The
  size comes from `TIOCGWINSZ`, else `LINES`/`COLUMNS`, else 24 × 80. A Linux wrapper's
  precondition (`may_pass`) proves only for constant arguments, so the file descriptor is a
  literal at each call.
- **The dump stays.** With `--dump`, or when standard input is not a terminal, `browse` prints
  the page as in B4, so the B4 tests and scripts are unchanged.
