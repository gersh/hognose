# Images, then a graphical browser

The text browser shows pages in a terminal. This plan adds images, then a graphical browser
that draws pages as pixels, in a window (X11) or over VNC. Everything that touches untrusted
bytes, such as image files, font files, pages and protocol messages from the display, is
written in Rattle and proved. Phases end with a check-in, as before.

## Decisions

- **Display: both VNC and X11.** The browser speaks the protocols itself, over sockets, in
  `#![never_panics]` code. It can't start other processes, and Rattle's standard library has TCP
  and Unix sockets but no GUI toolkit.
  - VNC (RFB 3.8) comes first: on a Mac, Docker's port 5900 opens in the built-in Screen Sharing
    (`vnc://localhost:5900`), with nothing to install.
  - X11 (the core protocol, over `/tmp/.X11-unix/X0` or TCP) gives a real window on a Linux
    desktop.
  - Both draw the same framebuffer.
- **Text: a TrueType rasterizer.** It parses `glyf` outlines, and CFF later, with `cmap`, `hmtx`,
  `kern` and `GPOS` pair kerning, and rasterizes with anti-aliasing. It must be total on every
  font file, since web fonts are untrusted too. The default fonts are DejaVu Sans, Serif and
  Sans Mono, which have a permissive license and are bundled.

## Phases

