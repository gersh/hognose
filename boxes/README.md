# `boxes`: CSS layout in pixels, in Rattle

The GUI's layout: a styled document laid out at a viewport width, in 1/64 pixels as Chromium's
layout units are, then a display list painted on a `raster::Canvas`. The crate is `#![total]`.

```
layout(&Doc { dom, styles, visuals, fonts, pictures, controls, focus, width, height }, root) -> Layout
paint::display_list(&doc, &layout) -> Vec<Item>         // fills, text runs, pictures
paint::paint(items, canvas, fonts, caches, bitmaps, scroll)
control::hit(&doc, &layout, x, y) -> Option<usize>      // the element under a pixel
```

`styles` come from the `css` crate's cascade, `visuals` from the `visual` crate (colors, font
sizes and families, margins, borders, padding, widths, `line-height`, `vertical-align`),
`fonts` are the six DejaVu faces, then the fallbacks (FreeSans, FreeSerif, WenQuanYi Zen Hei for CJK, Loma for Thai, Unifont and Noto Color Emoji, the last four where they are installed), `pictures` the intrinsic sizes of the page's images,
`controls` the form controls' live values (a page's scripts', or what was typed) and `focus` the
control with the keyboard.

## What it lays out

- `<center>`, `align` and `text-align: -webkit-center`/`-webkit-right`, which move blocks as
  well as lines.
- The box model: margins (with `auto` centering), borders, padding, `width`/`height` and
  `min-`/`max-`, `box-sizing`, percentages.
