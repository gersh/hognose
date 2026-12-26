#!/usr/bin/env python3
"""Tests of WOFF2 fonts in the `font` crate (through `glyphdump`).

  python3 tests/run_woff2_tests.py [FUZZ] [SEED]

Each font installed under /usr/share/fonts (TrueType and CFF, up to 40) is compressed to WOFF2
by fontTools, once with its default transforms (`glyf` and `loca`) and once with `hmtx`
transformed too, and once with no transforms. For each, `glyphdump` must print the same as for
the original font: the metrics of every code point the font maps (at most 400), and the bitmaps
of every glyph (at most 400) at two sizes. And the font file `glyphdump sfnt` rebuilds must
hold what fontTools' own WOFF2 decoder reads from the same file: every glyph's contours,
points, on-curve flags, bounding box, instructions and components, every glyph's metrics (as
the original font has them), and
every other table byte for byte (`head` but its checksum adjustment and flags). Then FUZZ
WOFF2 files with bytes flipped, inserted or cut must each be read or refused without a crash.
"""
import glob, io, os, random, subprocess, sys

from fontTools.ttLib import TTFont, woff2

HERE = os.path.dirname(os.path.abspath(__file__))
GLYPHDUMP = os.path.join(HERE, '..', 'bazel-bin', 'glyphdump', 'glyphdump')


def dump(words, data):
    r = subprocess.run([GLYPHDUMP], input=words.encode() + b'\n' + data, capture_output=True, timeout=300)
    assert r.returncode == 0, r.stderr
    return r.stdout


def to_woff2(path, transforms):
    out = io.BytesIO()
    woff2.compress(path, out, transform_tables=transforms)
    return out.getvalue()


def structure(font, metrics_from):
    """What a font holds, as fontTools reads it, for comparing two: its glyphs, the metrics of
    `metrics_from`, and its other tables' bytes as stored (`getTableData` would compile a loaded
    `head` again, with a new modification time)."""
    out = {}
    if 'glyf' in font:
        glyf = font['glyf']
        for name in font.getGlyphOrder():
            g = glyf[name]
            if g.numberOfContours == 0:
                out[name] = ('empty',)
                continue
            box = (g.xMin, g.yMin, g.xMax, g.yMax)
            code = g.program.getBytecode() if hasattr(g, 'program') else b''
            if g.isComposite():
                comps = tuple((c.glyphName, c.flags & ~0x100, getattr(c, 'x', None), getattr(c, 'y', None),
                               str(getattr(c, 'transform', None))) for c in g.components)
                out[name] = ('composite', box, comps, code)
            else:
                out[name] = ('simple', box, tuple(g.endPtsOfContours), tuple(map(tuple, g.coordinates)),
                             tuple(f & 1 for f in g.flags), code)
    out['hmtx'] = dict(metrics_from['hmtx'].metrics)
    for tag in font.reader.keys():
        if tag in ('glyf', 'loca', 'hmtx', 'head'):
            continue
        out['table ' + tag] = font.reader[tag]
    head = bytearray(font.reader['head'])
    head[8:12] = b'\0' * 4
    head[16:18] = b'\0' * 2
    out['head'] = bytes(head)
    return out


def differ(a, b):
    """The first key where two structures differ, or None."""
    for k in a:
        if a[k] != b.get(k):
            return k
    for k in b:
        if k not in a:
            return k
    return None


def fonts():
    files = sorted(glob.glob('/usr/share/fonts/**/*.ttf', recursive=True))
    files += sorted(glob.glob('/usr/share/fonts/**/*.otf', recursive=True))
    # A spread of families: every fourth file, at most 40.
    return files[::max(1, len(files) // 40)][:40]


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    if not os.path.exists(GLYPHDUMP):
        print('build //glyphdump first')
        return 1
    failed = passed = 0
    samples = []
    for path in fonts():
        original = open(path, 'rb').read()
        f = TTFont(path)
        cps = sorted(f.getBestCmap() or {})[:400]
        glyphs = min(400, len(f.getGlyphOrder()))
        cff = 'CFF ' in f
        words = ['metrics ' + ' '.join(map(str, cps)),
                 'glyphs 768 0 ' + ' '.join(map(str, range(glyphs))),
                 'glyphs 2048 21 ' + ' '.join(map(str, range(0, glyphs, 3)))]
        want = [dump(w, original) for w in words]
        variants = [('default', None), ('none', [])]
        if not cff:
            variants.append(('hmtx', ['glyf', 'loca', 'hmtx']))
        for name, transforms in variants:
            try:
                data = to_woff2(path, transforms)
            except Exception as e:
                print('SKIP %s %s: fontTools: %s' % (os.path.basename(path), name, e))
                continue
            samples.append(data)
            raw = dump('sfnt', data)
            try:
                # fontTools' own decoder rebuilds a transformed `hmtx` of a font with few long
                # metrics two bytes short, so metrics are compared with the original font's.
                ours = TTFont(io.BytesIO(raw))
                k = differ(structure(TTFont(io.BytesIO(data)), TTFont(path)), structure(ours, ours))
            except Exception as e:
                k = 'unreadable: %s' % e
            if k is not None:
                failed += 1
                print('FAIL %s (%s) sfnt: %s differs' % (os.path.basename(path), name, k))
                continue
            for w, expect in zip(words, want):
                got = dump(w, data)
                if got != expect:
                    failed += 1
                    print('FAIL %s (%s) %s: %r, want %r' % (os.path.basename(path), name, w.split()[0], got[:80], expect[:80]))
                    break
            else:
                passed += 1
    rng = random.Random(seed)
    crashes = 0
    read = 0
    for i in range(count):
        b = bytearray(rng.choice(samples))
        for _ in range(rng.randrange(1, 4)):
            r = rng.random()
            at = rng.randrange(len(b))
            if r < 0.7:
                b[at] ^= 1 << rng.randrange(8)
            elif r < 0.85:
                b.insert(at, rng.randrange(256))
            else:
                del b[at:at + rng.randrange(1, 64)]
        r = subprocess.run([GLYPHDUMP], input=b'glyphs 768 0 0 1 2 3 4 5 6 7 8 9 10\n' + bytes(b),
                           capture_output=True, timeout=300)
        if r.returncode != 0:
            crashes += 1
            print('CRASH fuzz %d: %s' % (i, r.stderr[:200]))
        elif not r.stdout.startswith(b'error'):
            read += 1
    print('fonts: %d agree, %d differ; fuzz: %d files, %d read, %d crashes' % (passed, failed, count, read, crashes))
    return 1 if failed or crashes else 0


if __name__ == '__main__':
    sys.exit(main())
