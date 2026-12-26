#!/usr/bin/env python3
"""Tests of the `brotli` crate (through `zdump`) against Python's brotli, which wraps the
reference C decoder.

  python3 tests/run_brotli_tests.py [COUNT] [SEED]

- Cases: text, HTML, fonts and random bytes compressed at every quality (0 to 11) with windows
  of 2^10 to 2^24 and each encoder mode (with matches further back than half a window);
  streams written here bit by bit that use what the encoder rarely does: stored and metadata
  meta-blocks, an empty last meta-block, simple prefix codes, and the padding rules; and what
  must be refused: cut streams, bytes after the end, the large-window header, nonzero padding.
- Fuzz: COUNT compressed streams with bytes flipped, inserted or cut. Each must decode to what
  the reference decodes it to, or be refused when the reference refuses it.
"""
import glob, os, random, subprocess, sys, time

import brotli

HERE = os.path.dirname(os.path.abspath(__file__))
ZDUMP = os.path.join(HERE, '..', 'bazel-bin', 'zdump', 'zdump')


def run(body):
    r = subprocess.run([ZDUMP], input=b'b' + body, capture_output=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return r.stdout


def reference(body):
    try:
        out = brotli.decompress(body)
    except brotli.error:
        return None
    return out if len(out) <= 64 << 20 else None


class Writer:
    """A bit writer, least significant bit first, as Brotli reads."""

    def __init__(self):
        self.bits = []

    def put(self, v, n):
        for k in range(n):
            self.bits.append((v >> k) & 1)

    def align(self):
        while len(self.bits) % 8:
            self.bits.append(0)

    def raw(self, data):
        self.align()
        for b in data:
            self.put(b, 8)

    def bytes(self):
        self.align()
        return bytes(sum(self.bits[i + k] << k for k in range(8)) for i in range(0, len(self.bits), 8))


def header(w, last, mlen, stored=False):
    """A meta-block header with MLEN of 4 nibbles."""
    w.put(1 if last else 0, 1)
    if last:
        w.put(0, 1)
    w.put(0, 2)
    w.put(mlen - 1, 16)
    if not last:
        w.put(1 if stored else 0, 1)


def simple_block(w, last, data):
    """A compressed meta-block of literals only, with every code simple: one block type of each
    category, a single literal code with up to four symbols, and one command."""
    syms = sorted(set(data))
    assert 1 <= len(syms) <= 4 and len(data) <= 5
    header(w, last, len(data))
    for _ in range(3):
        w.put(0, 1)                  # NBLTYPES = 1
    w.put(0, 2)                      # NPOSTFIX
    w.put(0, 4)                      # NDIRECT
    w.put(0, 2)                      # context mode of the one literal block type
    w.put(0, 1)                      # NTREESL = 1
    w.put(0, 1)                      # NTREESD = 1
    # Literal code: simple, NSYM symbols of 8 bits.
    w.put(1, 2)
    w.put(len(syms) - 1, 2)
    for s in syms:
        w.put(s, 8)
    if len(syms) == 4:
        w.put(0, 1)                  # four codes of length 2
    lengths = {1: [0], 2: [1, 1], 3: [1, 2, 2], 4: [2, 2, 2, 2]}[len(syms)]
    # Command code: one symbol, insert len(data) and copy 2 with the last distance.
    cmd = len(data) << 3             # cell 0: insert code = len, copy code 0
    w.put(1, 2)
    w.put(0, 2)
    w.put(cmd, 10)
    # Distance code: one symbol (unused) of the 64 in the alphabet.
    w.put(1, 2)
    w.put(0, 2)
    w.put(0, 6)
    # The literals, in the canonical code.
    codes, code, prev = {}, 0, None
    for s, l in sorted(zip(syms, lengths), key=lambda t: (t[1], t[0])):
        if prev is not None:
            code = (code + 1) << (l - prev)
        codes[s] = (code, l)
        prev = l
    if len(syms) == 1:
        return
    for c in data:
        v, l = codes[c]
        for k in range(l - 1, -1, -1):
            w.put((v >> k) & 1, 1)


def made_cases():
    """Streams written here, with what they decode to (None: refused)."""
    cases = []
    w = Writer(); w.put(0, 1); w.put(1, 1); w.put(1, 1)
    cases.append(('empty, window 2^16', w.bytes(), b''))
    w = Writer(); w.put(1, 1); w.put(0, 3); w.put(0, 3); w.put(1, 1); w.put(1, 1)
    cases.append(('empty, window 2^17', w.bytes(), b''))
    w = Writer(); w.put(1, 1); w.put(0, 3); w.put(1, 3); w.put(1, 1); w.put(1, 1)
    cases.append(('large-window header', w.bytes(), None))
    w = Writer(); w.put(0, 1); header(w, False, 5, stored=True); w.raw(b'hello'); w.put(1, 1); w.put(1, 1)
    cases.append(('stored meta-block', w.bytes(), b'hello'))
    w = Writer(); w.put(0, 1); header(w, False, 3, stored=True); w.raw(b'abc')
    header(w, False, 3, stored=True); w.raw(b'def'); w.put(1, 1); w.put(1, 1)
    cases.append(('two stored meta-blocks', w.bytes(), b'abcdef'))
    w = Writer(); w.put(0, 1); w.put(0, 1); w.put(3, 2); w.put(0, 1); w.put(1, 2); w.put(2, 8)
    w.raw(b'xyz'); header(w, False, 2, stored=True); w.raw(b'ok'); w.put(1, 1); w.put(1, 1)
    cases.append(('metadata then stored', w.bytes(), b'ok'))
    w = Writer(); w.put(0, 1); w.put(0, 1); w.put(3, 2); w.put(1, 1); w.put(0, 2); w.put(1, 1); w.put(1, 1)
    cases.append(('metadata with the reserved bit', w.bytes(), None))
    w = Writer(); w.put(0, 1); w.put(0, 1); w.put(3, 2); w.put(0, 1); w.put(2, 2); w.put(5, 8); w.put(0, 8)
    w.raw(b'\0' * 6); w.put(1, 1); w.put(1, 1)
    cases.append(('metadata length with a zero last byte', w.bytes(), None))
    w = Writer(); w.put(0, 1); w.put(0, 1); w.put(3, 2); w.put(0, 1); w.put(0, 2); w.align(); w.put(1, 1); w.put(1, 1)
    cases.append(('empty metadata', w.bytes(), b''))
    w = Writer(); w.put(0, 1); w.put(0, 1); w.put(3, 2); w.put(0, 1); w.put(0, 2); w.put(1, 1); w.put(1, 1)
    cases.append(('nonzero padding after metadata', w.bytes(), None))
    for data in [b'a', b'ab', b'abc', b'abcd', b'abba', b'dcab', b'aaaa']:
        w = Writer(); w.put(0, 1); simple_block(w, True, data)
        cases.append(('simple codes %r' % data, w.bytes(), data))
    w = Writer(); w.put(0, 1); simple_block(w, False, b'ab'); simple_block(w, True, b'cd')
    cases.append(('two compressed meta-blocks', w.bytes(), b'abcd'))
    w = Writer(); w.put(0, 1); header(w, False, 5, stored=True); w.raw(b'hello'); w.put(1, 1); w.put(1, 1)
    good = w.bytes()
    cases.append(('a byte after the end', good + b'\0', None))
    cases.append(('cut', good[:-1], None))
    bad = bytearray(good); bad[-1] |= 0x80
    cases.append(('nonzero padding at the end', bytes(bad), None))
    w = Writer(); w.put(0, 1); w.put(0, 1); w.put(0, 2); w.put(4, 16); w.put(1, 1); w.put(1, 1)
    w.raw(b'hello')
    stored = bytearray(w.bytes()); stored[3] |= 0x40
    cases.append(('nonzero padding before stored bytes', bytes(stored), None))
    w = Writer(); w.put(0, 1); w.put(0, 1); w.put(1, 2); w.put(4, 20); w.put(1, 1)
    w.raw(b'hello'); w.put(1, 1); w.put(1, 1)
    cases.append(('5 nibbles with a zero last one', w.bytes(), None))
    return cases


def corpus():
    """Inputs to compress: text, HTML, CSS, fonts and random bytes."""
    root = os.path.join(HERE, '..')
    files = []
    for pattern in ['README.md', 'CHANGELOG.md', 'tests/boxes/*.html', 'web/src/*.rt']:
        files += sorted(glob.glob(os.path.join(root, pattern)))[:4]
    files += sorted(glob.glob('/usr/share/fonts/truetype/dejavu/*.ttf'))[:2]
    data = [open(f, 'rb').read() for f in files]
    rng = random.Random(7)
    # Matches 140,000 bytes back: past a window of 2^17, inside one of 2^18.
    far = bytes(rng.randrange(256) for _ in range(140000)) * 2
    data += [b'', b'a', b'ab' * 3000, bytes(rng.randrange(256) for _ in range(5000)),
             bytes(rng.choice(b'acgt') for _ in range(70000)),
             far,
             'naïve café — 東京 ☃ '.encode() * 200]
    return data


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    if not os.path.exists(ZDUMP):
        print('build //zdump first')
        return 1
    failed = 0
    passed = 0
    for name, body, want in made_cases():
        ref = reference(body)
        got = run(body)
        expect = b'error invalid' if want is None else want
        if ref != want:
            print('CASE %s: the reference gives %r, the case says %r' % (name, ref, want))
            failed += 1
        elif got != expect:
            print('CASE %s: got %r, want %r' % (name, got[:60], expect[:60]))
            failed += 1
        else:
            passed += 1
    streams = []
    t_ours = t_ref = 0.0
    for data in corpus():
        for q in range(12):
            for lgwin in ([10, 16, 18, 22, 24] if len(data) < 300000 else [22]):
                mode = [brotli.MODE_GENERIC, brotli.MODE_TEXT, brotli.MODE_FONT][(q + lgwin) % 3]
                c = brotli.compress(data, quality=q, lgwin=lgwin, mode=mode)
                streams.append(c)
                t0 = time.time()
                got = run(c)
                t1 = time.time()
                brotli.decompress(c)
                t2 = time.time()
                t_ours += t1 - t0
                t_ref += t2 - t1
                if got != data:
                    print('COMPRESSED %d bytes, quality %d, window %d: got %r' % (len(data), q, lgwin, got[:60]))
                    failed += 1
                else:
                    passed += 1
    rng = random.Random(seed)
    fuzz_ok = 0
    for i in range(count):
        b = bytearray(rng.choice([s for s in streams if 0 < len(s) < 20000]))
        for _ in range(rng.randrange(1, 4)):
            r = rng.random()
            at = rng.randrange(len(b)) if b else 0
            if r < 0.6 and b:
                b[at] ^= 1 << rng.randrange(8)
            elif r < 0.8:
                b.insert(at, rng.randrange(256))
            elif b:
                del b[at:at + rng.randrange(1, 8)]
        body = bytes(b)
        ref = reference(body)
        got = run(body)
        expect = b'error invalid' if ref is None else ref
        if got != expect:
            failed += 1
            print('FUZZ %d: %s, got %r, the reference %r' % (i, body.hex()[:80], got[:40], expect[:40]))
        else:
            fuzz_ok += 1
    print('cases and streams: %d passed, fuzz: %d/%d agree, %d failed' % (passed, fuzz_ok, count, failed))
    print('time: %.1fs ours (with a process each), %.2fs the reference' % (t_ours, t_ref))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
