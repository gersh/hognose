# Changelog

Releases are on [GitHub](https://github.com/gersh/hognose/releases). Each version lists what is
new; the README has what is verified and how it is tested.

## Unreleased

- **Pages aren't laid out again for pictures that change nothing.** A page was styled and laid out again when
  its pictures were in, even if all of them had failed, and once more for its background images, which
  move nothing. The top 100's snapshot of cnn.com took up to four layouts of about a second each and loaded in 3.6 to 5.3 s
  (12 runs). The layout is
  now kept when what it reads of the pictures is the same, which is proved to be compared in full; the page
  is drawn again with what came. It loads in 2.5 to 3.0 s (12 runs). `tests/run_gui_kept_tests.py` counts layouts
  and compares each page with a layout from scratch.
- **List markers that are images have their room in containers.** In a page with `@container` rules or
  containers, items were as tall as if their `list-style-image` hadn't loaded. (Still missing: a container
  whose own size depends on such a marker, or on an image from `content`, beside it is styled for its size
  without them.)
- **Mozilla's limits on roots are kept, and proved.** Mozilla no longer trusts new certificates from four
  roots (Izenpe.com, Firmaprofesional, DigiCert Trusted Root G4 and emSign Root CA - G1), each after a date
  in 2026, and lets TUBITAK's root vouch only for names under `.tr`. Hognose trusted all five for
  anything. The limits are now part of what a valid chain is in the specification, which the path
  check and the TLS handshake are proved to meet. A site whose certificate breaks one doesn't load.
  NetLock Arany, which Mozilla removed in December, is out: the 112 roots come from NSS itself now, not
  from certifi, and the script that writes them stops if Mozilla's limits change.
- **Every CSS color, and dark pages.** One parser reads all of CSS Color 4 and 5: `lab()`, `lch()`,
  `oklab()`, `oklch()`, `hwb()`, `color()`, relative colors, `color-mix()` in any space,
  `contrast-color()`, `alpha()`, `light-dark()` and the system colors, with `none` and math. The
  cascade, SVG, gradients, `@supports`, transitions and canvas all use it. `color-mix()` was exact
  only in a few cases before, and an inherited `currentcolor` was the parent's color.
  Gradients blend in the space they name, and take color hints. `color-scheme` and its `<meta>` turn
  the canvas, text, links, controls and system colors dark when a page asks; the reader is still taken to
  prefer light. A new test compares thousands of colors with Chromium.
- **The inspector says what Chromium's does.** On every element of the 504 box test pages its
  values are `getComputedStyle`'s and its boxes Chromium's, but for 10 values of 432,762, each
  listed with its reason; about 2,900 differed, and the padding of every `<option>`, which the test
  hadn't looked at. Margins, padding, borders and `display` are
  the computed ones in the cases where the used ones are not.
- **Form controls** are drawn in the browser's look until the page gives them a background or a
  border, and disabled ones in Chromium's colors. List boxes stand on the bottom of the text, and
  low color inputs, zoomed menus and sliders with an `aspect-ratio` have Chromium's places and sizes.
- **A table's `frame` and `rules` attributes** draw its lines.
- **Aligned lines with `box-decoration-break: clone`** are where Chromium puts them wherever the
  line breaks, not only between elements.
- **The inspector's test takes a minute**, not hours: a page is laid out once for all its
  elements, and pages run side by side in one Chromium.
- **Contracts that promised only a bound say what the code does** (issue #2, found with
  rattle-guard). `add`, `skip_ws` and `close_paren` in `css` promised a result no less than their
  input, which a version that does nothing meets. They now promise the sum (or the most that fits),
  all the whitespace and nothing else, and just after the matching parenthesis. So do the same kind
  of functions in `css`, `web`, `cookie`, `layout` and `encdump`; where such a contract is still only
  a progress bound, its comment says so. 20 more planted bugs check it. What the browser does is
  unchanged.
- **What comes from others is written down.** [THIRD_PARTY.md](THIRD_PARTY.md) lists every outside thing
  that is shipped, built with or tested with: its origin, licence and pin, what was read of it, what it
  can reach, and what nobody here has read, which is much of it. `engine.wasm` was rebuilt byte for byte.
  Found and not fixed yet: licence texts are missing from what is shipped.
- **The installers' browser is today's.** They would have carried December's, in which https no longer
  worked, and their two https tests passed on its error page. Those now ask for the page's own
  background.
- **Downloads are pinned.** The installers' workflow names GitHub's actions by commit, checks the
  SHA-256 of QEMU (fetched over plain http before), Inno Setup and the payload
  (`packaging/payload.pin`) and the kernel's commit, and installs Python and NuGet packages by hash.
  The Dockerfile does the same for its base image, Bazelisk, Bazel and rustup. What the
  installers carry keeps its versions. Neither the workflow nor the Dockerfile has been run since.
- **The tests' Python packages** have versions and hashes, in `tests/requirements.txt`.
- **Checks on pull requests.** Each is compared with its base by `tests/check_contracts.py`: a new way
  round the proofs is refused, and a contract that is gone or different has to be named, with the
  reason. The workflow only reads, uses nobody else's actions and merges nothing.
- **A script can't undo an HttpOnly cookie that comes while it runs.** A page's scripts work on a
  copy of the cookies, and what they did to it is put together with what other tabs' responses set
  meanwhile. Where both changed the same cookie, the script's change won, so a script could replace
  or delete an HttpOnly (or Secure) cookie that way, which `document.cookie` refuses. It couldn't
  read one. The response's now stays. That is a rule in code (`loader/src/shared.rt`), not a proof;
  `tests/run_gui_shared_tests.py` tests it.
- **Drawing is stopped after 8 s too,** with a notice and what was drawn by then. The browser's
  one drawing thread drew on for a page with 20,000 gradients over one another, and no other tab
  was drawn for 167 s. What is being drawn of a page that isn't shown any more ends at once.
- **Glyphs of another page's web fonts** could be drawn where FreeSans and the fallbacks after it
  aren't installed, as the glyphs kept between pages were taken for those of the browser's fonts.
- **The top 100 sites' snapshots are in the repository.** `tests/sites/top100.tar.xz` (25.8 MB)
  has the page and the images of each site, so the scores can be repeated anywhere.
  `tools/top100_snapshots.py` packs it from the cache and unpacks what the cache lacks;
  `tools/top100.py`, `tools/top100_actions.py` and `tools/light.py` do so by themselves. Before a
  page is packed, what its site wrote for the visitor who fetched it is taken out (IP address,
  guessed place, session tokens, keys), and nothing is packed if any is left. No score changed by it.
- **A page keeps up to 1024 pictures, not 32.** What `Pictures::add` was proved to keep was: at
  most 32 pictures (`length pictures ≤ 32` before, so after). It is now: at most 1024, and at
  most 256 MiB of pixels together (`specs.pixels pictures ≤ 268435456` before, so after). The
  bytes had only been checked by its code. Images are fetched 32 at a time. The background of
  uol.com.br, a page with 169 images, never loaded.
- **`width: stretch` and `height: stretch`**, with their minimums and maximums and the old name
  `-webkit-fill-available`: the margin box fills the containing block, or what insets leave of it.
- **`list-style-image`**, inside and outside, with the type's marker for an image that doesn't
  load; `none` beside a type in `list-style` is the image's, and what is in `url("...")` there is
  no longer taken for a string as the marker.
- **List items by their markers.** An item with an outside marker and blocks in it is at least as
  wide as the marker where it shrinks to fit, one without a line is as tall as its marker's
  (with the margins before it going on after it, as on live.com), and its first line goes down to the
  marker's baseline. In quirks mode an item keeps its strut on every line (imageshack.us), a line
  break takes room on a line of its own only, an `<li>` in no list has its marker inside, and
  one that starts with a list has it on a line of its own.
- **List markers beside floats.** An item's outside marker is no longer under a float the item is
  beside, and stands at the item's border edge, not inside its padding.
