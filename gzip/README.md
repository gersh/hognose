# `gzip`: HTTP content codings, proved

Decodes two of the compressed content codings that `net` asks for with
`Accept-Encoding: gzip, deflate, br` (`br` is the `brotli` crate's), proved against specs written from the RFCs:

- **`gzip`** (RFC 1952): one member. The header (ID, method 8, no reserved flags, and the optional
  `FEXTRA`, `FNAME`, `FCOMMENT` and `FHCRC` fields), the DEFLATE body, and the trailer: its CRC-32
  and length must match what was decoded, and nothing may follow it. `x-gzip` is the same.
- **`deflate`**: what RFC 9110 means by it, a zlib stream (RFC 1950, with its Adler-32), and, as
  browsers do, raw DEFLATE (RFC 1951) when the body doesn't start with a zlib header.

DEFLATE itself, and the zlib stream, are Rattle's verified zlib in `third_party/zlib`, whose
`inflate` is proved against a spec of RFC 1951.

**Proved** (`#![total]`, in `src/lib.rt`, with the specs in `specs/Gzip.antt`):

- `crc32` equals the spec's CRC-32, which is defined bit by bit from the polynomial (RFC 1952 §8).
- `gunzip(stream, out)` returns `Ok(n)` only if the spec's decoding of the stream is the first `n`
  bytes written to `out`; `Err(Invalid)` only if the spec says the stream is no gzip member; and
  `Err(TooSmall)` only if the decoding is longer than `out`.
- `inflate_body` has the same contract against the spec of `deflate`.
- `decode(body, deflate, limit)` grows its buffer up to `limit`, and anything it returns is the
  spec's decoding.

The proofs say nothing of how a body decodes that the spec refuses, beyond that it is refused,
and nothing of speed: a 10 MB body decodes in about 0.16 s.

**Tested:** `tests/run_gzip_tests.py` checks 52 cases against Python's `gzip` and `zlib` (every
level, every header field, window sizes, raw DEFLATE, 3 MB bodies, and what must be refused: a
wrong CRC, length or Adler-32, a cut trailer, bytes after the member, a second member, a reserved
flag), then fuzzes 2,000 mutated members and streams against a model of the spec, in Python,
whose DEFLATE is C zlib's. `zdump` is its CLI: the first byte of its input is `g` or `d`.

**Limits:** one gzip member per body (a second is refused; RFC 1952 allows several, but HTTP
servers send one). No `zstd`; it isn't asked for.
