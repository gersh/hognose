# `layout`: an HTML page as terminal text, in Rattle

`layout(dom, root, sheets, width)` (or `layout_all`, given every author sheet in document order, as
the browser fetches them) lays out a parsed, styled document as lines of text, like lynx
or w3m. Each line carries its attribute spans (bold, italic, underline, strike, link). The result
also has the numbered links and the page title. `dump::page_text` writes a page as plain text or
with ANSI attributes, followed by a references list.

**Proved:** the crate is `#![total]`. No function can panic, read or write out of bounds,
overflow, or loop forever, on any input and at any width. There are no assumptions. Layout uses
no recursion, so that every loop has a measure. Tables are laid out innermost first, and an
enclosing table copies a nested one in as finished lines.

## What it does

- **Blocks.** Blocks stack. Blank lines stand in for the UA style sheet's vertical margins: around
  `p`, headings, `pre`, `table`, `dl`, `blockquote`, `fieldset`, and top-level lists. Blank lines
  never double, and there are none at the top or bottom of the page. `blockquote`, `figure` and
  `dd` indent by 4, and lists by 2.
- **Inline text** wraps greedily at the width.
  - `white-space` is honoured: `normal`, `nowrap`, `pre` (tab stops every 8), `pre-wrap` and
    `pre-line`.
  - Spaces collapse across element boundaries.
  - A word longer than the line is broken between code points (except in `pre`/`nowrap`, where
    it overflows).
  - `&nbsp;` and `nowrap` join words: a run that cannot break moves to the next line whole.
    `text-transform` and `text-align` (left, center, right) are applied.
- **Lists.** Markers hang: continuation lines align with the item's text. The markers are
  `* o +` for disc, circle and square, and `1.`, `a.`, `A.`, `i.`, `I.` for numbered lists.
  `ol start`, `li value` and `list-style-type` are respected.
- **Links** show as `text[n]`, numbered in tree order. Links that aren't displayed, or that show
  nothing (no text but white space, and no image or control with text), get no number. On a live
  page, form controls, elements with click listeners and elements with an `onclick` attribute get
  a number too, with no URL: the browser clicks them, or types into them, in the page's scripts.
  `Page::links[n - 1]` is the target.
- **Anchors.** `Page::anchors` gives, for each `id` (and each `a name`), the line where its
  element starts; an element that adds no line of its own gets its parent's. The pager uses this
  for `#fragment` URLs.
- **Replaced elements and controls.**
  - Pictures. With `--ansi`, `browse` fetches and decodes a page's images (`<img src>`, up to
    32 a page) and passes them to `layout_pictures`. An image at least 24 pixels each way is drawn
    as a block of half-block cells (`▀`, `▄`): two pixels a cell, each the alpha-weighted average
    of what it covers, in 24-bit color. A mostly transparent pixel is the terminal's own
    background.
    - A cell is 8 CSS pixels wide, and a half cell 8 tall.
    - The size comes from `width` and `height` (keeping the proportions when only one is
      given), or the image's own.
    - A picture is at most the width wide and 40 lines tall.
    - Without `--ansi` the cells' text is spaces, and `browse` doesn't fetch images at all.
    - `picture.rt` is total, like the rest of the crate.
  - An image that isn't drawn shows as `[alt]`, as `[image]` without `alt`, and as nothing for
    `alt=""`. That covers an image too small, not fetched, not decodable, or without `--ansi`. A spacer
    (no `alt`, `height` of 2 pixels or less) is blank space, a column per 10 pixels of `width`
    up to 60. Hacker News indents its comments with these.
  - Inputs show as `[value______]`, `[x]`, `(*)` and `[Submit]`. Selects show the selected
    option, as `[two v]`.
  - Buttons show their text, `[Go]`. A textarea shows `[textarea: text]`.
  - `iframe`, `video` and `audio` show as `[iframe]`, `[video]` and `[audio]`.
  - Inline SVG is not shown.
