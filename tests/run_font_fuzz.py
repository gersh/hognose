#!/usr/bin/env python3
"""Fuzz of glyphdump: mutated TrueType fonts must never crash it or hang it.

The seeds are the fonts given, cut down with fontTools' subsetter to printable ASCII (so each
case is small, and a mutation is likely to land in a table the crate reads). Each case flips
bytes, overwrites runs, inserts or deletes bytes, or truncates the font, mostly within one of
the tables the crate reads (`cmap`, `glyf`, `loca`, `hmtx`, `hhea`, `head`, `maxp`, `kern`).
glyphdump is then asked to draw every glyph id (up to 300) and a few past the font's count, at a random
size and shift. A case passes if glyphdump exits with status 0 within the time limit and prints
either `error ...` or one well-formed bitmap per glyph asked for. Where FreeType also loads every
real glyph of the case, how often all those bitmaps agree is counted too (corrupt fonts are where
rasterizers legitimately differ, so this is reported, not required).

    python3 tests/run_font_fuzz.py FONT.ttf|FONT.otf... [--seed N] [--cases N] [--binary PATH]
"""
import io, os, random, struct, subprocess, sys

import freetype
import numpy as np
from fontTools import subset
from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
BINARY = os.path.join(HERE, "..", "bazel-bin", "glyphdump", "glyphdump")
TABLES = [b"cmap", b"glyf", b"loca", b"hmtx", b"hhea", b"head", b"maxp", b"kern"]


def arg(name, default):
    if name in sys.argv:
        return sys.argv[sys.argv.index(name) + 1]
    return default


def small(path):
    """The font cut down to printable ASCII, hinting dropped, kern kept."""
    font = TTFont(path)
    opts = subset.Options()
    opts.hinting = False
    opts.layout_features = []
    opts.legacy_kern = True
    opts.notdef_outline = True
    s = subset.Subsetter(opts)
    s.populate(unicodes=range(0x20, 0x7F))
    s.subset(font)
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def tables(data):
    """Where each table the crate reads is: (offset, length)."""
    found = []
    if len(data) < 12:
        return found
    n = struct.unpack(">H", data[4:6])[0]
    for k in range(n):
        rec = data[12 + 16 * k: 28 + 16 * k]
        if len(rec) < 16:
            break
        tag, _, off, length = struct.unpack(">4sIII", rec)
        if tag in TABLES and off + length <= len(data) and length:
            found.append((off, length))
    return found


def mutate(rng, data):
    b = bytearray(data)
    spans = tables(data)
    for _ in range(rng.choice([1, 1, 2, 3, 8])):
        if not b:
            break
        if spans and rng.random() < 0.9:
            off, length = rng.choice(spans)
            i = min(off + rng.randrange(length), len(b) - 1)
        else:
            i = rng.randrange(len(b))
        k = rng.randrange(7)
        if k == 0:
            b[i] ^= 1 << rng.randrange(8)
        elif k == 1:
            b[i] = rng.choice([0, 0xFF, 0x7F, 0x80, rng.randrange(256)])
        elif k == 2:
            n = rng.randrange(1, 16)
            b[i:i + n] = bytes(rng.randrange(256) for _ in range(n))
        elif k == 3:
            b[i:i] = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 8)))
        elif k == 4:
            del b[i:i + rng.randrange(1, 32)]
        elif k == 5:
            # A big 16-bit value: counts, offsets and coordinates.
            b[i:i + 2] = rng.choice([b"\xff\xff", b"\x7f\xff", b"\x80\x00", b"\x00\x00"])
        else:
            del b[i:]
    return bytes(b)


def parse(out, count):
    """The bitmaps glyphdump printed, or None if its output is malformed."""
    res = []
    at = 0
    for _ in range(count):
        nl = out.find(b"\n", at)
        if nl < 0:
            return None
        try:
            left, top, w, h, adv = (int(v) for v in out[at:nl].split())
        except ValueError:
            return None
        if w < 0 or h < 0 or (w == 0) != (h == 0):
            return None
        at = nl + 1
        if len(out) < at + w * h:
            return None
        res.append((left, top, w, h, adv, out[at:at + w * h]))
        at += w * h
    return res if at == len(out) else None


def freetype_all(data, glyphs, size, shift):
    try:
        face = freetype.Face(io.BytesIO(data))
        face.set_pixel_sizes(size, size)
        face.set_transform(freetype.Matrix(65536, 0, 0, 65536), freetype.Vector(shift, 0))
        res = []
        for g in glyphs:
            face.load_glyph(g, freetype.FT_LOAD_NO_HINTING | freetype.FT_LOAD_RENDER)
            s = face.glyph
            b = s.bitmap
            a = bytes(np.array(b.buffer, dtype=np.uint8).reshape(b.rows, b.pitch)[:, :b.width].tobytes()) if b.rows else b""
            res.append((s.bitmap_left, s.bitmap_top, b.width, b.rows, s.advance.x, a))
        return res
    except Exception:
        return None


def main():
    paths = [a for a in sys.argv[1:] if a.endswith((".ttf", ".otf"))]
    binary = arg("--binary", BINARY)
    rng = random.Random(int(arg("--seed", "1")))
    cases = int(arg("--cases", "2000"))
    corpus = [small(p) for p in paths]
    bad = drawn = refused = both = agree = 0
    for n in range(cases):
        data = mutate(rng, rng.choice(corpus))
        size = rng.choice([7, 12, 16, 33, 64])
        shift = rng.randrange(64)
        try:
            count = TTFont(io.BytesIO(data), lazy=True)["maxp"].numGlyphs
        except Exception:
            count = 100
        glyphs = list(range(min(count, 300) + 3))
        line = " ".join(str(v) for v in ["glyphs", size * 64, shift] + glyphs).encode() + b"\n"
        try:
            p = subprocess.run([binary], input=line + data, capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            bad += 1
            print(f"HANG  case {n}")
            open(f"font_fuzz_{n}.ttf", "wb").write(data)
            continue
        out = p.stdout
        ok = p.returncode == 0
        if ok and out.startswith(b"error "):
            refused += 1
        elif ok:
            ours = parse(out, len(glyphs))
            ok = ours is not None
            if ok:
                drawn += 1
                real = min(count, len(glyphs))
                ref = freetype_all(data, glyphs[:real], size, shift)
                if ref is not None:
                    both += 1
                    agree += ours[:real] == ref
        if not ok:
            bad += 1
            print(f"FAIL  case {n}: exit {p.returncode}, {out[:40]!r}")
            open(f"font_fuzz_{n}.ttf", "wb").write(data)
    print(f"{cases} cases: {drawn} drawn, {refused} refused, {bad} crashed, hung or malformed")
    print(f"drawn by both: {both}, every bitmap the same: {agree}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
