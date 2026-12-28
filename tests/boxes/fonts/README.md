Fonts for `webfonts.html`, cut down to printable ASCII with fontTools' `pyftsubset`
(`--unicodes=U+20-7E --no-hinting`; `serif` also `--layout-features=''`, so that it isn't
kerned):

- `serif.ttf`: FreeSerif (GNU FreeFont, GPL with the font exception, as in
  `third_party/freefont`); `serif.woff` is the same font as WOFF 1.0, written by
  `woff()` in `tests/run_gui_tests.py`.
- `bold.woff`: DejaVu Serif Bold (the DejaVu fonts' free license), as WOFF 1.0 the same way.
- `kern.woff`: Inter Regular (SIL Open Font License), with only its `kern` feature
  (`--layout-features='kern' --flavor=woff`): CFF outlines, kerned only in `GPOS`.
- `italic.woff`: FreeSans Oblique (GNU FreeFont, as `serif`), with no layout features, the
  italic face of the page's "Web Serif".

For `webfonts-woff2.html`, the same fonts as WOFF2, written by fontTools (`woff2.compress`):
`serif.woff2` and `kern.woff2` with the default transforms (`glyf` and `loca`; `kern` has CFF
outlines, so none), `bold.woff2` with `hmtx` transformed too, and `italic.woff2` with none.

For `devanagari.html`, FreeSerif (`deva.woff`) and FreeSans (`devasans.woff`) cut down to
printable ASCII and Devanagari with every layout feature kept (`--unicodes=U+20-7E,U+0900-097F,
U+200C-200D,U+25CC --layout-features='*' --no-hinting --flavor=woff`), so that both browsers
shape the text with the same `GSUB` and `GPOS`.
