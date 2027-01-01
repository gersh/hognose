# `devtools`: view source and the inspector, in Rattle

The developer tools' logic, apart from the window, all pure and `#![total]`. `gui` draws what
it makes (F12 and Ctrl+U, see [gui](../gui/README.md)), and `boxdump` prints it for tests and
for `tools/pagecheck.py`.

| File | What it does |
|---|---|
| `source.rt` | `source_page(src, address)`: a page showing HTML source, a numbered `<div>` per line in DejaVu Sans Mono, with tags, attribute names, values, comments and the doctype in Chrome's colours. A scanner follows the source as a tag at a time (with the text of `<script>` and `<style>` left alone up to its end tag); every byte is escaped, tabs are four spaces, and sources over 4 MiB are cut, with a note. |
| `inspect.rt` | `describe(dom, root, styles, visuals, layout, sheets, screen, node)`: what the inspector says of an element, a line each: its path (`html > body > div#main.a`), its border box, its box's kind and its margins, borders and padding as `getComputedStyle` gives them, its computed `display`, `float`, `clear`, `box-sizing`, sizes and limits, margins and padding as specified, borders, font, colours, `text-align`, `white-space`, `vertical-align` and flex values, then the rules that match it. `highlight(layout, node)` is the overlay Chrome draws: the margins, borders, padding and content of each of the element's boxes in four translucent colours (or its pieces on lines, for an inline element). `panel(...)` is the panel along the bottom of the window, as a display list; `wrap` cuts its lines to the window's width at character starts. |
| `computed.rt` | What `getComputedStyle` resolves of a box in ways of its own: margins (those given in pixels as given, others as used), borders, padding, and the display an element computes to (a flex item, a table's part, a failed image, a button). |
| `rules.rt` | `matching(dom, root, sheets, screen, node)`: the style rules that match an element, latest first, its `style` attribute first of all, each as its selector list and declarations written back out as text (`text_of` writes CSS tokens). At most 200 rules from the sheets. |

## What is proved

The crate is `#![total]`: no panic, no overflow, no index out of bounds, and every loop ends,
whatever the source or the page. Lengths and positions that come from layout are added with
saturating arithmetic, so a page with boxes at the edges of `i64` draws a clipped highlight,
not a crash.

Five planted bugs check it (`tests/planted_bugs.py devtools`): padding a line number with a
loop that need not stop, wrapping a line that can back up to where it started (no progress),
the box around an element's pieces added without saturating, reading a rule's match flag
past its end, and writing a fifth side of an element's padding. All refused.

Not proved: that what it says is what Chromium says. The tests check that.

## How it is tested

`tests/run_devtools_tests.py` (needs `boxdump` and Playwright's Chromium):

- **View source**: the page `boxdump source` makes must show the document exactly. Its lines,
  read back with Python's HTML parser (each `<div>`, less its number), must be the document's
  lines; the numbers must count from 1; every run coloured as a tag must start or end one.
  The 504 box test pages and 300 random documents of HTML-ish pieces (comments, `<script>`
  with `<` in it, quotes, CRLF, tabs, UTF-8): **804/804** shown exactly.
- **The inspector**: for every element of the box test pages at 800×600, what it says is
  compared with Chromium's `getBoundingClientRect` and `getComputedStyle`: the border box, the
  margins, border widths and padding, `display`, `float`, the font size, `color` and
  `background-color`. **432,752/432,762** values agree, lengths within half a pixel. An element
  with no box of its own, as an inline one, has its margins, borders and padding compared as its
  style gives them. 13 values that the inspector shows only as `calc(...)` aren't compared. The
  ten that differ are listed in the script as known, by page, element and what ours is:
  - four `<style>` elements inside SVG are `inline` in Chromium and `none` in hognose, which
    doesn't show their text in the text browser; neither draws them;
  - the boxes of the text set along an arc in `svg-text-path.html` (its `<text>` and
    `<textPath>`) are 0.7 px wider at the left in Chromium, whose box of a glyph turned on a
    path reaches further from its pen than the glyph's own extent does (the pixels agree);
  - the 5% padding of an absolutely positioned box in an inline element
    (`inline-containing-block.html`) is 4.19 px, as both lay it out; Chromium's
    `getComputedStyle` says 20 px, 5% of the block around;
  - the margins, borders and padding of an element under `display: contents`
    (`spacing-percent-contents.html`), which are shown as 0 (see Limits).

`boxdump inspectall` says it of all of a page's elements from one layout; one element of each page
is asked for by `boxdump inspect` too, and must say the same. Pages run side by side, in one
Chromium: about a minute on four CPUs.

Writing the test found these, all fixed: the margins shown were the used ones, which an
over-constrained width changes (`getComputedStyle` gives the specified ones); a hidden input had a
white background, borders and padding; and an `<option>` had no padding (`visual`'s UA sheet).

`tests/run_gui_tests.py` drives both through the window (see `gui`).

## Limits

- An element under `display: contents` has no box, and its margins, borders and padding are shown
  as 0; only its background is kept.
- The display shown for an element is the cascade's (`flex`, `grid`, `flow-root` and their
  inline forms by name), blockified for floats, flex and grid items and the root as
  `getComputedStyle` does it. A grid item's `auto` margin is shown as 0, as Chromium shows it,
  though it moved the item. Replaced elements (`img`, `video`, `iframe` and the like),
  which the UA sheet makes `inline-block`, are shown as `inline`, as Chromium has them,
  unless the page sets their `display`.
- Matching rules are the author sheets' (and `style` attributes'), not the UA sheet's, and
  their order is the sheets' order, not sorted by specificity; which declaration wins is not
  marked.
- View source fetches the page again (as Chrome does), and doesn't follow links in it.
