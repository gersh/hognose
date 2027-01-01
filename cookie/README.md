# `cookie`: a cookie jar (RFC 6265bis), in Rattle

The browser's cookies: parsing `Set-Cookie`, deciding what to store, and writing the `Cookie`
header and `document.cookie`. The crate is `#![total]`: no panic, overflow or out-of-bounds index,
and every function returns, on any input.

```
store(jar, header, r) -> bool       // a Set-Cookie header (or a document.cookie write) from r
cookie_string(jar, r) -> Vec<u8>    // the Cookie header (or document.cookie) for r
context(url, http, same_site, top_level_safe, now) -> Context   // a script's (document.cookie)
request_context(url, initiator, top_level, method, now) -> Context   // a request's, flags worked out
for_request(jar, url, initiator, top_level, method, now, credentials) -> Sending
same_site(a, b) -> bool             // schemeful same-site, by registrable domain
same_site_as_all(within, url) -> bool // with every document a frame is in
to_text(jar, now) / from_text(text, now)   // the cookie file
```

A `Context` is one request or script access: its host and path, whether it is secure (`https:`
or `wss:`), whether it is HTTP (false for a script), whether it is same-site with what started it,
whether it is a top-level navigation by a safe method, and the time.

## What is proved

The policy is stated in `specs/Lib.antt` and is the contract of the code that enforces it:

- **Sending.** A cookie gets into a `Cookie` header, or `document.cookie`, only through
  `push_cookie`, which requires all of these:
  - `DomainMatch`: the cookie's domain is the request's host, or, for a cookie that is not
    host-only, a suffix of it that starts after a `.`;
  - `PathMatch`: the cookie's path is the request's path, or a prefix of it ending at a `/`;
  - a Secure cookie goes only to a secure request;
  - an HttpOnly cookie goes only to HTTP, never to a script;
  - on a cross-site request, a `SameSite=Strict` cookie is never sent, and a `Lax` one (or one
    with no SameSite, enforced as Lax) only on a top-level navigation by `GET` or `HEAD`;
  - the cookie has not expired.

  `sendable` checks these and `ensures` each, so `cookie_string` can't send a cookie that
  breaks one.
- **Storing.** A cookie gets into the jar only through `admit`, which requires that its domain
  domain-matches the host that set it, that a Secure cookie came from a secure origin, and that
  an HttpOnly cookie didn't come from a script.

- **`document.cookie` is the document's own.** `context` is proved to keep the URL's host and
  the `http` it is given. jsdom's context for `document.cookie` is a private field, set only by
  `jsdom::cookie_url`, proved to make it from the document's URL with `http` false, and moved
  in time only by `jsdom::cookie_time`, proved to keep its host and `http`. So a script reads
  and sets only cookies that domain-match its document's host, never an HttpOnly one. That the
  field is private is Rattle's type checking (see the README's Assumptions), and that the loader
  passes the document's own URL is held by its code. 
- **A request's cookies are its own URL's.** `net` gets a request's cookies only as a
  `Sending` (private fields), made only by `for_request`, proved to record the host it chose them for,
  and writes them only through `request`, which puts them in the request for `url` only if
  they were chosen for `url`'s host and path (`value_for`, proved for the host). So the
  `Cookie` header of a request, redirects included, holds only cookies the proved policy chose
  for that request's own host. Held by the code, not proved: that nothing else builds a request
  with `web::http` (only `cookie::request` does, by `grep`).
- **A request's same-site and top-level flags are worked out from the request.** `net` no
  longer passes them: it gives `request_context` and `for_request` the URL, the page that made
  the request (none for the user's own) and whether it navigates the window, with its method,
  and the flags are computed there. Proved: a request is lax-safe only if it navigates the
  window and its method is `GET` or `HEAD`; it is same-site only if the user made it or its
  initiator has the URL's scheme (`same_site` is proved to need equal schemes; that it compares
  registrable domains is held by its code and the SameSite live test). Two planted bugs
  (every initiator same-site; lax-safe without a top-level navigation) are refused by the
  prover, and a third (any two hosts same-site) fails the live test.

Five planted bugs check these proofs: sending without the domain check, sending a Secure
cookie over http, sending a Strict cookie cross-site, letting a script set an HttpOnly cookie,
and reading the suffix list's rule table one rule past its end. The build refuses all five, and two more for `document.cookie`: `cookie_url` making an HTTP
context, and `context` ignoring `http`; and two for requests: `value_for` not comparing the host,
and `sending` recording another host. A crate that sets jsdom's context or builds a `Sending`
directly is refused too. Two more are in the reading: a cookie's `;` looked for and the end given,
and the next label of a host taken for its end.
One more attempt showed something about the code rather than the proofs: removing `store`'s
early HttpOnly check is accepted. That check is only a shortcut, because `admissible` refuses the
cookie anyway, so the planted bug is placed in `admissible`.

