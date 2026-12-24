# `cors`: which responses a page's scripts may read, in Rattle

The Fetch Standard's same-origin rule and CORS check (§4.10), for the browser's `loader`, which
asks `admit` before it gives a script a response, and `net`, which marks responses that a
redirect tainted.

- `same_origin`: scheme, host and port (every `file:` URL is one origin).
- `origin_of`: a URL's origin as the `Origin` header has it, or `null`.
- `simple`: whether a request needs no preflight (GET, HEAD, or POST with a type a form sends).
- `allows`: the CORS check of `Access-Control-Allow-Origin` and `-Credentials`.
- `method_allowed`, `header_allowed`: a preflight's `Access-Control-Allow-Methods` and `-Headers`.
- `admit`: same origin (and not tainted), or `allows` against the page's origin (`null` if
  tainted).
- `mixed::allowed`: whether a page may load a URL at all, which `net::send` asks at every hop: no
  `file:` URL from a page that isn't one, and no `http:` part of an `https:` page but from
  `localhost` or `127.0.0.1` (W3C Mixed Content; the standard also trusts the rest of
  127.0.0.0/8 and `[::1]`, which this blocks).

The crate is `#![total]`. Proved: `same` is byte equality; `allows` says yes only for a non-empty
value that is the origin, or `*` without credentials, never `*` with credentials, and with
credentials only alongside `Access-Control-Allow-Credentials: true`; `same_origin` only for the
same scheme and (but for `file:`) host; and so `admit` only for an untainted response with the
page's scheme and host, or one that passes `allows`; and `mixed::allowed` says yes to a `file:` URL
only for a `file:` page, and to an `http:` part of an `https:` page only from `localhost` or
`127.0.0.1`. Four planted bugs check that the prover bites.
The contracts leave out the port, which the code compares too. That the loader sends every
script response through `admit` is held by the code, not proved.
