# `net`: fetching, in Rattle

`fetch(url)` gets a `file:`, `http:` or `https:` URL, following up to 10 redirects, and
returns the final URL, status, `Content-Type` and body.

- **`file:`** reads the percent-decoded path with `std::fs::read`. A `file:` URL with a host is
  refused.
- **`http:`** resolves the host with the standard library's resolver and connects to each address
  in turn, with a 15 s timeout. It sends `web::http::request`, and reads until the server closes,
  with a 15 s read timeout, up to 32 MiB.
- **`https:`** goes over TLS 1.3 (below), on the same kind of connection, up to 64 MiB.

Every response is parsed by `web::http`, which is proved total.

**Cookies.** `send(url, method, content_type, body, jar, origin)` takes the cookie jar
and where the request comes from (`Origin`: the page that started it, if any, and whether it is a
top-level navigation). On each hop, including after a redirect, it sends the `Cookie` header that
`cookie::cookie_string` builds for that URL. It stores every `Set-Cookie` in the response with
`cookie::store`. A hop is same-site if there is no initiator or the initiator is same-site with
it, and it counts as a safe top-level navigation if it is top-level and uses `GET` or `HEAD`.
`fetch(url)` is `send` with a fresh jar, for the user's own requests.

**Proved:** the crate is `#![never_panics]`: no function in it can panic, overflow or index out
of bounds, whatever the network, the file system or the peer does. I/O can't be proved total,
since a socket can block or a peer can send forever. The bounds above are what stop a fetch.

## `https:`

`https.rt` runs TLS 1.3 over the TCP connection, with the proved [`tls`](../tls) crate, the roots
compiled into [`x509`](../x509) (Mozilla's) and the clock. It sends the ClientHello, reads the
ServerHello and the encrypted flight, and gives them to `tls::client::establish`, which gives a
`Session` only if the protocol theorem holds: the server's chain is valid for the host, its leaf
signed the transcript, and its Finished is right. Then it sends the request in records, and reads
the response, every record of which `Session::open` authenticates. Each failure is a
`Failure::Tls` and says which step failed.

What this file does is only proved never to panic: which bytes it reads into which message, and
when it stops. It can't make a wrong connection look right. Every check is `tls`'s, and every
byte of the page has passed `Session::open`. The key comes from `getrandom`, as read, not proved.

`HOGNOSE_EXTRA_ROOTS`, if set, names a PEM file of more roots to trust (`pem.rt` reads it), for
a network whose proxy inspects TLS, or for tests (`tests/run_tls_tests.py`).
