# `css`: CSS for a text browser, in Rattle

The CSS a terminal browser needs, over the DOM from `../html`. It covers:

- **Syntax:** the CSS Syntax Level 3 tokenizer, plus rule and declaration parsing.
- **Selectors:** Selectors Level 4, minus what a static page can't use.
- **Cascade:** origin, importance, specificity and order, and inheritance.
- **UA sheet:** the user-agent style sheet from the HTML standard's rendering section.

**Proved:** the crate is `#![total]`. No function can panic, read or write out of bounds, overflow,
or loop forever, on any input. That includes malformed CSS, any selector text, and any DOM the
arena can hold. A few small functions are proved to do exactly what they say (`specs/Lib.antt` has
the words): the sum of two lengths, the whitespace that is skipped, a number's digits that are copied, and where the `)`
that matches a parenthesis is, in a selector and in a media query. As with the tree builder, this
is not a proof of matching the spec; the tests below check that. The other functions that return a
position promise only that it moves on, and their comments say so. There are no assumptions: nothing is `assume`d, admitted or trusted.

## What is computed

`compute(dom, root, sheets)` gives every node a `Style` with these fields:

| Field | From |
|---|---|
| `display` | `display` (flex and grid become `block`; inline-flex and inline-grid become `inline-block`) |
| `visible` | `visibility` |
| `white_space` | `white-space`, and `text-wrap` and `text-wrap-mode` (`wrap`, `nowrap`; `balance`, `pretty` and `stable` wrap), which `white-space` sets too as its longhand (CSS Text 4 §3); `pre-line` that doesn't wrap stays `pre-line` |
| `wrap_style` | `text-wrap-style` (`auto` and `stable` alike, `balance`, `pretty`), and `text-wrap`, whose other values set it back to `auto`; inherited |
| `list_style` | `list-style-type`, `list-style` (also `disclosure-closed` and `disclosure-open`) |
| `inside` | `list-style-position`, `list-style` |
| `bold` | `font-weight`, `font` (≥ 600, `bold` or `bolder`) |
| `italic` | `font-style`, `font` |
| `underline`, `strike` | `text-decoration-line`, `text-decoration`, propagated from ancestors |
| `transform` | `text-transform` |
| `align` | `text-align` |
| `block_align` | `text-align`: only `-webkit-center` and `-webkit-right` (from `<center>` and the `align` attribute) also move blocks |

The CSS-wide keywords work, on every property and on `all`: `inherit`, `initial`, `unset`,
`revert` (what an origin before says) and `revert-layer` (what a layer before says, in a custom
property and through `var()` too). A page that says either has every declaration kept for each
element, to roll back to (`Pending::log`). The sources are applied in this order:

1. the UA sheet (`src/ua.rt`);
2. author sheets in document order: `style_elements` collects the `<style>` elements whose `media`
   a screen meets, each with a `media` query wrapped in `@media` so it is evaluated where the
   sheet is applied;
3. `style` attributes, which rank above any selector of the same origin.

A declaration's rank (`layers::rank`) is (origin and importance, layer, specificity, order), as in
CSS Cascading 5 §6. SVG's presentation attributes `font-weight`, `font-style` and `display` are
author declarations below every layer.

**Cascade layers** (`src/layers.rt`, `src/rules.rt`). `rules::author` parses a page's sheets
together, so that they share their layers: `@layer` blocks and statements, dotted and nested
names, anonymous layers, in the order they are first named, a layer after those nested in it, and
unlayered rules after all; `!important` reverses them. A layer in an `@media` or `@supports` block
that doesn't hold isn't declared. A shadow tree's sheet has layers of its own.

**Nested rules** (CSS Nesting 1, `src/nesting.rt`). A rule in a style rule becomes one of its own,
its `&`s replaced by the parent's selectors (in `:is()` where there are several or they combine),
with an implied one where it has none. `@media`, `@supports`, `@layer` and `@container` nest too,
their bare declarations being the parent's. Declarations after a nested rule come after it.
`@scope` isn't known.

