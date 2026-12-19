# `net`: fetching, in Rattle

`fetch(url, helper)` gets a `file:`, `http:` or `https:` URL, following up to 10 redirects, and
returns the final URL, status, `Content-Type` and body.

- **`file:`** reads the percent-decoded path with `std::fs::read`. A `file:` URL with a host is
  refused.
- **`http:`** resolves the host with the standard library's resolver and connects to each address
  in turn, with a 15 s timeout. It sends `web::http::request`, and reads until the server closes,
  with a 15 s read timeout, up to 32 MiB.
- **`https:`** goes through the helper (below).

Every response is parsed by `web::http`, which is proved total.

**Cookies.** `send(url, method, content_type, body, helper, jar, origin)` takes the cookie jar
and where the request comes from (`Origin`: the page that started it, if any, and whether it is a
top-level navigation). On each hop, including after a redirect, it sends the `Cookie` header that
`cookie::cookie_string` builds for that URL. It stores every `Set-Cookie` in the response with
`cookie::store`. A hop is same-site if there is no initiator or the initiator is same-site with
it, and it counts as a safe top-level navigation if it is top-level and uses `GET` or `HEAD`.
`fetch(url, helper)` is `send` with a fresh jar, for the user's own requests.

**Proved:** the crate is `#![never_panics]`: no function in it can panic, overflow or index out
of bounds, whatever the network, the file system or the peer does. I/O can't be proved total,
since a socket can block or a peer can send forever. The bounds above are what stop a fetch.

## `https:` and the helper

The plan was to run `curl` as a subprocess. Rattle's standard library has no way to start a
process: no `std::process::Command`, and no `fork`, `clone` or `execve` in its Linux system
calls. So the helper runs alongside the browser instead:

```bash
tools/https-helper.sh "$XDG_RUNTIME_DIR/hognose" &
```

```bash
export HOGNOSE_HELPER="$XDG_RUNTIME_DIR/hognose"
```

The helper makes two named pipes in its directory. For each `https:` request, the browser writes
the URL (then, if there are cookies to send, a tab and the `Cookie` value, which the helper passes
to curl with `-H`) and a newline to `request`, and reads the raw response from `response`. The helper runs
`curl --include --raw --http1.1 --suppress-connect-headers`, without `-L`. So curl only makes the
TLS connection: the status line, headers, chunked framing and redirects all reach the browser's
verified parser as sent. The helper accepts only `https:` URLs and passes them to curl with
`--url` and `--proto =https`.

**The helper and curl are outside the proof boundary.** The browser treats what comes back as
untrusted bytes, like anything from a socket. One helper serves one browser at a time.