- **`:defined` on a page without scripts** (or whose policy refuses them) no longer matches custom
  elements in the window, as nothing can have defined them (live.com's header).
- **Transitions start with their first frame.** One that began in a layout was timed from the
  layout's start, so on a large page a menu could fade away between two steps of the pointer
  (whatsapp.com's); it is now timed from its end, as Web Animations has it.
- **Baselines from boxes.** Layout containment leaves a box without one (github.com), and that of
  a scroll container is within its border box (mirror.co.uk).
- **Collapsed table columns** keep their rows as tall as they were without the collapse, and
  their cells are no longer drawn.
- **Smaller layout fixes.** `letter-spacing` and `word-spacing` aren't rounded to 1/64 px; a box
  whose negative `text-indent` is longer than its text shrinks to nothing; a grid with no track
  has no size of its own, and `justify-content: start` keeps its auto columns narrow; a block with
  a line of no height keeps the margins around it apart; a spanning cell that starts in a
  collapsed column has the spacing before it.
- **Scripts run as native code, 5 to 30 times faster.** The script engine's WebAssembly is translated
  to Rattle when the browser is built (`wasm/aot/translate.py`), and the prover checks that the result ends,
  never panics and stays within the engine's memory, with no proof written by hand. The interpreter
  runs the rest and goes on when native code pauses or needs the browser. **That native code computes the same
  as the module is proved for 81 of the engine's 1,329 functions, small ones, and tested for the
  others**: the spec tests, random modules against wasmtime, QuickJS-ng's tests and the page tests go through the
  translator. The README's Assumptions say what that means. Only the engine that was translated runs so;
  `--define=native=off` builds without. Snapshots go on working.
- **All pages together under 1 GB.** The graphical browser has one account for the memory its
  pages take (`budget`): engines, documents, layouts, pictures, canvases, responses and the cache
  each hold a grant, and it is proved that the grants and what is left add up to the total, and
  that the holders keep within theirs. When it runs low, the tabs not shown for the longest give
  back their pages and load again, at the same place, when they are shown. A script that fills
  the page gets an out-of-memory error, a picture there is no room for is shown as broken, and a
  page that doesn't fit is shown in part, with a notice. A layout counts what it makes as it goes:
  a page of 1 MB whose style sheet gave 150,000 elements a paragraph each took 7.8 GB, and is
  refused now. Forty tabs that took 1.5 GB after twelve
  stay under half a GB.
- **Smaller pages.** Elements with equal computed styles share them, and only the declared
  properties of an element take room as the cascade runs. A page of 200,000 elements took 3 GB
  and takes 0.6; 8 MB of text in a paragraph 1.2 GB and now 0.8; both lay out in less than a third
  of the time. A page with web fonts no longer copies the browser's own, 20 MB of them.
- **A page's canvases** may hold 80 MB of pixels, not 256.
- **The window always answers.** A page's scripts, its layout, its painting and the fetches after
  its load run in threads of their own; the window goes on drawing, scrolling and switching tabs
  over the page as it last was. Tabs load side by side: one load doesn't wait for another. The
  loading strip runs until the page is drawn with all it loaded (and while a page is slow to
  answer the user), and a page with no pictures or
  frames is laid out once, not twice.
- **Pages that never end are stopped,** with a notice that says what was: scripts (loops, promise
  jobs, regular expressions, workers) after 8 s of processor time without a change to the page, a
  layout after 8 s (or at once with over 600,000 nodes), and a page that keeps sending the browser on after 20 loads. The
  page's links go on working. Escape or closing the tab ends a load's scripts, and a click that
  comes while the scripts are busy is heard after.
- **A page at work by itself leaves the processor alone.** Once loaded, its timers, animations and
  workers get about a fifth of a core together with the layouts and pictures they make, and a tab
  behind another nearly nothing. Timers are kept in a heap, and those nested more than five deep
  wait 4 ms at least, as the HTML standard says.
- **Faster layout of boxes in boxes.** 200 nested `overflow: hidden` boxes with a float in each
  took 9 s to lay out and take 0.1 s; 20,000 positioned boxes in 1,500 that clip, 33 s and now
  1.1 s; a layout reads the page's style sheets once; a paragraph of 20,000 positioned inline
  elements took over 20 s to draw and takes half a second, and 50,000 blocks of inline elements
  19 s and now 5 s. 100,000 elements each in the last took 28 s to parse and lay out and take 1.3 s.
- **Faster changes by scripts.** `innerHTML` with 25,000 elements took over a minute and takes under
  a second, since the browser no longer goes through the whole document for each; adding 5,000
  event listeners takes 2 s, not 90. An attribute, text or field set to what it is already lays
  nothing out. A node's text, `getElementById` and most selectors no longer index the whole
  document each time they are asked for, and the others keep the index until the document
  changes; an event goes through the elements around its target once, not once for each of them.
  The script engine starts only for pages that have scripts or event handlers. (A top site with
  an event handler on each of its 145 pictures loaded in 12 s for that, and does in 4.) The engine
  no longer looks at every element as it starts, for shadow trees in the markup.
- **One layout less in a load.** The page as its scripts leave it waits up to 0.4 s for its
  pictures, with the page as parsed on the screen, and is laid out with them.
- **An event handler attribute's handler runs before listeners added later,** as in Chromium: it
  ran after those added before the first event.
- **Scripts in markup set by `innerHTML`, `outerHTML` or `insertAdjacentHTML` don't run,** as the
  HTML standard says.
- **Less memory for pictures.** A decoded image is held once however often the page shows it, and
  a canvas's pixels aren't copied to be drawn.
- **Large pages take a third of the memory and half the time.** The box properties' cascade kept
  a place for each of its 197 properties for every node, text included (12 KB a node); it keeps
  those declared now. Whether a block's last line is trimmed (`text-box-trim`) was found by going
  through all its siblings for each of them. A page of 20,000 elements took 1.7 GB at its peak
  and takes 0.6 GB.
- **Custom properties are shared.** An element that declares any had a copy of every custom
  property it inherits; it shares what it doesn't change, a pointer and a hash each. One top site's page
  took 1 GB at its peak and takes 0.26 GB, and loads in a third of the time.
- **How light the browser is, measured.** `tools/light.py` loads the top sites, pages with scripts
  and pages made to be heavy, and says which keep within 1 GB of memory, leave the CPU alone,
  load in 5 s and leave the window answering. The script benches (`jsrun/bench/run.py`,
  `wasm/bench.py`) keep a baseline in `tests/bench_baseline.json` and print the ratio to it
  (`--baseline`).
- **Text fields with a percentage height.** A field whose percentage height is of nothing is as
  high as its font's own line, whatever its `line-height`, as in Chromium (jsr.io).
- **Fifteen of the top 100 replaced.** Thirteen sites refuse automated browsers and two addresses
  don't answer, so the next on Moz's list whose page can be had stand in for them;
  `tests/top100_left_out.json` and the report name every site passed over, and why.
- **Snapshots through Chromium.** `tools/top100.py --chromium` asks again for the top sites that
  refuse a script, through an automated Chromium that says what it is.
- **CSS transitions.** The whole of the module, in the window: the longhands, the shorthand and
  `transition-behavior`, delays and easings, lengths, colors, transforms, shadows, grid tracks and
  the discrete properties, `visibility` and `display`; started by `:hover`, the focus or a
  change of class, turned round part way and cancelled. The window is laid out again only while
  one runs, or when a delay ends. A menu that hides after a delay can be reached with the pointer.
- **`pointer-events`.** All its values, for HTML and SVG, in clicks, hovering and the focus: a
  label drawn over a field no longer keeps clicks from it.
- **How far a page scrolls.** The root's `overflow` goes to the viewport as the body's did, and
  `hidden` there keeps the page from being scrolled. A page's height is that of what can be seen:
  what a clip cuts away adds nothing, whatever is between it and the clip.
- **Clips and stacking.** An absolutely positioned box is cut by its containing blocks' clips
  only, not those of the boxes in between.
- **`SameSite` in frames.** A request from a page in a frame is same-site only if every page the
  frame is in is of its site too; a frame's own address likewise. Such a request took `Strict`
  and `Lax` cookies when only the page that made it was same-site.
- **Smaller layout fixes.** `auto` margins of a box too wide for its room are 0; `font: 0 …` has a
  size of 0 and not a weight; a box that `min-height` makes taller keeps its last child's bottom
  margin inside; a float with no width stays beside one that is wider than their block, and none
  goes above an earlier one that reaches out of a short box; one with no width takes no room from
  lines, and blocks nested more than three deep keep clear of floats too. A visible shape in a
  hidden `<svg>` is drawn.
- **Icons' colors.** `currentColor` in what a `<use>` draws is the color where the `<use>` is, so
  icon sprites have the text's color and are no longer black; it is inherited as the word, and the
  `color` attribute of SVG elements counts.
- **The top sites that still failed pass.** shopify.com, files.wordpress.com, slideshare.net and
  uol.com.br. For them and the others: WebP pictures (a new crate, lossy and lossless, with alpha);
  numeric font weights with `bolder` and `lighter`, faces chosen by the spec's order; `@property`'s
  syntaxes checked and its lengths computed, in keyframes too (a 0 is `0px`, which Tailwind's ring
  shadows add in `calc()`); grid items with an `aspect-ratio` stretched or not as the spec says; no
  `letter-spacing` in cursive scripts or before marks; right-to-left labels in menus; a broken
  image's `title`; `padding-inline-start` in the browser's own sheet, so lists follow the CSS
  `direction`.
- **Baselines.** `align-items: baseline` across a grid's rows, and `last baseline` in grids and
  flex containers.
- **Quirks mode.** Percentage heights in boxes of an automatic height, the browser's margins
  dropped at the top of the body and in table cells, tables' own text style. A `srcdoc`
  document never has quirks.
- **Negative `z-index`.** Boxes with one are drawn over their stacking context's own background
  (for the page, the root element's) and under everything else in it, as the spec has it; they were
  drawn over the text.
- **Rows with negative margins beside floats** go below a float that fills the line.
  `<b>` and `<strong>` are `bolder` than what is around them, not always bold.
- **`z-index: auto`** said outright makes no stacking context (it did, as 0). In a block with no
  width, lines stay beside its floats, as in Chromium.
- **List markers.** Strings, inside and outside, and `decimal-leading-zero`; a line may break
  after or in a marker inside its item.
- **Blocks positioned absolutely among text**, without `top`, are on the line they are in if
  nothing is before them there (they were on the next), where it was before floats moved it down.
- **Text drawn by Skia's edges.** Glyphs' curves are cut where Chromium cuts them, so that text
  is within a few levels of its on nearly every pixel.
- **Faster layout.** Custom properties are found by their names' hashes, selectors looked up by
  attribute, the document's tree and its rules' matches found once a styling pass, and groups'
  canvases kept only where they draw. A page with containers is styled again only if that changes a
  rule or a length, its pseudo-elements made again only if their rules say otherwise, and SVG shapes
  are rasterized only where they are seen. The slowest of the top sites, cnn.com and
  files.wordpress.com, are laid out and painted in about half the time.
- **Fixes where features meet.** Multi-column boxes and buttons have their columns' baselines
  and room for the first box's margin; percentages in cloned decorations and in inline boxes in
  columns are of the right width; SVG lengths in font units are zoomed once; an absolutely
  positioned inline box starts beside the floats; hanging `text-indent` no longer widens boxes
  sized by their content; `contain-intrinsic-size` sizes form controls. 26 new test pages.
- **Grid placement, the whole of the spec's section.** Placing grid items is now CSS Grid 1 §8
  from end to end: named lines counted from either end and in spans, their names kept wherever
  they are given; auto-placement sparse and `dense`, adding columns where a row is full;
  absolutely positioned items in their grid areas; the `grid` shorthand's `auto-flow` forms, and
  its resetting of the implicit grid. With it, `align-content` on grids, empty `auto-fit` rows
  collapsing, automatic repetitions that fill a `max-` or `min-` size, stretched items as short
  as their row, and text on both sides of a `display: contents` element of text in one item.
- **`grid-auto-flow: column`; vimeo.com passes.** Grid items without a definite position are
  placed column by column when `grid-auto-flow` says `column`, adding columns instead of rows
  (`dense` came after). vimeo.com goes from 76.0% to 96.9% of boxes.
- **Grid percentages and max-content, replaced cells, hits in tree order.** A grid item's
  percentage height is of its grid area when the rows it spans have fixed sizes, and counts as
  `auto` while other rows are sized, the item then filling its area. At a grid's max-content
  size, items in flexible columns set the size of an `fr` whatever the columns' minimums
  (`minmax(0, 1fr)`). A `width` of `max-content` or `min-content` is both of a box's intrinsic
  widths. An image, control or `<svg>` with `display: table-cell` goes in an anonymous cell, and
  an image shown by its alternative text gives a cell no baseline. `white-space: nowrap` keeps
  `word-break: break-word` from narrowing a word's min-content width. A point over boxes that
  overlap hits the one later in tree order, not the one laid out later. mail.ru passes; apple.com
  goes from 75.7% to 81.1% of boxes, plus.google.com from 76.9% to 81.5%, vimeo.com from 74.4%
  to 76.0%.
- **Animations and icon fonts; nicsell.com and line.me pass.** Endless CSS animations are drawn
  at their first keyframe, and ones that end at their end (`@keyframes`, the `animation`
  properties); the Chromium side of the tests pins endless ones at their start, where they had
  been measured wherever they had got to. The top-100 snapshots force DejaVu Sans on
  `::before`, `::after` and `::marker` too (an icon font's `::before` fell back to Liberation
  Serif, which only Chromium has). An empty element on a line of no height has an empty box
  where the line starts.
- **Closed `<details>` and `:where()` of complex selectors; afternic.com passes.** A closed
  `<details>`' hidden children are laid out, as Chromium lays them out, in a slot of no height
  after the summary (they had no boxes); `:is()` and `:where()` with complex selectors in them
  work after a combinator too (`:root :where(.a .b)`, all over WordPress sites).
  afternic.com goes from 94.1% to 97.7% of boxes, files.wordpress.com from 3.8% to 9.8%.
- **Wikipedia and more top sites lay out as Chromium does.** Fixed: a `white-space: nowrap` span
  let lines break around its images; percentage heights inside stretched flex items, and flex
  containers that grow so; synthesized small capitals making lines taller; `border-collapse`
  spacing on `display: table` boxes; small capitals and `text-transform` of accented and Cyrillic
  letters; table columns no cell starts in; rows growing to a table's `height` or
  `min-height`; percentage `min-height` and `max-height`; percentage `letter-spacing`;
  `display: contents` boxes; letter-spaced words breaking where they overflow; `@supports` of
  logical properties. The German, Spanish and Portuguese Wikipedias now pass, as do
  LinkedIn, VK, Netvibes, Indiatimes and Issuu.
- **WhatsApp, wa.me and Wikimedia pass too.** Fixed: `overflow: clip` made a scroll container
  (so a flex item with it lost its automatic minimum width); a declaration standing where a
  rule belongs in `@media` swallowed the rule after the block; a column flex container stopped
  by `max-height` didn't place its items in the room it has; `flex-basis: min-content`,
  `max-content` and `fit-content`.
- **Multiple columns, and the French Wikipedia passes.** `column-count`, `column-width` and
  `columns` lay a block's content out in balanced columns, and lists that wrap items break across
  them. Fixed: a line could not break at a space that collapsed into the one before it, where
  either side lets it break; a line beside a float counted the space at its end before the
  ends of inline elements, so it went below the float; a block with `align-content` set (not
  `normal`) is a new formatting context. fr.wikipedia goes from 65% to 96.5% of boxes within
  1 px, and abril.com.br to 100%.
- **cloudflare.com to 47.7%.** `text-wrap: balance` balances lines with an absolutely
  positioned child among them; negative `scale` and `scaleX()` mirror (they were taken as
  zero); an absolutely positioned box stretched by `top` and `bottom` gives percentage heights
  inside it something to resolve against; a replaced box's percentage `max-height` counts.
- **myspace.com passes (43.0% to 98.1% of boxes); cloudflare.com from 39.1% to 46.6%.** A
  box that holds its floats lets its margins go under floats beside it, as Chromium does (a
  category bar with `overflow: hidden` was narrowed by its margin and the float both, and its
  items wrapped). A percentage height inside `display: contents` is of the nearest ancestor with
  a box. The `scale` property multiplies `transform`'s scaling (a `transform: translateZ(0)`
  had reset it). Letter and word spacing round to the nearest 1/64 pixel (a negative spacing
  lost 1/64 pixel a letter). SVG shapes' percentages are of the viewport, not of 100. Hit
  testing stacks positioned boxes in tree order, not in the order they were laid out.
- **afternic.com from 44.8% to 93.8% of boxes.** Grid items placed by the line names of the
  track list (`grid-column: icon / end`); `repeat(auto-fit, minmax(0, 1fr))`, whose tracks
  repeated only once; `p:not(:has(+ p))` and `:is(:has(...))`, which made the whole rule invalid;
  and form controls stretched in grid areas and flex lines as Chromium stretches them (a search
  field was 24px wide), with a stretched checkbox drawn to its size.
- **`display: revert`, and replaced flex items sized by a percentage height.** `revert` and
  `revert-layer` of `display` roll back to the browser's value (a WordPress figure was laid out
  inline). An image or SVG flex item with `height: 100%` in a container of definite height
  takes its width from its ratio, and so does the container's own content width.
- **Google Play passes** (61.7% to 99.9% of boxes). Fixed: viewport units were rounded to
  1/64 pixel per `1vw` before being multiplied, so `16.6667vw` came out short and rows of such
  cards drifted; an image shown by its alt text is at least as tall as its floated icon; a
  `height` of `min-content`, `max-content` or `fit-content` was dropped (an earlier `height`
  won), and such a flex or grid item was stretched; a grid sized under a min-content
  constraint counted a clipped item's text, where its minimum contribution is 0.
- **More of Apple, nicsell and nodejs.org as Chromium lays them out.** The children of
  `display: contents` elements in a flex container are its items; an absolutely positioned
  box that shrinks to fit leaves out its `left` or `right` offset from its room; a percentage
  width of a grid item counts as `auto` when its tracks are sized, and a set `min-width` is
  then its least contribution; a column flex container passes what is left after shrinking to
  `justify-content`, and lays its items out again in a height it is given after its content
  (by `top` and `bottom`, or a stretched parent) that is less than they need; `<picture>`
  takes its first matching `<source>`; a broken image without alt text is a box with the
  icon, not a 16-pixel square image (a block one fills the width, an inline one ignores a lone
  `width` or `height`).
- **The top-100 snapshots force DejaVu Sans where pages can't undo it**: the rule now goes
  right after the doctype too, where an unclosed `<style>` of the page's can't swallow it.
- **More of the top sites lay out as Chromium does.** A nested `<svg>` is a viewport with its own
  `viewBox` (Blogger's logo); `scrollbar-gutter: stable` on the root keeps 15 px for the scrollbar
  (x.com, w3.org); `dvh`, `svh`, `lvh` and their kin are viewport units; `env()` gives the
  safe-area insets as 0. x.com goes from 17% to 99% of boxes within 1 px, Blogger from 95% to
  100%.
- **Column flex items grow as the spec says.** A column container's spare height went to its
  growing items on top of their laid-out heights; now they grow from their flex base sizes, with
  `min-height` and `max-height` freezing them (§9.7). Google's sign-in pages (docs, drive,
  accounts, sites) went from 8% to 89% of boxes within 1 px of Chromium's.
- **`tools/top100.py`** saves Moz's top 100 sites and scores each against Chromium: boxes within
  1 px and pixels of the first screen.
- **`tools/top100_actions.py`** does each of those sites' main action in the real window, with the
  pointer and the keys: its search box, menu, link or form (`tests/top100_actions.json`), and
  scrolling to its end and back. The request sent, or what shows, must be what Chromium's is on
  the same snapshot. It runs in a network namespace with only the loopback, so nothing goes out;
  `--teeth` breaks pages to see the checks fail. `tools/top100.py`'s report has a column for it.
- **The math under TLS is proved.** P-256's and P-384's field primes and group orders, and
  2^255 − 19, are proved prime inside the proofs (Pocklington certificates checked by
  computation, over Fermat's little theorem and Pocklington's criterion proved from scratch,
  with no axiom), so the inverses the ECDSA and X25519 specs use are proved to be inverses.
  The ClientHello is proved byte for byte against a spec of what it offers, and the handshake
  keys for the server's flight against RFC 8446's key schedule.
- **TLS from the server's bytes on is proved.** `tls::stream` frames the records, runs the
  handshake and opens each record, as a total machine over bytes; `Open::read` is proved to pass
  on only what the next record of the server's opened to under the handshake's keys. `net::https`
  is now only a loop that moves bytes between the socket and it.
- **Scripts are kept in their box, and the proofs say so.** CSP's `allows` is proved against a
  spec written from CSP §6.6–6.8 (fallbacks, and scheme, `'self'`, host, port and path
  matching), and a new `csp::gate`, through which `net` sends every hop of a script's request, is
  proved to let a hop out only where every policy allows it, a `same-origin` request only to the
  page's origin, and cookies only where the credentials mode allows them. `jsdom::call` is
  proved not to change whose cookies `document.cookie` is, and a page is proved to get only its
  own origin's `localStorage`. `tests/run_box_checks.py` checks that the crates a script's reach
  goes through stay total and that no native JavaScript engine is built.
- **Fixed: a script's request was checked at its first URL only.** A fetch that a page's
  policy allowed could be redirected to a URL it didn't, a `same-origin` mode request could be
  redirected to another origin, and a request with the `same-origin` credentials mode took its
  cookies to the origin it was redirected to. Each hop is now checked.
- **Devanagari is shaped.** A new crate, `shaping`, applies a font's own `GSUB` to
  Devanagari as OpenType's Indic model has it (syllables, the reph, half and below-base forms,
  conjuncts, the pre-base matra moved before its cluster), proved total whatever the font's
  bytes, and gives the same glyphs as HarfBuzz on every word and random sequence tried in
  FreeSerif and FreeSans. Pages, find and selection use it (canvas text doesn't yet); Devanagari marks also
  take their `abvm` and `blwm` positions.
- **`:hover`, `:active`, `:focus` and `:checked`.** Style sheets' user-action classes match in
  the window: `:hover` on the element under the pointer and its ancestors, `:active` while the
  button is held, `:focus`, `:focus-within` and `:focus-visible` (after Tab, or on a field that
  takes text), and `:checked` as the user toggles a checkbox, radio button or option. A pointer
  move lays the page out again only when the element under it changes, and only on a page
  whose sheets name `:hover` or `:active`. Scripts' `matches(':checked')` now follows the
  `checked` and `selected` attributes.
- **Frames in frames.** A frame's own frames are drawn in it, three levels below the page:
  fetched a level at a time under each frame document's own policy, shown only if every
  document above them may frame them (`frame-ancestors` for each ancestor, and
  `X-Frame-Options: SAMEORIGIN` only when all are same-origin), with one limit of 16 frames
  and the same image and font budgets for all of them. A click in a frame inside a frame
  follows its links (into that frame, `_parent` into the frame it is in, others the window),
  loading under the outer frame's own `frame-src` and checked against every document above;
  frames inside frames don't scroll with the wheel yet.
- **Frames scroll.** The wheel over a frame scrolls its document, and once the frame can't go
  further that way (or its document fits), the page. Where the frame is drawn from is kept
  within its document (proved), and a click in a scrolled frame lands on what is shown there.
  Only the frame is drawn again on each step. Its offset stays when the page is laid out
  again and goes when the frame goes to another document.
- **Links in frames work.** A click in a frame follows the link under it in the frame's own
  document, resolved against the frame's URL: with no target, `_self` or the frame's own
  name it replaces the frame's document (checked again against the page's `frame-src` and
  the document's `frame-ancestors` or `X-Frame-Options`); `_top`, `_parent`, `_blank` or
  another name send the window (a `<base target>` counts when the link has none). Ctrl-click
  and middle-click open a frame's link in a tab. A frame's navigation adds no history entry,
  and the page's scripts don't hear clicks in frames.
- **Frames draw their style sheets, images and fonts.** A frame from its `src` now has its
  linked style sheets, its images, its background images and its web fonts (at most 16 for
  all the frames), fetched as the frame document's own `Content-Security-Policy`
  allows (and the page's policy put back after). The frames' images share one store, so
  together they're bounded as a page's are: 32 images and 256 MiB of pixels.
- **Scripts copy memory natively.** QuickJS is built with bulk memory, so its memcpy and
  memset are single `memory.copy` and `memory.fill` instructions, and the interpreter does
  those as one slice copy or fill (proved in bounds). Benchmarks that build objects and
  strings run 5–15% faster.
- **Frames show their documents.** An `<iframe>` draws its `srcdoc`, or the document its `src`
  gives over http or https, laid out at the frame's size, transparent where it draws nothing
  (99.8% of pixels as Chromium on `tests/boxes/frames.html`). A frame's `src` follows the
  page's `frame-src`, and the document is shown only if its `frame-ancestors`, else its
  `X-Frame-Options`, allows the page. Frames are pictures for now: their own scripts and
  frames aren't loaded. A frame's document is fetched
  after its page is shown, with the page's pictures, so a slow one doesn't hold the page back. With
  scripts on, a same-origin frame's document is still asked for twice: by the page's scripts
  (for `contentDocument`) and to be drawn.
- **Inset, outset, groove and ridge borders shade as Chromium's.** Without a color they're
  drawn from #eeeeee (but a table's and a cell's), very dark colors are lightened first and
  near-white ones aren't lightened.
- **A page's pictures are bounded.** At most 32 images (proved) and 256 MiB of pixels
  together; past that an image shows as one that didn't load. The window had been adding
  pictures without the loader's check.
- **A document's size is capped, and proved.** No document holds more than 4,194,304 nodes,
  whether the parser, a script, cloning or `innerHTML` makes them; past that the parser leaves
  the rest of the page out. Before, only nodes a script made one at a time were capped.
- **Content Security Policy for `style` and event handler attributes.** A page whose policy
  doesn't allow inline styles (`style-src-attr`, else `style-src`, else `default-src`) no
  longer has its `style` attributes applied, from markup or `setAttribute`; a script's changes
  through `element.style` still apply, as in Chromium. Event handler attributes follow
  `script-src-attr`. A request's `SameSite` flags are now worked out, and proved, in the
  `cookie` crate rather than by `net`.
- **Underlines skip descenders.** `text-decoration-skip-ink` (`auto` by default, as in
  browsers): underlines and overlines leave a gap where a glyph crosses them, worked out from
  the glyph outlines as Chromium's Skia does (`skip-ink.html`, 99.9% of pixels; every gap but
  an antialiased line-end pixel). The ten other pages with underlines all came closer to
  Chromium. A double underline's second line moved a pixel down, to where Blink puts it.
- **Color emoji.** Emoji the text faces lack are drawn in color from Noto Color Emoji, where
  it is installed (the Docker image and installers include it): the `font` crate reads its
  PNG glyphs (`CBLC`/`CBDT`), `raster` draws them scaled to the text, and an emoji by default
  goes to the emoji font before other fallbacks, as in Chromium (`emoji.html`, 99.7% of
  pixels). They used to be black outlines from FreeSerif or Unifont, or boxes.
- **Emoji sequences.** Skin tones, flags, subdivision flags and sequences joined by U+200D
  (families, professions, the rainbow flag) are one emoji, joined by the emoji font's `ccmp`
  ligatures (`font::gsub`, all 3,993 of its sequences as HarfBuzz joins them); a character
  followed by U+FE0F is drawn in the emoji font, as Chromium does (`emoji-sequences.html`,
  every box within 1 px, 99.7% of pixels). (JSR's tiles, said
  then to have reached 100% from its emoji, only moved with its logo's animation: Chromium's
  screenshot had caught the squares settled. Its baseline is back at 98.3%.)
- **Up to eight gradient layers** in one background, where only the two topmost were drawn
  (`gradient-layers.html`, 99.8% of pixels; patterns built of stacked gradients now look right).
- **`background-clip: text`** shows the background through the glyphs, as browsers do:
  gradient headings now look like Chromium's (`background-clip-text.html`, 100.0% of pixels).
  Before, such text was drawn in one color taken from the middle of the gradient, and text
  with `color` set was drawn over nothing.
- **SVG `<textPath>`**: text set along a path, each glyph turned to the path's direction,
  from its `startOffset`; glyphs past the path's end aren't drawn (the text used to be
  dropped). `svg-text-path.html`: every box within 1 px, 100.0% of pixels.
- **SVG `textLength`**: text spread or squeezed to the length given (`lengthAdjust="spacing"`),
  or its glyphs stretched (`spacingAndGlyphs`), as Chromium fits it. `svg-text-length.html`:
  every box within 1 px, 100.0% of pixels.
- **SVG text placed character by character**: lists of `x`, `y`, `dx`, `dy` and `rotate` on
  `<text>` and `<tspan>`, as SVG 2 lays them out (only the first `x` and `y` were read, and
  `rotate` was ignored). `svg-text-positions.html`: every box within 1 px, 100.0% of pixels.
- **Dashed and dotted borders on rounded boxes**: drawn as dashes that run round the corners,
  as Chromium draws them (they were drawn solid). Dashed and dotted outlines around rounded
  corners follow them too (they were square), and so do rounded borders whose sides differ
  in style, width or color (`dashed-rounded-mixed.html`, 99.9%); `outline-dashed-rounded.html`, 99.9% of pixels. `dashed-rounded.html`: every box within 1 px,
  99.7% of pixels.
- **`text-overflow` with a string, and on right-to-left lines**: `text-overflow: " [more]"`
  marks the cut with the string, and a line keeps at least its first character. A
  right-to-left line too long for its box now starts at the right and overflows past the left,
  as Chromium lays it out (it used to start at the left), and its ellipsis is at the left,
  with marks like `<<` mirrored. `text-overflow-string.html`: every box within 1 px, 100% of
  pixels.
- **Faster everything, JavaScript most**: every binary is built with Rattle's O3 preset,
  whose backend theorem is the default preset's, so nothing proved changes. The WebAssembly
  interpreter, with its i32 operations inlined and whole-word memory access, takes 1.8 ns per
  instruction, not 3.4: QuickJS runs 1.6–1.9× faster (JSON round trip 2.6 s → 1.66 s,
  `fib(25)` 0.90 s → 0.47 s), the page tests 1.6× (10.6 s → 6.6 s), and
  and the full test suites take 16 minutes, not 17–20.
- **SVG text**: `<text>` and `<tspan>` are drawn, as glyph outlines filled and stroked like
  any shape, with `text-anchor`, `x`/`y`/`dx`/`dy`, per-`<tspan>` fonts and paint, white space
  collapsed, under any transform or `viewBox`; they used to draw nothing. Their boxes and hit
  areas are Chromium's: glyph cells and ink. `svg-text.html`: every box within 1 px, 100.0%
  of pixels. The page's CSS reaches it too (`text-anchor`, `letter-spacing`, `word-spacing`,
  `font-size`), as in the WHATWG standard's figure, whose box score rose from 99.6% to 99.9%
  (`svg-text-css.html`).