- **Tables.**
  - Rows come from `tr` or `display: table-row`, including those inside row groups. Cells come
    from `td`/`th` or `table-cell`. `colspan` is supported, and the caption is centred. In a table
    made by CSS (`display: table` on a `figure`, say), each other child element is a row and
    cell of its own, and a caption is at least as wide as its text needs, up to the width.
  - Columns get each cell's minimum width (its longest word) and share the rest in proportion
    to how much more their natural width needs.
  - Columns are separated by two spaces, with no borders. Empty rows take no lines.
- **Tables move as one block.** When a table sits in a centered or right-aligned block (in
  `<center>`, say), all its lines shift by the same amount, so its columns stay lined up.
- **Quirks mode.** In a document without a doctype, a table doesn't inherit the text style around
  it (§15.3.6): `font-weight`, `font-style`, `white-space` and `text-align` start over. So the
  cells of a table in a `<center>` aren't centered, as in a browser.
- **`display`.** `none` and `contents` work. `inline-block` is laid out as inline.
  `visibility: hidden` text is left out.
- **Terminal safety.** Page text never reaches the terminal with a control character. C0 controls
  other than tab and newline, DEL, and the C1 controls (U+0080–U+009F) are dropped before
  layout. The only escape sequences in `--ansi` output are the ones `dump` writes itself.

## Tests

| What | Result |
|---|---|
| `tests/run_render_tests.py`: 37 golden cases (`tests/render/render.txt`) | **37/37** |
| `tests/run_layout_props.py`: random documents, 3 seeds × 2,000 | **6000/6000** on every property |
| tag-soup fuzzing, random `display`/`white-space` styles, widths 0 to 5000 | 10,000 runs, all clean |

The property tests generate random nested blocks, lists, inline formatting, links, `<br>` and
tables, at random widths. They check four properties:

- **Words:** the output's words (without list markers and link numbers) are exactly the
  document's words, in document order. With tables, the check is on the same multiset, because
  cells side by side interleave their lines.
- **Width:** no line is wider than the width. Tables that can't fit are exempt, since a cell is
  never narrower than its longest word.
- **Links:** the link numbers are 1…n with one reference each.
- **Safety:** with control characters mixed in, none reaches the output.

Timings:

| Input | Time |
|---|---|
| the Go spec (290 KB, 6,500 lines out) | 0.05 s |
| a 1 MB paragraph | 0.06 s |
| a 2000 × 8 table | 0.10 s |
| 20,000 links | 0.16 s |
| 3,000 nested `div`s | 0.03 s |

Three of the golden cases came from Wikipedia in B4. Its CSS made two bugs show: a `nowrap`
run overflowed the line, and a `figure` with `display: table` lost its image and had its caption
laid out one letter per line.

Three planted bugs were refused by the prover:

- an unchecked index in `place_broken`;
- a `sanitize` loop that may not advance;
- a sum of two columns that is only the first of them.

## Layout of the crate

| File | What |
|---|---|
| `src/lib.rt` | `layout`: styles, link and list numbering, tables innermost first, the page |
| `src/engine.rt` | block layout of one subtree: events, blocks, markers, replaced elements |
| `src/line.rt` | lines and spans, paragraph items, `white-space`, wrapping, sanitizing |
| `src/table.rt` | table layout |
| `src/dump.rt` | plain and ANSI text output |
| `proofs/Invariants.antt` | loop measures |

## Limits

- One column per code point. East Asian wide characters and emoji take two columns in most
  terminals, and combining marks take none, so lines with them can be off by a little.
- No CSS box model: margins, padding, widths and floats come from the tag (the UA defaults), not
  from CSS. Floats and positioning are laid out in flow.
- A nested table is laid out at the full width and then copied into its cell. In a narrow cell
  its lines overflow.
- Cells are top-aligned. A cell that spans rows (`rowspan`, 0 for the rest of the table) takes
  its columns in the rows below, and its lines run on into them; the last row it spans is
  made tall enough for what is left of it.
- `visibility: hidden` content is dropped, not left as blank space.
- Generated content, counters and `::marker` styling are not supported.
- `caption-side` is ignored: captions are always on top.
- A list item that shows nothing (say, one holding only an empty link) still gets its marker.
