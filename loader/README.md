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
  cached and decoded (up to `MAX_IMAGES`).
- `refresh_sheets`: the style sheets read again as the scripts have left the document (a
  `<style>` added or changed, a shadow tree's sheet, a new `<link>`), fetching only linked
  sheets the page has not fetched yet (`sheets_with`). Both browsers call it before they lay a
  live page out again; `run_live_tests`' `style.html` fails without it.
- `Fetcher` holds the cookie jar and the file it is kept in (`save_cookies`).

Tested through the browsers: `browse`'s suites (`run_ui_tests`, `run_render_tests`,
`run_live_tests`, `run_image_page_tests`, `run_cookie_live_tests`, `run_net_tests`) all passed
after the move, and `run_gui_tests` drives `gui` with it.