- **Rounded overflow clips**: a box with `border-radius` and `overflow: hidden` (or any
  clipping `overflow`) now cuts its content at its rounded corners, as cards with images do on
  many sites; before, the content showed in the corners. Boxes with rounded corners are hit
  only inside them. `overflow-rounded.html`: every box within 1 px, 100.0% of pixels. Form
  controls with `border-radius` drop the native square line and show their rounded border
  (`controls-rounded.html`). Text areas are as wide as Chromium's in proportional fonts too:
  sized from the font's average character width, not its "0" (`textarea-cols.html`). Solid
  outlines follow rounded corners, as focus rings on rounded buttons do in Chromium
  (`outline-rounded.html`). `double` outlines are two stripes, not one solid band
  (`outline-double.html`).
- **SVG patterns**: a fill naming a `<pattern>` draws its content tiled over the shape and
  clipped to it, with `patternUnits`, `patternContentUnits`, `viewBox`, `patternTransform` and
  `href`; it used to draw nothing. `svg-patterns.html`: every box within 1 px, 100.0% of
  Chromium's pixels.
- **SVG `<image>`**: pictures in SVG are fetched like `<img>` pictures and drawn in their box
  by `preserveAspectRatio` (alignments, `meet`, `slice`, `none`), and hit anywhere in it.
  `svg-image.html`: every box within 1 px, 100.0% of Chromium's pixels; a new GUI case loads
  one over HTTP.