- Block formatting with margin collapsing: siblings, parent and first or last child, empty
  blocks that margins collapse through (with no height or a zero one, nested too, each placed
  where it would be with a bottom border, below its children's margins), negative margins;
  the root's margins don't collapse.
- Inline formatting: white space collapsing and `white-space` (`pre`, `nowrap`, `pre-wrap`,
  `pre-line`), greedy line breaking at spaces, `<wbr>` (even between `nowrap` runs; it has no
  box, `wbr.rt`) and `<br>` (with `text-wrap: balance`, as
  narrow as the lines can be without taking more of them, up to six lines, as Blink does, an
  absolutely positioned child among them not stopping it, `balance-with-absolute.html`; with
  `pretty`, no last line much shorter than the rest, as Blink's scoring breaks the last four
  lines; `balance.rt`, `text-wrap-style.html`), `text-align`, `line-height` (normal,
  numbers, lengths) with half-leading as Chromium rounds it, `vertical-align` (baseline, sub,
  super, middle, top, bottom, text-top, text-bottom, a length, and a percentage of the line
  height, `normal` taken as 1.164 em; the boxes of inline elements that hold text move with it,
  `top` and `bottom` as subtrees of the line's own, `valign.rt`, `inline-vertical-align.html`), inline padding, borders and backgrounds. A line with
  text or an atom on it gives its block a baseline even when `line-height: 0` makes it no
  height; an empty line gives none.
- Breaking inside words (`wrap.rt`): `overflow-wrap: break-word` cuts a word that has no room
  on a line where the line ends, beside floats only if a letter fits there; `overflow-wrap:
  anywhere` and `word-break: break-all` let a line break after any letter, which also makes
  the narrowest the content can be a letter wide. None of them breaks a word where lines can't
  wrap (`nowrap`, `pre`). The rest of a cut word is measured on its
  own (no kerning across the cut), and beside a broken image's icon the next word is cut to
  the room there, as beside the float Chromium makes of the icon. Not done: combining marks
  are cut from their letters.
- `-webkit-line-clamp` (`line_clamp.rt`): a vertical `display: -webkit-box` with a clamp of N
  is laid out as a block that holds its floats, and its content ends at its N-th line's
  bottom. Lines in blocks inside it count too, and the last line shown ends in an ellipsis
  where more follow (`line-clamp-ellipsis.html`).
- Any other `-webkit-box` is a flex container that the `-webkit-box-` properties arrange
  (`visual/src/legacy_box.rt`), as Chromium has it: a run of its children that are inline
  makes one anonymous item instead of an item each, and an item starts no wider than the box
  and shrinks, by its `-webkit-box-flex`, below its content's least width.
- A `<button>`'s content is centred vertically when the button is taller than it (`button.rt`),
  as Chromium's button layout does; an absolutely positioned child isn't moved with it.
  A `<button>` with `display: block`, `flex` or `grid` and an automatic width shrinks to fit
  (`button-display.html`).
- `box-decoration-break: clone` on inline elements (`cloned.rt`): each line's part has its own
  start and end margin, border and padding, which take room on the line, and its own
  background, corners and shadow (`box-decoration-break.html`). A right-to-left element
  starts at its right edge: the margins, borders and paddings on its sides are where they are
  named, on whichever lines it starts and ends.
- `text-box-trim` and `text-box-edge` (`text_box.rt`): the first and last lines of a block, or
  of the blocks first and last in it, cut to the font's cap height, x-height, alphabetic
  baseline or text edges, and an inline element's box likewise (`text-box.html`).
- Font features (`features.rt`, `shaping::simple`): `liga`, `clig`, `dlig`, `hlig`, `calt` and
  the figure features as `font-variant-ligatures` and `font-variant-numeric` ask, and any of 64
  tags by `font-feature-settings`; `font-kerning: none` (`font-features.html`). Letters are
  shaped a word at a time within one element. Not done: `ccmp` and `locl` for Latin text,
  form controls' text, small capitals' runs, ligatures across elements, and the kerning Chromium keeps
  between two letters that `word-break: break-all` parts.
- Soft hyphens (`&shy;`, U+00AD): not drawn nor measured, but a line may break after one, and
  then a hyphen is drawn at its end; a break there counts only where the hyphen fits too, and a
  word's narrowest (min-content) part includes it (`soft-hyphens.html`: 100.0% of Chromium's
  pixels). `hyphens: none` (inherited) takes those breaks away, also where the soft hyphen
  ends one element's text and the word goes on in the next (`hyphens.html`: every box within
  1 px, 100.0% of Chromium's pixels)
- `text-align: justify`: the shown spaces of each line but the block's last, and but one a
  `<br>` ends, share the room left, evenly to 1/64 pixel, so the line reaches both edges; the
  other lines are at the start (the right in a right-to-left block) (`justify.html`: 100.0% of
  Chromium's pixels)
- `text-align-last` (inherited): the block's last line and those a `<br>` ends go at the
  start, end, left, right or center, or are spread with `justify`; `auto` keeps `text-align`'s
  (`text-align-last.html`: every box within 1 px, 100.0% of Chromium's pixels)
- `::first-letter` (`first_letter.rt`): the first letter of a block container's text, with the
  punctuation and spaces before it and the punctuation after, in the block or the blocks and
  inlines it begins with, is an element of its own, styled by its rules (all of them, where
  Chromium takes only some properties), floated ones too; `::first-line` isn't known
  (`first-letter.html`)
- `text-indent`: a block's first line, in its shrink-to-fit width too, starts in by it (a length, a percentage of the block's
  content width, or a `calc()` of both; negative for a hanging indent), at the right in a
  right-to-left block; inherited, so a child block's first line is indented too, and an
  anonymous block's only when it is its element's first child (CSS 2.1 §16.1); lines after a
  `<br>` are not (`text-indent.html`: 100.0% of Chromium's pixels). With `each-line` they are
  too, and `hanging` indents the other lines instead (`text-indent-keywords.html`: every box
  within 1 px, 100.0% of Chromium's pixels). In a box as wide as its content, what `hanging`
  takes of lines that wrap isn't counted, as in Chromium (`text-indent-intrinsic.html`)
- `letter-spacing` after every character (not in a cursive script, Arabic say, nor between a
  letter and its marks, `letter-spacing-scripts.html`) and `word-spacing` on every space and no-break space
  (lengths, negative ones too, kept to 1/65536 px as over a long line 1/64 px is too coarse,
  `letter-spacing-fine.html`), and `font-variant: small-caps` synthesized as Chromium
  synthesizes it for fonts without small capitals: runs of lowercase letters drawn as capitals
  at 0.7 of the size (`spacing.rt`), the line still as tall as the element's own font makes it.
  Spaced text is measured and drawn a character at a time, kerned across them; a spaced word
  with no room breaks between its characters where `overflow-wrap` lets it. Both spacings may
  be percentages of the font size. Small capitals and `text-transform` change the letters of
  Latin-1 and basic Cyrillic as well as ASCII's (`case.rt`).
- Text measured with the fonts' advances and `kern` pairs, summed unrounded as browsers sum
  them, each text node's run snapped up to 1/64 px once at its end as Blink snaps a text item
  (each piece's width is how much the snapped total grows), and line heights from the fonts'
  rounded ascent, descent and line gap. Text is shaped at the font size cut to 1/64 px, as
  FreeType takes it, but a number `line-height` is, as Chromium has it, a percentage of the
  font size rounded to 1/64 px (14.4 px is 14.40625), the product cut down to a whole 1/64 px
  (16 px at 1.4 is 22.390625 px). What fits on a line may pass its edge by one layout
  unit, as Blink's line breaker allows.
- `inline-block` and images as atoms on lines, sized from `width`/`height`, the image or both;
  block-level images. An inline-block sits on its last line's baseline (on its bottom margin
  edge if its `overflow` isn't `visible`; an image shown by its alternative text in the size
  it is given, on its text's first line, as in Chromium), an inline flex or grid
  container on its first (its first item's, or that item's bottom when it has no line, in a
  row or a column alike). A box with layout containment gives no baseline (CSS Containment 2
  §3.2), and a scroll container's is no further down than its border edge (CSS Align 3 §9.1),
  to a line, a flex or grid line, a table row or the block it is in (`contain.rt`,
  `contained-baselines.html`).
- Lists: markers (disc, circle, square, decimal, decimal-leading-zero, alpha, roman, the
  disclosure triangles, a string, which wraps as text when it is inside, `list-inside-string.html`),
  `start`, `list-style: none`. `list-style-position: inside` makes the marker the first word of
  the item's first line, as wide as Chromium makes it (a number's text; a symbol's width and
  margins from `ListMarker::InlineMarginsForInside`), or a line of its own where the item starts
  with a block. A `<details>`'s first `<summary>` is such an item, with a triangle pointing right
  or, when open, down (HTML §15.3.12). The symbols are drawn as glyphs, not shapes.
  `list-style-image` (`marker_box.rt`, `list-style-image.html`): an image at its own size (what an
  SVG file doesn't say of a square half the font's ascent wide), 7px from the item outside, or as
  the first line's first thing inside; the type's marker if it doesn't load. Not done: a
  gradient as the image, which leaves the type's marker.
  An outside marker is beside its item's border edge, past the floats before the item that reach
  into it there (`marker-floats.html`). It takes no room, but as in Chromium (`marker-room.html`) an
  item of blocks that shrinks to fit is at least as wide as its marker, one without a line is as
  tall as its marker's, and its first line goes down where the marker's baseline is lower. The
  margins before an item that only its marker holds open go on after it, and where only inline
  elements are in it, taken apart by blocks, the marker is beside those blocks as beside a line
  (`marker-alone.html`). In quirks mode an item keeps its strut on every line, an `<li>` in no
  list has its marker inside (`quirks-list-items.html`), and one that starts with a list has its
  marker on a line of its own (`quirks-first-list.html`).
- A closed `<details>` lays out its other children, as Chromium does, in an anonymous slot
  box after its first `<summary>`: as wide as the details' content box, of no height and no
  intrinsic width, a formatting context of its own and the containing block of positioned
  boxes in it. Nothing in it is painted or hit (`build.rt` `details_content`; the cascade keeps
  their `display` aside as `slot_display`, so the text browser still hides them).
- Tables: columns from the cells' minimum and maximum widths (a cell's fixed `width` is its
  widest, so a table with no room squeezes it to its content's narrowest), percentage widths on cells (CSS
  Tables 3's min-content, percentage, specified and max-content guesses, ported from Blink's
  `DistributeInlineSizeToComputedInlineSizeAuto` in `spread.rt`), a `colspan` cell's narrowest
  and widest spread over its columns the same way (shorter spans first; a spanning cell's own
  percentage isn't shared out to its columns), the widths, spans and `min-width` of `<col>` and
  `<colgroup>` (`columns.rt`, `table-column-widths.html`, `table-columns.html`), `table-layout:
  fixed` (the columns' widths, then the first row's cells', the rest evenly,
  `table-layout-fixed.html`), `visibility: collapse` on rows and columns (a
  collapsed column takes its width and a spacing away, and rows stay as tall as they were without
  it; a cell only in collapsed ones is drawn and hit nowhere, `collapsed-columns.html`,
  where Chromium draws it nowhere either but still gives a click on its unseen words to it), `rowspan` (cells below skip the columns a cell
  above spans down into; 0 spans to the table's last row; a spanning cell taller than its rows
  grows them as Blink does: the rows without a set height by their heights, else the empty ones
  evenly, else all; hit testing puts its rows under it),
  `width` (as a border box), `border-spacing` (one length or two), captions above the table's border, row groups,
  `vertical-align` in cells (a `baseline` cell, and one with a value that acts as it there, is
  moved down to the lowest first-line baseline in its row, or its content box's bottom where
  it has no line, and the row grows to hold it; not done: a cell spanning rows stays at its
  top), nested tables, `border` and `cellpadding` attributes. Columns no cell starts in (past
  the last cell of every row, under a `colspan`) are dropped, taking neither width nor spacing,
  as Chromium drops them (`table_absent.rt`). A table's `height` or `min-height` past its rows
  is dealt out to its bodies, and a row group's to its rows: up to percentages first, then by
  height to rows with none set, evenly if they are empty, else by height to all
  (`table_fill.rt`, `table-heights.html`); a table is never shorter than its rows and captions.
  Not done: a row group with no rows takes no part of it. An absolutely positioned
  caption takes no room, shrinks to fit and starts at the table's content box's top (not
  done: Chromium puts it below a `<thead>`). Backgrounds of column groups, columns, row groups and
  rows are drawn behind each cell, placed on the whole group, column or row
  (`table-backgrounds.html`).
  `border-collapse: collapse` (`collapse.rt`, CSS 2.2 §17.6.2): no spacing or table padding, and
  each line of the grid has one border, the widest of its cells', row's, row group's, column's,
  column group's and table's there (`hidden` wins; on a tie the style, then that order), half
  of it taken by the cell on each side, and by the table on its edges
  (`table-border-collapse.html`). Not done: where two lines cross, the thicker border goes
  through, whatever their styles; Chromium also widens the second column and the table's end
  edge when only cells below the first row have borders, which looks like an accident.
- Floats (CSS 2.1 §9.5): `float: left|right`, and `align` on images and tables; lines get
  shorter beside them, a float in the middle of a line goes on it if it fits and below it if not,
  floats stack along their side and drop below when there's no room, `clear` and
  `<br clear>`, a float's width shrinks to fit, and boxes that hold their floats (the root, floats,
  inline-blocks, cells, `overflow` other than `visible` or `clip`, `display: flow-root`, flex
  containers and items) grow to hold them. A box that holds its own floats goes beside the floats around it,
  narrowed if its width is `auto` (laid out again at that width), or below them; its margins may
  go under the floats and its border box not, so a margin on the floats' side counts only where
  it reaches past them (`bfc-margin-under-float.html`). As in Chromium, whether it fits beside
  them takes in its width and the margin at its starting side only
  (`bfc-negative-margins.html`).
  Floats inside blocks that don't hold them (however deep, in the same formatting context) are
  cleared and avoided by the boxes after those blocks, so a clearfix (`::after { clear: both;
  content: ""; display: table }`) encloses floats nested in its element's children.
  An empty block with `clear` that applies to a float in its formatting context, even one that
  ends above it, ends the collapsing of the margins before it, as Chromium settles them: the
  margins after it start again from its own (`clear-empty.html` has the cases, fitted to
  Chromium's results: a second such block right after one collapses through when the floats
  came out of a first child joined with the parent's top margin, and a last such child keeps its
  bottom margin inside its parent).
- Flexbox (`flex.rt`, `column.rt`, CSS Flexbox 1 §9): `display: flex`, `flex-direction`,
  `flex-wrap` (`wrap-reverse` too), `flex` and `flex-grow`/`-shrink`/`-basis` with the spec's
  freezing loop and automatic minimum sizes, `justify-content`, `align-items`/`align-self`
  (stretch, start, end, center, first and last baseline, `baseline-first-last.html`),
  `align-content`, the `place-content`/`-items`/`-self`
  shorthands, auto margins, `gap`; a flex container's intrinsic widths; absolutely
  positioned children start where its only item would (§4.1). Text of white space only between
  a flex or grid container's children makes no item, whatever `white-space` says.
  `order` (`order.rt`) puts a flex or
  grid container's children in order-modified document order once the tree is built, so lines,
  `row-reverse` and grid auto-placement all follow it.
  A row item's `flex-basis` may be `min-content`, `max-content`, `fit-content` or `content`: that
  width of its content (the `-webkit-` forms are not taken, as in Chromium). An item whose
  `overflow` is `clip` keeps its automatic minimum size, as one with `visible` does.
  A column's items go from their flex base sizes (`flex-basis`, percentages of a definite height
  and `content` too, else `height`, else their content) to its height, no smaller than their
  `min-height`, or for `auto` the lesser of their content's height and their own
  (`flex-column-basis.html`, `flex-column-shrink-min.html`); auto margins take the free room first
  (`flex-column-auto-margins.html`). A column whose height is automatic but stopped by
  `max-height` has that much room. One that wraps goes on in further columns, each as wide as
  its widest item, placed or widened by `align-content` (`flex-column-wrap.html`).
  Replaced items stretch both ways, their other side following their ratio
  (`flex-images.html`); they shrink to the lesser of their size and their natural one, and a
  control whose width is a percentage to nothing; a broken image without alternative text whose
  two sides are set keeps them (`flex-replaced-min.html`). `start`, `end`, `left`
  and `right` go by the box where the direction or the wrapping is reversed
  (`flex-start-end.html`). Not done: `self-start` and `self-end` by the item's own direction, and
  text on both sides of a `display: contents` element's edge as one item. A box that
  shrinks to fit a wrapping column is as wide as its columns together, which takes a second
  layout of the page (`flex-column-wrap-fit.html`).
- Definite heights (`definite.rt`): a box whose height is settled after its content was laid out
  has its content laid out again in it, once, from the root down: a flex item stretched across
  its line or flexed down a column of a definite height (CSS Flexbox 1 §9.8), a grid item
  stretched to its area or a percentage of it (CSS Grid 1 §6.2), an absolutely positioned box
  between its offsets or a percentage of its containing block, and a box that `min-height` or
  `max-height` changes. Percentage heights in it resolve then, replaced elements' and controls'
  too, its flex lines and grid tracks share the room, and so on down through any nesting of
  them, blocks in inline elements too (`definite-block.html`, `-replaced`, `-flex`, `-grid`,
  `-inline`).
- Multi-column layout (`multicol.rt`, CSS Multi-column 1): `column-count`, `column-width`,
  `columns` and `column-gap` (`normal` is 1em) give the number and width of the columns (§3.4);
  the container is a new formatting context. Its content is balanced: the least height that
  holds it in that many columns. Blocks and paragraphs break across columns between blocks and
  lines (`orphans` and `widows`, `break-before`, `-after` and `-inside`), each fragment drawn with
  the borders and backgrounds it has; `column-fill: auto` with a height, `column-span: all`,
  column rules, and the container's own narrowest and widest (`columns-balance.html`,
  `columns-fragments.html`, `columns-widths.html`). Not done: flex and grid containers,
  tables and floats are kept whole in one column, `text-box-trim` on the container does
  nothing, and `box-decoration-break: clone` is taken as `slice` on a block broken across columns.
- Grid (`grid.rt`, CSS Grid 1): `display: grid` and `inline-grid`; `grid-template-columns`/`-rows`
  with lengths, percentages, `fr`, `auto`, `min-content`, `max-content`, `minmax()`,
  `fit-content()` and `repeat()` (a count, `auto-fill` and `auto-fit`, whose empty tracks
  collapse, and whose tracks count as 1px at least when finding how often they repeat, so
  `repeat(auto-fit, minmax(0, 1fr))` shares the row among the items, `grid-auto-fit-zero.html`); `grid-template-areas`; `grid-auto-columns`/`-rows`; the `grid-template`, `grid`,
  `grid-area`, `grid-row` and `grid-column` shorthands; items placed (`place.rt`, §8) by
  line numbers (negative ones too), spans, line names (`foo`, which is `foo-start` or
  `foo-end` where there is one; `2 foo`, `-1 foo`, `span 2 foo`; a line past those named is an
  implicit one), wherever the names are given: areas, brackets, inside `repeat()` and after an
  automatic one, between a template's strings (`grid-placement-lines.html`); the rest
  auto-placed by the whole of §8.5, by rows or columns, sparse or `dense`, adding tracks as it
  needs (`grid-placement-auto.html`), in at most 4,000 each way; absolutely positioned items in
  the areas their lines give (`grid_out.rt`, §9, `grid-positioned.html`); `align-content`;
  automatic repetitions counted from `max-` and `min-` sizes too (`grid-repeat-limits.html`);
  implicit tracks before and after the explicit grid. Track sizing is §12's: base sizes
  and growth limits from single-span items, then from spanning ones, maximizing, `fr` with a
  definite and an indefinite size, and stretching `auto` tracks under `justify-content:
  normal` or `stretch`, the columns placed by its other values (`start`, `end`, `center`, the
  `space-*` ones, `grid-justify-start.html`); a scroll container's minimum
  contribution to an `auto` column is only its edges (§6.6), also when the grid's own
  intrinsic widths are found, as Chromium does (`grid-clipped-min.html`); a percentage `width`
  counts as `auto` there, and a set `min-width` is then the item's minimum contribution. A replaced flex item's percentage height is of its container's definite height, and its width
  follows through its ratio (`flex-replaced-pct-height.html`). An item
  whose `height` is `min-content`, `max-content` or `fit-content` isn't stretched, in a grid or
  a flex line (`stretch-fit-height.html`). `justify-items`/`-self` and
  `align-items`/`-self` (stretch, start, end, center, baseline as start), auto margins,
  `gap`; a grid's intrinsic widths. A grid whose container or `min-height` makes it taller than its
  rows shares the room among its `auto` and `fr` rows. Row
  subgrids (`subgrid.rt`, CSS Grid 2 §9): `grid-template-rows: subgrid` gives an item its
  parent's rows; its items size them (those on its edge rows with its margin, border and padding
  added) and sit in them, nested subgrids too, and the subgrid is stretched over them. A subgrid's own
  `row-gap` takes half its difference from the grid's from the items at each side of a gap
  (`subgrid-row-gap.html`). Not yet: column subgrids, items past a subgrid's last row.
  Tracks are sized by §12 (`tracks.rt`): items across several tracks by how many they span,
  those across `fr` tracks last and by the tracks' factors, `fr` sums under 1, growth limits and
  `fit-content()` (`grid-spans-tracks.html`, `grid-row-sizes.html`, `grid-spans-flexible.html`,
  `grid-tracks-empty.html`).
