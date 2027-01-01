# `net`: fetching, in Rattle

`fetch(url)` gets a `file:`, `http:` or `https:` URL, following up to 10 redirects, and
returns the final URL, status, `Content-Type` and body.

- **`file:`** reads the percent-decoded path with `std::fs::read`. A `file:` URL with a host is
  refused.
- **`http:`** resolves the host with the standard library's resolver and connects to each address
  in turn, with a 15 s timeout. It sends `web::http::request_with`, and reads until
  `web::http::message_end` says the response is whole, or the server closes, with a 15 s read
  timeout, up to 32 MiB.
- **`https:`** goes over TLS 1.3 (below), on the same kind of connection, up to 64 MiB.

**Room.** With an account (`Pool::memory`), a response takes a grant as it is read
([budget](../budget/README.md)); without, the bounds above. Either way what is read is proved to
fit its room, and a response that doesn't fails with `Failure::TooLarge`.

**Connections are kept.** Requests say `Connection: keep-alive`. A `Pool` (`new_pool()`) keeps up
to 8 open connections, the oldest closed first. A connection goes back to the pool when its
response ended where `message_end` says (by `Content-Length` or the last chunk, or without a body)
with nothing after it, and the server didn't say `Connection: close` or answer in HTTP/1.0. The
next request to the same scheme, host and port goes over it; for `https:`, with the TLS session of
its handshake, so there is no new handshake. If a kept connection fails, or ends before any of the
response comes (the server may have closed it while it was idle), it is dropped and the request
goes again over a new one. `loader::Fetcher` holds the pool, so a page's style sheets, images,
scripts and the pages after it share it.

**Several at once.** `send_all(urls, jar, origin, pool)` `GET`s a list as `send` would, six
exchanges at a time (`PARALLEL`). Only the exchanges run in threads, each on its own connection (a
kept one if the pool has it, else a new one). The parts that keep state run in order, in the
calling thread, as `send` has them: looking in the cache, choosing the cookies a request carries,
storing the response's cookies and putting it in the cache. Redirects are then followed one at a
time. `loader` uses it for a page's images and, when there are two or more, its linked style
sheets. On a saved copy of sfpublicworks.org served with 100 ms per response, its 18 resources
come in 0.78 s, not 9.5 s. (Before, the window also fetched a scripted page's images a second
time; it now keeps the ones the load thread fetched.)

Every response is parsed by `web::http`, which is proved total.

**A cache.** The `Pool` also holds a `cache::Cache`. A `GET` whose stored response is fresh
gets it with no request; a stale one goes out with `If-None-Match` and `If-Modified-Since`, and a
304 answer reuses the stored body. What is stored, and for how long, is `cache`'s
([cache/README.md](../cache/README.md)). Stored responses don't set cookies.

**Compression.** Requests say `Accept-Encoding: gzip, deflate, br`. The body of a response
with a `Content-Encoding` has its codings undone, the last applied first: `gzip` and `x-gzip`,
and `deflate` (zlib or raw), by the proved `gzip` crate; `br` by the `brotli` crate (total, but
its decoding is tested against the reference decoder, not proved); each to at most 32 MiB;
`identity` as it is. A coding it doesn't know, such as `zstd`, or a body that doesn't decode,
fails the fetch with `Failure::Coding`.

**Cookies.** `send(url, method, content_type, body, jar, origin, pool)` takes the cookie jar
and where the request comes from (`Origin`: the page that started it, if any, and whether it is a
top-level navigation). On each hop, including after a redirect, it sends the `Cookie` header that
`cookie::cookie_string` builds for that URL. It stores every `Set-Cookie` in the response with
`cookie::store`. A request made in a frame says which documents the frame is in, and is
same-site only if every one of them is too (`cookie::same_site_as_all`, the cookie draft's "site for
cookies"); a frame's own navigation, with the documents above it. A hop is same-site if there is no initiator or the initiator is same-site with
it, and it counts as a safe top-level navigation if it is top-level and uses `GET` or `HEAD`.
`fetch(url)` is `send` with a fresh jar and pool, for the user's own requests.

**What a page may load.** Before each hop of a request a page made (the first, and each a
redirect leads to), `send` asks `cors::mixed::allowed`, and fails with `Failure::Blocked` if the
answer is no: a page that isn't a `file:` page loads no `file:` URL, and an `https:` page loads no
`http:` part but from `localhost` or `127.0.0.1`. The user's own requests have no initiator and
aren't checked. A script's request also carries a `csp::gate` (`Origin::gate`): on
every hop `send` asks `csp::gate::hop`, which is proved to let it through only where the page's
policies and the request's mode allow, and which decides whether that hop carries cookies (in
place of `credentials`). `send_all` leaves gated requests to `send`.

**Proved:** the crate is `#![never_panics]`: no function in it can panic, overflow or index out
of bounds, whatever the network, the file system or the peer does. I/O can't be proved total,
since a socket can block or a peer can send forever. The bounds above are what stop a fetch.

## `https:`

`https.rt` runs TLS 1.3 over the TCP connection, with the proved [`tls`](../tls) crate, the roots
compiled into [`x509`](../x509) (Mozilla's, with its limits on some of them) and the clock. It only moves bytes: it writes what a
`tls::stream::Client` has to send and feeds it what the server sends. The `Client`, which is
total and proved, frames the records, sends the ClientHello and runs the handshake, which gives a
`Session` only if the protocol theorem holds: the server's chain is valid for the host, its leaf
signed the transcript, and its Finished is right (`handshake`). Then `request` sends a request in
records, and reads the response, every record of which `Open::read` is proved to have opened
under that session's keys; a kept
connection sends the next request under the same session. Each failure is a
`Failure::Tls` and says which step failed.

What this file does is only proved never to panic: which bytes it reads into which message, and
when it stops. It can't make a wrong connection look right. Every check is `tls`'s, and every
byte of the page has passed `Session::open`. The key comes from `getrandom`, as read, not proved.

`HOGNOSE_EXTRA_ROOTS`, if set, names a PEM file of more roots to trust (`pem.rt` reads it), for
a network whose proxy inspects TLS, or for tests (`tests/run_tls_tests.py`). An added root with the subject of one that Mozilla limits has
that root's limit.

## Proxies

`https_proxy` and `http_proxy` (or the same names in capitals) name a proxy, `http://host:port`,
for `https:` and `http:` URLs. `no_proxy` lists the hosts that go direct: a name (and the names
under it, with or without a leading `.` or `*.`), an IPv4 range like `10.0.0.0/8`, or `*` for
all. A connection through a proxy asks it, with `CONNECT host:port`, for a tunnel to the host;
TLS then runs inside the tunnel just as it would over a direct connection, so the proxy sees
only encrypted bytes, unless it inspects TLS, which works only if its root is trusted
(`HOGNOSE_EXTRA_ROOTS`). A plain `http:` request goes through a tunnel too, not as a
proxy-form request. Proxies with a user name and password, and `https://` or SOCKS proxies, are
not used: such a setting is ignored and the connection goes direct.

`proxy.rt` parses the settings, matches `no_proxy`, and reads the proxy's answer, and is proved
total. `run_net_tests.py` checks each case against a CONNECT proxy on loopback.
