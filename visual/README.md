# `visual`: CSS box properties, in Rattle

The `css` crate cascades what a text browser needs (`display`, weight, alignment, `white-space`
and the like). This crate cascades the rest of what a graphical browser lays out and paints, and
computes their values. It is `#![total]`.

```
compute(dom, root, sheets, viewport_width, viewport_height) -> Vec<Visual>   // one per node
compute_grids(dom, root, sheets, viewport_width, viewport_height) -> (Vec<Visual>, Grids)
```

- Properties: `color`, `background-color`, `font-size`, `font-family`, `line-height`, margins,
  padding, border widths, styles and colors, `width`, `height`, `min-`/`max-`, `box-sizing`,
  `border-spacing` (one length or two), `table-layout`, `border-collapse`, `vertical-align`, `letter-spacing`, `word-spacing` (lengths, rounded to the nearest 1/64 pixel, or percentages of the font size; one inherited takes the length), `text-indent` (a length or percentage, with `hanging` and `each-line`, inherited), `font-variant`/`font-variant-caps` (`small-caps`, also from the `font` shorthand), `font-kerning`, `font-variant-ligatures`, `font-variant-numeric` and `font-feature-settings` (`typeset.rt`, 64 known tags; others do nothing), and `overflow-wrap` (`word-wrap`) and `word-break` (`break-word`, `anywhere`, `break-all`; all inherited), `-webkit-line-clamp`, and `-webkit-box-orient`, `-pack`, `-align`, `-flex`, `-direction` and `-ordinal-group` (`legacy_box.rt`: a `-webkit-box` is a flex container that only these arrange, and with a vertical one's line clamp a block that holds its floats); and for floats and flexbox (`flow.rt`): `float`, `clear`,
  `display: flex`/`-webkit-flex`/`-webkit-box`/`flow-root` and their `inline-` ones, and the two-word values (`inline flow-root`), `flex-direction`, `flex-wrap`, `flex-grow`,
  `flex-shrink`, `flex-basis`, `justify-content`, `align-items`, `align-self`, `column-gap`, `column-count`, `column-width`, `columns` (`fragment.rt`: `column-fill`, `column-span`, `column-rule`, `break-*`, `orphans`, `widows`, `box-decoration-break`, `text-box-trim`, `text-box-edge`),
  `row-gap`, `order` (an integer, for flex and grid items), `overflow-x` and `overflow-y` (one of them that scrolls makes the other's `visible` `auto`), and whether they make a box hold its floats; and for grid (`grid.rt`):
  `display: grid`/`inline-grid`, `grid-template-columns`/`-rows`/`-areas`,
  `grid-auto-columns`/`-rows`, `grid-auto-flow` (`row` or `column`, and `dense`), `grid-row-start`/`-end`, `grid-column-start`/`-end`,
  `justify-items`, `justify-self` (a track list may be `subgrid`, its own line names dropped); the shorthands are in `grid_template.rt`, `grid: auto-flow / ...` among them. `scroll-snap-type`, `scroll-snap-align`, `scroll-padding` and `scroll-margin` with their longhands (`scroll_snap.rt`), kept in the same side table. Track lists and area maps don't fit in a `Visual` (it is
  `Copy`), so `compute_grids` returns them in a side table that `Visual.grid` points into.
  And for decorations (`decor.rt`): `border-top-left-radius` and the other three corners, each
  a horizontal and a vertical radius; and `background-image` when it is a `linear-gradient`
  (an angle in `deg`, `rad`, `grad` or `turn`, or `to` a side or corner, and up to 8 stops with
  up to two places each; a hint between stops is skipped) or a `radial-gradient` (`circle` or
  `ellipse`, an extent keyword or a size, `at` a position of one or two parts), or a
  `repeating-` one. Its tokens go in the grid side table
  and are read when the value is computed, with the element's `currentColor`. Of a list of
  layers, the eight topmost gradients are kept, with their layer numbers. A `url()` image (`backdrop.rt`) is numbered in the side table's list
  of URLs, with `background-repeat`, `background-position` (one, two or four values) and
  `background-size`, read from their longhands or the `background` shorthand (the position
  before a `/`, the size after it). `mask-image`, `-repeat`, `-position` and `-size`, their
  `-webkit-` names and the `mask` shorthand are read the same way into a second set (a mask that
  is a gradient isn't kept). And `box-shadow` (and
  `-webkit-box-shadow`): up to 4 shadows that aren't transparent, each `inset`, two to four
  lengths and a color. And SVG's `fill`, `stroke` (a color, `currentColor` or `none`) and
  `stroke-width`, as declared on the element itself (`Visual::paint`, not inherited: `boxes`
  inherits them down the SVG tree; a `url()` fill or stroke is a number in `Grids::urls`), a
  gradient stop's `stop-color`, `clip-path: url()`, `fill-rule`, `clip-rule` and `text-anchor`.
  SVG elements' presentation attributes `display`, `font-size`, `font-family`, `letter-spacing`,
  `word-spacing`, `text-anchor`, `visibility` and `transform-origin` (and in `css`, `font-weight`,
  `font-style` and `display`) are author declarations below every rule, as SVG 2 §6.6 has them; a
  bare number is in pixels. So are an outer `<svg>`'s `width`, `height` and `transform`. The
  geometry properties `x`, `y`, `cx`, `cy`, `r`, `rx` and `ry` of the elements inside an `<svg>`
  are in a list of their own (`Grids::shaped`), and `transform-box` is `Visual::transform_box`.
  `content` with an image is `Visual::content`.
  `text-overflow` (`clip`, `ellipsis` or a string, the string kept in `Grids::urls` and
  numbered in `Flow::mark`) among the flow properties.
  And `outline` (`outline.rt`): its width, style and color in any order, and `outline-offset`.
  And `text-decoration` (`textline.rt`): `text-decoration-line`, `-style`, `-color` and
  `-thickness`, the shorthand with its parts in any order, and the inherited
  `text-underline-offset` and `text-decoration-skip-ink` (`Line::skip`); each element keeps its own line (`Decor::line`), and `boxes` gathers
  its ancestors'. The user-agent sheet underlines links, `u` and `ins`, and strikes `s`,
  `strike` and `del`, as the `css` crate's does.
  `background-clip` (and `-webkit-`) and `background-origin`, also from the `background`
  shorthand's box keywords (one for both, or the origin then the clip). With
  `background-clip: text` the background is kept; `boxes` draws it through the text.
- The image an `<img>` shows (`picture_src.rt`, HTML §4.8.4.3): the `<source>`s of its `<picture>`,
  its `srcset` (`x` and `w` descriptors, with `sizes`) and its `src`, chosen as Chromium does at one
  device pixel a CSS pixel; the density divides its natural size, and the chosen `<source>`'s
  `width` and `height` stand for the `<img>`'s. `sizes="auto"` is passed over.
- Shorthands: `margin`, `padding`, `border` and its sides and parts, `background` (its color,
  a gradient or `url()` image, its repeat, position and size), `font`, `flex`, `flex-flow`, `gap` (and `grid-gap`), `overflow`, `place-content`, `place-items`, `place-self`, `grid-template`, `grid`, `grid-area`,
  `grid-row`, `grid-column`, `border-radius` (with `/` for elliptical corners, and
  `-webkit-border-radius`).
- `@media` is evaluated on the viewport (see `css/README.md`).
- The math functions of CSS Values 4 (`css::calc` and `css::math`): `calc()`, `min()`, `max()`,
  `clamp()` (with `none`), `round()` with its strategies, `mod()`, `rem()`, `abs()`, `sign()`,
  `pow()`, `sqrt()`, `hypot()`, `exp()`, `log()`, the trigonometric functions, `progress()`,
  and `e`, `pi`, `infinity` and `NaN`, nested in any way, wherever a length, percentage,
  number, integer or angle is taken, inside other functions too (`minmax()`, `translate()`).
  A sum in a single unit becomes a plain length; one that mixes them is kept as `Spec::Calc`
  and computed to pixels plus a percentage (`Len::Pct` has a pixel offset for it). `math.rt`
  replaces every other one by its value. One whose percentages must be known first
  (`min(100%, 300px)`) is a program in `Grids::math` that `Spec::Math` and `Len::Math` number:
  `boxes` runs it when it knows what the percentages are of, and where a percentage would be
  `auto`, so is it. Not done: such a program as the distance from the right or bottom edge in a
  four-value `background-position`, which counts as 0. A negative result is 0 where the property can't be negative, and an
  integer is rounded.
- One with relative units that can't be summed without the element (`max(1em, 10px)`), and a
  length in `lh`, `rlh`, `cap`, `rcap`, `ic`, `ric`, `rex` or `rch`, is pending like a `var()`
  (below) if it is valid with nominal pixels for them: each element makes them pixels (in
  `font-size` by the parent's font, elsewhere by the element's own, which may take a second
  pass). `lh` is the line height, the parent's in `line-height` and `font-size`. The `ex`,
  `cap`, `ic` and `ch` are DejaVu Sans's shares of the font size (`ch` is DejaVu Sans Mono's in
  it), whatever the font.
