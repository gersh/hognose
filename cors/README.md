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
- `Readable`, `readable`, `refused`, `text`: a response a script may read. Its one field is
  private, so outside the crate one is made only by `readable`, which asks `admit`, or by
  `refused`, which holds only status 0.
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
`readable` makes one only when `admit`'s conditions hold, and `refused` holds exactly `0 NUL NUL
NUL`.
The contracts leave out the port, which the code compares too.

**Every response a script reads passed `admit`.** jsdom's event queue (`Page.events`) is private,
its `push_event` is proved to drop a response (`RESPONSE`) and leave the page unchanged, and
`jsdom::respond` gives a request its response only as a `Readable`. So outside `cors` and
`jsdom`, a response reaches a script only through `readable`, or as a refusal; images go by
`jsdom::respond_image`, which gives the script only an image's status, type, URL and size,
its pixels kept in jsdom and tainted unless CORS allowed them. Two steps here are Rattle's
type checking, not proofs: that private fields can't be read or set from another crate (checked:
a crate that builds a `Readable { text }` or pushes to `events` is refused), and that the values
the loader passes to `readable` are the response's own URL and headers, which a reading of
`loader::script_fetch` shows. Two more planted bugs check the prover: `push_event` queuing a
response, and `readable` checking without credentials; the build refuses both.
