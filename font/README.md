# `font`: TrueType fonts, in Rattle

The browser's font reader and glyph rasterizer. Untrusted font bytes go in; glyph ids, metrics,
kerning and anti-aliased glyph bitmaps come out. The crate is `#![total]`: no panic, overflow or
out-of-bounds index, and every function returns, on any input.

```
parse(bytes) -> Result<Font, Error>        // Error: Invalid | Unsupported
font.glyph(code point) -> glyph id          // cmap formats 0, 4, 6 and 12
font.metrics(glyph) -> (advance, lsb)       // hmtx, in font units
font.kerning(left, right) -> i32            // kern format 0, else GPOS, in font units
font.attachment(prev, mark, to_mark)        // GPOS mark-to-base/mark-to-mark offset, font units
outline(font, glyph, scale) -> Outline      // glyf: simple and composite glyphs
render(font, glyph, size, shift) -> Bitmap  // coverage bytes, as FreeType draws it unhinted
glyph_skia(font, glyph, size, shift, italic) -> Bitmap  // the same, by Skia's edges
Cache::new().glyph(font, glyph, size, shift) -> &Bitmap
```

`size` is in 1/64 pixels per em and `shift` moves the pen right by 1/64 pixels (0 to 63), so
text can be placed at fractions of a pixel.

## What is proved

- Totality, for every input: no panic, no overflow, no index out of bounds, and termination.
  A malformed font gives glyph 0, zero metrics or an empty outline, never a crash.
- Limits that keep a hostile font cheap: at most 65,536 points in an outline, 512 components,
  composites nested 8 deep, and 4,194,304 pixels in a bitmap. A composite glyph that includes
  itself stops at the component limit.

Five planted bugs check these proofs. The build refuses all five:

- a composite glyph that includes itself, followed forever;
- a kerning search that can stop narrowing;
- a component's matrix applied one point past the end;
- a line's walk from cell to cell with no bound;
- an overlapping glyph's samples added one pixel past the bitmap.

They are in `tests/planted_bugs.py`.

What isn't proved is that the bitmaps are the right ones. The tests check that, against FreeType.

## What it does

- **Tables.** `head`, `hhea`, `maxp`, `cmap`, `hmtx`, `loca`, `glyf`, `CFF ` and `kern`. A
  font with only bitmaps is refused as unsupported. A collection (`ttcf`) is read as its first
  font.
- **WOFF 1.0** (`woff.rt`, total): a file that starts `wOFF` is unwrapped into the TrueType or
  CFF font it holds, each table inflated by the verified zlib decoder (`third_party/zlib/zip`)
  where it is compressed and its length checked, then read as any other font. The font made is
  at most 32 MiB. Without a `kern` table, kerning comes from `GPOS` (see below).
- **WOFF2** (`woff2.rt`, total): a file that starts `wOF2` has its tables decompressed from
  one Brotli stream (the `brotli` crate) and its transformed tables rebuilt: `glyf` from its
  seven streams (contour counts, point counts, flags, coordinate triplets, components,
  bounding boxes with their bitmap, instructions), `loca` from the glyphs' offsets, and `hmtx`
  from its advances and the glyphs' xMin where its left side bearings are left out. The
  rebuilt `glyf` has the original outlines but not always its bytes (flags are written
  without repeats). Collections (`ttcf` flavour) are refused, as is a font over 32 MiB.
  `brotli` is total but its decoding is tested, not proved.
- **Mark attachment** (`gpos.rt`): the MarkBasePos, MarkLigPos and MarkMarkPos subtables
  (lookup types 4, 5 and 6, also behind extension lookups) of every script's `mark` and
  `mkmk` features. For a mark after a base glyph or a ligature, or after a mark it stacks on,
  the first subtable covering both gives the offset that puts the mark's anchor on the
  other's anchor for its class; on a ligature, the anchor of the component the mark belongs
  to, or of the last component when it names none (as HarfBuzz does). Anchor contour points
  and device tables are not read. `raster::text` draws an attached mark there instead of at
  the pen; a zero width joiner after a ligature moves its marks on to the next component.
  `run_font_tests.py` checks the offsets of marks on bases, on every component of ligatures,
  and on marks against fontTools' reading of the same subtables (DejaVu Sans: 4,900 pairs;
  FreeSerif: 16,300; none wrong). Three planted bugs (type 5 not read, the component
  ignored, a ligature anchor read from the wrong table) are each caught.
