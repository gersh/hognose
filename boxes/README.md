# `boxes`: CSS layout in pixels, in Rattle

The GUI's layout: a styled document laid out at a viewport width, in 1/64 pixels as Chromium's
layout units are, then a display list painted on a `raster::Canvas`. The crate is `#![total]`.

```
layout(&Doc { dom, styles, visuals, fonts, pictures, width, height }, root) -> Layout
paint::display_list(&doc, &layout) -> Vec<Item>         // fills, text runs, pictures
paint::paint(items, canvas, fonts, caches, bitmaps, scroll)
```

`styles` come from the `css` crate's cascade, `visuals` from the `visual` crate (colors, font
sizes and families, margins, borders, padding, widths, `line-height`, `vertical-align`),
`fonts` are the six DejaVu faces, and `pictures` the intrinsic sizes of the page's images.

## What it lays out

- The box model: margins (with `auto` centering), borders, padding, `width`/`height` and
  `min-`/`max-`, `box-sizing`, percentages.
- Block formatting with margin collapsing: siblings, parent and first or last child, empty
  blocks that margins collapse through, negative margins; the root's margins don't collapse.
- Inline formatting: white space collapsing and `white-space` (`pre`, `nowrap`, `pre-wrap`,
  `pre-line`), greedy line breaking at spaces and `<br>`, `text-align`, `line-height` (normal,
  numbers, lengths) with half-leading as Chromium rounds it, `vertical-align` (baseline, sub,
  super, middle, top, bottom, text-top, text-bottom), inline padding, borders and backgrounds.
- Text measured with the fonts' advances and `kern` pairs, summed unrounded as browsers sum
  them, and line heights from the fonts' rounded ascent, descent and line gap.
- `inline-block` and images as atoms on lines, sized from `width`/`height`, the image or both;
  block-level images.
- Lists: markers (disc, circle, square, decimal, alpha, roman), `start`, `list-style: none`.
- Tables: columns from the cells' minimum and maximum widths, `colspan` spread in proportion,
  `width` (as a border box), `border-spacing`, captions above the table's border, row groups,
  `vertical-align` in cells, nested tables, `border` and `cellpadding` attributes.
- `display: none`, the canvas background propagated from the root or `<body>`, inset and outset
  border shading as Chromium computes it, underline and line-through, and scrolling the painted
  viewport.

Not done: floats, positioning, `overflow`, `direction` and writing modes, `text-indent`,
`letter-spacing`, justification, hyphenation, row spans, fixed table layout, italic faces
(the six faces are regular and bold of DejaVu Sans, Serif and Sans Mono), and text shaping
beyond `kern` (GPOS kerning and ligatures are G5's).

## What is proved

Totality: no panic, no overflow, no index out of bounds, and termination, whatever the document
and its styles hold. Huge, negative and percentage lengths are clamped to ±2^36 1/64 pixels, and
every loop has a measure.

Five planted bugs, in `tests/planted_bugs.py`, check that the proofs bite (two are in `visual`):
an inline atom's box placed without checking it exists, line breaking that stops moving on after
a forced break, and border shading that divides by a zero channel are all refused.

Not proved: that the layout is CSS's. The tests check that.

## How it is tested

`boxdump` is a CLI that reads fonts, images and a page from stdin and prints every element's
border box, or paints the page as a PPM (its header comment has the format).

- `tests/run_box_tests.py` lays out pages in Chromium (through Playwright) and in `boxdump`, and
  compares every element's `getBoundingClientRect` within 1 px:
  - 6 hand-written pages (block margins, inline formatting, lists, tables, images) at 800 and
    360 px wide: 12/12 page layouts, 436/436 elements;
  - 600 random documents (`--random 300` with seeds 1 and 3; nested blocks, inline elements, inline-blocks, `<br>`, lists, tables,
    three font families, sizes, line heights, margins, padding, borders, widths, alignment):
    575/600 pages with every box within 1 px; 41,837/42,836 elements. The rest are mostly
    inline-element edge cases where one line breaks differently, which then moves what follows.
  - `--causes` prints the likeliest first wrong box of each failing page.
- `tests/run_box_props.py` checks properties with no browser, on 1,000 random documents,
  1,000 "fitting" documents built so nothing is wider than its container, and 100 extreme ones
  (lengths of ±10^30 px, 2,000 nested blocks, 20,000-letter words, 400 columns, `colspan=65535`):
  boxdump finishes and stays in range; block boxes start inside their parent, end above its
  bottom, and stack in order; the page covers every box; and in fitting documents every box
  nests left to right and nothing passes the page's right edge. 0 failures.
- `tests/run_box_goldens.py` paints each hand-written page at 800×600 and compares it with
  `tests/boxes/golden/` pixel for pixel (`--update` rewrites them). With `--chromium` it also
  scores the paint against a Chromium screenshot: 99.9% of pixels within a tolerance of 48 on
  average (the differences are anti-aliasing, hinting and the missing italics).

Laying out and painting a 1280×800 page of text takes about 15 ms, the process start included.