- A box that starts a formatting context (the root, floats, inline-blocks, cells, `overflow`
  other than `visible` or `clip` (CSS Overflow 3 §3.1: `clip` makes no scroll container),
  `flow-root`, absolutely positioned boxes, flex and grid items) keeps its
  children's margins inside it. The root's `overflow` goes to the viewport, or the body's when
  the root's is `visible`, so then the body is not one.
- How far a page scrolls (`reach.rt`, CSS Overflow 3 §2.2): to the end of every box, as its
  transforms place it and as the clips between it and its containing blocks cut it; what a clip
  cuts away, or is above or left of the page, adds nothing. A box that scrolls holds what is
  in it. `Layout::locked` is a page whose `overflow` is `hidden` or `clip`: its reader can't
  scroll it. `tests/run_scroll_tests.py` compares both with Chromium.
- `scrollbar-gutter: stable` on the root narrows the page by a scrollbar's width, as Chromium
  keeps room for one whether or not the page scrolls: 15 px, 10 if it is `thin`, or what
  `::-webkit-scrollbar` rules say (`scrollbar-gutter-root.html`, `scrollbar-gutter-webkit.html`),
  on both sides with `both-edges`. A box whose `overflow` isn't `visible` or `clip` keeps it
  beside its content (`scrollbar-gutter.html`). Scrollbars take no room without it. Not yet: a
  gutter wider than the box, one on a button, and one along the bottom in vertical text.
- Margins don't collapse through an empty box that starts a formatting context
  (`margins-through-empty.html`).
- Containment (`contain.rt`): a box with `contain: size` or `inline-size` is as large as its
  `contain-intrinsic-size` or as if it were empty, whatever it holds (`contain-size.html`, `contain-size-controls.html`). The
  content of a `content-visibility: hidden` box isn't drawn but has boxes. A
  `content-visibility: auto` box is laid out like that too, except when it is near the viewport: the page is laid out with all of them
  at their placeholders' size, then again with those found within one and a half viewports of it
  at their own, up to four times (`content-visibility-auto.html`, `content-visibility-list.html`).
  Not yet: the margins of a child of a size-contained box of no set height, which Chromium lets
  through its bottom.
- Transformed and filtered boxes, and those with layout or paint containment, are the containing
  block of the fixed and absolutely positioned boxes in them (`contain-positioned.html`).
- `zoom` scales a box and what it holds, with its room in the layout: lengths, text, borders,
  form controls, images and `<svg>` (`zoom-lengths.html`, `zoom-text.html`, `zoom-layouts.html`,
  `zoom-replaced.html`).
- An inline element that holds a block is taken apart around it (`split.rt`, CSS 2.1 §9.2.1.1;
  `block-in-inline.html`): what comes before and after the block is on lines with what is
  beside the element, its margins, borders and padding are at its first piece's start and its
  last one's end (the other way round in right-to-left text), its vertical margins do nothing,
  and percentage heights in it are of the block that holds the element. Its rectangle is that
  of its pieces and of the room its blocks take (`Layout::wraps`, `relative::parts`), as
  `getBoundingClientRect` reports it.