- **CFF outlines** (`cff.rt`, fonts that start `OTTO`). The `CFF ` table's INDEXes and DICTs
  are read to find the glyph's charstring, its local and global subroutines, and for a
  CID-keyed font its Font DICT (FDSelect formats 0 and 3). The Type 2 charstring is run as
  FreeType's unhinted CFF driver runs it: 16.16 numbers, the width found by the first operator
  that clears the stack, stem hints counted so `hintmask` and `cntrmask` skip their bytes, the
  path operators (lines, curves and flex) into a cubic outline in font units, and each contour
  closed as `ps_builder_close_contour` closes it. It runs with a stack of 48, subroutine calls
  10 deep and a budget of 2^20 operators, so a charstring that loops is cut off. The Font
  matrix isn't applied (fonts whose matrix isn't the identity at their `unitsPerEm` are drawn
  at the wrong size), and CFF2 (variable OpenType) isn't read.
- **cmap.** The best subtable: Unicode format 12, then format 4, then formats 6 and 0, then the
  Mac Roman one.
- **kern.** The first horizontal format 0 subtable, searched by binary search.
- **GPOS kerning** (`gpos.rt`), for a font without a `kern` table (a font with one is kerned by
  it, as before): the pair adjustments (PairPos formats 1 and 2, also inside extension lookups)
  of the lookups its `kern` features name, as HarfBuzz applies them to a pair: lookups in
  lookup-list order, the first subtable of each that applies, their adjustments added. Only the
  first glyph's `XAdvance` is read; lookup flags, device tables, and the script and language a
  feature is listed under are not (every `kern` feature counts). At most 256 subtables.
- **Outlines.** Simple glyphs (flags with repeats, coordinate deltas) and composites (offsets,
  point matching, scale, x and y scale, and 2×2 matrices, `SCALED_COMPONENT_OFFSET` and
  `USE_MY_METRICS`).
- **Rendering**, without hinting, by FreeType 2.13's arithmetic, so the bytes match:
  - points scaled with `FT_MulFix`; each component scaled, then transformed, then moved by its
    scaled offset, in the order `TT_Process_Composite_Component` uses;
  - the outline moved so its first phantom point (box left less left side bearing) is the
    origin; the advance is the difference of the scaled phantom points;
  - the box floored and ceiled to whole pixels;
  - conics cut by forward differences (`gray_render_conic`), lines walked through cells
    (`gray_render_line`, the 64-bit version), and the sweep with the non-zero rule;
  - a glyph whose flags say its contours overlap drawn at 4× and averaged down, as
    `ft_smooth_raster_overlap` does (up to 262,144 pixels; a larger one is drawn at 1×).
- **Rendering as Skia does** (`edges.rt`, `render_skia`), which is how Chromium draws text and what
  `raster` uses: the curves are cut into lines at Skia's steps, ending at whole quarters of a
  pixel vertically, and the area they close off is added up by the same sweep. Within a few levels in
  255 of Skia's own.
- **Cache.** 1,024 slots, direct mapped by glyph, size and shift.

Hinting (the bytecode interpreter and the CFF hinter), variable fonts (`gvar`, CFF2) and color glyphs are not done.

