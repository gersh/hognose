# `image`: PNG, GIF, JPEG and WebP decoders, in Rattle

The browser's image decoders. Untrusted bytes go in, RGBA pixels come out. The crate is
`#![total]`: no panic, overflow or out-of-bounds index, and every function returns, on any input.

```
decode(bytes) -> Result<Image, Error>   // sniffs PNG, GIF87a/89a, JPEG or WebP
Image { width, height, rgba }           // rgba: width × height × 4 bytes, rows top to bottom
Error: Unknown | Invalid | TooLarge | Unsupported
```

## What is proved

- Totality, for every input: no panic, no overflow, no index out of bounds, and termination.
- The shape of every image returned. Each decoder ends in `image`, the only constructor, whose
  contract every `Ok` result carries:
  - `0 < width` and `0 < height`;
  - `width × height ≤ MAX_PIXELS` (16,777,216);
  - `length rgba ≡ width × height × 4`.

  A caller can index the pixels without checks of its own.
- PNG's inflate is Rattle's verified zlib (`third_party/zlib`), proved to decode as RFC 1950/1951
  says.

Eight planted bugs check these proofs. The build refuses all eight:

- an RGBA buffer of 3 bytes a pixel;
- a pixel limit twice as large;
- a CRC that reads past the file;
- a PNG unfilter loop that never moves on;
- LZW reading past the image data;
- LZW tables read one past their end;
- a JPEG scan that stops moving once its data runs out;
- a lossless JPEG's samples read past the end.

They are in `tests/planted_bugs.py`.

What isn't proved is that the pixels are the right ones. The tests check that, against Pillow.

## What it does

- **PNG.**
  - Every color type and bit depth, and Adam7 interlacing.
  - All five filters.
  - `PLTE`, and `tRNS` for gray, RGB and palette images.
  - The CRC is checked on every chunk.
  - `IDAT` chunks must be consecutive.
  - An unknown critical chunk is refused as unsupported.
  - 16-bit samples keep their high byte.
  - Gamma and color chunks are ignored.
- **GIF.**
  - The first frame only, drawn on the logical screen.
  - LZW with codes up to 12 bits, interlacing, and the transparent index from the graphic control
    extension.
  - A frame past the pixel limit is left out.
- **JPEG.**
  - Baseline, extended (8-bit) and progressive Huffman-coded files, and lossless (SOF3)
    unsubsampled ones.
  - Gray, YCbCr and RGB, with any sampling factors up to 4, and restart markers.
  - It decodes the way libjpeg-turbo's C code does: its integer IDCT and range-limit table,
    16-bit coefficients, fancy upsampling and YCbCr constants.
  - It also handles corrupt data as libjpeg does: a bad Huffman code, a coefficient index past
    63, and data that ends before a restart. A truncated file shows what was decoded.
  - Refused as unsupported: arithmetic coding, 12- and 16-bit samples, hierarchical files,
    CMYK/YCCK, and subsampled lossless files.
- **WebP** is the `webp` crate's (`webp/README.md`).

## Tests

`imgdump` (in `imgdump/`) prints `W H` and the RGBA bytes, or `error KIND`.

- `tests/run_image_tests.py DIR...` compares every file's pixels with Pillow's.
  - Pillow's 16-bit samples are cut to their high byte.
  - Fully transparent pixels compare equal whatever their color.
  - The reference is libjpeg-turbo's C path (`JSIMD_FORCENONE=1`). Its SIMD IDCT saturates
    where the C code doesn't, which shows only on corrupt data.
  - A JPEG Pillow refuses as truncated is compared with Pillow's `LOAD_TRUNCATED_IMAGES`.
  - Results:
    - PNG: 335/335 of image-png's PngSuite, pngsuite-extra and bugfixes, plus libpng's
      `contrib/testpngs` (with `badpal` and `crashers`). Corrupt `x*` files must be refused.
    - GIF: 37/37 of Pillow's test GIFs, and one known difference: `decompression_bomb.gif`,
      whose frame is past the pixel limit, so this crate shows an empty canvas where Pillow
      refuses the file.
    - JPEG: all 56 of Pillow's test JPEGs, and 6 of libjpeg-turbo's 7 `testimages`. The
      seventh, `testimgari.jpg`, is arithmetic-coded and refused.
- `tests/run_image_fuzz.py DIR...` mutates those files (bit flips, overwrites, inserts, deletes,
  truncation). Every case must exit cleanly with well-formed output. 30,000 cases passed. Of the
  4,046 mutated files that both decoders decoded to the same size, 3,725 had the same pixels too.
- Speed: a 2048×1536 JPEG takes 0.18 s against Pillow's 0.09 s, and a 3 MP PNG takes 0.18 s
  against 0.13 s.

The test images aren't vendored: get them from libpng (`contrib/pngsuite`, `contrib/testpngs`),
image-png (`tests/`), Pillow (`Tests/images`) and libjpeg-turbo (`testimages`).
