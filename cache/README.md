# `cache`: an HTTP cache, in memory and in a file

A private (browser) cache as RFC 9111 describes it. `net` keeps one in its connection `Pool`, so
a page's repeated resources and the pages visited again in a session come from it.

- **Stored:** responses to `GET` with a status cacheable by default (200, 203, 204, 300, 301,
  308, 404, 405, 410, 414, 501), or 302 and 307 with an explicit lifetime. Not with `no-store`,
  a `Vary` on anything but `Accept-Encoding`, or a body cut short; and only if fresh for some
  time or with a validator to revalidate with. A request with another method than `GET` and
  `HEAD` drops what is stored for its URL.
- **Fresh for:** `max-age`, else `Expires` less `Date`, else a tenth of the time since
  `Last-Modified` (at most a day); less `Age`. `no-cache` and `Pragma: no-cache` mean none, and a
  malformed `max-age` means none.
- **Used:** fresh, as it is, with no request. Stale, with `If-None-Match` and `If-Modified-Since`:
  a 304 answer keeps the entry, with the 304's headers in place of its own, fresh again; any
  other answer replaces it. Stored responses set no cookies.
- **Bounded:** 512 entries and 64 MiB of bodies, at most 8 MiB each; the oldest go first.
- The key is the URL without its fragment.
- **Kept** between runs with `--cache FILE` (`browse` and `gui`): `disk::save` writes the
  entries, oldest first, after each page, and `disk::load` reads them at the start. `Set-Cookie`
  headers are not written.

**Proved** (`#![total]`): `served`, the one function that hands back a stored response without
asking the server, requires that the entry is for the request's URL (the same bytes, stated
element by element in `specs/Lib.antt`) and that `now` is within its lifetime. `revalidated`,
which takes a 304 as leave to reuse an entry, requires that the entry is for the URL asked. `net`
proves both before each call. Which responses are stored and for how long is tested, not proved.
`disk::load` reads the file as untrusted bytes. It is proved to give a cache within the bounds
(at most 512 entries and 64 MiB of bodies), whatever the file holds. A damaged file gives the
entries before the damage, and an entry from the file is used only as any entry is: fresh, for
its own URL, or after revalidation. Two planted bugs, which drop the entry and byte checks, are
refused.

**Tested:** `tests/run_cache_tests.py` runs 19 pager sessions against a loopback server that
logs every request and its validators: each of the rules above, a 304 that makes the entry fresh,
a stored redirect, and the fragment. Four more cases run the browser once for each visit, with a
cache file. A fresh page stored by one run is shown by the next without a request, and a stale
one is revalidated with its `ETag`. Four kinds of damaged file are read as far as they can be.
`Set-Cookie` is not in the file, and a page from the file sets no cookies.

Across runs, sfpublicworks.org's second visit takes 0.28 s, not 1.8 s. Hacker News asks for
revalidation each time, and takes 0.27 s, not 0.37 s.

**Limits:** the file is written whole after each page (up to 64 MiB; in `gui`, on the window's
thread, so a large cache makes the window pause) and not locked, so two
browsers with one file keep the last one's. Responses marked `private` are written too, as in
any browser's private cache: the file holds what the pages held. No `stale-while-revalidate`, no
`must-revalidate` beyond what staleness already does, no partial (206) responses, and no reload
that bypasses it.
