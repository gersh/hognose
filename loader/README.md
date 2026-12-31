# `loader`: loading a page, for both browsers

The page machinery `browse` (the text browser) and `gui` (the graphical one) share, moved out of
`browse` in G3. It is `#![never_panics]`: it does I/O, through `net`.

- `fetch(url, form, origin, fetcher)`: a GET, or a form's request, with the cookie jar.
- `parse_fetched`: the body decoded by its `charset` and parsed; plain text is shown as `<pre>`,
  other types as a line saying what they are.
- `open(fetched, parsed, fetcher, engine, images)`: a live page: its scripts (inline and fetched,
  up to `MAX_SCRIPTS`) run in the page engine until they wait, their requests are answered (same
  origin only), then the style sheets and images are fetched as the scripts left the document.
- `pump`, `serve`, `navigation`: later, run what is due (timers, events, responses), and where
  the scripts asked to go.
- `sheets_of`, `image_sources`, `fetch_pictures`, `uses_of`: style sheets, and images by URL,
  cached and decoded (`pictures.rt`: at most `MAX_IMAGES`, 1024, with at most `MAX_BYTES`,
  256 MiB, of pixels together. `Pictures::add` is proved to keep both (`specs.held` is the sum),
  and is the only way in, the fields being private. One that would pass the second is kept empty,
  as an image that didn't load; `tests/run_image_page_tests.py`'s `/budget` and `/many` try both).
  They are fetched 32 at a time, so no more files than that are in memory together.
- `refresh_sheets`: the style sheets read again as the scripts have left the document (a
  `<style>` added or changed, a shadow tree's sheet, a new `<link>`), fetching only linked
  sheets the page has not fetched yet (`sheets_with`). Both browsers call it before they lay a
  live page out again; `run_live_tests`' `style.html` fails without it.
- `settle`, `serve` and `pump` run a live page's scripts for the fuel they are given in all, and
  stop scripts that take `Doc::most` without once waiting (`jsdom::halt`): `SCRIPT_FUEL` while
  the page loads, `RUNAWAY_FUEL` after. `Fetcher::cancel` ends the scripts of a load nobody wants
  any more, at the next step of `WINDOW_FUEL`.
- `Fetcher` holds the cookie jar and the file it is kept in (`save_cookies`).
- The page itself asks for its parts (`policy::page_of`): the policy, the cookies sent
  (`SameSite`) and CORS go by its URL, never by the base URL that `<base href>` or an
  importing sheet sets. Of a frame's requests, `SameSite` goes by the documents around it too, up
  to the window's. One fetcher serves every tab and frame, so a page keeps its URL and
  policies (`policy::Kept`) and gives them back to the fetcher before parts load for it.
  `run_cookie_live_tests` checks both.

Tested through the browsers: `browse`'s suites (`run_ui_tests`, `run_render_tests`,
`run_live_tests`, `run_image_page_tests`, `run_cookie_live_tests`, `run_net_tests`) all passed
after the move, and `run_gui_tests` drives `gui` with it.

## Web fonts

`webfonts.rt` fetches the fonts of the page's `@font-face` rules (`css::faces`): for each
face, the first source in a format it reads (WOFF2, WOFF, TrueType, OpenType, or no
`format()` on a URL that isn't `.eot` or `.svg`), at most 16 fonts a page, `data:` URLs too. A
font is a CORS request: the page's Content-Security-Policy `font-src` is checked first, a
font from another origin is sent with `Origin` and without credentials, and it is used only
if `cors::admit` lets the page read it. A linked sheet's `url()`s are made absolute against
the sheet's own URL when it is fetched (`rebase`), as the CSS spec resolves them, so that the
page can resolve them later.

In `gui`, a page with web fonts gets its own font list: the browser's 11 fonts, copied, and
then its own (so about 20 MB more for such a page), with glyph caches for the web fonts'
places emptied when the page's fonts change. A page without scripts is shown once its fonts
are in (Chromium also holds text back while a font loads, for up to 3 seconds; there is no
such limit here). A page with scripts is shown first as parsed, in the fallback fonts, and
then with its web fonts once its scripts have run.