- A shorthand's values may touch where the syntax lets them (`calc(3px)4px`,
  `1px solid rgb(0,0,0)`).
- `accent-color`: a color, or `auto` for the control's own.
- `color-scheme`, and the page's `<meta name=color-scheme>`: `Visual::dark` is whether an element is
  drawn in a dark scheme.
- Gradients (`gradient.rt`): linear, radial and conic, repeating too, with color hints and a space
  to blend in (`in oklch longer hue`).
- A table's `frame` and `rules` attributes as borders of it, its cells, rows and groups
  (`table_lines.rt`).
- `appearance: none` (and `-webkit-appearance`), which leaves a checkbox or radio button a plain
  empty box; without it they have no borders or padding, as in Chromium. Without it a select has
  its arrow, too, and takes its font's line height instead of its own.
- `zoom` (`zoom.rt`): a number or percentage, multiplied down the tree. Values are computed and
  inherited without it, and the lengths of the element's final style are multiplied by it at the
  end; percentages aren't. `zoom: reset` and `document`, which Chromium doesn't have, aren't read.
- Containment (`contain.rt`): `contain`, `content-visibility` and `contain-intrinsic-width`,
  `-height`, `-size` and their logical names (`auto` keeps no last size: a page is laid out
  once). It also says which boxes contain the absolutely positioned and fixed boxes in them:
  those with a transform, a perspective, a filter or a `backdrop-filter`, paint or layout
  containment, or a `will-change` that names one of these.