The rest of RFC 6265bis is tested, not proved. That covers the date format, `Max-Age`, the
cookie prefixes, leaving Secure cookies alone, limits and eviction, ordering, and the public
suffix rule.

## What it does

- **Parsing** follows RFC 6265bis §5.6. Names and values are trimmed, and a header with a
  control character is refused. `Expires` uses the cookie-date algorithm (`src/date.rt`), and
  `Max-Age` takes precedence over it. Both are capped at 400 days. A `Domain` attribute loses a
  leading dot and goes through `domain_to_ascii`. `Path` must start with `/`. `Secure`,
  `HttpOnly` and `SameSite` (`None`, `Lax`, `Strict`, anything else is the default) are the
  other attributes, and an attribute over 1024 bytes is ignored.
- **Storing** (§5.7):
  - A `Domain` that is a public suffix is refused, unless it is the host itself, in which case
    the cookie becomes host-only.
  - Secure needs a secure origin, HttpOnly needs HTTP, and `SameSite=None` needs Secure.
  - `__Secure-`, `__Host-`, `__Http-` and `__Host-Http-` are checked in any case. A nameless
    cookie whose value starts with `__Secure-` or `__Host-` is refused.
  - An insecure origin can't overwrite or shadow a Secure cookie.
  - A cookie that replaces another keeps its creation time, and an expired one deletes it.
  - Limits: name and value 4096 bytes together, 180 cookies a domain and 3000 in all. Expired
    cookies are removed first, then the oldest.
- **Sending** orders cookies by longer path first, then earlier creation.
- **Public suffixes.** `src/psl_data.rt` holds the Public Suffix List, both its ICANN and
  private sections: 10,611 rules from publicsuffix/list at `12c041cdee5e`. It is split into
  chunks under Rattle's 64 KiB constant limit and searched by binary search
  (`src/psl.rt`, which handles exception and wildcard rules). It is generated by:

  ```bash
  python3 -I tools/gen_psl.py public_suffix_list.dat COMMIT > cookie/src/psl_data.rt
  ```

  The list is under MPL-2.0.
- **The cookie file** (`to_text`, `from_text`). The first line is `# hognose cookies 1`, then
  each cookie is a line of 10 tab-separated fields: domain, host-only, path, secure, HttpOnly,
  SameSite, expiry, creation, name, value. Tab, newline, CR and backslash are escaped. Only
  persistent, unexpired cookies are written. On reading, malformed lines and expired cookies are
  dropped.

## Tests

`tests/run_cookie_tests.py` drives the crate through `cookiejar`, a test CLI. It runs:

- **WPT `cookies/`**: the `httpCookieTest` and `domCookieTest` cases. 751 of 752 pass, and 7 are
  skipped because their headers hold raw NUL, CR or LF, which HTTP framing rejects before
  cookies see them. The one failure is `test9secure2=t; Secure\t;` set from an http page by
  `document.cookie`. The test expects the cookie to be set, but RFC 6265bis refuses a Secure
  cookie from an insecure origin. We think the test is wrong and leave the result as it is.
- **The Public Suffix List's own tests**: 78 of 78.
- **http-state's cookie-date examples**: 70 of 70.

`tests/run_cookie_live_tests.py` runs the browser against a loopback site and checks what the
server receives. It covers a login (a POST whose response sets a cookie and redirects), cookies
on redirect hops, HttpOnly cookies hidden from scripts, `document.cookie` writes, `fetch`,
Secure over http, paths, `--cookies FILE` across runs, SameSite on a link from another site, and
SameSite on a page's parts from another site, through `<base href>` and `@import` too.
It has 11 cases.

## What it doesn't do (yet)

- **IP addresses and the suffix list aren't in the spec.** The proofs don't say that a
  `Domain` attribute can't be a public suffix, or that an IP host is only matched exactly. Those
  are tested.
- **The cookie file is trusted.** `from_text` checks each line's shape, but a cookie read from
  the file doesn't go through `admit`. It is the user's own file.
- **Where a request comes from** is decided in `browse`, outside the crate:
  - style sheets and scripts are initiated by their page;
  - a link followed, or a URL typed with `g`, counts as a navigation from the page shown;
  - the start URL and a reload count as the user's own.
- No partitioned (CHIPS) cookies, no third-party cookie blocking beyond SameSite,
  and no cookie change events.