- **Fix**: `xlink:href` on `<use>` and on gradients did nothing in HTML pages, whose parser
  names the attribute `xlink href`; only SVG files worked.
- **SVG focal radius**: a radial gradient's `fr` starts it on a circle about the focal point,
  drawn as a cone between two circles (`raster::shade` solves the general two-circle case,
  leaving unpainted what no circle reaches); with `reflect` and `repeat` the inside of the
  focal circle is spread too. `svg-focal-radius.html`: every box within 1 px, 100.0% of
  Chromium's pixels.
- **SVG stroke lengths**: `stroke-width`, `stroke-dasharray` and `stroke-dashoffset` take
  percentages (of the viewport's normalized diagonal), `em` and absolute units; a percentage
  width used to be read as user units, and a list with units was solid. Dashes of no length
  are drawn as dots with round or square caps, one at the start of a line included (one
  landing exactly on the end is left out, as Chromium does).
  `svg-dash-lengths.html`: every box within 1 px, 100.0% of Chromium's pixels.
- **SVG rules from the page's CSS**: `fill-rule` and `clip-rule` in the page's style sheets
  now reach SVG elements. `svg-page-rules.html`: 100.0% of Chromium's pixels.
- **SVG `url()` paints from the page's CSS**: `fill: url(#id)`, `stroke: url(#id)` and
  `clip-path: url(#id)` in the page's style sheets now reach SVG elements, where they used to
  draw nothing; the window no longer fetches such a `#id` as a background image.
  `svg-page-urls.html`: every box within 1 px, 100.0% of Chromium's pixels.
- **SVG clipping paths**: `clip-path="url(#id)"` on SVG shapes, groups and `use` elements
  draws them only inside the `<clipPath>`, with `clip-rule`, `clipPathUnits`, the clip's
  `transform` and nested clips; hit testing follows the clip. `svg-clip.html`: every box
  within 1 px, 100.0% of Chromium's pixels.
- **SVG focal points**: a `<radialGradient>`'s `fx` and `fy` now move where the gradient
  starts. `svg-focal.html`: every box within 1 px, 100.0% of Chromium's pixels.
- **SVG gradients**: a fill or stroke of `url(#id)` naming a `<linearGradient>` or
  `<radialGradient>` is drawn with it, where it used to draw nothing: box or user-space units,
  `gradientTransform`, `spreadMethod`, `href` links, stop opacities and the fallback color
  after a `url()` that names nothing. The page's CSS `stop-color` is read too.
  `svg-gradients.html`: every box within 1 px, 100.0% of Chromium's pixels.
- **SVG dashes**: `stroke-dasharray` and `stroke-dashoffset` cut strokes into dashes, each
  with the stroke's caps and joins, scaled with the shape (progress rings drawn with a dash
  now show as arcs). `svg-dashes.html`: every box within 1 px, 100.0% of Chromium's pixels.
- **SVG stroke joins and caps**: strokes now have miter joins (the initial value, beveled
  past `stroke-miterlimit`), `bevel` and `round` joins, and `butt`, `round` and `square`
  caps, where every join used to be round and caps could only be butt or round.
  `svg-joins.html`: every box within 1 px, 100.0% of Chromium's pixels.
- **SVG `fill-rule: evenodd`**: shapes whose `fill-rule` is `evenodd` (as an attribute or in
  an SVG `<style>`, inherited) are filled by the even-odd rule, so the holes in icons drawn
  that way show, and hit testing goes by the same rule. `svg-fill-rule.html`: every box within
  1 px, 100.0% of Chromium's pixels.
- **Anonymous cells in rows and row groups**: what a table row holds that isn't a cell, and
  what a row group holds that isn't a row, was dropped; it now goes in anonymous cells and
  rows, as CSS 2.1 §17.2.1 says. `anonymous-cells.html`: every box within 1 px, 100.0% of
  Chromium's pixels.
- **`display: inline-table`**: an inline table now sits on its line as an inline-block
  does, on its first row's baseline, and the inspector shows it as `inline-table`. A table's
  baseline with no cell on its row's baseline is the bottom of the lowest cell's content box,
  and a `width` on a `display: table` that isn't `<table>` is its content box's, as in
  Chromium (only `<table>` has `box-sizing: border-box`). `inline-table.html`: every box
  within 1 px, 100.0% of Chromium's pixels.
- **Matching bidi control characters**: a PDI now also ends the embeddings and overrides
  opened inside its isolate, a stray PDI is ignored, a PDF no longer ends an isolate, and
  overrides opened inside an isolate (or a `<bdo>`) apply to its text but not to the isolates
  inside them, as UAX #9 matches them. `bidi-pdi.html`: every box within 1 px, 100.0% of
  Chromium's pixels.
- **`text-indent: hanging` and `each-line`**: `hanging` indents every line but the first,
  `each-line` the lines after a `<br>` too, in either order and inherited. `text-indent-
  keywords.html`: every box within 1 px, 100.0% of Chromium's pixels.
- **`hyphens: none`**: no line breaks at soft hyphens, inherited, also where the soft
  hyphen ends one element's text. `hyphens: auto` is still taken as `manual` (Chromium
  hyphenates English words by its dictionary). `hyphens.html`: every box within 1 px, 100.0%
  of Chromium's pixels.
- **`text-align-last`**: the last line of a block, and lines ended by a `<br>`, aligned
  with `start`, `end`, `left`, `right`, `center` or `justify`, in right-to-left blocks too;
  inherited, and shown by the inspector. `text-align-last.html`: every box within 1 px, 100.0%
  of Chromium's pixels.
- **Margins around empty blocks**: an empty block with `clear` after floats that end above
  it now ends the collapsing of the margins before it, as Chromium does (the text after it was
  up to 6 px too high); a block with `height: 0` lets margins collapse through it, and an empty
  block holding empty ones sits below their margins too (CSS 2.1 §8.3.1). `clear-empty.html`
  and `empty-through.html`: every box within 1 px, 100.0% of Chromium's pixels.
- **WOFF2 web fonts**: `@font-face` fonts in WOFF2, the format nearly every site serves, are
  read: `font::woff2` decompresses the tables and rebuilds the transformed `glyf`, `loca` and
  `hmtx`. `webfonts-woff2.html` has every box within 1 px of Chromium's and 100% of its pixels
  as Chromium paints them; WOFF2 copies of 40 installed fonts give the same metrics and glyph
  bitmaps as the originals.
- **Soft hyphens**: `&shy;` is hidden, and lines break there with a hyphen shown, only where
  the hyphen fits; min-content widths include it. Before, every soft hyphen was drawn as a
  hyphen and no line broke there. `soft-hyphens.html`: every box within 1 px, 100.0% of
  Chromium's pixels.
- **`text-align: justify`**: lines spread to both edges, all but the last and those ended by a
  `<br>`; the inspector shows `justify`. `justify.html`: every box within 1 px, 100.0% of
  Chromium's pixels.
- **`text-indent`**: lengths, percentages and `calc()`, negative for hanging indents,
  inherited, at the right in right-to-left blocks. `text-indent.html`: every box within 1 px,
  100.0% of Chromium's pixels.
- **Text over floats**: the inline content of the boxes in flow is drawn after the floats
  (CSS 2.1 §E.2), so text a float covers is on top, and floats are clipped by the
  `overflow` boxes around them. Inline-blocks and inline images are drawn whole with the
  line content, over floats too. `float-over-text.html`: 99.9% of pixels; four goldens
  updated (`tailwind` 99.9% → 100.0% of Chromium's pixels).
- **Direction-control characters**: LRI, RLI, FSI and PDI isolate, LRO, RLO and PDF
  override, LRE and RLE embed (taken as isolates), and none is drawn or measured.
  `bidi-controls.html`: every box within 1 px, 100.0% of pixels.
- **`unicode-bidi`**: the CSS property is computed (not inherited), and the HTML style
  sheet's rules for `[dir]`, `<bdi>`, `<output>` and `<bdo>` set it; text is set apart and
  overridden by it, so CSS alone can isolate or override (`embed` and `bidi-override` are
  taken as their isolating forms). `unicode-bidi.html`: every box within 1 px, 100.0% of
  pixels.
- **`<bdo>`**: `<bdo dir>` overrides the bidi algorithm, as Chromium draws it: Latin text
  reversed under `rtl`, Hebrew and Arabic kept in logical order under `ltr` (Arabic joined as
  HarfBuzz joins it in that direction). `bdo.html`: every box within 1 px, 100.0% of pixels.
- **Marks on ligatures**: `GPOS` mark-to-ligature (type 5) is read, each mark on its own
  component's anchor. Lam with alef now makes its ligature past the lam's marks (لَا), and
  Arabic marks are put in canonical order (shadda first, as HarfBuzz orders them).
  `arabic-marks.html` matches Chromium on 100.0% of pixels; a new font test checks every
  attachment offset against fontTools.
- **`Content-Encoding: br`**: requests say `Accept-Encoding: gzip, deflate, br`, and Brotli
  bodies are decoded (also under gzip, and chunked).
- **Brotli**: a new crate, `brotli`, decodes RFC 7932 streams, for WOFF2 and `br`. It is total (no
  crash, overflow or endless loop on any input) and tested against the reference decoder on
  1,067 streams and 2,000 fuzzed ones; what it decodes isn't proved.
- **Mark attachment**: Arabic harakat, Hebrew points and other combining marks sit on
  their letter's `GPOS` anchors (`mark`), and a mark stacked on another on its anchors
  (`mkmk`), as HarfBuzz places them. The pointed words on `arabic.html`, `bidi.html` and
  `fallback.html` are closer to Chromium's: 420, 190 and 1,792 pixels differ, from 460, 236
  and 1,810.
- **Floats over the flow**: a float is drawn after the blocks in flow around it, so a
  later block's background no longer covers it, and a float's own floats are drawn with it
  (`float-paint.html`, 100% of pixels as Chromium paints them).
- **Right-to-left paragraphs**: `direction: rtl` and `dir="rtl"` make a block's lines
  right to left: Latin runs and digits in their place among Hebrew and Arabic, `text-align:
  start` on the right, bracket pairs resolved and mirrored, over-constrained blocks on the
  right, lists padded and marked on the right, and `:dir()` in selectors. `rtl.html` has every
  box within 1 px of Chromium's. Flex rows and columns' cross axes, table columns and grid
  columns run right to left too (`rtl-flex-table.html`, every box within 1 px). Logical
  properties follow an element's direction: `margin-inline-start`, `padding-inline`,
  `inset-inline-end`, `border-inline-start`, `float: inline-start` and the rest go on the
  right in a right-to-left element, in cascade order with the physical ones
  (`rtl-logical.html`, every box within 1 px).

- **Bidi**: Hebrew and Arabic text on a left-to-right line is in visual order, as UAX #9 puts
  it: runs of right-to-left words reversed, digits kept left to right among them, punctuation
  taking the direction around it, inline elements moved with their words, and `dir` and
  `<bdi>` isolating their text. Hebrew words are
  drawn right to left too. `bidi.html` has every box within 1 px of Chromium's. Not yet:
  explicit embeddings.

- **GPOS kerning**: a font without a `kern` table is kerned by its `GPOS` pair adjustments
  (PairPos formats 1 and 2), as many web fonts and Inter, Carlito, Caladea and Loma need. On
  about 11,800 pairs a font, every adjustment equals HarfBuzz's; `webfonts.html`, with a line
  in Inter, has every box within 1 px of Chromium's.

- **Web fonts**: `@font-face` fonts in TrueType, OpenType and WOFF 1.0 draw a page's text in
  `gui`, picked by the first two names of `font-family` that the page has `@font-face` rules for
  (before any generic family), by style (an italic face draws italic
  text, unslanted) and by weight. A font from another
  origin is used only if CORS allows it, and `font-src` is obeyed. `font::woff` unwraps WOFF
  with the verified zlib decoder and is proved total; a linked sheet's `url()`s now resolve
  against the sheet. `webfonts.html` has every box within 1 px of Chromium's, the font tests
  check every font again as WOFF, and a GUI case covers loading, CORS refusal and a sheet's
  relative URL. WOFF2 isn't read yet.

- **A window of its own on Linux**: `gui --x11` (or `--display :N`) shows the browser in an X
  window instead of serving VNC: drawn with only what changed sent, typing, clicks, the wheel,
  resizing, the window manager's close, the clipboard (Ctrl+C, Ctrl+V) and a hand over links (or
  what CSS `cursor` says),
  with the Xauthority cookie. The `x11` crate speaks the
  protocol and is proved total. `tests/run_x11_tests.py` runs it on Xvfb (12 cases).