- Scrollbars' room (`scrollbar.rt`): `scrollbar-gutter`, `scrollbar-width`, `scrollbar-color` (only
  whether it is set) and the `width`, `min-width`, `max-width` and `display` of
  `::-webkit-scrollbar` rules, which count for an element while the other two are `auto`. The
  root's gutter is the viewport's, by the body's `::-webkit-scrollbar` rules before its own. A
  percentage width counts as 0. Rules for the scrollbar's parts and states do nothing.
- A `line-height` in a length, a percentage or `calc()` is rounded to the nearest 1/64 pixel.
- Transforms (`transform.rt`): the functions of `transform` in order, 2D and 3D, with `calc()`,
  math functions and percentages in their arguments, and the `translate`, `rotate` and `scale`
  properties, kept apart from it. Each element's are steps in `Grids::moves`, which boxes makes
  a matrix of; percentages wait for its box. `transform-origin` (three values), `perspective`,
  `perspective-origin`, `transform-style` and `backface-visibility` too. `transform-box` isn't
  read.
- The cascade keeps the winner of each property an element has declared, a row an element
  (`wins.rt`), so a page's memory goes with what its sheets say, not with elements times
  properties.
- Computed values are shared (`shared.rt`): elements whose box properties come out equal hold one
  `Visual`, and most of a page's do. What few elements have (transforms, grid templates, filters)
  is in side tables. With the layout's rows made smaller too, a page of 450,000 nodes (200,000
  elements and their text) takes 1.1 KB a node at the peak of its layout, everything included; it
  took 6.4 KB.