**Imports** (`src/import.rt`). `Imports` puts the sheets a sheet imports into its text, in blocks for
the `layer`, `supports()` and media query of each `@import`; the caller gets them (`loader` by
URL, at most 32 for a sheet, 8 deep). The parser itself skips `@import`.

**Media queries** (`src/media.rt`, Media Queries 4). `compute_on(dom, root, sheets, screen)`
evaluates `@media` against a screen of a given size in CSS pixels; `compute` (the text browser's)
takes every query that names a screen to hold, as before. On a screen a query list matches if one
query does: `not` and `only`, the media types `all` and `screen`, and conditions of `and`, `or`,
`not` and nested parentheses over `width`, `height` (with `min-`/`max-`, `device-` and the range
forms such as `400px < width <= 900px`, in `px`, `em`, `rem`, `pt`, `pc`, `in`, `cm`, `mm`),
`orientation`, `aspect-ratio`, `resolution` and `-webkit-device-pixel-ratio` (one device pixel
per CSS pixel), `color`, `monochrome`, `hover`, `pointer`, `prefers-color-scheme` (light),
`prefers-reduced-motion` and `prefers-contrast` (no preference), `forced-colors` (none),
`display-mode` (browser), `scripting`, `update`, `color-gamut`, `dynamic-range`, `grid` and
`overflow-block`/`-inline`. A feature it doesn't know doesn't hold, as in browsers. Range forms
are for `width`, `height` and `resolution` only. A width or height can be a `calc()` (in a
range form, on the right of the name only).

**Colors** (`src/color.rt`, CSS Color 4 and 5). One parser reads every `<color>`: names, hex, `rgb()`,
`hsl()`, `hwb()`, `lab()`, `lch()`, `oklab()`, `oklch()`, `color()` in its nine spaces, `color-mix()`,
relative colors (`rgb(from red r g b)`, `alpha(from red / .5)`), `light-dark()`, `contrast-color()`,
the system colors and `currentcolor`, with `none`, old and new syntax, and math in any channel. The
cascade, SVG, gradients, `@supports`, `@property`, canvas and the legacy attributes all ask it (the
last for names and hex only). `color_space.rt` converts between the fifteen spaces, `color_mix.rt`
blends two colors (`none` carried over, premultiplied, the four ways round the hue circle) and
`color_text.rt` writes a computed color as `getComputedStyle` does. A color is kept in its own space,
each channel in single precision, and becomes sRGB when it is painted, its channels cut to the
gamut as Chromium cuts them (not the gamut mapping of Color 4 §13).

Where Chromium and the specification part, these do as Chromium does:

- a percentage below 0% or above 100% in `color-mix()` is refused, and cut when it is math;
- `contrast-color()` is black or white by WCAG 2's contrast;
- `hsl()` cuts a saturation or lightness over 100% when both are percentages and nothing is `none`;
- the alpha of `rgb()` with commas is kept to a byte;
- a hue that comes from `oklab()` is left between -180 and 180 degrees, which shows in `h * 2`;
- a gradient's stop has its places after its color, not before.

One thing of Chromium's isn't done: before the first stop of a radial or conic gradient `longer hue`,
when that isn't at 0, it paints a whole turn of hues. Here, as in Images 4 §3.4.3, that is the first color.

Not done: `sibling-index()` and `random()` in a color, and colors more than about 30 deep in one
another. `@supports` refuses both.

`tests/run_color_tests.py` compares thousands of values, and what they paint, with Chromium. What
still differs is listed there with its reason: an alpha of 99.9%, which Chromium writes as `1` but leaves
out when it is `.999`, the hue of a gray that a conversion leaves, infinite
channels, `currentcolor` after an old color with fractions, `hsl()` past 100% inside another color.
None of this is proved: what is proved is that reading and mixing end and never panic.

**`color-scheme`** (`src/scheme.rt`, CSS Color Adjustment 1). An element's used scheme is dark if its
`color-scheme` has `dark` and not `light`, since the reader is taken to prefer light;
`<meta name=color-scheme>` says what `normal` is: the first in the page's tree with a valid
value, `inherit` and the like among them, which say nothing. An SVG image isn't told of the scheme of
the element it is on, as Chromium tells it (`prefers-color-scheme`). The system colors, `light-dark()`, the canvas,
the default text and links, and the controls follow it. `forced-color-adjust` and
`print-color-adjust` are known to `@supports`, and there is nothing for them to change.

**`@container` rules** (`src/container.rt`). A rule in an `@container` block has the blocks'
preludes (`Rule::queries`). `stylesheet_on` leaves these rules out; `compute_sized` and
`generate_sized`, given the containers' sizes from a layout, offer them to the elements they hold
for, as `visual` does, so they reach every property and `::before` and `::after` (whose own
element can be their container). `media::container_holds` reads a condition as a media query's on
a container's size. A query about the height, `aspect-ratio` or `orientation` passes over the
containers of only an `inline-size`. `style()` queries ask about
custom properties of any element around (`asked.rt`): a value or that there is one, not a range,
and not other properties; at most 64 different ones. An SVG's `<style>` is one of the
document's style sheets.

**A custom property's open `url(`.** Chromium substitutes a custom property's text and reads it
again, so a `url(` that a style attribute's end leaves open (`style="--bg: url("a.jpg")"`, where
the quote ends the attribute) takes in what follows the `var()`. `style_attribute` marks such a
value (`vars::OPEN_URL`), and `substitute` finds the value it is used in invalid when anything
but whitespace follows the mark.

