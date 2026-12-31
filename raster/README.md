# `raster`: a framebuffer and painting, in Rattle

What the GUI paints with: a canvas of `0x00RRGGBB` pixels, and filled rectangles, glyph coverage,
scaled images and runs of text drawn on it, alpha blended and clipped to a rectangle. The crate is
`#![total]`.

```
Canvas::new(width, height, rgb) -> Option<Canvas>   // up to 16384 a side, 2^24 pixels
canvas.clip(rect), canvas.unclip()
canvas.fill(rect, argb)
canvas.glyph(coverage, w, h, x, y, argb)
canvas.image(rgba, iw, ih, rect)                    // scaled bilinearly to fill rect
canvas.rounded(shape, inner, argb)                  // a rectangle with elliptical corners,
                                                    // less `inner` if given (a border)
canvas.image_in(rgba, iw, ih, rect, shape)          // an image clipped to such a shape
canvas.tiled(rgba, iw, ih, tile, area, repeat, clip) // tiles the size of `tile`, one at it,
                                                    // repeated across and/or down over area
canvas.masked(rgba, iw, ih, tile, area, repeat, clip, argb) // color argb through such tiles' alpha
canvas.gradient(shape, dx, dy, stops)               // a linear gradient over such a shape
canvas.gradient_repeat(shape, dx, dy, stops, repeat) // the same, its stops repeated if repeat
canvas.radial(shape, cx, cy, rx, ry, stops, repeat) // ellipses about (cx, cy), radii rx and ry
canvas.shadow(shape, sigma, argb, hole, inside)     // a blurred shadow outside (or inside) hole
text::text(canvas, font, cache, utf8, x_26_6, baseline, size, argb) -> pen x
```

## What is proved

- Totality: no panic, no overflow, no index out of bounds, and termination, whatever the
  coordinates and sizes (negative, huge, or past the canvas), and whatever the image or glyph
  buffers hold (too short is drawn as transparent).
- So every write is to a pixel of the canvas, also one that goes on with pixels it is given
  (`Canvas::resumed`: refused unless there are as many as the canvas has).
- A rounded pixel's coverage is at most 16 of its 16 sample points.

`warp` (what a group drew put where a 3 × 3 matrix maps it, for `transform`: turned, mirrored,
skewed, foreshortened, blended from the four pixels around each point) is total too; its
arithmetic is checked by the goldens, not proved against a definition.

Not proved: that drawing stays inside the clip, and that the arithmetic is the one below. The
tests check both.

Ten planted bugs check the proofs. The build refuses all ten:

- a pixel written one past the end of the canvas;
- an image texel's alpha read past the end of the pixels;
- a glyph's row loop that never moves on;
- text that trusts the UTF-8 decoder to move on, which nothing proves;
- a rounded pixel's coverage that counts a 17th sample point;
- a corner's ellipse test that squares an unbounded ratio (it can overflow);
- a gradient that divides by the distance between two stops in the same place;
- a gradient whose offset from the center isn't clamped before it is multiplied;
- a repeating gradient that wraps by a period that may be zero;
- a shadow's normal-distribution table read one past its end;
- a shadow that divides by a blur deviation that may be 0.

They are in `tests/planted_bugs.py`.

## The arithmetic

- Coordinates and sizes are clamped to ±2^40, then the rectangle is cut to the clip.
- Blending a channel at alpha `a`: `(s × a + d × (255 − a) + 127) / 255`.
- A glyph pixel's alpha: `(coverage × alpha + 127) / 255`.
- Images are premultiplied (`(c × a + 127) / 255`) and sampled at each drawn pixel's center,
  `((2x + 1) × iw × 256) / (2w) − 128` in 1/256 pixels, clamped to the image, with 8-bit
  bilinear weights. At the image's own size this copies it exactly. The result goes over the
  canvas: `p + (d × (255 − a) + 127) / 255`, at most 255.
- An opacity group, a turned element and a rounded clip keep the canvas before them (`kept.rt`),
  only the rows they may draw on.
- Text: UTF-8, with each malformed byte or cut-off sequence drawn as U+FFFD. Each glyph comes
  from the font's cache at the pen's 1/64-pixel shift, the pen moves by the glyph's advance and
  by the `kern` pair, scaled as FreeType scales kerning.
- Color glyphs (`emoji.rt`, a font with `CBLC`/`CBDT`): the glyph's PNG is decoded once, kept in
  the font's cache (the last 64), and drawn as an image into its box, the strike's bearings
  and size times the text's size over the strike's, rounded to whole pixels. A color font's
  run is first joined by its ligatures (`emoji_line.rt`, `Font::joined`).
- A knocked-out background (`knock.rt`, `background-clip: text`) is the canvas before mixed
  with the background by a white mask's green.
- Rounded shapes (`shape.rt`) are in 1/64 pixels. The radii are first scaled down together, by
  the smallest side over the sum of its two corners' radii (in 1/65536ths), until they fit
  (CSS Backgrounds §5.5). A pixel's coverage is how many of 16 points, on a 4 × 4 grid at
  `8 + 16k` 64ths across and down, fall inside the shape and outside `inner`; a point is inside a
  corner's ellipse when `(dx·1024/rx)² + (dy·1024/ry)² ≤ 1024²`. The color goes over the pixel
  at alpha `(alpha × coverage + 8) / 16`; an image clipped to a shape has its premultiplied
  channels and alpha scaled by `coverage / 16` first.
- Gradients (`gradient.rt`): the line runs through the shape's center along `(dx, dy)` (in
  1/65536ths), `w·|dx|/65536 + h·|dy|/65536` long. A pixel's place on it is
  `(ex·dx)/65536 + (ey·dy)/65536 + length/2` from its center's offset `(ex, ey)`, both
  products truncated toward 0. Its color is mixed, premultiplied, from the stops either side
  (a stop before an earlier one moves to it) with weight `(t − a) × 256 / (b − a)`:
  `(p × (256 − f) + q × f + 128) >> 8` a channel. It goes over the pixel as an image does, times
  the shape's coverage.
- Shadows (`shadow.rt`): without blur, the shape's coverage. With a deviation σ, the alpha is
  the Gaussian blur of the shape's rectangle (its corners aren't rounded by the blur):
  `Φ((x1 − p)/σ) − Φ((x0 − p)/σ)` across times the same down, at the pixel's center, with Φ
  from a table at σ/16 steps over ±4σ in 1/65536ths, linearly between them, all products
  `a × b / 65536`. An outer shadow is scaled by the part of the pixel outside the hole, an inset
  one is `1 −` that blur, inside the hole.

## How it is tested

`paint` is a small CLI that runs a drawing script from stdin and prints the canvas as a PPM (its
header comment has the commands). `tests/run_raster_tests.py` writes random scripts and draws
each with a numpy model of the arithmetic above too, using FreeType for the glyphs. Coordinates
are often off the canvas or the clip, some sizes are negative or 2^41, and the text includes
malformed UTF-8.

- 400 scripts (650,057 pixels), with rounded fills, rings, images clipped to shapes,
  gradients (up to 19 stops, any direction) and shadows (outer and inset, blurred or not) among
  them: every pixel matches.

A 1280×800 page with 45 lines of text over a blended fill paints in 35 ms.
