#!/usr/bin/env python3
"""Tests of the `gzip` crate (through `zdump`) against Python's zlib, which wraps C zlib.

  python3 tests/run_gzip_tests.py [COUNT] [SEED]

- Cases: gzip members from `gzip.compress` at each level, and members written here with each
  optional header field (FEXTRA, FNAME, FCOMMENT, FHCRC); `deflate` bodies as zlib streams at each
  level and window size, and as raw DEFLATE; empty and large bodies; and what must be refused: a
  wrong CRC or length, a cut trailer, bytes after the member, a second member, reserved flags,
  another method, and a zlib stream with a wrong Adler-32.
- Fuzz: COUNT members and zlib streams with bytes flipped, inserted or cut. Each output must
  match a model in Python of `specs/Gzip.antt` whose DEFLATE decoding is C zlib's.
"""
import gzip, os, random, struct, subprocess, sys, zlib

ZDUMP = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bazel-bin', 'zdump', 'zdump')


def run(kind, body):
    r = subprocess.run([ZDUMP], input=kind + body, capture_output=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


def raw_inflate(b):
    """C zlib's raw DEFLATE decoding of the stream at the start of b: the output and what follows,
    or None."""
    d = zlib.decompressobj(-15)
    try:
        out = d.decompress(b)
    except zlib.error:
        return None
    if not d.eof:
        return None
    return out, d.unused_data


def field_end(b, p):
    for i in range(p, len(b)):
        if b[i] == 0:
            return i + 1
    return None


def start(b):
    if len(b) < 10 or b[0] != 31 or b[1] != 139 or b[2] != 8 or b[3] >= 32:
        return None
    f, p = b[3], 10
    if f & 4:
        if p + 2 > len(b):
            return None
        p = p + 2 + b[p] + 256 * b[p + 1]
        if p > len(b):
            return None
    if f & 8:
        p = field_end(b, p)
        if p is None:
            return None
    if f & 16:
        p = field_end(b, p)
        if p is None:
            return None
    if f & 2:
        if p + 2 > len(b):
            return None
        p += 2
    return p


def model_gzip(b):
    h = start(b)
    if h is None:
        return None
    r = raw_inflate(b[h:])
    if r is None:
        return None
    out, rest = r
    if len(rest) != 8 or struct.unpack('<II', rest) != (zlib.crc32(out), len(out) % 2 ** 32):
        return None
    return out


def model_deflate(b):
    if len(b) >= 2 and b[0] % 16 == 8 and b[0] // 16 <= 7 and (b[0] * 256 + b[1]) % 31 == 0 and not b[1] & 32:
        r = raw_inflate(b[2:])
        if r is None:
            return None
        out, rest = r
        return out if rest == struct.pack('>I', zlib.adler32(out)) else None
    r = raw_inflate(b)
    if r is None or r[1]:
        return None
    return r[0]


def member(data, flags=0, extra=b'', name=b'', comment=b'', level=6):
    """A gzip member with the header fields asked for."""
    h = bytes([31, 139, 8, flags]) + struct.pack('<I', 1700000000) + bytes([0, 3])
    if flags & 4:
        h += struct.pack('<H', len(extra)) + extra
    if flags & 8:
        h += name + b'\0'
    if flags & 16:
        h += comment + b'\0'
    if flags & 2:
        h += struct.pack('<H', zlib.crc32(h) & 0xffff)
    c = zlib.compressobj(level, zlib.DEFLATED, -15)
    return h + c.compress(data) + c.flush() + struct.pack('<II', zlib.crc32(data), len(data) % 2 ** 32)


def cases(rng):
    text = (b'<p>The quick brown fox jumps over the lazy dog. ' * 400) + bytes(rng.randrange(256) for _ in range(3000))
    big = os.urandom(200_000) + b'a' * 3_000_000
    out = []
    for level in range(10):
        out.append((f'gzip level {level}', b'g', gzip.compress(text, level), text))
    out += [
        ('gzip, empty', b'g', gzip.compress(b''), b''),
        ('gzip, 3 MB', b'g', gzip.compress(big), big),
        ('gzip, FEXTRA', b'g', member(text, 4, extra=b'AP\x04\x00abcd'), text),
        ('gzip, FNAME', b'g', member(text, 8, name=b'index.html'), text),
        ('gzip, FCOMMENT', b'g', member(text, 16, comment=b'a comment'), text),
        ('gzip, FHCRC', b'g', member(text, 2), text),
        ('gzip, every field', b'g', member(text, 2 | 4 | 8 | 16, b'xy', b'n', b'c'), text),
        ('gzip, stored blocks', b'g', member(text, level=0), text),
    ]
    good = gzip.compress(text)
    bad = [
        ('a wrong CRC', good[:-8] + struct.pack('<I', zlib.crc32(text) ^ 1) + good[-4:]),
        ('a wrong length', good[:-4] + struct.pack('<I', len(text) + 1)),
        ('a cut trailer', good[:-1]),
        ('a byte after the member', good + b'\0'),
        ('a second member', good + gzip.compress(b'more')),
        ('a reserved flag', good[:3] + bytes([32]) + good[4:]),
        ('another method', good[:2] + bytes([7]) + good[3:]),
        ('an unended FNAME', bytes([31, 139, 8, 8]) + bytes(6) + b'name'),
        ('a header alone', good[:10]),
        ('nothing', b''),
    ]
    out += [(f'gzip refused: {n}', b'g', b, None) for n, b in bad]
    for level in (0, 1, 6, 9):
        for wbits in (9, 12, 15):
            c = zlib.compressobj(level, zlib.DEFLATED, wbits)
            out.append((f'deflate, zlib level {level}, window 2^{wbits}', b'd', c.compress(text) + c.flush(), text))
    c = zlib.compressobj(6, zlib.DEFLATED, -15)
    raw = c.compress(text) + c.flush()
    z = zlib.compress(text)
    out += [
        ('deflate, raw', b'd', raw, text),
        ('deflate, zlib, empty', b'd', zlib.compress(b''), b''),
        ('deflate, zlib, 3 MB', b'd', zlib.compress(big), big),
        ('deflate refused: a wrong Adler-32', b'd', z[:-1] + bytes([z[-1] ^ 1]), None),
        ('deflate refused: raw, a byte after it', b'd', raw + b'x', None),
        ('deflate refused: nothing', b'd', b'', None),
    ]
    return out


def mutate(rng, b):
    b = bytearray(b)
    for _ in range(rng.choice([1, 1, 2, 3])):
        if not b:
            break
        i = rng.randrange(len(b))
        op = rng.random()
        if op < 0.5:
            b[i] ^= 1 << rng.randrange(8)
        elif op < 0.75:
            b.insert(i, rng.randrange(256))
        else:
            del b[i:i + rng.randrange(1, 4)]
    return bytes(b)


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    if not os.path.exists(ZDUMP):
        sys.exit('build first: bazel build -c opt //zdump')
    rng = random.Random(seed)
    failures = 0
    for label, kind, body, want in cases(rng):
        got = run(kind, body)
        ok = got == want if want is not None else got == b'error invalid'
        model = (model_gzip if kind == b'g' else model_deflate)(body)
        ok = ok and model == want
        failures += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {label}{'' if ok else f': got {got[:40]!r}, model {model is not None}'}")
    agree, decoded = 0, 0
    for n in range(count):
        data = bytes(rng.choice(b'abc <>/\n') for _ in range(rng.randrange(0, 600)))
        if rng.random() < 0.5:
            kind, body = b'g', rng.choice([lambda: gzip.compress(data, rng.randrange(10)),
                                            lambda: member(data, rng.choice([0, 2, 4, 8, 16, 30]), b'e', b'n', b'c')])()
        else:
            kind, body = b'd', zlib.compress(data, rng.randrange(10))
        body = mutate(rng, body) if rng.random() < 0.9 else body
        want = (model_gzip if kind == b'g' else model_deflate)(body)
        got = run(kind, body)
        if (want is None and got == b'error invalid') or got == want:
            agree += 1
            decoded += want is not None
        else:
            failures += 1
            if failures <= 5:
                print(f"MISMATCH {n}: {kind!r} {body!r}\n  got {got[:60]!r}\n  want {want if want is None else want[:60]!r}")
    print(f"fuzz: {agree}/{count} agree with the model ({decoded} decoded, seed {seed})")
    print(f"{failures} failures")
    sys.exit(1 if failures else 0)


main()