**`calc()`** (`src/calc.rt`, CSS Values 4 §10). `eval` reads `calc()`, `min()`, `max()` and
`clamp()`, nested and with parentheses, into a sum of terms, one per unit: absolute units become
pixels, and `em`, `rem`, `ex`, `ch`, the viewport and container units and `%` stay apart for layout to
resolve. A product needs a plain number on one side, a quotient a non-zero number on the right,
and `+` and `-` need whitespace around them (`calc(10px+5px)` is invalid, as in browsers).
`min()`, `max()` and `clamp()` need their arguments in one unit (`min(300px, 3in)` works,
`min(300px, 50%)` doesn't), since comparing others takes the layout. `visual` uses it for
lengths, and a media query for its bounds. The tokens are flat, so it keeps a stack of open
parentheses, 32 deep at most, instead of recursing.

**The other math functions** (`src/math.rt`). `parse` reads any math function of the standard
into a program in postfix order, with the types of §10.9: lengths may be multiplied and divided
as long as the whole is a plain length, angle, time or number. `settled` makes its relative
units pixels, and `run` its value, in floats as Chromium's are; percentages may be left in it as
a share to add, or taken of a base. Whatever comes to more than Chromium's largest length is
cut to it, and a NaN is 0. Not done: `sibling-index()`, `sibling-count()`, `random()` and
`calc-size()`.

**Custom properties and `var()`** (`src/vars.rt`, CSS Variables 1). The parser keeps a value
with a `var()` as it is, and a custom property's name as written (it is case-sensitive). The
names and values an element inherits, or a sheet gives to many, are shared, not copied.
`vars::cascade` gives an element its custom properties: its parent's, then its own winning
declarations (`inherit` and `unset` keep the parent's value, `initial` none), each resolved
against the others. `substitute` replaces each `var(--name, fallback)` with the property's
tokens, or the fallback when it has no valid value; with neither the value is invalid at
computed-value time, and the declaration acts as `unset` (§3.1). One `var()` is replaced a pass,
at most 64 of them, and a value may grow to 4,096 tokens, so a cycle (`--a: var(--b); --b:
var(--a)`) runs out and is invalid, as in browsers. `env()` is replaced the same way: the
safe-area insets are `0px`, and any other name takes its fallback. `visual` computes custom properties for the
graphical browser, and this crate's own cascade for its properties (`display`, `font-weight`
and the rest), keeping each element's declarations with a `var()` aside (`deferred`) and
substituting them going down the tree, each still ranked in its place in cascade order.
`content` substitutes from the custom properties the sheets declared before it (the rule's
own last), not per element: enough for a rule that sets one and uses it, as Tailwind's do.

**Registered properties** (CSS Properties and Values API 1). `@property`
with an `initial-value` (`property.rt`) becomes a rule before every other one, declaring that
value on every element and pseudo-element (or on the root, if the property inherits); one
that doesn't inherit and has none declares `initial` (guaranteed-invalid) on every element, so
an element doesn't take its parent's value and `var()`s of it take their fallbacks. An invalid
rule is dropped: without `syntax` or `inherits`, or with an initial value that doesn't fit its
syntax or depends on an element. A value is checked against the syntax (`property::matches`), and
its lengths made pixels where the element's font is known, in `visual` (`registered.rt`).

**`font-weight`** (`weight.rt`) is a number from 1 to 1000, `bolder` and `lighter` steps from the
parent's (CSS Fonts 4 §2.2); `faces.rt` picks a family's face for it by the spec's order (§5.2).

`:host`, `:host()` and `:host-context()` never match (there are no shadow trees), so a list
like `:root, :host` keeps its `:root`. Numbers take an exponent (`3.40282e38`), held to the
limit.

## Tests

**Selector matching, against an independent implementation.**

```bash
python3 tests/run_css_tests.py --runs 2000 --seed 1
```

- Random documents are matched against random selectors by `cssdump --match` and by `cssselect`
  1.6.0 with `lxml`.
- The selectors cover every combinator, attribute operator and structural pseudo-class, plus `:not`,
  `:is`, `:where` and `:lang()` (checked with cssselect's `HTMLTranslator`, which reads `lang`).
  `:dir(ltr|rtl)` follows the nearest `dir` attribute (`auto` counting as left to right) and is
  checked against Chromium by the box tests' `rtl.html`, through the HTML style sheet's lists.
- Results over three seeds of 2,000 cases each:
  - **5597/5597 agree**, and 2,055 of those match at least one element.
  - 403 cases were skipped because cssselect rejects `:not(a, b)` with a list argument, which this
    crate supports.

**Selectors and `@supports`, against Chromium.**

```bash
python3 tests/run_selector_tests.py --runs 3000 --seed 1
python3 tests/run_supports_tests.py
```

- The first matches random selectors with functional pseudo-classes nested in each other, form
  states and invalid arguments, on random pages, and cascades pairs of rules to compare their
  specificities.
- The second asks both browsers each condition of `tests/css/supports.txt`: conditions of the
  top 100 sites, their declarations, and sweeps of values and syntax.

**The cascade, by hand.**

```bash
python3 tests/run_cascade_tests.py
```

`tests/css/cascade.txt` has 31 cases (**31/31 pass**). They cover:

- importance against specificity against order, and `style` attributes;
- inheritance and the CSS-wide keywords;
- decoration propagation;
- shorthand resets;
- invalid values and invalid selectors (which drop the whole rule);
- `@media`, `@supports`, `@import` and other at-rules (in a block, a prelude that meets the block's `}` before any `{`, as a stray declaration does, is dropped and the `}` still closes the block);
- `var()` fallbacks (the text cascade's);
- comments, `<!--` and `-->`;
- escapes;
- unbalanced brackets;
- nested rules;
- the UA sheet's lists, hiding, white space and alignment.

**Robustness.**

- 10,000 fuzzed style sheets, `style` attributes and selector texts all exited cleanly. The slowest
  run took 12 ms.
- Other timings:
  - 2,000 rules against 6,000 elements: 0.24 s;
  - 150,000 rules: 0.17 s;
  - nesting depth 3,000: 0.07 s.

Twenty-three planted bugs were refused by the prover:

- an unchecked index in `selector::flag`;
- a tokenizer loop that might not advance;
- a media query's closing parenthesis searched for without moving on;
- a media query number read one byte past its end;
- a custom property's value read, and one set, by the index of its name without a check;
- `calc()` dividing without checking the divisor isn't zero;
- `calc()` dividing the most negative product by -1;
- `calc()` reading an operator with no open parenthesis;
- `@supports` reading the frame below the bottom of its stack at a `)` with no `(` open;
- thirteen in the functions that are proved exact: a sum that gives its first number back, or 0 where
  it doesn't fit; whitespace in a selector not skipped, or one token too many; a selector's function
  whose end is where it started, at its `)` and not after it, or at a nested one's; a media query's
  group that goes on to the end; whitespace that ends at a newline, or isn't skipped; digits that
  end one early, or are all written as 0; a specificity count past 255 taken for none.

## Layout

| File | What |
|---|---|
| `src/syntax.rt` | the tokenizer (CSS Syntax §4), with input preprocessing |
| `src/parse.rt` | style sheets, rules, declaration lists, `style` attributes |
| `src/alias.rt` | the `-webkit-` names of standard properties |
| `src/vars.rt` | custom properties: their cascade per element and `var()` substitution |
| `src/media.rt` | media queries evaluated on a screen |
| `src/calc.rt` | `calc()`, `min()`, `max()` and `clamp()` as sums of terms by unit |
| `src/math.rt` | the math functions in full, as programs for layout to run |
| `src/selector.rt` | selectors as data, the document's index, matching a simple selector |
| `src/selector_parse.rt` | selector parsing and specificity |
| `src/matching.rt` | matching whole selectors |
| `src/forms.rt` | the pseudo-classes of form controls, and `:defined` |
| `src/supports.rt`, `src/supports_names.rt` | `@supports`, and the properties and values it knows |
| `src/gradient.rt` | whether a gradient is one, for `@supports` |
| `src/cascade.rt` | property values, the cascade, inheritance |
| `src/ua.rt` | the user-agent style sheet |
| `src/dump.rt` | the text dumps that `cssdump` prints, for the tests |
| `specs/Lib.antt` | what the exact contracts say with: a run of a kind of thing, matching parentheses |
| `proofs/Invariants.antt` | loop invariants and termination measures |

A cascade given a flag (`css::stop`) looks at it once for each rule and node, and ends early when it is set.
The flag sets itself once what the cascade holds comes to more bytes than it was given (`Stop::take`).

## How matching works

Matching works on sets, with no backtracking. Take `A > B C` as an example:

1. Mark every element that matches `A`.
2. Then mark every element that matches `B` and whose parent is marked.
3. Then mark every element that matches `C` and has a marked ancestor.

Each step is one pass in tree order. A node's parent and its previous siblings come before it, so
the transitive combinators (descendant and `~`) carry the "reaches a mark" flag along in the same
pass. The cost is the number of compounds times the number of nodes. That is linear for a fixed
selector, and termination is plain loop counting.

`tree` also indexes the elements by class, id and lowercase type name (`Tree::classes`, `ids`,
`types`). A selector one of whose compounds needs a name no element has matches nothing, and is
not run (`absent`); most of a big site's rules are like that on any one page. A compound that
needs a name is tried only on the elements that have it (`candidates`), the fewest of its names'.
Neither changes what matches. `run_css_tests.py` lets an id be the same as a class, so a lookup
in the wrong index fails it.

Functional pseudo-classes keep their lists in an array (`Selector::lists`), each list after the
one it is written in, so nothing recurses. A list is worked out as a set too, the innermost
first, and only when a compound that uses it has elements left to try. `:has()` goes the other
way: from the elements that match its last compound back to those the relative selector starts
at. So the cost stays linear in the document at any depth of nesting.

## Web fonts

`faces.rt` reads a sheet's `@font-face` rules (at most 64): the family, `font-weight` (bold at
600 and up), `font-style` (italic or oblique), and the `src` list's `url()`s with their `format()`s (`local()` is
skipped). `visual` keeps a `font-family` list whole, and once the page's sheets are known
`named_in` packs the first two of its names that an `@font-face` rule declares, before any
generic family, as hashes (31 bits each, FNV-1a of the lowercased name) in `Visual::web`.
`boxes` matches them against the faces the page loaded: the first that has a face wins, else
the generic family. Of a family's faces, one of the text's style (italic or upright) is taken
before one of its weight, as CSS Fonts orders them; italic text in an italic face isn't
slanted again. A declared face that failed to load still takes one of the two places,
and an installed font named before a web font is passed over (Chromium would use it). A hash
collision between two of the page's family names would pick the wrong face. `<font face>`
keeps its first two names, declared or not.

## Limits and deviations

- **Selectors:**
  - `:nth-child()`, `:nth-last-child()`, `:nth-of-type()` and `:nth-last-of-type()` take
    `An+B`, `odd` and `even`; the first two also `An+B of S`, with S any selector list. A and B
    are kept within 10^9.
  - `:is()`, `:where()`, `:not()`, `:has()` and `of S` take lists of complex selectors, `:has()`
    relative ones, inside each other to any depth. `:is()` and `:where()` are forgiving: what
    doesn't parse is left out of them. In the others it makes the whole selector invalid, as a
    `:has()` inside a `:has()` does. They weigh as Selectors 4 §17 says, `:where()` nothing.
  - `:lang(L)`: the nearest `xml:lang` or `lang` attribute, on the element or an ancestor, is L
    or starts with `L-`, ignoring case (an empty one is no language). The document's
    `Content-Language` isn't consulted.
  - Namespaces: `*|E` (any namespace) and `|E` (none), for elements and attributes. A named
    prefix needs `@namespace`, which isn't supported, so it makes the selector invalid.
  - `:scope` is the element a query runs on (`querySelector`, `matches`), and `:root` in a
    style sheet.
  - A pseudo-element browsers don't know (`::example`) makes the selector invalid; the ones
    they know, and any `::-webkit-` one, are kept. A `]` missing at the very end is taken as
    there.
  - `:link` and `:any-link` match an HTML `a` or `area` with an `href` (HTML §16.3.1; a `link`
    element is not one). `:enabled` and `:disabled` match the form controls, `optgroup`,
    `option` and `fieldset` by HTML's "disabled": their own `disabled` attribute, an `option`'s
    disabled `optgroup`, or a disabled `fieldset` around one, unless it is in that fieldset's
    first `legend`.
  - `:hover`, `:active`, `:focus`, `:focus-within`, `:focus-visible` and `:checked` match by
    marks the graphical browser puts on the copy of the document it draws (`state.rt`,
    attributes `hognose-state` and `hognose-checked`, as `hognose-scope` marks a shadow tree).
    Without them (the text browser, scripts' `matches()`), the user-action ones never match and
    `:checked` is the markup's: a checkbox or radio button with `checked`, an `option` with
    `selected`, or the first one of a menu that has none.
  - `:defined` (`forms.rt`) matches every element but the custom ones (a name with a hyphen, or
    an `is` attribute); on a page that came with scripts it may run, the graphical browser marks those as defined
    too, since `customElements.define` here doesn't upgrade them.
  - `:required`, `:optional`, `:read-only`, `:read-write`, `:placeholder-shown`,
    `:indeterminate`, `:default`, `:valid`, `:invalid`, `:in-range`, `:out-of-range` and `:open`
    (`forms.rt`) are the markup's, or for a control the reader changed what the graphical browser
    says it holds (`hognose-value`). Validity knows missing required values, addresses without
    `@`, URLs without a scheme and numbers out of range, not `pattern` or `step`.
  - `:nth-child(An+B of S)` takes a pseudo-element in `S`, as Chromium does; it matches nothing.
  - The other dynamic pseudo-classes (`:target`, `:visited`, `:autofill`, `:fullscreen`, ...)
    never match. Neither do pseudo-elements other than `::before`, `::after`, `::placeholder` and
    `::first-letter`.
- **Generated content** (`generated.rt`, for the graphical browser): `generate` adds to a copy
  of the document a stand-in element for each `::before` and `::after` whose `content` isn't
  `none` or `normal`, named `::before` or `::after` (a name no parser makes), as its element's
  first or last child, with the text. Selectors match a stand-in only through its
  pseudo-element, and aren't otherwise aware of it (it isn't a sibling or a child to them), so
  both cascades style it as the pseudo-element, inheriting from its element, and layout treats
  it as any element. A control whose `::placeholder` (or `::-webkit-input-placeholder`) a rule
  styles has a stand-in for it too, without text. A `::first-letter`'s stand-in
  is put where the letter is once the page is styled (`boxes::first_letter`). `content` takes strings, `attr()`, `counter()`, `counters()` and the
  quotes; images in it give nothing. The text browser
  doesn't show generated content.
- **Quotes** (CSS Generated Content 3 §3): `<q>` draws its quotes from the user agent's
  rules (`q::before{content:open-quote}`, `q::after{content:close-quote}`), below every author
  rule. The quotes nest: the depth goes up at each `open-quote` and `no-open-quote` and down at
  each close one, in document order; a close quote at depth 0 draws nothing. `quotes`
  (inherited, on elements and on the pseudo-elements, from style sheets and `style`
  attributes) is pairs of strings, a depth past the last pair taking the last, `none`, or
  `auto`, taken as English's “ ” ‘ ’ whatever the language. Tested in
  `tests/boxes/quotes.html`, boxes and pixels against Chromium.
- **Counters** (`counters.rt`, CSS Lists 3 §4): `counter-reset`, `counter-increment` and
  `counter-set`, from style sheets and `style` attributes, on elements and on `::before` and
  `::after`, applied in tree order (an element's, then its `::before`'s, its descendants', its
  `::after`'s). A counter belongs to its element's parent: it is seen by the element, its
  descendants and its following siblings, and a sibling's reset replaces it. `counters()`
  joins the nested ones, outermost first. Styles: `decimal`, `decimal-leading-zero`,
  `lower-`/`upper-alpha` and `-latin`, `lower-`/`upper-roman`, `disc`, `circle`, `square`,
  `none`; others count as `decimal`, as do values outside a style's range. Values stop at
  ±10⁹. Not done: the implicit `list-item` counter, and elements with `display: none` still
  count. Tested in `tests/boxes/counters.html`, boxes and pixels against Chromium.
  - Type selectors on SVG and MathML elements are compared ignoring case.
  - Quirks mode's case-insensitive classes and ids aren't implemented.
- **Rules:**
  - `@media` is evaluated by media type only: `all`, `screen` or none matches, and media features
    are taken to hold.
  - `@supports` (`src/supports.rt`) answers as Chromium does, so that a site takes the same one
    of its designs here: `not`, `and`, `or`, parentheses, `selector()` (one selector, nothing
    dropped from a forgiving list), `font-tech()`, `font-format()`, `at-rule()` and
    declarations. A declaration holds if Chromium has the property and every component of the
    value is of a kind, or a keyword, that it takes (`src/supports_names.rt`). What is inside a
    function, the order of components and most limits on their number aren't checked. It is yes
    for properties Hognose doesn't draw, too.
  - Other block at-rules, `@scope` among them, are skipped with their contents.
  - A declaration under one of the `-webkit-` names Chromium keeps for a standard property
    (`-webkit-flex`, `-webkit-margin-start`, ...) is one of that property (`src/alias.rt`).
- **Quadratic case:** `-of-type` pseudo-classes walk the siblings. 20,000 siblings that all have
  different tag names take 2.5 s.
- **Not yet:** `<link rel=stylesheet>` sheets come in B4, with networking. HTML presentational
  hints are covered only through the UA sheet (`align`, on div, p, headings, caption and table
parts only, as §15.3.3 has it; `nowrap`, `hidden`, list `type`). A `<th>` is centered only
when its parent's `text-align` is the initial `start` (§15.3.8; Chromium's
`-internal-center`), else it inherits. Form controls don't inherit
a bold or italic font, as Chromium's `font: -webkit-small-control` resets them.
