# A text-mode web browser in Rattle: the plan

This branch (`browser`) extends the verified tokenizer into a lynx/w3m-style terminal browser. Scope,
as agreed:

- **Rendering:** text mode. Block and inline layout, wrapping, headings, lists, `pre`, simple tables,
  numbered links you can follow, `alt` text.
- **Networking:** a verified HTTP/1.1 client over the standard library's TCP for `http://`, plus
  `file://`. For `https://`, a `curl` subprocess, labelled as an unverified helper outside the
  proof boundary.
- **CSS:** parsing, selectors, the cascade and specificity, for the properties a text browser uses
  (`display`, `visibility`, `white-space`, `list-style-type`, …). **No JavaScript**, so `noscript`
  content is shown.

## Phases

| Phase | What | Status |
|---|---|---|
| B1 | HTML tree construction (§13.2.6): DOM arena, insertion modes, adoption agency, foster parenting, templates, foreign content, fragments | **done**: 1777/1784 tree-construction tests, crate proved total |
| B2 | CSS: syntax, selectors, cascade, UA stylesheet, `style` attributes | **done**: crate proved total; selector matching agrees with cssselect on 5590/5590 random cases; 29/29 cascade tests |
| B3 | Layout to text: wrapping, blocks, lists, tables, links | **done**: crate proved total; 27/27 golden tests; 6000/6000 random documents on every layout property |
| B4 | Networking: URLs, HTTP/1.1 (chunked, redirects), `file://`, `https://` via `curl` | next |
| B5 | Terminal UI: pager, follow numbered links, back | |

## The proof boundary

| Part | Verified? | What is proved |
|---|---|---|
| `tokenizer` | yes | total: no panic, no out-of-bounds access, terminates on every input |
| `html` (tree builder, DOM) | yes | total, as above |
| `css` (B2) | yes | total |
| `layout` (B3) | yes | total |
| HTTP over TCP (B4) | planned: yes, `never_panics` | no panic. I/O can't be total, since a socket can block |
| `https://` via `curl` (B4) | **no** | it runs as a separate process; its output is just bytes to the verified parser |
| Terminal I/O (B5) | planned: `never_panics` | no panic |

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
