# `webp`: a WebP decoder, in Rattle

Untrusted bytes go in, RGBA pixels come out (RFC 9649). The crate is `#![total]`: no panic,
overflow or out-of-bounds index, and every function returns, on any input. `image` calls it.

```
is(bytes) -> bool                 // starts as a WebP file does
decode(bytes) -> Option<Picture>  // width, height, rgba; at most MAX_PIXELS pixels
```

## What it does

- **The container** (`lib.rt`): simple files and extended ones (`VP8X`), alpha
  from an `ALPH` chunk, plain or compressed, with its filters. Of an animation, the first
  picture, on its canvas. Color profiles and metadata are passed over.
- **Lossless** (`lossless.rt`): prefix codes and their groups, backward references, the color
  cache, and the predictor, color, subtract-green and color-indexing transforms.
- **Lossy** (`vp8.rt`, `predict.rt`, `blocks.rt`, `filter.rt`; RFC 6386): a VP8 key frame, with
  its segments, partitions, predictions, transforms and both loop filters. Color is
  brought up to full size and made RGB as libwebp does (`color.rt`).

What is proved is totality. That the pixels are the right ones is tested.

## Tests

`python3 tests/run_image_tests.py --webp` has Pillow (libwebp) write 387 files: sizes from
one pixel, lossy at several qualities and filter strengths, lossless, with and without alpha,
animated and cut off. Every one decodes to Pillow's pixels exactly, or is refused by both.
