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
text::text(canvas, font, cache, utf8, x_26_6, baseline, size, argb) -> pen x
```

## What is proved

- Totality: no panic, no overflow, no index out of bounds, and termination, whatever the
  coordinates and sizes (negative, huge, or past the canvas), and whatever the image or glyph
  buffers hold (too short is drawn as transparent).
- So every write is to a pixel of the canvas.

Not proved: that drawing stays inside the clip, and that the arithmetic is the one below. The
tests check both.

Four planted bugs check the proofs. The build refuses all four:

- a pixel written one past the end of the canvas;
- an image texel's alpha read past the end of the pixels;
- a glyph's row loop that never moves on;
- text that trusts the UTF-8 decoder to move on, which nothing proves.

They are in `tests/planted_bugs.py`.

## The arithmetic

- Coordinates and sizes are clamped to ±2^40, then the rectangle is cut to the clip.
- Blending a channel at alpha `a`: `(s × a + d × (255 − a) + 127) / 255`.
- A glyph pixel's alpha: `(coverage × alpha + 127) / 255`.
- Images are premultiplied (`(c × a + 127) / 255`) and sampled at each drawn pixel's center,
  `((2x + 1) × iw × 256) / (2w) − 128` in 1/256 pixels, clamped to the image, with 8-bit
  bilinear weights. At the image's own size this copies it exactly. The result goes over the
  canvas: `p + (d × (255 − a) + 127) / 255`, at most 255.
- Text: UTF-8, with each malformed byte or cut-off sequence drawn as U+FFFD. Each glyph comes
  from the font's cache at the pen's 1/64-pixel shift, the pen moves by the glyph's advance and
  by the `kern` pair, scaled as FreeType scales kerning.

## How it is tested

`paint` is a small CLI that runs a drawing script from stdin and prints the canvas as a PPM (its
header comment has the commands). `tests/run_raster_tests.py` writes random scripts and draws
each with a numpy model of the arithmetic above too, using FreeType for the glyphs. Coordinates
are often off the canvas or the clip, some sizes are negative or 2^41, and the text includes
malformed UTF-8.

- 400 scripts (613,556 pixels): every pixel matches.

A 1280×800 page with 45 lines of text over a blended fill paints in 35 ms.