| Phase | What | Proved | Checked against |
|---|---|---|---|
| I1 | `image` crate: PNG (every color type and bit depth, Adam7, `tRNS`, gamma ignored), GIF (LZW, the first frame), JPEG (baseline and progressive, 4:4:4/4:2:2/4:2:0, restart markers, CMYK refused) | total; the output is `width × height` RGBA, under a pixel limit; PNG's inflate is Rattle's zlib, proved correct against RFC 1950/1951 | PngSuite (libpng's `contrib/pngsuite`), libjpeg-turbo's test images and GIFs, all pixel for pixel against Pillow; fuzzed files against Pillow; planted bugs |
| I2 | Images in the text browser: `<img>` fetched (cookies, `Referer`), `width`/`height`, `alt`; drawn as half-block true-color cells with `--ansi`, or `[alt]` | total (scaling, cell packing) | render goldens; a loopback page of images |
| G1 | `raster`: framebuffer, clipped fills and blits, bilinear scaling, alpha blending. `font`: the TrueType parser and rasterizer, a glyph cache | total | glyphs against FreeType (via Pillow's `ImageFont`), within a coverage tolerance; fuzzed fonts |
| G2 | `boxes`: CSS layout in pixels. The box model (margins, borders, padding, `width`/`height`, `min`/`max`), block and inline formatting with real font metrics, line breaking, `text-align`, lists, tables, images inline, `background-color`, borders, `display: none`/`inline-block`, scrolling | total | screenshot goldens; property tests on random documents (boxes nest and don't overflow the page) |
| G3 | `vnc`: an RFB 3.8 server (raw and copy-rect encodings, then ZRLE), pointer and keyboard events. The GUI shell: an address bar, back and forward, reload, scrolling, clicking links, typing into fields, live scripts | the protocol parser total; the server `#![never_panics]` | a Python RFB client driving sessions (clicks, typing, screenshots) against the loopback site |
| G4 | `x11`: the core protocol client (connect with MIT-MAGIC-COOKIE-1 from `~/.Xauthority`, `CreateWindow`, `PutImage` in strips, `Expose`, key and button events, the keyboard map) | the reply/event parser total; the client `#![never_panics]` | sessions on Xvfb, with screenshots via `xwd` |
| G5 | Polish: page zoom, find, `:hover`, cursor shapes, more CSS (`float`, `position`), CFF fonts, animated GIFs | | |

## The proof boundary

- **Inside:** decoding every image and font file; layout; painting; parsing every message from
  the VNC client or the X server. A malformed PNG, font or X reply can't crash the browser or
  write outside the framebuffer.
- **Outside:** the VNC viewer and the X server are other programs. What they draw is up to them.
- **Not proved:** that the decoders match the formats' specs pixel for pixel (except inflate, which
  Rattle's zlib proves), that glyphs look like FreeType's, and that layout follows CSS. The test
  suites check these.

## Results

(Filled in as phases finish.)

- G4: `gui --x11` and the `x11` crate (`#![total]`): setup with MIT-MAGIC-COOKIE-1, a window
  with WM_DELETE_WINDOW, PutImage in strips of only what changed, keys through the keyboard map,
  buttons, motion, exposure and new sizes, the CLIPBOARD selection both ways, and the
  pointer's shape over links and fields and by CSS `cursor`. `tests/run_x11_tests.py` on Xvfb, 12
  cases, eight planted bugs caught. Screenshots are read back
  with GetImage, not `xwd`.

**I1, the `image` crate (done).**
- Proved: totality, and that every image returned is `width × height` RGBA under the pixel
  limit. Inflate is Rattle's verified zlib, vendored, cut to decompression only.
- Tested pixel for pixel against Pillow:
  - PNG 335/335;
  - GIF 37/37, plus 1 known difference: a frame past the pixel limit;
  - JPEG 62/62, plus 1 known difference: an arithmetic-coded file, refused.
- 30,000 fuzzed files with no crash, no hang and no malformed output.
- 8 planted bugs, all refused.
- Beyond the plan: lossless JPEG; libjpeg's handling of corrupt and truncated data.
- The JPEG reference is libjpeg-turbo's C path, since its SIMD IDCT saturates on corrupt data.
- Speed is within 2× of Pillow.

**I2, images in the text browser (done).**
- With `--ansi`, `browse` fetches a page's images (up to 32, with its cookies) and draws each as
  half-block cells in 24-bit color.
  - Size: from `width` and `height`, at most the page width and 40 lines.
  - Scaling: alpha-weighted box averaging.
  - An image under 24 pixels either way keeps its `alt` text, so icons don't break up text.
- Drawing is in the `layout` crate and total. One planted bug, a drawing loop that never moves
  on, is refused.
- 16 loopback cases read the colors back from the SGR sequences. The render, net, pager,
  layout-property, live and cookie suites still pass.
- Not done:
  - `Referer`, which needs a change to the request builder and the https helper's protocol;
  - `srcset` and `data:` URLs;
  - images that a live page's scripts add after load. Those show their `alt` text.

**G1, fonts and painting (done).**
- `font`: TrueType `cmap` (formats 0, 4, 6, 12), `hmtx`, `kern` (format 0), `glyf` (simple and
  composite glyphs, point matching, all transform kinds), a rasterizer and a glyph cache. Total.
- The rasterizer follows FreeType 2.13's unhinted arithmetic step by step (`FT_MulFix` per
  component, phantom points, `gray_render_conic`, `gray_render_line`, the sweep, and 4×
  oversampling for glyphs flagged as overlapping), so the plan's coverage tolerance became 0:
  - 111 fonts (system fonts and 54 Google Fonts files): 637,460 bitmaps at 10 sizes and 2 pen
    shifts, all byte for byte identical to FreeType's;
  - metrics of 182,999 code points and 198,610 kerning pairs, all as fontTools reads them;
  - CFF and bitmap-only fonts refused as unsupported.
- 30,000 fuzzed fonts with no crash, no hang and no malformed output.
- `raster`: a canvas with clipped, alpha-blended fills, glyphs, bilinear-scaled images and UTF-8
  text with kerning. Total; every write is inside the canvas. 400 random scripts match a numpy
  model pixel for pixel. Staying inside the clip is tested, not proved.
- 9 planted bugs (5 in `font`, 4 in `raster`), all refused.
- The DejaVu fonts are bundled in `third_party/dejavu` with their license.
- Not done: hinting, GPOS kerning, variable fonts, CFF (planned for G5).

**G2, pixel layout (done).**
- `visual`: the cascade and computed values of the box properties the `css` crate leaves out
  (colors, `font-size` and `font-family`, `line-height`, margins, padding, borders, sizes and
  their limits, `box-sizing`, `border-spacing`, `vertical-align`), their shorthands, the
  CSS-wide keywords, and HTML's presentational attributes. Total.
- `boxes`: layout in 1/64 pixels in passes over a box tree (intrinsic widths up, used widths
  down, lines and heights up with margin collapsing, then places), and a display list painted on
  a `raster::Canvas`. Block and inline formatting with the fonts' metrics, line breaking,
  `text-align`, `line-height`, `vertical-align`, inline-blocks, images, lists, tables (colspan,
  captions, spacing, row groups), borders with Chromium's inset/outset shading, backgrounds,
  `display: none`, scrolling. Total.
- Against Chromium (`getBoundingClientRect` of every element, within 1 px): 6 hand-written pages
  at 800 and 360 px, 12/12; 600 random documents, 575/600 pages and 41,837/42,836 elements.
- Property tests, no browser: 2,100 random, fitting and extreme documents; boxes start inside
  their parents, stack, stay on the page, and in fitting documents nest and don't overflow it;
  extreme lengths, depth and widths finish in range. 0 failures.
- Screenshot goldens of the hand-written pages; 99.9% of pixels match Chromium's screenshots
  within a tolerance (the rest is anti-aliasing, hinting and italics).
- 5 planted bugs (2 in `visual`, 3 in `boxes`), all refused.
- Changes made on the way: text widths sum unrounded advances (Chromium does; rounding each
  glyph made long monospace lines overflow), and `paint` keeps a glyph cache per face.
- Not done: floats, positioning, `overflow`, italic faces, justification, row spans, fixed
  table layout. Not yet in a window: that is G3.

**G3, the browser over VNC (done).**
- `vnc`: the server side of RFB 3.3, 3.7 and 3.8: the handshake with no security or VNC
  Authentication (DES), the client's messages buffered until whole and bounded, and updates in
  Raw, CopyRect and ZRLE in any true-colour pixel format. Total, whatever a client sends.
- `vncdump` plays a session from a script, and `tests/rfb.py` is a client written from RFC 6143:
  901 cases with `--fuzz 600` (versions × passwords, 9 pixel formats × 4 encoding sets, refusals,
  random scripts and junk), all passing.
- `loader`: the page machinery (fetching, scripts, sheets, images) moved out of `browse`, so both
  browsers share it. Every `browse` suite passes after the move.
- `boxes` gained form controls (text fields, checkboxes, radio buttons, buttons, selects and
  textareas, sized and painted as Chromium does, with live values and a caret) and hit testing
  (`elementFromPoint`: 98.0% of 780,000 points agree with Chromium). The forms page joins the
  hand-written ones: 14/14 layouts and 512/512 elements within 1 px; random documents unchanged.
- `jsdom` gained two events for a graphical browser's typing: a keystroke's new value (an
  `input` event, no submission) and Enter in a field (the form is sent).
- `shell`: keysyms, editing a field's text, the bar (back, forward, reload, the address), and
  the bands of rows that differ between two frames. Total.
- `gui`: the browser. A bar and the page, clicks on links, buttons and controls, a select's
  option list, typing, Tab, scrolling by wheel and keys, `#fragment` links, history, reload, the
  address bar, live scripts with their timers running between events, and updates of only what
  changed, with CopyRect for scrolls. `#![never_panics]`.
- `tests/run_gui_tests.py` drives it over a socket: 20 sessions against a loopback site, checking
  pixels and the site's requests, and that every incremental frame equals a full one. One case
  uses vncdotool, an independent client.
- 6 planted bugs (2 in `vnc`, 2 in `shell`, 1 in `boxes`, 1 in `gui`), all refused.
- Docker: the image builds `gui` too, and `docker run -p 127.0.0.1:5900:5900 hognose gui URL`
  starts it. Untested: there's no Docker daemon where this was written, and macOS Screen Sharing
  hasn't been tried.
- Not done: more than one viewer at a time, resizing, moving the caret within a field, copying
  out, `fieldset`/`legend` layout. A slow page freezes the window while it loads.