Shaping with `GSUB` (Devanagari's conjuncts, reph and matras) is the `shaping` crate's, over
the table offsets `Font` keeps (`gsub`, `gdef`) and `gpos::coverage` and `gpos::class`; its
marks and reph are placed here, by the `abvm` and `blwm` features' attachments as well as
`mark` and `mkmk`'s. `run_font_tests.py` checks a font with Devanagari glyph for glyph against
HarfBuzz (`glyphdump shape`).

## How it is tested

`glyphdump` is a small CLI over the crate. It reads a command line, then the font file, from
stdin:

```bash
(echo "render 1024 0 65 66"; cat DejaVuSans.ttf) | bazel-bin/glyphdump/glyphdump
```

prints, per glyph, `left top width height advance` and then the coverage bytes. `metrics CP...`
and `kern CP CP...` print what the tables say.

- `tests/run_font_tests.py FONT...` checks metrics and kerning against fontTools and bitmaps
  against FreeType (freetype-py's build, `FT_LOAD_NO_HINTING`, gray), and that a font without
  TrueType outlines is refused. Each font is checked again as WOFF (fontTools writes it), and
  a WOFF cut in half must be refused. Bitmaps are drawn at 10 sizes from 8 to 96 pixels and 2 pen
  shifts, and must match byte for byte. Each is drawn twice; the second comes from the cache.
  On 111 TrueType fonts (the system's DejaVu, Liberation, FreeFont, Carlito, Caladea, JetBrains
  Mono and OpenSymbol, and 54 Google Fonts families' files such as IBM Plex, Crimson Pro and
  Geist Mono), all pass:
  - metrics of 182,999 code points;
  - kerning of 198,610 pairs in the 20 fonts with a `kern` table;
  - for a font without one, `GPOS` kerning of every printable ASCII pair and 3,000 random
    Latin pairs, against HarfBuzz (uharfbuzz) shaping the pair with only `kern` on: the 80
    system fonts that kern only in `GPOS` (Inter and Inter Display, Carlito, Caladea, Loma and
    others), each also as WOFF, 1,892,454 pairs, all equal;
  - 637,460 bitmaps, every one identical to FreeType's;
  - the color emoji font (bitmaps only, `cbdt.rt`): metrics of its 1,494 code points, and
    every glyph's image (its strike, size, bearings and PNG bytes) at 16, 48 and 300 px, 11,802
    images, all equal to fontTools'; and again with a second strike at half the size, so the
    strike each size takes is checked; and its `ccmp` ligatures (`gsub.rt`, read only for a
    color font): every one of its 3,993 sequences (and a few with selectors or nothing to
    join) joined as HarfBuzz joins them.
- The same test over the 47 CFF fonts on the test machine (Inter and Inter Display in 36
  weights and styles, the four Loma faces, and seven Unifont fonts, which are CID-keyed): metrics
  of 458,898 code points, and 353,580 bitmaps, every one identical to FreeType's.
- `tests/run_woff2_tests.py` makes WOFF2 files of 40 installed fonts (TrueType and CFF) with
  fontTools, with its default transforms, with `hmtx` transformed too, and with none: 111
  files. For each, the metrics of up to 400 code points and the bitmaps of up to 400 glyphs at
  two sizes are the same as the original font's, and the font `glyphdump sfnt` rebuilds holds
  what fontTools' own decoder reads (every glyph's points, on-curve flags, contours, bounding
  box, components and instructions, and every other table byte for byte), with the metrics of
  the original. 300 fuzzed WOFF2 files: no crash. Planted bugs each caught: a triplet's sign,
  255UInt16's code 254, short `loca` offsets not halved, `hmtx` side bearings, a composite's
  scale size, the on-curve bit, a computed bounding box, glyphs not aligned, and the `glyf`
  transform version. `webfonts-woff2.html` has every box within 1 px of Chromium's.
- `tests/run_font_fuzz.py FONT...` mutates fonts (cut to printable ASCII, with most mutations in
  the tables the crate reads) and draws every glyph of each. 30,000 cases: no crash, no hang
  and no malformed output. Where FreeType also loaded every glyph (11,180 cases), every bitmap
  matched in 9,742. Over CFF fonts (Loma and Inter), 2,000 cases: no crash, no hang and no
  malformed output; where FreeType also loaded every glyph (560 cases), every bitmap matched in
  552.

Both need freetype-py, fonttools and numpy, at the versions in `tests/requirements.txt`.