- **Scaled text**: the text in a scaled box (`transform: scale()`, the `scale` property, and
  scalings inside scalings) is drawn at the scale, and inline elements' boxes on its lines are
  scaled with it. The hand page `scale-text.html` is 100.0% of Chromium's pixels, every box
  within 1 px.

- **Rotation**: `transform: rotate()` (and `rotateZ()`, among other functions) and the `rotate`
  property turn a box and what is in it about its `transform-origin`, drawn as a group after
  layout (`visual::turn`, `raster::turn`, both proved total). The hand page `rotate.html` is
  99.7% of Chromium's pixels, and every box's reported rectangle (the turned bounds) is within
  1 px of Chromium's. Clicks land on what is drawn: the point is turned back into each box's frame
  (97.8% of `rotate.html`'s points agree with Chromium's hit test, from 90.7%). Turned edges
  aren't anti-aliased yet.

- **Input kept across a page's scripts**: what is typed and checked on a page shown before its
  scripts ran is kept when they have: it shows as typed, the scripts hear of it as edits and
  clicks once the load is done, and the field keeps the keyboard (`case_typed_before_scripts`).

- **Typing without laying the page out again**: text typed into a field (and, on a page with
  scripts, a box they report checked) is drawn on the layout the page has, since those
  controls' sizes don't depend on their values
  (`jsdom` tells such changes, `CONTROL`, apart from the rest with a new `moved` flag). Text
  out of sight isn't drawn at all. On a page of 5,000 paragraphs a key takes 0.37 s, not 0.82 s
  (`case_typing`, which counts layouts with the new `HOGNOSE_TRACE_LAYOUT`).

- **Pages shown before their scripts run**: the window shows a page as parsed, with its style
  sheets, while its scripts come and run, then the page as they leave it, at the same scroll
  (`case_before_scripts`). Wikipedia's HTML5 article, served on loopback, first shows after
  1.4–2.2 s, not 11–14 s.

- **Small images in the window**: an image whose `width` or `height` is under 24 px is no longer
  left to its alt text in the window, only in the text browser; the window leaves out only
  images under 2 px (`loader::SEEN_PIXELS`). Wikipedia's tagline, 140 × 11, now shows
  (`case_thin`).

- **Faster pages**: selectors that need a class, id or type no element has are skipped, and a
  compound is tried only on the elements with the names it needs. The big-number code allocates
  each number once instead of growing it. Wikipedia's HTML5 article, served on loopback, is
  ready in 12–14 s, not 16 s; a TLS connection to Wikipedia (three P-384 signatures and a P-256
  one) takes about 2 s of computing, not 3.8 s.

- **Proxies**: `https_proxy`, `http_proxy` and `no_proxy` are followed, with a `CONNECT`
  tunnel through which TLS still runs end to end (7 new cases in `run_net_tests.py`). Through
  this setup's own proxy, Wikipedia's HTML5 article loads in full.

- **Pages drawn before their pictures**: the window shows a page once its HTML and style sheets
  are in, then adds its pictures when they come (`case_ahead`, with and without scripts).

- **Several resources at once**: a page's images and linked style sheets are fetched six at a
  time (`net::send_all`), with the cache and cookies kept in order. A scripted page's images are
  no longer fetched twice. A saved sfpublicworks.org, served with 100 ms per response, loads its
  resources in 0.78 s, not 9.5 s. GUI test `case_parallel`.

- **Resizing** the window from the viewer: the RFB ExtendedDesktopSize extension (SetDesktopSize
  in, the new size out), in the vnc crate and the window, with the protocol fuzz sending it. The Windows app's window
  is now resizable and asks for its size; its client test checks the resize against `gui`.

- **Downloads** in the window: files the window can't show, and `attachment` responses, are
  saved in `--downloads DIR` under a safe name, with a page saying where.

- **Bookmarks** in the window: Ctrl+D, a star for a bookmarked page, Ctrl+Shift+O (or
  `about:bookmarks`) for the list, kept in `--bookmarks FILE`.

- **Tabs** in the window: Ctrl+T, Ctrl+W, Ctrl+Tab, Ctrl+1 to 9, a strip of tabs under the
  bar, and links opened in a tab behind with a middle click or Ctrl+click.

- **Selecting and copying text** in the window: drag to select, to the character, Ctrl+A for the
  page, Ctrl+C to the viewer's clipboard. Selections agree with Chromium's
  (`tests/run_find_tests.py`, 6/6).

- **Zoom** in the window: Ctrl+plus, Ctrl+minus and Ctrl+0, from 25% to 300%. The page is laid
  out narrower and drawn larger, as browsers zoom, and clicks follow.

- **Find in page** in the window: Ctrl+F, type, Enter and Shift+Enter between the matches, which
  are lit and scrolled into view. Matches and their boxes agree with Chromium's on every test
  page (`tests/run_find_tests.py`, 10/10).

- **Web workers.** `new Worker(url)` runs a script in a realm of its own (its own built-ins and
  global scope, no `document`), with messages copied each way, ports transferred, timers,
  `importScripts` (blob: and data: URLs), errors reported to the worker and then to the page,
  and `terminate()`. Workers share the page's event loop rather than a thread. `URL.createObjectURL`
  now gives real blob URLs, which workers and `fetch` read. WPT `workers` (with
  `broadcastchannel`): 23 of 396 subtests before, 150 of 414 now.

- **`XMLHttpRequest` follows the standard**: its states, `open()` and header checks,
  `overrideMimeType()`, the response types (`arraybuffer`, `blob`, `json`, `document`) with the
  body kept byte for byte, text decoded by the response's charset, progress events on `upload`,
  `timeout`, and `abort()`. WPT `xhr`: 57 of 475 subtests before, 92 of 474 now.

- **`BroadcastChannel`** between the channels of a page. WPT `webmessaging/broadcastchannel`:
  0 of 56 before, 22 of 58 now (the rest need workers or frames).

- **Shadow DOM** for scripts: `attachShadow`, `ShadowRoot`, slots and their assignment (named
  and manual), `slotchange`, events retargeted across shadow boundaries with `composedPath()`,
  declarative shadow roots and `clonable`. WPT `shadow-dom`: 298 of 775 subtests before, 642 of
  793 now.

- **Shadow trees are drawn.** The browser lays out the composed tree: each host with its shadow
  tree, and each slot with its assigned nodes or its fallback. Shadow trees' style sheets
  are scoped (`:host`, `:host()`, `::slotted()`), and the page's own rules don't reach inside
  them.