- The cascade holds a value that a rule gives many elements once (`wins.rt`), and counts what it
  holds against the memory the layout was given (`css::stop::Tally`).
- Custom properties (`css::vars`). The cascade keeps each element's custom declarations, and a
  declaration whose value has a `var()` wins its longhands as `Spec::Pending`. Going down the
  tree, an element gets its custom properties (an element that declares none shares its
  parent's), and then its pending values are substituted, parsed and put in their place (as
  `unset` if they're invalid).
- Logical properties (`logical.rt`), for horizontal text (writing modes aren't followed):
  `margin-`, `padding-`, `inset-` and `border-` `block` and `inline` and their `-start`/`-end`
  sides, `block-size`, `inline-size` and their limits, and `float` and `clear`'s
  `inline-start` and `inline-end`, each set as the physical property it stands for. An
  inline side is offered to each element as its left or its right by the element's
  `direction`, which `compute_grids` and `compute_sized` take from the css crate's styles, so
  it competes with the physical property in cascade order (`var()` values too).
- `aspect-ratio` (`16 / 9`, `1.5`, with or without `auto`), a ratio of width to height; and
  `filter`, of which only `blur()` in `px` is kept (other filters are taken as none).
- `container-type` (`inline-size`, `size`), `container-name` (its first name) and the `container`
  shorthand (`name / type`): the container units in a container are of its
  content box, the width alone for `inline-size`; outside every container, of the viewport.
  A container's size comes from layout, so a page with containers is computed (`compute_sized`)
  and laid out again with the sizes a layout gave (`boxes::styled`). `@container` rules
  (`css::container`) hold for an element when its nearest container (the one the rule names, by
  `container-name`; never the element itself) meets the condition. `style()` queries are
  answered from custom properties (`css::asked`).
- `cursor` (inherited): its last keyword it knows, as `pointer`, `text`, an arrow, or `auto`.
- Cascade layers, nested rules, `revert` and `revert-layer` (in `css`, whose ranks and rules this
  cascade shares), and registered custom properties: `@property`'s `initial-value` is declared on every
  element (or on the root, if the property inherits) below every author rule. What an element computes for
  one (`registered.rt`) is its inherited or initial value if its own isn't of the property's
  syntax, and lengths in pixels, which its children inherit.
- `mask-image` (and `-webkit-mask-image`, `mask`): masks aren't applied, so a box with one
  doesn't paint its background (usually an icon's colour, which the mask would cut to shape).
- `inherit` on a property that isn't inherited (margins, padding, sizes, their limits and
  `box-sizing`) takes the parent's computed value, so the common reset `html { box-sizing:
  border-box } *, ::before, ::after { box-sizing: inherit }` works; percentages stay
  percentages, of the element's own containing block.
- Values: lengths in `px`, `em`, `rem`, `ex`, `ch`, `%`, `vw`, `vh`, `vmin`, `vmax` (and their `d`, `s` and `l` forms, the same on a desktop), `pt`, `pc`,
  `in`, `cm`, `mm`, `q`, and the container units `cqw`, `cqh`, `cqi`, `cqb`, `cqmin` and `cqmax` (viewport and container units rounded to 1/64 pixel only after they are multiplied, `vw-precision.html`); `min-content`, `max-content`, `fit-content` and `stretch` (also by its old name `-webkit-fill-available`; `stretch.rt`) for `width` and `height`, the last for their minimums and maximums too; `list-style-image`; font-size keywords; every CSS color (`css/src/color.rt`),
  kept as it is written until the element's own color and scheme are known (`ink.rt`), so that an
  inherited `currentcolor` is the child's, while the scheme and the units around it stay those of the
  element that declared it (`Visual::origins`, `color-declared.html`); `inherit`, `initial`, `unset`; `!important`; quirks-mode
  unitless lengths.
- Animations (`animate.rt`, with `@keyframes` read by `css/src/keyframes.rt`), as the page is
  a moment after it loads: every animation of the list, the later over the earlier. One that
  ends is over, and applies the values it ends with only if it fills forwards; an endless one is
  where a negative delay puts it, else at its start, applied if it has started or fills
  backwards. Between two keyframes (`between.rt`) lengths, percentages, numbers, colors and
  transforms are blended along the easing (`ease.rt`: `cubic-bezier()`, `steps()`, `linear()`),
  other values flip half way, custom properties too. The declarations win over the element's
  own, not over its `!important` ones. Two transform lists that don't match are blended as 2D
  matrices; 3D ones flip. A shadow, a gradient or a track list isn't blended. The Chromium side
  of the tests settles its animations
  the same way (`tests/boxes_chromium.js`: `finish()`, or for an endless one `pause()` at time
  0), so that what it measures doesn't depend on how long the page took.
- Transitions (`transition.rt`, CSS Transitions 1 and 2): `transition-property`, `-duration`,
  `-delay`, `-timing-function`, `-behavior` and the shorthand, prefixed or not. `compute_timed`
  is given the time and a `Past`, what the last layout's elements computed to for the properties
  the page's sheets name in a transition, and gives the next one. A value that changed starts one
  from where the element was; one that turns back takes only the time it had run (§3.1's reversing
  factor); one whose property, duration or element goes is cancelled. An element that inherits a
  changing value follows it, and its own transition starts from it. `blend.rt` blends what
  `between.rt` doesn't: shadows, background sizes and positions, grid tracks, chains of
  transforms. A value that can't be blended flips, only with `allow-discrete`; `visibility`
  is seen as soon as either end is, `display` as long as either end isn't `none`.
  `Past::next` says when the page is to be laid out again, or never. Not yet: `@starting-style`,
  properties the text cascade (css) holds (`font-weight`, `white-space`), a `calc()` with a
  percentage inside `min()` or `max()`, the documents in frames, transition events for scripts.
- `pointer-events` (`pointing.rt`), all its values, inherited.
- The page's own scrolling (`viewport.rt`, CSS Overflow 3 §3.3): the root's `overflow` goes to
  the viewport, or the body's when the root's is `visible`, and the box it came from clips nothing.
- The user-agent sheet (`ua.rt`), as Chromium's for these properties.
- HTML's presentational attributes (`hints.rt`): `width`, `height`, `bgcolor`, `<body text>`,
  `border` (tables, their cells, images), `cellpadding`, `cellspacing`, `valign`, and
  `<font size color face>`, `align` on images and tables (floats, or a centered table) and
  `<br clear>`, with HTML's legacy color and dimension parsing.

Computed lengths are in 1/64 pixels, clamped to ±2^36; percentages stay percentages until layout
knows what they are of. Colors are `0xAARRGGBB`.

## What is proved

Totality: no panic, no overflow, no index out of bounds, and termination, whatever the
stylesheets and attributes hold. Planted bugs in `tests/planted_bugs.py` check it: one reads the
color after an SVG paint's `url()` from a number with none in it. The build refuses them.

`Visuals::at` gives a node the value that [specs/Lib.antt](specs/Lib.antt) says it has (`values`), which
`boxes` builds on to tell which pictures a layout reads; what was set is what is given isn't proved.

Not proved: that the values are CSS's.

## How it is tested

Through `boxes`: `tests/run_box_tests.py` compares the layout of hand-written and random pages
with Chromium's, and every box depends on these values (see `boxes/README.md`).
