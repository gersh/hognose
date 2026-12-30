# shaping

OpenType shaping with a font's `GSUB`, for Devanagari (`deva.rt`) over a small lookup engine
(`lookups.rt`). `raster::text` calls it for each run of Devanagari it draws or measures, so
`boxes` (layout, painting, find, hit testing) gets conjuncts, the reph and the pre-base matra.
Canvas text (`fillText`) lays characters out on its own and isn't shaped yet.

`simple.rt` shapes a word of any other left-to-right font text with the features asked for
(`liga`, `dlig`, the figure features and so on), each lookup in lookup order; `boxes::features`
calls it and keeps the glyphs that result as private-use characters from U+100000.

## What it does

- **Script and features.** The font's `dev2` script (the new Indic model), else `deva` (the
  old one: the halant moves after the last consonant, and pre-base consonants don't take
  `blwf`), else `DFLT` or `latn`; the default language system's features.
- **Text made ready** as HarfBuzz's normalizer makes it: dotted circles for vowel signs
  Unicode forbids after an independent vowel, nukta letters decomposed (all but RRA) and
  composed again where HarfBuzz does, marks in canonical order.
- **Syllables** by HarfBuzz's Devanagari machine; a broken one (starting with a mark) gets a
  dotted circle.
- **Reordering**, initial and final, as `hb-ot-shaper-indic.cc` does it for Devanagari.
- **Stages.** `locl`+`ccmp`; then `nukt`, `akhn`, `rphf`, `rkrf`, `pref`, `blwf`, `abvf`,
  `half`, `pstf`, `vatu`, `cjct` one by one, each to the glyphs with its bit; then `init`,
  `pres`, `abvs`, `blws`, `psts`, `haln`, `calt`, `clig`, `liga`, `rclt`, `rlig` together in
  lookup order. Each syllable is shaped on its own.
- **Lookups**: types 1, 2, 4, 5, 6 (formats 1 to 3) and 7; flags 2, 4, 8, mark attachment
  classes and mark filtering sets (`GDEF` 1.2). A ligature's components and a context rule's
  input glyphs must have the feature's bit.

Not done: lookup types 3 and 8, context lookups nested in context lookups, `GPOS` `dist`,
cross-syllable `liga`/`calt`, other Indic scripts (their categories and positions differ).

## How it is tested

`tests/run_font_tests.py` (`check_devanagari`): 40 words and 1,500 random sequences, through
`glyphdump shape`, glyph for glyph against HarfBuzz, on each font given that has Devanagari
and `GSUB`, and on a copy without `dev2` (so by `deva`). FreeSerif and FreeSans are the
browser's fallback fonts with Devanagari.