- **`text-decoration` in the window.** Lines are drawn in the color of the element that sets
  them (not each word's own), across the spaces between words, and not into inline blocks,
  floats or positioned boxes; overlines, the `double`, `dotted`, `dashed` and `wavy` styles,
  `text-decoration-color` and `-thickness` and `text-underline-offset` are drawn, sized as
  Chromium sizes them. The hand page matches 99.8% of Chromium's pixels; JSR's snapshot went
  from 98.3% to 100% of tiles, PyPI's and Tuck's to 100%.

- **Style sheets scripts add later apply.** A `<style>` or `<link>` a script adds or changes
  after the page is first laid out (CSS-in-JS libraries do this), and a shadow tree's sheet, are
  read when the page is laid out again. They were read only once, at load. Linked sheets are
  fetched once per page.

- **Fixed:** in the text browser, text directly inside an element with `display: table` (one that
  is not a `<table>`) was not shown.

- **Messaging.** `window.postMessage` delivers a `message` event (it used to do nothing), and
  `MessageChannel` and `MessagePort` are new, with ports transferred along with a message.
  `structuredClone` takes a transfer list. WPT `webmessaging`: 10 of 36 subtests before, 32 of
  37 now.

- **FileReader** is new: text, data URLs, `ArrayBuffer`s and binary strings, with its events in
  order, and the encoding found from a byte order mark, the argument or the blob's type. WPT
  `FileAPI`: 271 of 415 before, 359 now.

- **TextDecoder** uses the browser's decoders (`web::encoding`): every label of the Encoding
  Standard, the single-byte encodings, UTF-16 and x-user-defined, with `fatal`, `ignoreBOM` and
  streaming. It used to know only UTF-8 and kept byte order marks. WPT `encoding`: 304 of 4,898
  before, 4,086 of 4,562 now.

- **Microtasks after each listener.** A listener the browser calls is followed by the promise
  jobs it queued, before the next listener, as in other browsers.

- **Fixed:** a UTF-16 document or text ending in a lead surrogate and an odd byte decoded as two
  U+FFFD rather than one.

- **Frames run their scripts.** A same-origin frame's scripts, inline and fetched, run before its
  `load`, with the frame's window as their global scope. Their top-level declarations are live on
  `contentWindow`, and their errors go to the frame's own `onerror`. The frame still shares the
  page's built-ins rather than having a realm of its own. WPT `cloneContents`, `extractContents` and `deleteContents`
  in `dom/ranges` now pass completely, and `dom/ranges` is at 3,997 of the 4,060 subtests that report.

- **Ranges.** `Range` is now the standard's live range, where it used to be a stub. Its boundary
  points follow every change to the tree and to text (`insertData`, `splitText`, insertion,
  removal, `normalize`). `extractContents`, `cloneContents`, `deleteContents`, `insertNode`,
  `surroundContents`, `compareBoundaryPoints`, `comparePoint`, `isPointInRange`,
  `intersectsNode` and `toString` all work as the standard says. `StaticRange` and
  `AbstractRange` are new. `normalize()` queues its records in the newer standard's order, and
  `createElementNS(HTML, 'x:span')` makes an `HTMLSpanElement`.

- **Selection.** `getSelection()` gives the document's selection (it used to be `null`). It holds
  one live range with a direction, and has `setBaseAndExtent`, `extend`, `collapse`,
  `selectAllChildren`, `containsNode`, `deleteFromDocument` and the rest. A range can now start or
  end in an `Attr`. WPT `dom/ranges` goes from nearly nothing to 3,504 of 8,239 subtests.

- **Mutation observers.** A node removed from an observed subtree stays observed until the
  observer is next notified (transient registered observers), `replaceChild` and `outerHTML`
  queue the records the standard says, in its order.

- **Attributes and namespaces.** `setAttributeNode` binds the given `Attr` and returns the one
  it replaced (or throws `InUseAttributeError`), `element.attributes` has its indices and names
  as own properties, `lookupNamespaceURI` follows the standard's "locate a namespace",
  `classList.remove` no longer adds an empty `class`, and `createElement('a:b')` in an XML
  document keeps `a:b` as its local name.

- **`:enabled` and `:disabled`** match, for scripts' selectors and for style sheets, by HTML's
  rules (fieldsets and their first legend included). `:link` no longer matches `<link>`. WPT
  `dom/nodes` 97.2%.

- **Processing instructions in HTML.** The parser keeps `<?target data>` as a processing
  instruction, as the standard now says, rather than a bogus comment, and `innerHTML` writes it
  back. Scripts can read and change its pseudo-attributes (`getAttribute`, `setAttribute`,
  `toggleAttribute`...). WPT `dom/nodes` goes from 90.8% to 96.8% (841 more subtests).

- **Canvas files.** `toDataURL` and `toBlob` give a PNG of the canvas, which used to be
  `data:,` and `null`. Pillow and our own decoder read it back exactly. `jspage` now serves
  `data:` images.

- **Canvas fill rules.** `fill('evenodd')`, `clip('evenodd')` and `isPointInPath(..., 'evenodd')`.

- **Canvas shadows.** `shadowColor`, `shadowBlur` and `shadowOffsetX`/`Y` work for every
  drawing. The blur is three box blurs near a Gaussian. Five shadow drawings each match
  Chromium. The canvas comparison now compares premultiplied channels.

- **Canvas compositing.** `globalCompositeOperation` supports the Porter-Duff operators and
  all the blend modes (separable and not). Each of the 24 new ones matches Chromium on at least 99% of pixels.

- **Canvas strokes.** Miter and bevel joins (with `miterLimit`) are now drawn as such instead of
  round. `setLineDash` and `lineDashOffset` work. Six stroke drawings each match Chromium.

- **Canvas clipping.** `clip()` (of the path or a `Path2D`) limits every later drawing. Clips
  intersect, and `restore` brings back the one saved. Four clip drawings each match Chromium on
  at least 99% of pixel values.

- **Images for scripts, `drawImage` and patterns.** `new Image()` and `<img>` now load, with
  `naturalWidth`, `complete`, `decode()` and `load` and `error` events. `drawImage` draws
  images and canvases at any transform, smoothed or not. `createPattern` fills with each kind of
  repetition. Another origin's image taints the canvas, so `getImageData` and `toDataURL` throw a
  `SecurityError`, and the host is proved never to give a tainted canvas's pixels to scripts.
  Eleven image drawings each match Chromium on at least 99% of pixel values.
- **Fix:** setting a canvas's `width` or `height`, or calling `reset()`, now resets the context's
  state (font, alignment, alpha, styles), not only its transform.

- **Canvas gradients.** Linear, radial (two circles) and conic gradients now paint fills,
  strokes and text, instead of the first stop's colour. Eight gradient drawings each match
  Chromium on at least 99% of pixel values.

- **Text on canvases.** `fillText`, `strokeText` and `measureText` now use the browser's fonts.
  That includes kerning, alignment, baselines, `maxWidth` and transforms, and fallback fonts for
  characters a face lacks. Against Chromium with the same fonts, twelve drawings are each at
  least 99% the same (`tests/run_canvas_tests.py`), and `measureText`'s widths agree within 0.1 px. `jspage --fonts DIR` gives
  its pages the fonts.

- **The HTTP cache lasts between runs.** With `--cache FILE` (`browse` and `gui`), what the
  cache holds is written after each page and read at the start. A second run's visit to
  sfpublicworks.org takes 0.28 s, not 1.8 s. Reading the file is proved to keep the cache within
  its bounds whatever the file holds, and `Set-Cookie` headers are not written to it.

- **Pages start faster.** The page engine is saved once after its prelude, and each page starts
  from that save instead of running the prelude again: an empty page starts in 0.04 s instead of
  0.29 s. The engine may ask nothing about the page before it is ready, so the save is the same
  for every page. A save of another engine, or a damaged one, is not used, and reading one is
  proved never to go out of bounds. `jspage --snapshot` makes it, and the installers ship it.

- **A faster WebAssembly interpreter.** Seven common instruction sequences are compiled into one
  instruction each, and the interpreter dispatches on a dense class number (a jump table). On
  QuickJS's benchmarks that is 1.05–1.33× faster. Every spec test, fuzzing against wasmtime and
  QuickJS's tests agree as before; the fuel a unit buys is now up to three instructions.
- **Content Security Policy.** A page's `Content-Security-Policy` headers and `<meta>` policies
  now govern its scripts, style sheets, images and script requests, and its inline scripts,
  `<style>` elements, event handler attributes and `javascript:` URLs (by nonce or
  `'unsafe-inline'`). The new `csp` crate is total, and what its sources match is proved (`'none'`
  nothing, `'self'` the page's scheme, `*` no `data:`). Without `'unsafe-eval'`, `eval`, the
  function constructors and string timers are refused. Not yet: `style` attributes, reports.
- `browse --dump` now fetches the page through the loader, so its policy holds there too.
- **Mixed content and local files.** An `https:` page no longer loads `http:` images, style
  sheets, scripts or script requests (but from `localhost` and `127.0.0.1`), and a web page no
  longer loads `file:` URLs at all, as a part or by a link. It was possible before: a page could
  pull a local file in as a style sheet or script. `net::send` checks each hop, redirects
  included, with `cors::mixed::allowed`, which is proved.
- **Canvas.** Scripts draw on `<canvas>` with a 2D context: paths with lines, arcs, ellipses and
  curves, fills and strokes, transforms, `save` and `restore`, `getImageData`, `putImageData`,
  `drawImage` from another canvas, and `Path2D`. Paths are filled by the font rasterizer, and the
  window shows the result. A page's canvases are proved bounded in number and size. Not yet:
  text, gradients, patterns, images, clipping.
- **CORS.** Scripts can read responses from other origins that allow them: `Origin` is sent,
  cookies go only with `credentials: 'include'` or `withCredentials`, and requests that aren't
  simple wait for a preflight. The new `cors` crate is proved total, and its `admit` to give a
  script only a response from the page's own origin or one whose `Access-Control-Allow-Origin`
  allows it. A same-origin request that redirected to another origin no longer hands the script
  that origin's response.
- **`localStorage` that lasts.** Items are kept for each origin in the browser, and in a file
  with `--storage FILE` (`browse`, `gui`). A page sees only its own origin's; the new `storage`
  crate is proved total and to keep each origin within its 5 MB quota, past which `setItem`
  throws `QuotaExceededError`. Items are also the object's properties. WPT `webstorage`: 48.1%,
  now 97.1%.
- **Keys and focus.** A key typed in the window fires `keydown`, `keypress`, `beforeinput`,
  `input` and `keyup`, and a listener can refuse it; clicks move the focus with `focus`, `blur`,
  `focusin` and `focusout`; `tabIndex`, `PointerEvent`, and `pointerdown` and `mousedown` before
  a click.
- **The History API.** `pushState`, `replaceState`, `back`, `forward` and `go` with `popstate`
  and `hashchange`, and `location` following the entry; `structuredClone` copies cycles, dates,
  maps and sets, and refuses functions. WPT's history-interface tests: 23%, now 57%.
- **The Fetch API, as the standard has it.** `Headers` with its guards, `Request`, `Response` and
  their bodies, `Blob`, `File`, multipart `FormData`, `ReadableStream`, and `data:` URLs. WPT
  `fetch/api` has a baseline: 21.2%, now 67.8%.
- **What a click does.** Clicks from scripts and from the browser go through the DOM Standard's
  activation behavior: a checkbox changes before the listeners and is put back if they cancel,
  the nearest button submits its form with a `SubmitEvent`, labels click their control, a
  `<summary>` opens its `<details>`, links to a fragment fire `hashchange`, and `javascript:`
  links run. Also `window.event`, passive touch and wheel listeners, `WheelEvent`, and a body's
  `onload` and friends as the window's handlers. WPT `dom/events` has a baseline: 50.8%, now
  84.2%.

- **XML.** `DOMParser` and frames parse XML documents (the new `xml` crate, proved total): with
  namespaces, CDATA sections and processing instructions, and a `parsererror` document for one
  that isn't well-formed. 3,216 documents give the same tree as in Chromium. Attributes keep
  their namespaces, and names follow the DOM Standard's newer, wider rules.
- **Selectors**: `:lang()`, `:scope`, `*|E` and `|E`, and unknown pseudo-elements are refused
  as browsers refuse them. `createEvent` knows every interface the standard lists but
  `TouchEvent`. WPT `dom/nodes` passes 90.8%, up from 83.4%.
- **Every encoding's name, and most of their decoders.** All 227 labels of the Encoding Standard
  are known, and documents in any single-byte encoding (the ISO 8859 parts, the windows-125x,
  KOI8, IBM866, macintosh …) or UTF-16 are decoded, checked against Chromium's decoders. The
  East Asian multi-byte encodings are still read as UTF-8.
- **Frames load their documents.** An `iframe` whose `src` is on the page's own origin gets that
  document, decoded as the browser decodes pages, with its `characterSet` and URL, before its
  `load`. Its scripts don't run. `onload="..."` on a parsed element now runs, and `new URL()` of
  one absolute URL no longer loses its first letter.
- **HTTPS with proofs.** `https:` goes over a TLS 1.3 client written in Rattle (`tls`), with the
  cryptography (`crypto`), certificate validation (`x509`) and the protocol proved against specs
  written from the RFCs. curl and the https helper are gone, from the browsers, the Docker image
  and the installers' Linux. `HOGNOSE_EXTRA_ROOTS` adds roots, for a proxy that inspects TLS.
- **Connections are kept open.** A page's style sheets, images and scripts, and the next pages,
  reuse the connection (and the TLS session) to their origin, instead of a handshake each. A page
  with many subresources loads three to four times as fast.
- **Pages load in the background.** The graphical browser's window keeps answering while a page
  loads, shows a strip moving under the bar, and stops the load on Escape or the reload button.
- **A cache.** Responses are kept in memory and reused while fresh, or revalidated with
  `If-None-Match` and `If-Modified-Since` (RFC 9111), so pages visited again and repeated
  resources come without a download. That a stored response is reused unasked only for its own
  URL while fresh is proved.
- **Conic gradients.** `conic-gradient` and `repeating-conic-gradient`, with `from` and `at`:
  color wheels, pie charts and checkerboards.
- **Tailwind CSS v4 pages.** Cascade layers (`@layer`), registered custom properties
  (`@property`'s `initial-value`), theme variables on `:root, :host`, logical properties
  (`padding-inline`, `margin-block`, `inset-inline-start` and the rest, for left-to-right
  text), `aspect-ratio`, `filter: blur()`, pill radii written as `3.40282e38px`, and `var()` in
  `font-weight`, `display` and `content`. RubyGems, hex.pm and pub.dev went from a quarter to
  half of their tiles to nearly all.
- **`box-sizing: inherit`**, and `inherit` on margins, padding and sizes: the reset most
  sites begin with. Floats nested in blocks are cleared by clearfixes and boxes further up,
  and flex items stretched across a line stretch their own items. PyPI went from 87.7% of its
  tiles to 97%.
- **`:is()` of complex selectors**, at the start of a selector, as CSS nesting and Tailwind
  write them (`:is(main h1, main h2):first-child`, `:where(.space-y-4 > :not(:last-child))`).
- **`order`** on flex and grid items, and **`calc()`** in `line-height` (of numbers, as
  Tailwind's `text-*` sizes write it) and in border widths (`divide-y`'s). JSR's home page went
  from 37% of its boxes in place to 99%, Node.js's from 55% to 91% (and from 85% to 98% of its
  tiles), hex.pm's from 34% to 46%.
- **Icon fonts, buttons and broken images.** A `font` shorthand naming a font we don't have
  still applies (as Font Awesome's does), and `content: var(--fa)` in `::before` takes each
  element's own custom property, so icons draw their own glyphs. A `<button>`'s content is
  centred vertically and buttons are border-box. An image that fails to load and is a flex
  item or a block keeps its size and shows its alternative text inside it, its `aspect-ratio`
  height growing to the text. White space before an inline element's end no longer widens a
  shrink-to-fit box.
- **`overflow-wrap` and `word-break`.** `break-word` and `anywhere` break a word too wide for
  its line where the line ends, as long URLs and user names need, and `break-all` after any
  letter.
- **`<wbr>`.** A line may break at a `<wbr>` where the text around it wraps, even between
  two `nowrap` runs, and it no longer makes a box. Ubuntu went from 97.5% to 98.0% of boxes.
- **Flex `align-content`.** A multi-line flex row container of a set height places its
  lines by `align-content` (start, end, center, space-*), not always stretching them, and
  `place-content`, `place-items` and `place-self` are read. Node.js went from 98.8% to 100.0%
  of boxes.
- **Balanced lines.** `text-wrap: balance` (and `text-wrap-style`) breaks a block's lines
  as narrow as they can be without taking more of them, up to six lines, as Blink does.
  Node.js went from 95.3% to 98.8% of boxes.
- **`transform-origin`.** A scaled box is scaled about its `transform-origin` (`-webkit-`
  too), not always its center. Ubuntu went from 96.3% to 97.5% of boxes.
- **Percentages of stretched flex items.** A flex item stretched across its line has a
  definite height, so its children's percentage heights resolve against it, even in a
  container of `auto` height (Ubuntu's search button).
- **Grid `justify-content`.** A grid's columns are placed by `justify-content` (`end`,
  `center`, `space-between`, `space-around`, `space-evenly`), and its `auto` columns are only
  stretched when it is `normal`.
- **Stretched positioned flex and grid containers.** An absolutely positioned flex or grid
  container whose `top` and `bottom` make it taller lays its content out again in that height,
  so `justify-content`, `fr` rows and centring use the room (Ubuntu: 95% to 96% of boxes).
- **Numeric font weights.** A weight is bold from 550, the nearest of a regular and a bold
  face as Chromium on Linux picks it (it was 600; Ubuntu: 92.7% to 95% of boxes).
- **SVG `<use>`.** Inline SVG draws `<use href="#id">` of an element or a `<symbol>` in the
  same page (icon sprites), moved, transformed and fitted by the symbol's `viewBox`.
- **Scroll containers in grid columns.** An item whose `overflow` isn't `visible` no longer
  widens an `auto` column past the grid's width (nodejs.org's code sample: 91% to 95% of
  boxes).
- **`text-wrap: nowrap`, unbroken words under `nowrap`, clipped inline-block baselines.**
  `text-wrap` and `text-wrap-mode` stop or allow wrapping; `overflow-wrap` and `word-break`
  don't break words where lines can't wrap; an inline-block that clips its content sits on its
  bottom edge, and an image shown by its alternative text in a given size on that text's first
  line (pub.dev: 91% to 98% of boxes).
- **White space in tables.** Text of white space only right in a table, row group or row
  shows nothing, even between inline children in one anonymous cell, as in Chromium (Hackage's
  menu: 88% to 99% of boxes).
- **Row subgrids.** `grid-template-rows: subgrid` lines cards' titles, texts and buttons up
  across a row, and subgrids nest. A grid stretched by its container grows its `auto` rows to
  fill the height, and an image with a percentage width needs no room at least, so a grid's
  `auto` column holding one is no wider than the grid. Ubuntu went from 43% of boxes to 93%.
- **Widths from `aspect-ratio`, image attributes as a ratio, thin lines, stretched grid items.**
  A box with a definite height and `aspect-ratio` gets its width from them; an `<img>`'s `width`
  and `height` attributes are an `aspect-ratio` for it (so a logo sized by height alone keeps its
  shape before it loads). A line made no height by `line-height: 0` still gives its block a
  baseline (Ubuntu's logo rows sat 16px high). A flex container stretched to its grid row lays
  its items out again in that height (Ubuntu's performance rails were 0 tall).
- **Cells on their row's baseline, number line heights to the 1/64 px.** A cell with
  `vertical-align: baseline` moves down to its row's baseline (CSS 2.1 §17.5.3), an absolutely
  positioned caption takes no room in its table, and `line-height: 1.4` at 16px is
  22.390625px a line, as Chromium makes it, not 22.40625px. PyPI went from 53% of its boxes
  in place to 98.6%.
- **Header cells and column flex baselines.** A `<th>` inherits its table's `text-align: left`
  instead of centering, and an inline column flex box sits on its first item's baseline even
  when that item is an image. PyPI went from 12% of its boxes in place to 53%.
- **`:has()`**, for relative selectors of one compound (`:has(.x)`, `:has(> img)`,
  `:has(+ p)`, `:has(~ .x)`). Alt text that breaks under `overflow-wrap: break-word` fills
  the room beside the broken-image icon, and the rest of a cut word is measured on its own.
  PyPI went from 7% of its boxes in place to 12%.
- **The `align` attribute, form-control fonts, fixed-width cells.** `<table align=center>`
  centres the table, not its text; buttons and inputs don't inherit `bold`; a cell's `width`
  gives way when the table has no room. CPAN went from 74% of its boxes in place to 100%.
- **`-webkit-line-clamp`.** Tailwind's `line-clamp-N`: a vertical `-webkit-box` shows its
  first N lines. hex.pm went from 51% of its boxes in place to 100%.
- **Registered properties that don't inherit**, and **`aspect-ratio` on images and SVG.** A
  property registered with `inherits: false` isn't taken from the parent (Tailwind's
  `--tw-leading`, `--tw-tracking` and the rest under `leading-*` and `tracking-*`), and an SVG
  logo with `aspect-ratio` and `w-auto` is as wide as its height makes it. RubyGems went from
  21% of its boxes in place to 84%.
- **Column flex items shrink.** In a column flex container too short for them, items that clip
  their content shrink to fit, as card layouts with a fixed height need. pub.dev went from 59%
  of its boxes in place to 91%.
- **SVG icons styled by the page.** `fill`, `stroke` and `stroke-width` from the page's style
  sheets reach inline SVG, as icon sets and Tailwind's `fill-*` classes write them: on the
  `<svg>` and inherited, or on a shape, above the presentation attributes. Node.js's logo has
  its letters.
- **`color-mix()`**, mixed with premultiplied alpha: exact for a color and `transparent`
  (Tailwind's way of writing opacity, so JSR's search box has its border again); two opaque
  colors are mixed in sRGB whatever space is named, an approximation for `oklab` and the rest.
  And a `box-shadow` list keeps the shadows that show: Tailwind puts four transparent ones before
  its own, which pushed it out of the four kept.
- **Container queries.** `@container` rules, by name or the nearest container, on its width,
  height, ratio or orientation, nested in `@media` too; `container-name`.
- **SVG sizes as Chromium takes them.** An `<svg>`'s `width` and `height` attributes are CSS
  sizes under the author's, an SVG's own `<style>` styles the page, and an `<svg>` centred in a
  column flex container keeps its width. JSR's logo appears, and its page went from 89% of its
  tiles to 96%.
- **Container units.** `container-type` and the `cqw`, `cqh`, `cqi`, `cqb`, `cqmin` and `cqmax`
  lengths, of the nearest container's size: a page with containers is laid out twice, the
  second time with the sizes the first gave. A custom property whose `url(` a style attribute
  left open makes what it is used in invalid, as in Chromium. Ubuntu's desktop picture went
  from 78% of its tiles to 99%.
- **Site and page tests measure Chromium after its animations end**, as a reader sees a page
  a moment after it loads, not at their first frame.
- **SVG styled by CSS.** `fill` and `stroke` from the `<style>` inside an SVG (as
  Illustrator's exports write them) and from `style` attributes, and masks as one strength.
- **Ten more sites** in the site tests: PyPI, Node.js, Ubuntu, RubyGems, Packagist, pub.dev,
  hex.pm, Hackage, CPAN and JSR.
- **Video controls** as Chromium draws them before a video plays: the panel, the gradient, and
  the play, time, mute, fullscreen and menu buttons and the timeline that fit the video's size.
- **Text shadows.** `text-shadow`, sharp or blurred, several at once, inherited.
- **Double borders**, with Chromium's stripe widths (solid under 3 pixels).
- **Images that don't load** keep the room their `width` and `height` give, framed in silver
  with the broken-image icon, their alternative text wrapped inside, or show the icon before
  their alternative text, as Chromium does (in standards and quirks mode).
- **Rounded corners.** `border-radius` (elliptical corners too) rounds backgrounds, borders,
  inline boxes and images, anti-aliased.
- **CSS counters.** `counter-reset`, `counter-increment`, `counter-set`, `counter()` and
  `counters()` with the usual counter styles, so numbered headings, nested outline numbers and
  Wikipedia's reference back-links (a b c) appear as in Chromium.
- **Collapsed table borders.** `border-collapse: collapse` shares borders between a table and
  its cells, half each, with no spacing; Wikipedia's tables are drawn with single lines and the
  right size. Wikipedia's article 29.3% -> 42.6% of boxes.
- **Fallback fonts for Thai, Khmer, Myanmar and Telugu.** Fonts with CFF outlines are read for
  their metrics, and Loma and Unifont are fallbacks where installed, in the order Chromium finds
  them, so text in those scripts is laid out the width and height Chromium gives it. Wikipedia's
  article page lists languages in them: its mismatched boxes went from 133 to 62.
- **CFF outlines are drawn.** The `font` crate runs Type 2 charstrings (subroutines, hints
  skipped, flex, CID-keyed fonts) into cubic outlines and the rasterizer draws cubic curves as
  FreeType does, so Thai (Loma), Khmer, Myanmar and Telugu (Unifont) text is painted, as is any
  OpenType font with CFF outlines. Over the 47 CFF fonts on the test machine, 353,580 bitmaps,
  every one identical to FreeType's. The graphical browser, Docker image and installers now
  carry Loma and Unifont.
- **`text-overflow: ellipsis`.** Lines cut at the last character that leaves room for the
  "…"; 100% of the hand page's pixels.
- **`background-clip` and `background-origin`.** By longhand and from the shorthand's box
  keywords; gradients are tiles repeated into the border area as Chromium draws them, which
  changed the old backgrounds page under its dashed border. `background-clip: text` gives
  transparent text one color of the gradient. Hand page 99.0%.
- **Dashed and dotted borders; outlines.** Sides drawn as Blink strokes them (dash lengths
  by width, gaps fitted so each side starts and ends with a dash, round dots from 3 px), 99.7%
  of the hand page's pixels; `outline` and `outline-offset`, 99.9%. The prover caught the new
  outline properties' numbers overlapping the next family's when they were first added.
- **Radial and repeating gradients, background layers.** `radial-gradient` (circles and
  ellipses, extent keywords or sizes, `at` a position), `repeating-` gradients, and lists of
  layers: the two topmost gradients and a `url()` image, drawn bottom first, so a gradient over
  a photo shades it. The hand page is 99.7% of Chromium's pixels; the gradients page went to
  100%. A `url()` after a layer with commas inside it (`rgba(…)`) was missed; fixed.
- **`rowspan`.** Cells span rows: the cells below skip their columns, and a spanning cell
  taller than its rows grows them as Blink does. The hand page is 148/148 boxes and 100% of
  Chromium's pixels (it was 26/110); hit testing puts the rows under a spanning cell.
  The text browser too: a spanning cell's lines run on into the rows below.
- **Stacking contexts.** A positioned box with `z-index: auto` no longer keeps the positioned
  boxes in it to itself: they are ordered by `z-index` with those of the stacking context
  around it, so a logo with `z-index: 99` in a header is drawn over the hero image after the
  header (SF Public Works tiles 97.2% to 98.4%).
- **Mixed-unit `min()`, `max()` and `clamp()`.** `max(calc(1rem - 4px), 10px)` and the like
  (Wikipedia sizes its icons so) were invalid; each element now makes their relative lengths
  pixels and evaluates them. Percentages mixed with lengths in them are still invalid.
- **Partial opacity.** A box with `opacity` between 0 and 1 is drawn, with everything in it,
  as one group at that opacity, after the boxes in flow as Chromium orders it (it was drawn
  opaque). The hand page is 100% of Chromium's pixels; the stacking page went from 99.8% to
  100%.
- **SVG arcs.** The `A` path command is drawn as an elliptical arc (it was a straight line):
  Wikipedia's search icon, rounded tabs and pie shapes. The hand page is 100% of Chromium's
  pixels.
- **Mask images and `data:` URLs.** `mask-image` (and `-webkit-mask-image`, the `mask`
  shorthand and its placing longhands) shows a box's background color through an image's
  alpha, which is how Wikipedia draws its icons; images in `data:` URLs (percent-encoded or
  base64) are read for `<img>`, backgrounds and masks. The hand page is 99.7% of Chromium's
  pixels.
- **SVG files as images.** An `<img>` or a `url()` background whose file is SVG is drawn with
  the inline-SVG shapes, transparent where the file draws nothing; a file with only a viewBox
  fills the width as Chromium does. SVG `rect` draws its rounded corners. The hand page is 100%
  of Chromium's pixels.
- **Background images from URLs.** `background-image: url()`, `background-repeat`,
  `background-position` and `background-size`, and those parts of the `background` shorthand,
  on blocks, inline elements and the canvas; the GUI fetches the images the styles name. The
  hand page is 99.9% of Chromium's pixels. Site snapshots (`tools/pagecheck.py`) now fetch the
  CSS images too, so the site scores can count them.
- **A paragraph that clears floats lays its lines out below them.** Its words were placed as
  if it still sat beside the floats before it: pushed right, or below them all.
- **`background-color: inherit` takes the parent's color.** It was transparent: Wikipedia's
  figure captions lost their gray.
- **Empty boxes between margins are placed as in Chromium.** A box whose margins collapse
  through it is placed after the margins before it and its own top margin, not its bottom one,
  so the floats in it start there (CSS 2.1 § 8.3.1). SF Public Works 97.8% -> 98.9% of boxes.
- **Inline SVG is drawn.** The shapes in an `<svg>` (`path`, `rect`, `circle`, `ellipse`,
  `line`, `polyline`, `polygon`, in groups) are placed by `viewBox`, `preserveAspectRatio` and
  `transform`, filled and stroked with the presentation attributes (`fill`, `stroke`,
  `stroke-width`, round caps, opacities, `currentColor`), and hit-tested as Chromium does. Each
  shape's box is what `getBoundingClientRect` gives. Arcs are drawn as straight lines for now.
- **`letter-spacing`, `word-spacing` and small capitals.** Spacing in lengths (negative too),
  and `font-variant: small-caps` (and `font-variant-caps`, and in the `font` shorthand)
  synthesized as Chromium does for fonts without small capitals. Wikipedia's `v · t · e`
  template links now have Chromium's widths.
- **Table columns are sized as Blink sizes them.** A spanning cell's widths, and the table's
  own width, are spread over the columns with Blink's guesses (percentage columns, then columns
  of a set width, then the others), so a `colspan` title no longer widens a `width: 1%`
  column, as in Wikipedia's navigation boxes.
- **`:nth-child()` and its family.** `:nth-child()`, `:nth-last-child()`, `:nth-of-type()`
  and `:nth-last-of-type()` with `An+B`, `odd`, `even` and `of S`, so zebra-striped tables and
  alternating layouts get their rules. They used to make the rule invalid.
- **Images keep their proportions within `min-width`, `max-width`, `min-height` and
  `max-height`** (the CSS 2.1 §10.4 table): a logo with `max-width: 100%` is scaled down
  whole, not squashed.
- **A multi-column container is a new formatting context**: `column-count`, `column-width`
  and `columns` are read, and margins no longer collapse through such a box. Wikipedia's
  article went from 54.9% to 96.3% of boxes in place. (The content is still one column.)
  The visual crate's hand-numbered property families are now proved not to overlap.
- **Absolutely positioned children of a flex container** start where its only item would be,
  by `justify-content` and `align-self`, as Chromium places them (CSS Flexbox §4.1): an
  icon button's hidden label sits in its middle.
- **Inside list markers and `<summary>` triangles**: `list-style-position: inside` puts the
  marker on the item's first line, as wide as Chromium makes it, and a `<details>`'s summary
  shows ▸ or ▾ before its text. `<summary>` is no longer bold (Chromium's isn't).
- **Fieldset legends** sit in the fieldset's top border, which breaks behind them, and
  `groove` and `ridge` borders are drawn in two shaded halves as Chromium draws them, so a
  fieldset has all four sides (its right and bottom ones were white on white).
- **A closed `<details>` hides its text** as well as its elements, showing only the summary.
- **Lists inside definition lists have no margins**, as the HTML standard's style sheet says
  for any list in a list, `dt` or `dd`. The WHATWG spec's pages 57.4% -> 99.4% of boxes.
- **Line heights of fractional font sizes.** A number `line-height` multiplies the font size
  as Chromium keeps it (14.4 px, not the 14.39 px text is shaped at) and rounds to the nearest
  1/64 px, so long lists no longer drift up: Wikipedia's article 47.8% -> 54.8% of boxes.
- **Quotes.** `<q>` draws its quotes, and they nest (“ ‘ ’ ”); `quotes` says which, so
  Wikipedia's citations quote titles with straight quotes as in Chromium.
- **Lines break where Chromium's do, to the last fraction of a pixel.** A run of text is
  measured unrounded and snapped up once at its end, as Blink does, instead of rounding each
  word down, and a line may pass its edge by one layout unit (1/64 px) as Blink's line breaker
  allows. Random documents 575/600 -> 586/600 pages with every box within 1 px.
- **Inline flex boxes sit on their first baseline**, as CSS says, so a line holding Wikipedia's
  language button is as tall as Chromium's.
- **Footnote marks wrap like Chromium's.** Whether a line may break between two elements'
  text is up to `white-space` on their nearest common ancestor, so Wikipedia's `nowrap`
  `[13]` marks go to the next line alone. Wikipedia's article 27.6% -> 29.3% of boxes.
- **Italics.** Italic and oblique text is drawn slanted, as Chromium draws DejaVu Sans and
  Serif italics (a synthetic italic: each row moved right by a quarter of its height above
  the baseline). The italic test page went from 98.8% to 99.8% of pixels like Chromium's.
- **`vertical-align` lengths and percentages.** `vertical-align: 3px` raises a box by 3px,
  `-25%` lowers it by a quarter of its line height, and the line grows to hold it.
- **Kerning across inline elements.** `the <span>body</span>.` kerns the y with the period, as
  Chromium shapes a run of one font as one across element edges that have no margin, border
  or padding.
- **Line breaks inside words, as Chromium's table has them.** Between ASCII characters a line
  may break before `(`, `<`, `[` and `{` after most punctuation, and after `-` and `?` before
  most letters and symbols (after `-` before a digit only following a letter or digit), also
  where the two characters are in different elements: `"<code>&lt;body&gt;</code>"` may break
  after the quote.
- **`<dt>` isn't bold.** The default style sheet made definition terms bold, which HTML's
  rendering rules and Chromium don't; the WHATWG standard's contents went from 55.8% to 57.1%.
- **Video, canvas, frames and audio.** They take their room (300 by 150 by default, or as
  their attributes and CSS say, a video's and canvas's attributes giving their proportions);
  a video shows its poster, or a player with a play mark; `<audio controls>` is a bar.
  Nothing plays yet. Wikipedia's article went from 19.4% to 27.5% of boxes in place.
- **Culled inline elements.** An inline element without a border, padding or background
  reports the rectangle Chromium gives it: its own text at its font's height, with the boxes in
  it that have the same font metrics.
- **Chinese, Japanese and Korean.** Characters DejaVu lacks fall back to WenQuanYi Zen Hei
  where it is installed (the Docker image and installers include it), as in Chromium; the font
  crate reads the first font of a TrueType collection (`.ttc`). Lines break between CJK
  characters (not before closing punctuation, nor after opening brackets).
- **Line breaks after hyphens.** A line may break after a hyphen or en dash inside a word
  (`long-hyphenated-word`), and around an em dash, as Chromium's breaker allows.
- **Arabic joining.** Arabic letters take their isolated, initial, medial and final forms
  and lam-alef its ligature, as DejaVu Sans's own shaping gives them, and a word wholly in
  Arabic is drawn right to left. Serif and mono text falls back to DejaVu Sans first, as in
  Chromium. (Words on a right-to-left line are still in source order: no bidi yet.)
- **Fallback fonts.** A character none of the DejaVu faces has (Bengali, Devanagari, many
  more) is measured and drawn in GNU FreeFont's FreeSans, or FreeSerif for serif text, as
  Chromium falls back to them; with `line-height: normal` its line is as tall as that font's.
  A font that sets USE_TYPO_METRICS has its typographic metrics. FreeSans and FreeSerif ship
  in `third_party/freefont` and in the installers. (No shaping yet: Arabic letters don't join
  and Indic conjuncts don't form.)
- **Floats and nested blocks.** Lines in a block inside a block beside a float now go beside
  the float too (a list beside an image, say), below the floats the block clears. Wikipedia's
  main page went from 66.1% to 78.2% of boxes in place.
- **Scaling.** `transform: scale()` (and `scaleX`/`Y`, `scale3d`, the `scale` property) makes
  a box and the boxes in it larger or smaller about its center, and a translation after a
  scaling is scaled with it; text inside is still drawn at its own size. A space hidden at the
  end of a line no longer makes the line taller. Hacker News on a phone went from 36.2% to
  98.8% of boxes in place (94.7% to 99.8% of its picture). The inspector's rectangle for an
  inline element leaves out empty pieces, as `getBoundingClientRect` does.
- **Quirks mode.** The line height quirk (a line without text of the block's own has no
  strut, so an image alone in a cell has no gap under it) and the body filling the viewport.
  A table cell with a set width is still as wide as its content, and columns of a set width
  don't take a table's spare width while others can. Hacker News went from 94.4% to 99.0% of
  boxes in place, and from 6.5% to 36.2% (79% to 95% of its picture) on a phone.
- The site tests fail every request Chromium makes outside the snapshot at once, and load lazy
  images as the others, so images from hosts the test machine can't reach no longer show
  as loading in one run and failed in the next.
- **Tables and images that fail to load.** A table's children that aren't rows go in
  anonymous rows and cells (CSS 2.1 §17.2.1); `caption-side: bottom`; a table is at least as
  wide as its captions' narrowest. An image that fails to load shows its alt text after
  Chromium's 16-pixel icon, as an inline block that ignores its `width` and `height`
  attributes; without alt text it keeps their size (or is the 16-pixel icon); percentage
  sizes don't count in an image's intrinsic width. Hanging spaces no longer widen a
  `white-space: nowrap` box's min-content width. Wikipedia's article picture went from 85% to
  96% matching, its main page's boxes from 14% to 66%, and the WHATWG spec from 0% to 56% of
  boxes (82% to 99% of its picture).
- **Sizing.** `width: min-content`, `max-content` and `fit-content`; `min-height` now sets a
  flex container's room for aligning its items; `min-` and `max-` sizes of controls and images
  under `box-sizing: border-box`; percentage heights of absolutely positioned controls.
  Wikipedia's header and menus are now laid out as Chromium does (an article went from 3% to
  7.5% of boxes in place, the main page from 4% to 13.5%).
- **Generated content.** `::before` and `::after` with strings, `attr()` and quotes: icons,
  separators, badges, clearfixes and quotation marks now show.
- **Shadows.** `box-shadow`, blurred or not, outer and inset, several to a box.
- **Gradients.** `linear-gradient` backgrounds, at any angle or toward a side or corner.
- **Compressed responses.** Pages and their resources come in `gzip` or `deflate`, decoded by a
  new crate, `gzip`, proved against RFC 1952 and 1950 over the verified inflate.

## v0.2.0 (2026-12-21): the first browser release

Installers for macOS (`Hognose-0.2.0-macos.dmg`, macOS 13 or later, one universal app) and
Windows (`Hognose-0.2.0-windows-x64-setup.exe`, Windows 10 2004 or later or Windows 11, with
WSL). Each runs the graphical browser in a small Linux of its own. They aren't signed:
[packaging/README.md](packaging/README.md) says how to open them.

New since v0.1.0, which had only the tokenizer:

- **Parsing:** the HTML tree builder (§13.2.6), CSS syntax, selectors and cascade, the WHATWG URL
  parser with IDNA, all proved total.
- **Networking:** HTTP/1.1 with chunking, redirects and encodings, `https://` through a helper,
  and cookies (RFC 6265bis) with their policy proved.
- **JavaScript:** QuickJS-ng running on a WebAssembly interpreter proved never to panic, with DOM
  bindings, events, timers, forms, `fetch` and XHR.
- **Images:** PNG, GIF and JPEG decoders, proved total.
- **Graphics:** a TrueType rasterizer that matches FreeType, layout in pixels checked against
  Chromium (block and inline formatting, lists, tables, floats, flexbox, grid, `calc()`, custom
  properties, `@supports`, media queries, positioning, stacking, clipping), painting, hit testing,
  form controls, and a VNC server for the window.
- **Two browsers:** `browse`, a text browser for the terminal, and `gui`, the graphical one.
- **Developer tools:** view source, an inspector, and `pagecheck`.

How close real sites come to Chromium (boxes within 1 px; tiles of the picture that match):
Hacker News 94.4% / 99.7%, Google 96.5% / 99.9%, a Wikipedia article 3.0% / 84.6% (its table of
contents now shows). The README's site table has the rest and what each is missing.

## v0.1.0 (2026-12-19)

A verified HTML5 tokenizer and `html5tok`, a static binary for x86-64-v3 Linux.
