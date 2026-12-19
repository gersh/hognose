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
the URL and a newline to `request`, and reads the raw response from `response`. The helper runs
`curl --include --raw --http1.1 --suppress-connect-headers`, without `-L`. So curl only makes the
TLS connection: the status line, headers, chunked framing and redirects all reach the browser's
verified parser as sent. The helper accepts only `https:` URLs and passes them to curl with
`--url` and `--proto =https`.

**The helper and curl are outside the proof boundary.** The browser treats what comes back as
untrusted bytes, like anything from a socket. One helper serves one browser at a time.