- `<svg>` as a replaced box sized by CSS, its `width`/`height`, or its `viewBox`'s proportions
  (filling the containing block's width when that is all it has). Its shapes (`svg.rt`,
  `svg_paint.rt`): `path` (all commands; arcs are made cubics in `svg_arc.rt`,
  from SVG 2's endpoint-to-center conversion done on the unit circle, so that radii of millions
  of units don't overflow; a shape far larger than its `<svg>` is cut to what shows (`svg-larger-than-page.html`);
  an arc of at most 90° is one cubic found from its chord,
  `svg-large-arcs.html`),
  `rect` (with rounded corners), `circle`, `ellipse`, `line`, `polyline` and `polygon` (their
  sizes with every CSS unit, percentages of the viewport they are in and `calc()`, from the
  attributes or from the page's CSS `x`, `y`, `width`, `height`, `cx`, `cy`, `r`, `rx` and `ry`,
  `svg_len.rt`, `svg-geometry.html`; under a `textPath` percentages are of 100), inside `g`, `a` and nested
  `svg` elements (a nested `svg` a viewport of its own, its `viewBox` fitted into its `x`, `y`,
  `width` and `height` and clipped to it unless `overflow` is `visible`, as a `symbol` a `use`
  draws is, `svg_nested.rt`) and what a `use` draws (an element of the same document by `#id`, moved by
  its `x` and `y`; a `symbol`'s `viewBox` fitted to the `use`'s `width` and `height`, or the
  `svg`'s; a `use` in what a `use` draws draws nothing, and so does a reference to another
  file, which isn't loaded; the `use`'s box is that of what it draws) and the first child of a `switch` that may be
  shown, placed by `viewBox`,
  `preserveAspectRatio` and `transform` (`matrix`,
  `translate`, `scale`, `rotate`, `skewX`, `skewY`). CSS `transform`, `translate`, `rotate` and
  `scale` apply to the elements in it too, the property over the attribute, about their
  `transform-origin` in their `transform-box` (`visual::motion`, `svg-transforms.html`); turns
  out of the plane are left out. An `<svg>` with no width or no height draws nothing. The boxes of
  the elements in it (`svg_box.rt`) are as `getBoundingClientRect` gives them: a shape's is the
  tight box of its fill in its own coordinates, a group's its children's together in the group's,
  their corners mapped to the page through every transform around them, those of the HTML boxes
  too (`svg-turned.html`); a shape of no size and an empty group have a place and no size. A
  `foreignObject` has its area's box, but the HTML in it isn't laid out. Fills and strokes come from the `fill`,
  `stroke`, `stroke-width`, `stroke-linecap`, `stroke-linejoin`, `stroke-miterlimit`, `fill-opacity`, `stroke-opacity` and `opacity`
  attributes (inherited, with `currentColor` and what is computed from it left open: inside a `<use>`, the color
  that comes down from the `<use>`, `svg_color.rt`, `svg-color-inherit.html`), drawn by the glyph rasterizer with the non-zero
  rule, or the even-odd one where `fill-rule` (an attribute, in an SVG `<style>` or the page's CSS, inherited)
  says `evenodd` (`svg-fill-rule.html`: every box within 1 px, 100.0% of pixels), in the content
  box snapped to whole pixels; a stroke is quadrilaterals along its lines with its joins
  (`miter`, initial, as a bevel where the miter is longer than `stroke-miterlimit` times the
  width; `round`; `bevel`) and caps (`butt`, initial; `round`; `square`), all wound one way so
  that their union is filled (`svg-joins.html`: every box within 1 px, 100.0% of pixels); with
  `stroke-dasharray` (an odd list given twice; `none`, a negative length or a zero sum is solid)
  and `stroke-dashoffset`, each dash is an open line of its own, capped (`svg-dashes.html`: every
  box within 1 px, 100.0% of pixels); a dash of no length is a dot, its caps alone. Stroke widths,
  dash lengths and offsets take absolute units, `em` and percentages of the viewport's normalized
  diagonal (`svg_len.rt`; `svg-dash-lengths.html`: every box within 1 px, 100.0% of pixels). A fill or stroke `url(#id)` naming a `<linearGradient>` or
  `<radialGradient>` (in the same `<svg>` or another on the page) is drawn with it, through
  the shape's coverage mask (`svg_grad.rt`, `raster::shade`): stops with `offset`,
  `stop-color` (an attribute, the SVG's CSS or the page's) and `stop-opacity`, times the fill
  or stroke opacity, blended in Oklab if one of them isn't an old color, as in Chromium; `x1`…`y2`, `cx`, `cy`, `r` and the focal point `fx`, `fy` (on the
  circle, moved just inside it; outside it, the last stop's color, as in Chromium:
  `svg-focal.html`, every box within 1 px, 100.0% of pixels) and the focal radius `fr` (a cone
  between two circles, unpainted where none reaches; `fr` as large as `r` is the first stop
  inside the circle and the last outside: `svg-focal-radius.html`, every box within 1 px,
  100.0% of pixels) in the box's units or user space;
  `gradientTransform`; `spreadMethod`; attributes and stops taken through `href` links; one
  stop or no length is one color, no stops none; a `url()` naming nothing falls back to the
  color after it (`svg-gradients.html`: every box within 1 px, 100.0% of pixels). A
  `clip-path="url(#id)"` (attribute or the SVG's CSS) on a shape, group or `use` draws it only
  inside the `<clipPath>`'s shapes united, each by its `clip-rule`, in user space or the shape's
  box (`clipPathUnits`), through the `<clipPath>`'s `transform`; clips nest, and one naming
  nothing is ignored (`svg_clip.rt`; `svg-clip.html`: every box within 1 px, 100.0% of pixels,
  hit testing 99.4%). The page's CSS `fill: url(#id)`, `stroke: url(#id)` and
  `clip-path: url(#id)` on SVG elements work as the attributes do (`svg-page-urls.html`:
  every box within 1 px, 100.0% of pixels), as do its `fill-rule` and `clip-rule`
  (`svg-page-rules.html`: 100.0% of pixels). `<image>` (`svg_image.rt`) draws a PNG, GIF, JPEG
  or SVG picture, fetched like an `<img>`'s, in its `x`, `y`, `width` and `height` box (a
  missing size keeps the picture's proportions) by `preserveAspectRatio` (the nine alignments,
  `meet`, `slice` clipped to the box, `none`), under maps that scale and move (a turned one keeps its
  box and isn't drawn); it is hit anywhere in its box. `href` and `xlink:href` both link `<use>`, gradients and images
  (`svg-image.html`: every box within 1 px, 100.0% of pixels). A fill `url(#id)` naming a
  `<pattern>` (`svg_pattern.rt`) draws the pattern's content again in each tile over the
  shape (up to 1,024), each copy clipped to the shape and to its tile (half a pixel wider, so
  turned tiles leave no seams): `patternUnits`, `patternContentUnits`, `viewBox`,
  `patternTransform`, attributes and content taken through `href`, the pattern's own paint
  inherited by its content, the stroke on top; the shape is hit where it is filled
  (`svg-patterns.html`: every box within 1 px, 100.0% of pixels). A stroke `url(#id)` naming
  a pattern tiles it over the stroke's outline (its dashes, joins and caps), and a pattern
  fill or stroke takes the fill or stroke opacity and the element's `opacity`
  (`svg-pattern-strokes.html`: every box within 1 px, 100.0% of pixels). `<text>`
  (`svg_text.rt`) is drawn as its glyphs' outlines, so it is filled, stroked, clipped and
  mapped as any shape is: its characters from its `x` and `y` (and `dx`, `dy`), white space
  collapsed, kerned, each `<tspan>` with its own `x`, `y`, `dx`, `dy`, `font-family`,
  `font-weight`, `font-size` and paint, `letter-spacing` and `word-spacing` in each glyph's
  advance, and each run from an `x` of its own moved by `text-anchor`, all from the cascade,
  which takes the presentation attributes below the page's rules (`svg-text-css.html`: every
  box within 1 px, 100.0% of pixels); `<text>` computes to `display: block`, as in Chromium. Its box is its glyphs' cells and their ink rounded out to whole units, with
  the ascent and descent the font's at its size on the screen, as Chromium has them; it is hit
  where the pixel at the point overlaps a glyph's cell (`svg-text.html`: every box within
  1 px, 100.0% of pixels). Characters are placed one by one from lists of `x`, `y`, `dx`,
  `dy` and `rotate` (SVG 2 §11.8.1): each takes the next value of each list from the innermost
  `<text>` or `<tspan>` around it that has one, `rotate`'s last value going on to the end of
  its element; an absolute `x` or `y` starts a chunk that `text-anchor` moves, and a rotated
  glyph's box is its cell and ink turned about its pen (`svg-text-positions.html`: every box
  within 1 px, 100.0% of pixels). `textLength` fits an element's glyphs to the length given
  (SVG 2 §11.8.2): with `lengthAdjust="spacing"` the difference is spread over the n − 1 gaps
  between its characters and the text after it moves on by one gap more, as in Chromium; with
  `spacingAndGlyphs` its glyphs and their places are scaled along the line; `text-anchor`
  moves the fitted chunk (`svg-text-length.html`: every box within 1 px, 100.0% of pixels).
  `<textPath>` (`svg_textpath.rt`) sets its glyphs along the path it refers to: each glyph's
  middle at its distance along the path from its `startOffset` (a length or a percentage of
  the path's length), turned to the path's direction there; the path is cut into lines, its
  direction blended across each and carried on at its ends where it turns only a little, so
  that corners stay sharp. A glyph whose middle is off the path isn't drawn, though its cell
  counts in the text's box at the origin, as in Chromium; a glyph's kerning with the next is
  part of its advance, so its middle is where Chromium has it (`svg-text-path.html`: every box
  within 1 px, 100.0% of pixels; the arc's box is 0.7 px narrower at the left than Chromium's,
  listed as known by the inspector's tests). Not yet for text: `textPath`'s `side`, `method` and
  `spacing`, vertical writing, bidi. Hit testing finds the shape
  on top whose fill or stroke is under the point, by the same rule. Not done: a `use` inside a `<clipPath>`, a group's box for `clipPathUnits`,
  an `<image>` under a map that turns or skews, or its clipping paths and
  opacity, a `use` of
  another file, and
  the CSS `fill` and `stroke` properties.
- An inline element's percentage margins and padding are of its block's width; in the block's
  intrinsic widths they count as nothing (`inline-percent-sides.html`).
- Positioning (`position.rt`): `relative` (offsets, percentages of the parent's content box, `auto` down where its height is),
  `absolute` and `fixed` (taken out of flow; the containing block is the nearest positioned
  ancestor's padding box, or the viewport; `left`/`right`/`top`/`bottom` and `inset`,
  stretching between two offsets, percentage heights, `auto` margins centring between offsets,
  and the static place, inline or block, when there are none); a shrink-to-fit width, in the
  room left from the static place where there are no offsets (`position-static-fit.html`), an
  inline one's place being that of an empty line, by `text-align` and `text-indent` (not in
  a grid container's own absolute children, nor where a transform or a scroll moves the place). `fixed` boxes don't follow scrolling.
- Positioned inline elements (`relative.rt`, `inline-relative.html`,
  `inline-containing-block.html`): the offsets move an element's text, the boxes on its lines
  and the blocks in it, and it is the containing block of the absolute boxes in it, from its
  first piece's start to its last one's end. A `transform` on an inline element does nothing,
  as in CSS. A box that is relatively positioned only by such an element is drawn at that
  element's level.
- `position: sticky` (`sticky.rt`) where nothing has scrolled: the box moves to keep its offsets
  from its scroll container's edges (or the viewport's), within its containing block; rows,
  cells and row groups too (`position-sticky.html`). Not done: inline boxes, following
  scrolling, and a row group's own box staying where it is when one of its rows moves.
- Scroll snapping (`snap.rt`): a scroll container starts scrolled to where `scroll-snap-type`,
  `scroll-snap-align`, `scroll-padding` and `scroll-margin` put it (`scroll-snap.html`). Not
  done: the page's own snapping, and inline boxes as snap areas.
- Transforms (`turned.rt`, `matrix.rt`): boxes are laid out without them, then each one's
  `translate`, `rotate`, `scale` and `transform` make a 4 × 4 matrix about its
  `transform-origin`, seen from its parent's `perspective`; `preserve-3d` keeps the space of the
  boxes in it. What only moves and scales is done to the boxes themselves, with the text on their
  lines drawn at the scale down (`turned::follow` for the pieces of inline elements), so
  it stays sharp. What turns, mirrors, skews or foreshortens is a map that a box and those in it
  share (`turned::Maps`): they are drawn as a group (a stacking context), upright, near the
  size they are seen at, and `raster::warp` puts the pixels in place. The part that will be
  seen is drawn on the canvas (`window.rt`), so of a group whose seen part is larger than the canvas before it is
  turned, the edges are missing. Hit testing takes the point back into each box's frame
  (`turned::frames`); the rectangles `boxdump` and the inspector give are the bounds of the
  mapped corners, as `getBoundingClientRect`'s. The `transform-` pages are within 1 px in every
  box, and 99.5% to 99.9% of their pixels match Chromium's; the rest is anti-aliased edges, and
  glyphs under a scale that differs across and down, which keep their shape. Boxes in one 3D
  space are painted in their order, not by depth.
- Painting order: the boxes in flow (backgrounds, borders, replaced content), then the floats
  around them, each drawn whole (its boxes, its floats, then its text), then the inline
  content of the boxes in flow, so text a float covers is drawn over it, as Chromium draws it
  (CSS 2.1 §E.2, steps 4, 5 and 7); floats and the text set aside are drawn inside the clips
  that were open around them; an atom on a line (an inline-block or inline image) is drawn
  whole in its place among the line content, after the floats, as a float is drawn whole
  (`float-paint.html`, `float-over-text.html`: 99.9% of pixels, the rest where a clip cuts
  through a line of text); flex and grid items are drawn whole too, one after another, and one
  with a `z-index` as if positioned (CSS Flexbox 1 §5.4, `flex-paint-order.html`); positioned
  boxes after the flow, sorted by `z-index` (stable, tree order for
  ties; those of a negative one over their context's own background and borders (for the page,
  the root element's) and under the rest of it, `negative-z.html`, `z-index-negative.html`), in
  stacking contexts: a positioned box with a `z-index`, `position: fixed` or
  partial opacity keeps its positioned descendants to itself, drawn after it; one with
  `z-index: auto` makes none, so the positioned boxes in it are sorted among those of the
  context around it (CSS 2.1 §9.9.1); `overflow` other than `visible` clips its
  content to the padding box, except absolute boxes whose containing block is outside it: a box
  is cut by the clips of its containing blocks, and of nothing in between (`clip.rt`);
  `visibility: hidden` (inherited, overridable) and `opacity: 0` draw nothing. A box with
  partial opacity is drawn as a positioned one with `z-index: 0` is, after the flow, and with
  everything in it (its positioned boxes too) as one group at that opacity: the canvas is kept
  before it and mixed back in after (`raster::Canvas::fade`). Groups nest up to 8 deep (deeper
  ones are opaque). An inline element that is positioned or partly transparent is drawn after
  the flow in the same order (`lifted.rt`, `inline-stacking.html`: 99.8% of pixels), its text at
  its opacity; with one such element in another, the inner one is drawn with the outer one's
  text, without a level or an opacity of its own, and the boxes in a partly transparent one
  fade each on its own. Hit testing follows the same order and clips
  (`hit.rt`), and `pointer-events` (`svg_hit.rt` for shapes: `fill`, `stroke`, `painted`, `all`,
  their `visible` forms and `bounding-box`); a box it is `none` for is passed through.
- `object-fit` (fill, contain, cover, none, scale-down) for images, clipped to the content box.
- Background gradients (`gradient.rt`): a `linear-gradient` over the padding box (rounded
  when the box is), between the background color and the borders. The direction comes from the
  angle by a table of sines a degree apart, linearly between them, or for a corner from the
  box's sides (an integer square root); stops without a place are spread as CSS Images §3.4.3
  says. A `radial-gradient`: its center, and its radii from a given size or an extent keyword
  (to the closest or farthest side; through the closest or farthest corner, an ellipse keeping
  the sides' proportions), its stops along the horizontal radius. `repeating-` gradients repeat
  their stops. Colors are blended in the space the gradient says, or in oklab if one of them isn't an
  old color, by more stops between (`color-spaces.html`, `gradient-spaces.html`); a color hint is
  nine stops on its curve, as in Chromium (`gradient-hints.html`). A gray stop has no hue and takes
  the other's in `oklch`, `lch`, `hsl` and `hwb`; Chromium often gives it one. Of a list of layers, the eight topmost gradients and the first `url()` image are
  drawn (`gradient-layers.html`, 99.8% of pixels), bottom layer first (`paint::layered`); the image takes the other lists' entries for
  its layer. `background-clip` and `-origin` (`backdrop::area_of`): the color and images
  drawn inside the clip box, placed in the origin box; a gradient is a tile the origin box's
  size, repeated into the rest of the clip box. Each gradient takes its layer's own
  `background-size`, `-position` and `-repeat`, `round` and `space` included (`tiles.rt`;
  `gradient-tiles.html`: 99.9% of pixels); at most 16384 tiles of one layer are drawn, from
  the top. A `url()` image takes `round` and `space` as `repeat`. `background-clip: text` (`through.rt`): the
  background is drawn over the border box between `Item::Knock` and `Stencil`, then the glyphs
  of the box and the boxes in it are drawn again in white as its mask, and at `Unknock` each
  pixel is the canvas before mixed with the background by the mask (`raster`'s `knock.rt`);
  the text itself is then drawn in its own color over it, and the border as usual
  (`background-clip-text.html`: 100.0% of pixels).
- SVG files as images (`svg_file.rt`), for `<img>` and `url()` when the file is not PNG, GIF or
  JPEG: parsed as an `<svg>` element and drawn with the same shapes at the file's size (its
  `width` and `height`, or one of them and the viewBox's proportions). A file with only a viewBox
  has proportions and no size: as an `<img>` it fills its containing block's width, like an
  inline `<svg>`, and as a background it is contained in the area. One with neither, or with
  `preserveAspectRatio="none"` and a side missing, has no proportions and is 300 by 150; a
  `viewBox` with an empty side draws nothing (`svg-image-no-viewbox.html`). Its own `<style>` and
  `style` attributes apply. Drawn over black and over
  white, which gives each pixel's coverage, so edges and `opacity` stay transparent.
- SVG paint from CSS (`svg_css.rt`): `fill`, `stroke` and their widths, caps and opacities
  from the `<style>` elements inside an `<svg>` (matched by its selectors, the higher
  specificity and then the later winning) and from `style` attributes, over the presentation
  attributes. Rules elsewhere in the page give `fill`, `stroke` and `stroke-width`
  (`visual::Visual::paint`, what CSS declares on the element itself), below those and above
  the attributes; their other paint properties aren't read for SVG. Masks (`svg_mask.rt`,
  `mask="url(#id)"`) are one strength for the whole element: the most its mask's shape lets
  through (a color's alpha, or the strongest stop of a gradient), not a shape or a gradient.
- `filter: blur()`: a box's background color spread by a Gaussian of that deviation, as a
  shadow is (rounded corners blurred as a shadow's are); the rest of the box is drawn sharp.
- An outer `<svg>`'s `width` and `height` attributes are presentation attributes (CSS sizes
  under the author's, with every unit and `calc()`, `svg-units.html`), and so is its `transform`; so an icon whose CSS sets only its height keeps the
  width its attribute gives. A replaced item in a column flex container is as wide as its own
  sizes make it.
- `content: url()` on an element (`content_image.rt`, `content-image.html`): it is replaced by the
  image, or by nothing when that didn't load; not on form controls, media, frames or SVG. A
  pseudo-element's image isn't shown.
- Containers (`container-type`) have layout containment, so each is a formatting context
  of its own; `container_sizes` reads their content sizes from a layout. `styled::settle` styles
  and lays out a page with containers in turn until those sizes stay the same, or change no
  rule's answer and no length in `cq` units (`css::container::alike`), at most seven times, so `@container` rules and container units see them, nested containers too
  (`container-display.html`, `container-generated.html`).
- `aspect-ratio`: a box whose height is `auto` gets it from its width (in the box `box-sizing`
  names), in the flow and when absolutely positioned (between `top` and `bottom`
  alone, with an `auto` width, it is stretched and its width follows, `absolute-ratio.html`). On images and SVG it takes the place of the natural ratio (unless it says
  `auto` too and there is one), so a width follows a height there. Any other box whose width
  is `auto` and whose height is definite takes its width from the height, in the flow, as a
  float or inline-block, and in its container's intrinsic widths (it grows to its content's
  narrowest while `min-width` is `auto` and it doesn't clip). An `<img>` with `width` and
  `height` attributes has `aspect-ratio: auto w / h` (HTML's presentational hint), except one
  showing its alternative text inline, which has no ratio. Replaced elements of every kind
  take it (`replaced.rt`), with their limits carried over by it, as flex and grid items too
  (`replaced-aspect-ratio.html`, `replaced-aspect-ratio-items.html`).
- A percentage `max-width` lets a replaced element that loaded shrink to nothing in its
  container's intrinsic widths, down to a `min-width` in pixels
  (`replaced-max-width-percent.html`).
- Absolutely positioned boxes with both offsets on an axis and `auto` margins are centred in the
  room their size leaves, whether the size is given or comes from a limit, an image or a ratio;
  one too high for it sticks out as far above as below.
- Mask images (`backdrop.rt`): a box with a `mask-image` shows its background color through
  the image's alpha, placed, sized and repeated as a background image is but in the border box
  (CSS Masking §6–7), and none of its other decorations; with no picture for the mask, none at
  all. Its text and descendants aren't masked. Wikipedia's icons are drawn this way.
- `data:` URLs (`data_url.rt`), for `<img>`, background and mask images: percent-decoded, and
  base64-decoded when the type ends in `;base64`.
- Background images from URLs (`backdrop.rt`): tiles sized by `background-size` (`cover`,
  `contain`, lengths and percentages, an `auto` side kept in proportion), the first placed in
  the padding box by `background-position` (keywords, lengths, percentages of the room left,
  and edge offsets such as `right 10px top 5px`), repeated across and down as
  `background-repeat` says, over the border box and inside its rounded corners; on inline
  elements too, and the root's (or the body's) over the whole canvas, placed in the viewport.
  `raster` draws the tiles pixel by pixel, so a 1×1 pattern costs what the area does. Only the
  first layer of a list is drawn; `background-attachment`, `-origin` and `-clip` keep their
  initial values. The hand page: 99.9% of pixels as Chromium paints them.
- Percentage `min-height` and `max-height` are of the containing block's height where it is
  definite (a length, or a percentage of one), and count as `auto` and `none` where it isn't.
- `display: contents`: the element has no box, nor margins, borders, padding or background;
  its content is laid out where it is (as an inline's would be). In a flex container its
  children are the container's items, however deep the `contents` elements nest
  (`flex-contents-items.html`), and a percentage height inside it is of its nearest ancestor
  with a box (`contents-pct-height.html`).
- An inline element around a block is laid out as a block with no size of its own: `width`,
  `height`, their limits, `aspect-ratio` and size containment don't apply to it, and a
  percentage height in it, or in an anonymous box, is of its containing block's
  (`around-block.html`). Not yet: where that height comes from stretching or a grid area.
- An absolutely positioned box with `height: auto` and both `top` and `bottom` has the height
  between them while it is laid out, when its containing block's height is known by then, so
  percentage heights inside it resolve; and a replaced box's percentage `max-height` limits it
  (its width following by its ratio) where its containing block's height is known
  (`abs-stretch-pct-height.html`). Not yet: a containing block whose height comes from its
  content.
- A line may break before or after an image or inline block only where the inline element it is
  in wraps: not inside a `white-space: nowrap` span in a block that wraps.
- Images that fail to load (`broken.rt`), as HTML §15.4.2 has them and Chromium lays them out:
  one without `alt` or with an empty one (or any in quirks mode) whose size is known, by both
  its sides or by one and its proportions, is an empty frame of that size. Any other is an
  inline block with Chromium's 16-pixel broken-image icon, which is floated, and the
  alternative text after it (`broken::inline_alt`): an inline one ignores its `width` and
  `height`, and a blockified one (a flex or grid item, a float, an absolutely positioned one,
  also through `display: contents` parents) or one of another `display` keeps them. In quirks
  mode one with only a width or a height is square. `<input type=image>` is such an image too,
  its text from `alt`, `title`, `value` or "Submit" (`broken-image-inline.html`,
  `broken-image-block.html`, `broken-image-items.html`, `broken-image-quirks.html`,
  `image-button.html`). An `<img>` that names no picture and has no alternative text is
  only outlined, without the icon: it is as large as its `width` and `height` say, 0 for want
  of one (`image-no-source.html`, `image-unnamed.html`). Not yet: the line of a list item's marker beside one.
- `srcset` and `sizes` of an `<img>`, and `<picture>` (`visual/src/picture_src.rt`): the first
  `<source>` before the `<img>` whose `type` is a format it decodes (or none) and whose `media`
  matches the viewport, else the image itself; of its candidates (`2x`, `640w` with `sizes`) the
  one Chromium picks for a device pixel ratio of 1, its natural size divided by its density.
  The `width` and `height` of the `<source>` used give the image's size and ratio. The window's
  loader picks the same way (`picture-source.html`, `srcset.html`). Not yet: `sizes=auto`.
- Quirks mode (a page without a DOCTYPE; `quirks.rt`): percentage heights in a box of an `auto`
  height are of the nearest box around with one, or of the window (`quirks-percent-height.html`);
  the browser's own margins are dropped at the top of the body and at the ends of table cells
  (`quirks-margin-body-1.html` to `-6`); tables don't take their surroundings' font size, weight,
  style and color (`quirks-tables.html`). A frame's `srcdoc` document is never in it
  (`frame-srcdoc-quirks.html`). And the line height quirk, for the block's strut and
  for inline boxes without text of their own or vertical borders and padding, in limited
  quirks mode too; the root element and body fill the viewport (quirks mode only).
- Anonymous table parts: a table's children that aren't rows, row groups, columns or captions
  go in anonymous rows, each cell among them its own and each run of other content an
  anonymous cell, and so in a row group (each run of what isn't a row an anonymous row, taking
  the group's `height`) and in a row (each run of what isn't a cell an anonymous cell, CSS 2.1
  §17.2.1; `anonymous-cells.html`: every box within 1 px, 100.0% of pixels). White space right in a
  table, a row group or a row shows nothing, as in Chromium, even between inline children that
  share an anonymous cell. Table parts outside a table (cells, rows, row groups, captions or
  columns in a row, with only white space between them) go in an anonymous table, a block's
  among blocks and an inline one's on a line or in an inline element (`table_tree.rt`,
  `anonymous-tables.html`). Percentage columns widen a table only where it isn't in a cell or a flex
  container (`percent-columns-nested.html`). Captions go above or
  below (`caption-side`), and the table is at least as wide as their narrowest. An
  `inline-table` sits on its line as an inline-block does, shrunk to fit with its margins as
  given, on its first row's baseline: that of the cells on the row's baseline, or with none
  the bottom of the lowest cell's content box (CSS 2.1 §17.5.3); in a flex container or
  floated it is a table (`inline-table.html`: every box within 1 px, 100.0% of pixels). A
  `width` is the table's content box's, as for any box; only `<table>` has `box-sizing:
  border-box`, from the UA style sheet as in Chromium.
- Box shadows (`round.rt`): outer ones under the background, bottom first, the border box
  moved, grown by the spread (with round corners growing too) and blurred by half the blur
  radius, cut out of the box; inset ones over the background inside the padding box. Blur
  doesn't round a shadow's corners, and inline boxes have no shadows.
- Rounded corners (`round.rt`): `border-radius` rounds a box's background and borders, an
  inline element's where it starts and ends, and clips an image to its rounded padding box,
  percentages against the border box. Each border side is the ring between the border box and
  the box less that side's width, so where two colors meet at a corner the later side covers
  the earlier (browsers split the corner along a diagonal). A box whose `overflow` clips cuts
  its content at its rounded padding box too (one that clips on one axis, `overflow: clip visible`,
  only at that axis's sides, square): a `Corners` item after its clip keeps a copy of
  the canvas and, at the clip's end, puts back what was drawn outside the corners, mixed on
  their edge by coverage (`raster::Canvas::unround`); positioned boxes inside get the rounded
  clips around them as well (`overflow-rounded.html`: every box within 1 px, 100.0% of
  pixels). Hit testing follows: a box with rounded corners is hit only inside them, and
  nothing is hit in the corners a rounded clip cuts away. A form control with rounded corners
  drops its native 1-pixel line and shows its stylesheet border, rounded, as Chromium does
  (`controls-rounded.html`: every box within 1 px, 99.8% of pixels). A `<textarea>` is as wide
  as Chromium makes it (measured): the font's average character width (`OS/2`), rounded up to
  a pixel where its fraction is half a pixel or more, times `cols`, rounded up, and a 15-pixel
  scroll bar, at the font size kept finer than 1/64 pixel (`textarea-cols.html`: 104 text
  areas in three families at four sizes, every box within 1 px and every width within half a
  pixel in the inspector).
- A fieldset's rendered legend (`fieldset.rt`): its first `legend` child in flow shrinks to
  fit and sits in the top border at the content's left, centred in a border taller than it;
  the content starts below it, its top margin ignored and its bottom margin kept, as Chromium
  does; the border is drawn through its middle and broken behind it. Not yet: text on both
  sides of a legend joining into one line, as Chromium takes the legend out of the flow.
- `display: none`, the canvas background propagated from the root or `<body>`, inset and outset
  border shading as Chromium computes it, `groove` and `ridge` as two halves (the outer
  shaded as `inset`, the inner as `outset`, or the reverse), underline and line-through, and scrolling the painted
  viewport.
- `text-decoration` (`decoration.rt`): a word's lines are its element's and its ancestors', up
  to the first inline block, float or positioned box, each in the color of the element that
  set it, across the spaces between words too; underline, overline and line-through, solid,
  double, dotted, dashed and wavy, with a thickness and an underline offset, placed and sized
  as Chromium does for DejaVu Sans (an `auto` thickness a tenth of the font size, the
  underline's top half of it below the baseline, rounded up; Blink's dash and dot lengths and
  its wavy curves). The hand page `text-decoration.html` matches 99.9% of Chromium's pixels.
  Dashes, dots and waves are laid from where the line's content starts, so they run on from
  word to word. Underlines and overlines skip ink (`text-decoration-skip-ink: auto`, the
  initial value; `skip_ink.rt`): each glyph's outline is cut by a band from half a pixel inside
  the line's top to half a pixel inside its bottom, its thickness unrounded, and the line leaves
  a gap from the outline's leftmost to its rightmost point there, widened by the thickness (at
  most 13 px) each side, its ends rounded to whole pixels, as Blink clips the line by Skia's
  glyph intercepts; the word's neighbours of the same element are skipped too, since Blink
  clips a whole text fragment's line (`decoration_ink.rt`). A double line's second line is the
  thickness, unrounded, and a pixel past the first. `skip-ink.html` matches 99.9% of
  Chromium's pixels, and every gap on its lines but the first antialiased pixel at a few line
  ends; the ten other pages with underlines all came closer to Chromium. Not yet: emoji leave
  no gap (Skia cuts their bitmaps' bounds), nor does text in a scaled box.
- `text-overflow` (`ellipsis.rt`): in a box that clips, each line whose words run past the
  content box is cut at the last whole character that leaves room for the mark, "…" for
  `ellipsis` or the string given, which is drawn after it; the rest of the line isn't drawn.
  A line keeps at least its first character, so a mark wider than the box still follows one.
  A right-to-left line that is too long is start-aligned (CSS Text 3 §7.1), so it overflows
  past the left, and is cut there: the end of its text kept, a cut space keeping nothing, and
  a mark with no letters drawn backwards with its brackets mirrored (`<<` as `>>`), as
  Chromium draws it. `text-overflow.html` and `text-overflow-string.html`: every box within
  1 px, 100% of pixels. Not yet: a right-to-left word piece (Hebrew, Arabic) cut inside itself
  (its text is cut from its end, as a left-to-right one's), and the two-value syntax.
- `dashed` and `dotted` borders (`dash.rt`), as Blink strokes them: each side a row of dashes
  along its whole length, three times the border's width under 3 px and twice it from there,
  the count chosen so that the gaps come nearest their nominal size (twice the width, or once)
  with a dash at each end; dots as wide as the border, round from 3 px. And `outline`, a ring
  `outline-offset` outside the border box, solid, dashed or dotted, drawn with the box's own
  decorations. A solid outline around a box with rounded corners is a rounded ring, the
  corners' radii grown by the offset and width (square corners stay square;
  `outline-rounded.html`: every box within 1 px, 99.9% of pixels). A `double` outline from 3
  pixels is two rings each `(width + 1) / 3` whole pixels wide at its outer and inner edges,
  square or rounded (`outline-double.html`: every box within 1 px, 100.0% of pixels). Not
  Dashed and dotted outlines around rounded corners follow them, drawn as rounded dashed
  borders are, below (`outline-dashed-rounded.html`: every box within 1 px, 99.9% of pixels).
- Dashed and dotted borders on rounded boxes (`dash_round.rt`), as Blink strokes them: one
  dash pattern runs round the border's centerline, the rounded rectangle halfway through it,
  corners included, starting at the top side's left end; the gaps are fitted so that a whole
  number of dashes goes round. Each dash fills the ring across; dots wider than 3 px are circles
  on the centerline, thinner ones squares. Drawn as a coverage mask with 4 × 4 samples a pixel,
  each sample placed along the centerline at its nearest point (a polyline with 16 pieces a
  corner, its length summed in 1/1024 pixels). `dashed-rounded.html`: every box within 1 px, 99.7% of pixels. Sides that
  differ in style, width or color are each clipped to their part of the ring, up to the line
  from the outer corner to the inner one; sides alike share one pattern
  (`dashed-rounded-mixed.html`: every box within 1 px, 99.9% of pixels).

## Form controls

`control.rt` lays out and paints `<input>` (text, password, search, email, number and the like,
checkbox, radio, submit, reset, button; `hidden` is not shown), `<button>`, `<textarea>` and
`<select>` as atoms on lines, sized as Chromium sizes them with its default style sheet:

- a text field's width from `size` (20) and the font's average character width and bounding box,
  as Chromium measures them, the average rounded up from half a pixel
  (`field-width-rounded.html`);
- `<progress>`, `<meter>`, ranges and color inputs drawn as Chromium's theme draws them
  (`gauge.rt`, `control-bars.html`: 98.9% of pixels): the value's share of the bar, a meter's
  color from `low`, `high` and `optimum`, a range's thumb, `accent-color` (on checkboxes and
  radio buttons too), disabled ones gray, in the light or the dark theme (`theme.rt`) by the
  control's `color-scheme`, or the other one where the accent would hardly show, right to left and zoomed. A progress bar with a
  background, a border or `appearance: none` is a plain green and gray one; a meter so
  styled, or a range with `appearance: none`, draws no bar. `::-webkit-progress-*`, `::-webkit-meter-*` and `::-webkit-slider-*`
  rules aren't read, and a progress bar without a value is an empty one, not an animated one;
- labels and values in the order they are read in, Arabic joined (`label.rt`,
  `select-right-to-left.html`);
- a control drawn in the browser's own look until the page gives it a background or a border
  (`Flow::dressed`), when it is drawn as its style says; disabled ones in Chromium's colors
  (`control-look.html`);
- checkboxes and radio buttons 13×13 with their margins; buttons from their label; a select from
  its widest option (in its `text-transform`, `letter-spacing` and `word-spacing`; by its `label`;
  set in by four spaces in an `<optgroup>`) plus the arrow, which `appearance: none` leaves out
  (`select-sizes.html`); a textarea from `cols` and `rows` in the monospace face;
- a line of its own `line-height` in a field, a textarea and a select without an appearance, no
  lower than the font's in a field; the font's in a button and a menu (`control-line-height.html`);
- baselines where Chromium puts them (a text field's in its middle, a checkbox's at its bottom);
- stretched in grid areas and flex lines as blocks are, though laid out as atoms: a text field,
  select, textarea or checkbox fills its area (an image button doesn't), and a checkbox bigger
  than 13×13 is drawn as a square of its shorter side (`control-stretch.html`). An explicit
  `stretch` also stretches images and other replaced elements in a grid area, as `normal`
  doesn't (`grid-stretch-images.html`). A checkbox or radio button has
  no room for author padding or borders unless its `appearance` is `none`, when it is an
  empty box (and a select has no arrow);
- `<progress>`, `<meter>` and the `range` and `color` inputs (`gauge.rt`) at their Chromium
  sizes and baselines, drawn plainly with their values (`control-kinds.html`);
- with `aspect-ratio` (`control_ratio.rt`, `control-ratio.html`) a control is no narrower or
  lower than its content where its proportions make that side, unless it scrolls. Not yet: the
  `date` and `time` kinds and `file`, which are text fields here;
- as flex and grid items their baselines are Chromium's (`control-baselines.html`), and an
  inline block whose last child is a flex, grid or table container sits on that one's
  (`inline-block-last-child.html`).

They are painted with their values: the text (a password as bullets, a placeholder in gray or by its
`::placeholder` rules' color, opacity and font, `placeholder.rt`), a
caret in the focused field, checked boxes and radio buttons, a select's option and arrow, a
textarea's lines, and Chromium's flat 1 px borders.

## Hit testing

`hit::hit` finds the element under a pixel as `document.elementFromPoint` does: the last box
painted that overlaps the pixel's square, a rounded corner's only where it reaches in, with list
items taking their marker, and a table, not its rows, being hit between its cells; then the deepest inline element there. Positioned
boxes are over the rest by `z-index`, then by the tree order of the outermost positioned box
each is in, as Chromium paints them (`positioned-hit-order.html`: an absolutely positioned box
inside a static block is under a later one). Outside every
box it is the root. `tests/run_hit_tests.py` compares it with Chromium at every 9th pixel of the
hand-written pages without images and 40 random documents, and fails if a point differs on the
pages named `EXACT` in it (`pointer-events.html` and the like): 99.3% of 3,190,205 points agree. The points that
don't are near edges: inline elements' (whose boxes Chromium makes from the glyphs), list
markers' (a disc, circle or square where Chromium sizes its symbol's box, the rest by their
text) and table cells'.

Not done: in grid, column subgrids, `calc()` as a line
number, line numbers past 1,000 and children past the 10,000th; opacity on inline elements, 3D boxes sorted by depth, glyphs stretched by a scaling that differs across and down, `fixed` and `sticky` boxes following
scrolling, `clip-path`, `align-content` in a column flex container and
`wrap-reverse` (as `wrap`), a float's
own placement against floats from outside the block it is in (lines and blocks nested in a
block do go beside them), writing modes,
justification by letters (for scripts without spaces), automatic hyphenation (`hyphens: auto` is taken as `manual`, where Chromium hyphenates English words by its dictionary), the "Details"
summary of a `<details>` without a summary,
italic faces
(the six faces are regular and bold of DejaVu Sans, Serif and Sans Mono; italic text is
drawn slanted, as Chromium draws DejaVu Sans and Serif italics where no italic face is
installed, a quarter of each point's height above the baseline, and monospace the same,
where Chromium has DejaVu Sans Mono Oblique), and text shaping
beyond kerning, the features above and the `shaping` crate's scripts. Arabic marks sit on
their letter's `GPOS` anchors, or on the mark below them, in canonical order (HarfBuzz's
modified classes: shadda first); lam with alef makes its ligature past the lam's marks, and
each mark is drawn on its own letter's part of it (mark-to-ligature, `arabic-marks.html`). Right-to-left text on a line is ordered as UAX #9 orders it (`bidi.rt`), in a paragraph
whose direction is the block's `direction` (`dir="rtl"` sets it, by the HTML style sheet): words are cut where right-to-left letters, digits and the
rest meet; each piece's level is resolved over the inline formatting context (W7, N1, N2, I1,
a `<br>` ending the paragraph, using the `web` crate's Bidi_Class table); and each line's runs
are reversed from the highest level down (L1, L2), each piece mirrored within the room its run
takes. An inline element whose edges take no room then spans its contents on the line; one
with padding, borders or margins keeps its start edge on its left. An element with `dir` (which
HTML's style sheet makes `unicode-bidi: isolate`) or a `<bdi>` is an isolate: one neutral in
the text around it, its own text resolved at its own base level (`rtl`, `ltr`, or `auto` from
its first strong letter). Bracket pairs that are pieces of their own resolve together (N0)
and are drawn mirrored at odd levels (L4); the kerning between two words at different levels
is taken back, as they are shaped apart. In a right-to-left block `text-align: start` is the
right and `end` the left, a block whose margins over-constrain it sits on the right, `<br>`'s
box is at a line's left end, a flex row (and a column's cross axis), a table's columns and
a grid's columns start on the right (`rtl-flex-table.html`), and list markers are after the
content's right edge (a disc
4 px nearer the text than Chromium draws it). `:dir()` follows `dir` attributes. A `<bdo>`
with `dir` overrides (HTML's `unicode-bidi: isolate-override`): all its text is at its own
level and drawn in its direction, Latin words reversed under `rtl`, and Arabic under `ltr`
joined as HarfBuzz joins it then (in reverse, so لا makes no ligature); `bdo.html` has every
box within 1 px of Chromium's and 100.0% of its pixels match. A `<bdo>` inside another
isolate is drawn reversed but resolved with the outer one's text. All of this goes by the
computed `unicode-bidi` and `direction`, so CSS can set it without `dir` or `<bdo>`:
`isolate`, `isolate-override`, `plaintext` (its direction from its first strong letter) and
`normal` are followed; `embed` and `bidi-override` are taken as `isolate` and
`isolate-override` (`unicode-bidi.html`: every box within 1 px of Chromium's, 100.0% of
pixels). The direction-control characters in text are followed too: LRI, RLI and FSI open an
isolate that PDI ends, LRO and RLO an override that PDF ends (an override's text reversed
across elements too), and LRE and RLE are taken as isolates; none is drawn or takes room
(`bidi-controls.html`: every box within 1 px, 100.0% of pixels). They are matched as UAX #9
matches them: a PDI ends the isolate and every embedding and override opened inside it, and is
ignored with no isolate open; a PDF ends only an embedding or override opened inside the
innermost isolate; an override opened inside an isolate (or inside an overriding element)
applies to its text up to that, but not to an isolate opened inside it, and Arabic under an
override is shaped by it (`bidi-pdi.html`: every box within 1 px, 100.0% of pixels). Still:
brackets inside a word aren't paired; an isolate inside
another is resolved with the outer one's text; and an inline element whose contents are split
by a reversal gets one box over them where Chromium gives it one for each part.
`bidi.html` has every box within 1 px of Chromium's and its pixels match Chromium's but for the
pointed Hebrew line; `elementFromPoint` agrees with Chromium's at 96.6% of its points, and at
93.6% on `rtl.html`, most differences being rows on a paragraph's top edge, where Chromium's
text for Hebrew lines reaches a pixel above the line box. Offsets inside right-to-left words
are still counted from the left. Arabic letters take their joining forms (isolated, initial,
medial, final, and lam-alef), from Unicode's presentation-form blocks (`arabic_data.rt`,
generated by `tools/gen_arabic.py`), and a piece wholly right to left (Arabic or Hebrew) is drawn
reversed, each letter with its marks. A
character a face lacks is measured and drawn in a fallback (DejaVu Sans first for the serif
and mono faces): FreeSans, Loma (Thai), FreeSerif, WenQuanYi Zen Hei and Unifont (Khmer,
Myanmar, Telugu), in that order, as fontconfig orders them for Chromium; serif text tries
FreeSerif before FreeSans. Noto Color Emoji comes last; but a character shown as an emoji by
default (`Emoji_Presentation`, `emoji.rt`) that the text's own face lacks is drawn in it before
any other fallback, as Chromium does; its glyphs are PNG images (`font::cbdt`), drawn by
`raster::emoji` scaled from their strike to the text's size (`emoji.html`: every box within
1 px, 99.7% of pixels). A sequence stays in the emoji font, measured and drawn as its
`ccmp` ligatures join it (`font::gsub`): skin tones, two regional indicators (a flag; one alone
is text, as in Chromium), tags, and whatever follows U+200D; and a character followed by
U+FE0F is drawn in the emoji font even where the face has it (`pick_at`;
`emoji-sequences.html`: every box within 1 px, 99.7% of pixels). With `line-height: normal` its line is as tall as that font's would
be. Loma and Unifont have CFF outlines, drawn by the `font` crate's CFF interpreter; the
graphical browser loads them where they are installed, and the Docker image and installers
include them.
A font that sets USE_TYPO_METRICS has its typographic ascent, descent and gap, as in Skia.
Two letters either side of an inline element's edge are kerned, as Chromium shapes a run of
one font across elements, unless the edge has margin, border or padding or the font, size,
style or baseline changes there.
A line may break inside a word where Chromium's breaker lets it. Between two ASCII characters
that is Chromium's own table: before `(`, `<`, `[` and `{` after most punctuation, and after `-`
and `?` before most letters and symbols (after `-` before a digit only when a letter or digit
comes before the `-`). Otherwise it follows ICU's UAX #14 in part: after a hyphen (‐) or en
dash between a letter and anything but a digit, around an em dash, and before and after CJK
characters (not before closing punctuation or iteration marks, nor after opening brackets;
small kana and ー may start a line, as `line-break: normal` allows). The same holds where the
two characters are in different elements, the break coming before the elements that open
there, and `white-space` on the two characters' nearest common ancestor saying whether the
line may break (so a `nowrap` footnote mark may still go to the next line). A wrapping
element inside a `nowrap` one isn't matched: Chromium lets the line break after it. Other UAX #14 classes (slashes and quotes outside ASCII, emoji) and `word-break`,
`line-break` and `overflow-wrap` aren't read.

A frame (`frame.rt`) shows its document, from `srcdoc` or what the loader fetched for its
`src`, laid out at the frame's content size and drawn as its picture. Where the document draws
nothing the frame is transparent, as Chromium's are: unless its root or body has a background
it is drawn over black and over white, and each pixel's opacity is the difference. A frame
from its `src` comes with its style sheets, images, background images and web fonts (`frame::Page`,
which the loader fills under the frame document's own policy; background images are those
its styles name at 300 × 150, so one only a media query at the frame's own size asks for is
missed); a `srcdoc` frame has only its `<style>` elements. Its own frames are drawn into its
picture before it is painted, `frame::MAX_DEPTH` (3) levels below the page, with one count of
`MAX_FRAMES` for them all (the recursion ends as the depth falls: its measure is proved); its
scripts aren't loaded. A frame is drawn from an offset down its document, kept within it (`frame::offset`), and
`frame::chain` splits a wheel step between the frame and the page: the frame takes it if it can
move at all that way, else the page gets all of it (both proved). `frame::arrange` lays a frame's document out for the gui to hit-test a click in it, at
the point `frame::to_frame` gives (proved inside the document). At most 16 frames a page are drawn, at
most 4096 pixels a side. `tests/boxes/frames.html` matches Chromium at 99.8% of pixels.

Inset, outset, groove and ridge borders are shaded as Chromium shades them: the dark side
`Color::Dark`, the light side `Color::Light`, but a color as dark as #202020 is first made
lighter and one as light as #ececec isn't made lighter, and a `currentcolor` one is drawn from
#eeeeee unless it is a table's or a cell's (`tests/boxes/border-shades.html`, 99.9%).

`<video>`, `<canvas>` and `<iframe>` are replaced elements of 300 by 150 unless their `width`
and `height` (attributes or CSS) say otherwise, a video's or canvas's attributes giving its
proportions; `<audio controls>` is 300 by 54 and `<audio>` without controls isn't shown. A
video's `poster` is its picture (its size and what it draws). A video with `controls` that has
no picture is drawn as Chromium draws one before it plays (`media.rt`): a dark panel unless it
has a `poster`, a gradient up from the bottom, and the buttons that fit its size (play from 122
pixels across, mute from 170, fullscreen from 197, the time from 245; under 72 pixels high the
buttons take the timeline's place), the play and menu buttons dimmed when there is nothing to
play. An audio player is a light bar with a play mark. Nothing plays, a canvas isn't drawn on
and a frame's page isn't loaded. `<object>` and `<embed>` (`object.rt`,
`objects.html`) have such a box when they show an image or a page (an `<object>` that names
nothing and has no fallback too); an `<object>` that can't show its `data` is its fallback, an
ordinary inline element, and an `<embed>` without a `src` has no box.

An inline element with no border, padding or background is culled, as Chromium culls it: its
rectangle (in boxdump and the inspector) is its own text at its own font's height, with the
boxes in it whose font has the same ascent, descent and line gap.

## What is proved

Totality: no panic, no overflow, no index out of bounds, and termination, whatever the document
and its styles hold. Huge, negative and percentage lengths are clamped to ±2^36 1/64 pixels, and
every loop has a measure.

Twenty-five planted bugs, in `tests/planted_bugs.py`, check that the proofs bite (four are in
`visual`): a grid line's `-start` suffix cut from a shorter name, auto-repeat trusting its
group to end inside the track list, auto-placement reading an item's flag without checking it
is there, a grid area's size reading a track start past the end, an inline atom's box placed without checking it exists, line breaking that stops
moving on after a forced break, border shading that divides by a zero channel, a textarea's
lines split one byte past its value, capping a table's percentages one column past the end,
sharing a table's extra width over columns that want none, a `viewBox` of three numbers read as
four, walking up from a float to the root with no bound, laying a box out again beside floats
past its own index, looking for room beside floats without counting the tries, finding a
positioned box's containing block reading a box past the end, an offset added without
saturating, a box laid out anew beside floats with no less fuel, the paint-order loop with a budget that may never run out, and walking up for the
clips around a box reading an ancestor past the end are all refused; so are the four below.

When a layout can be kept (`kept.rt`, [specs/Lib.antt](specs/Lib.antt)): `keeps(visuals, old, new)` is
true exactly if what a layout reads of the pictures `old` is what it reads of `new`, in the same order
and with every field the same. What it reads is every element's own picture, and those that an
element's `content` or `list-style-image` names; the other background and mask images are only drawn.
That a layout reads no more isn't a claim about the layout's code: `gui` gives `layout` that list and
nothing else (`read_by_layout`), and `layout` is a function of what it is given. Four planted bugs are
refused: a picture's density left out of the comparison, marker images left out of the list, only the
number of pictures compared, and a node's values looked up one place off (`visual`). Not proved: that
`gui` asks at the right time, or that nothing else a layout is made from has changed, which
`tests/run_gui_kept_tests.py` tests.

`Doc::stop` ends a layout from outside: the loops over boxes, lines, floats and frames look at it,
and the layout ends early with what it has, still total. `gui` sets it for a page that takes too
long.

Boxes laid out anew beside floats, in boxes that hold floats, share one fuel (`beside.rt`): each
takes some from those around it, so that 200 nested ones take no more turns than their number and
the fuel allow. (Past the fuel a box keeps the width it had: percentages of widths more than three
such boxes deep can then differ from Chromium's.)

Not proved: that the layout is CSS's. The tests check that.

## How it is tested

`boxdump` is a CLI that reads fonts, images and a page from stdin and prints every element's
border box, or paints the page as a PPM (its header comment has the format).

- `tests/run_box_tests.py` lays out pages in Chromium (through Playwright) and in `boxdump`, and
  compares every element's `getBoundingClientRect` within 1 px:
  - 504 hand-written pages (Devanagari shaping in a web font,block margins (collapsing through empty boxes too, and settled by those that clear) and formatting contexts, inline formatting, lists,
    tables, images, form controls, centering and percentage columns, floats, flexbox, grid,
    `calc()`, custom properties, `@supports`, media queries with `var()`, `<svg>` sizes, inline SVG shapes and arcs, SVG files as images, mask images and `data:` URLs, partial opacity, mixed-unit `min()`/`max()`/`clamp()`, positioning and
    transforms, stacking, clipping, `object-fit` and visibility, rounded corners, gradients, shadows, generated content, counters, quotes, collapsed table borders, spanning cells over percentage and fixed columns, `letter-spacing`, `word-spacing` and small capitals, `:nth-child()` and its family, images kept in proportion by their limits, inline flex baselines, text runs snapped once and lines that fit one layout unit past their edge, intrinsic and limited sizes, images that fail to load, anonymous table parts and captions, `order`, `:is()` of complex selectors, Tailwind's `space-*` and `divide-*`, `calc()` in line heights and border widths, quirks mode) at
    800 and 360 px wide: 1,008/1,008 page layouts, 96,542/96,542 elements;
  - random documents (`--random 300` with seeds 1 and 3; nested blocks, inline elements, inline-blocks, `<br>`, lists, tables,
    three font families, sizes, line heights, margins, padding, borders, widths, alignment):
    588/600 page layouts with every box within 1 px; 42,181/42,836 elements. The rest are mostly
    inline-element edge cases where one line breaks differently, which then moves what follows.
  - `--causes` prints the likeliest first wrong box of each failing page.
- `tests/run_find_tests.py` compares find in page (`boxes::find`, through `boxdump find`) with
  Chromium's `window.find` on 10 pages: the same matches, in the same order, each with a box per
  line and font within 2 px of the selection's client rectangles (10/10). It then compares 6
  selections dragged between two points (`boxdump select`) with Chromium's between the carets
  there: the same text (runs of line breaks counted as one) and the same area lit on each line
  (6/6).
- `tests/run_box_props.py` checks properties with no browser, on 1,000 random documents,
  1,000 "fitting" documents built so nothing is wider than its container, and 100 extreme ones
  (lengths of ±10^30 px, 2,000 nested blocks, 20,000-letter words, 400 columns, `colspan=65535`):
  boxdump finishes and stays in range; block boxes start inside their parent, end above its
  bottom, and stack in order; the page covers every box; and in fitting documents every box
  nests left to right and nothing passes the page's right edge. 0 failures.
- `tests/run_box_goldens.py` paints each hand-written page at 800×600 and compares it with
  `tests/boxes/golden/` pixel for pixel (`--update` rewrites them). With `--chromium` it also
  scores the paint against a Chromium screenshot: 99.8% of pixels within a tolerance of 48 on
  average (the media page 96.2%, for its native controls; the fallback fonts page 97.2%; the
  gradient page 98.3%, for its one list of two gradients; the rest are anti-aliasing and
  hinting).

Laying out and painting a 1280×800 page of text takes about 15 ms, the process start included.
