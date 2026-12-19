# `web`: URLs, HTTP/1.1 messages and encodings, in Rattle

The parts of a browser's networking that read untrusted bytes, written to be proved: the URL
parser, the HTTP response parser and the character decoders. `net` does the I/O around them.

**Proved:** the crate is `#![total]`. No function can panic, read or write out of bounds,
overflow, or loop forever, on any input. There are no assumptions.

## What it does

- **`url`: the WHATWG URL Standard** (§4.4 basic URL parser, without a state override; §3.5
  host parser; §4.5 serializer). It is a byte-level transcription of the state machine, with
  every percent-encode set. Hosts can be IPv4 (with hex and octal parts), IPv6 (compressed, with
  embedded IPv4), opaque, or domains. Windows drive letters in `file:` paths, `.`/`..`
  (including `%2e`) and the `/.` path prefix are handled. The machine goes back twice (to start
  over when there is no scheme, and to reread an authority as a host). It runs on fuel, 4 steps a
  byte plus 64, which is far more than any input needs. Running out would fail the parse; it
  doesn't happen in the tests.
- **`http`: HTTP/1.1 messages** (RFC 9110/9112).
  - `request(url)` builds a `GET` with `Host`, `Connection: close` and `Accept-Encoding: identity`.
  - `parse_response(raw)` reads a whole response, as received until the server closed. It
    skips interim 1xx responses, accepts lines ending in LF alone, and joins folded header
    lines. Header names are lowercased.
  - The body is framed by `Transfer-Encoding: chunked` (when it is the last coding; chunk
    extensions and trailers are ignored), else by `Content-Length` (a list of equal values
    counts as one), else by the connection's end. 204 and 304 have no body.
  - Two different lengths, a length that is not a number, a bad chunk size, a missing status
    line or headers that never end are errors. A body shorter than its framing says is kept and
    flagged `truncated`.
  - `redirect(response, base)` gives the target of a 301, 302, 303, 307 or 308, resolved against
    the request's URL, keeping the fragment if the target has none.
- **`encoding`: what a document is in, and its decoding to UTF-8** (Encoding Standard, HTML
  §13.2.3).
  - The encoding comes from a byte order mark, then `Content-Type`'s `charset`, then a
    `<meta>` prescan of the first 1024 bytes. Failing those, it is UTF-8 if the bytes are valid
    UTF-8, and windows-1252 otherwise.
  - The UTF-8 decoder replaces each maximal ill-formed subsequence with U+FFFD, as the standard
    does. windows-1252 also covers the labels `iso-8859-1`, `latin1`, `us-ascii` and the rest of
    that group.

## Tests

| What | Result |
|---|---|
| WPT `url/resources/urltestdata.json`: parse and serialize, or fail, with `tests/run_url_tests.py` | **969/987** (98.2%) |
| `tests/run_http_fuzz.py`: generated and mutated responses, `httpdump` against a Python model of the rules above | **12,000/12,000** over 4 seeds |
| `tests/run_net_tests.py`: `browse` against a loopback server with hand-written raw responses | **34/34** |

All 18 failing URL cases need IDNA (UTS #46): a host that is not ASCII after percent-decoding
(`http://你好你好`, full-width letters, `faß`, soft hyphens…). That host fails to parse here,
where a browser would map it and Punycode it.

The URL test data is from [web-platform-tests](https://github.com/web-platform-tests/wpt),
downloaded on 2026-12-19 from
`https://raw.githubusercontent.com/web-platform-tests/wpt/master/url/resources/urltestdata.json`,
SHA-256 `3a3b289969b327a7801c62cc05001a441bb4b8acd64ef33c4b8b761f04640af3`.

```bash
python3 tests/run_url_tests.py path/to/urltestdata.json
```

Timings: a 30 MB chunked body decodes in 0.07 s, and a 1 MB URL parses in 0.03 s.

Four planted bugs were refused by the prover (`tests/planted_bugs.py`):

- the URL parser's loop not burning fuel;
- a status line read one byte short;
- a line search that doesn't advance;
- a UTF-8 decoder reading one byte past its input.

## Limits

- No IDNA, as above. No Shift_JIS, GBK, EUC, ISO-8859-2… or UTF-16: such documents decode as
  UTF-8, so their non-ASCII text shows as U+FFFD.
- No compression (`Accept-Encoding: identity` is sent), no cookies, no authentication, no
  caching, no keep-alive.
- What is proved is safety and termination. Conformance comes from the tests above.
