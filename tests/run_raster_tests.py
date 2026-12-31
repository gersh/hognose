#!/usr/bin/env python3
"""Checks the `raster` crate (through `paint`) against a model of its arithmetic in numpy.

Each case is a random script: a canvas, then fills, clips, scaled images (with random alpha) and
runs of text, at random places, many partly or wholly off the canvas or the clip, some with
negative or huge sizes. The model follows the formulas in raster/src/lib.rt; its text draws
FreeType's outlines (freetype-py, unhinted) as Skia does (tests/skia_glyph.py), with fontTools'
kerning and FreeType's scaling of the kerning. Every pixel must match.

    python3 tests/run_raster_tests.py [FONT.ttf] [--cases N] [--seed N] [--binary PATH]
"""
import math, os, random, subprocess, sys

import freetype
import numpy as np
from fontTools.ttLib import TTFont

import skia_glyph

HERE = os.path.dirname(os.path.abspath(__file__))
BINARY = os.path.join(HERE, "..", "bazel-bin", "paint", "paint")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
WORDS = [w.encode() for w in ["Hognose", "AVAW", "Typography", "wave", "To", "fjord", "Ångström", "naïve", "Ωμέγα", "日本"]]
WORDS += [b"x\xffy", b"\xe6\x97", b"\xc3"]  # malformed UTF-8: each bad byte or cut sequence is U+FFFD
FAR = 1 << 40


def near(v):
    return min(max(v, -FAR), FAR)


def arg(name, default):
    if name in sys.argv:
        return sys.argv[sys.argv.index(name) + 1]
    return default


def mul_fix(a, b):
    neg = (a < 0) != (b < 0)
    p = (abs(a) * abs(b) + 0x8000) >> 16
    return -p if neg else p


class Model:
    def __init__(self, face, tt):
        self.face, self.tt = face, tt
        self.cmap = tt.getBestCmap()
        self.ids = {n: i for i, n in enumerate(tt.getGlyphOrder())}
        self.order = tt.getGlyphOrder()
        self.kern = {}
        if "kern" in tt:
            for t in tt["kern"].kernTables:
                if getattr(t, "format", None) == 0 and t.coverage & 1:
                    self.kern = t.kernTable
                    break
        self.upem = tt["head"].unitsPerEm
        self.drawn = {}
        self.canvas = np.zeros((1, 1), np.int64)
        self.clip = (0, 0, 1, 1)

    def new(self, w, h, rgb):
        if 0 < w <= 16384 and 0 < h <= 16384 and w * h <= 1 << 24:
            self.canvas = np.full((h, w), rgb & 0xFFFFFF, np.int64)
            self.clip = (0, 0, w, h)

    def set_clip(self, x, y, w, h):
        H, W = self.canvas.shape
        x, y, w, h = near(x), near(y), max(near(w), 0), max(near(h), 0)
        x0 = min(max(x, 0), W)
        y0 = min(max(y, 0), H)
        self.clip = (x0, y0, min(max(x + w, x0), W), min(max(y + h, y0), H))

    def span(self, x, y, w, h):
        cx0, cy0, cx1, cy1 = self.clip
        x, y, w, h = near(x), near(y), max(near(w), 0), max(near(h), 0)
        x0 = min(max(x, cx0), cx1)
        y0 = min(max(y, cy0), cy1)
        return x0, min(max(x + w, x0), cx1), y0, min(max(y + h, y0), cy1)

    @staticmethod
    def blend(d, rgb, a):
        out = 0
        for sh in (16, 8, 0):
            s, dd = (rgb >> sh) & 255, (d >> sh) & 255
            out |= ((s * a + dd * (255 - a) + 127) // 255) << sh
        return out

    def put(self, x, y, rgb, a):
        if a == 0:
            return
        a = min(a, 255)
        self.canvas[y, x] = rgb & 0xFFFFFF if a == 255 else self.blend(int(self.canvas[y, x]), rgb, a)

    def fill(self, x, y, w, h, argb):
        x0, x1, y0, y1 = self.span(x, y, w, h)
        for py in range(y0, y1):
            for px in range(x0, x1):
                self.put(px, py, argb, argb >> 24)

    def glyph(self, cov, x, y, argb):
        bh, bw = cov.shape
        x0, x1, y0, y1 = self.span(x, y, bw, bh)
        alpha = min(argb >> 24, 255)
        for py in range(y0, y1):
            for px in range(x0, x1):
                c = int(cov[py - y, px - x])
                self.put(px, py, argb, (c * alpha + 127) // 255)

    @staticmethod
    def sample(d, n, size):
        at = ((2 * d + 1) * size * 256) // (2 * n) - 128
        at = min(max(at, 0), (size - 1) * 256)
        a = at >> 8
        return a, min(a + 1, size - 1), at & 255

    def image(self, rgba, iw, ih, x, y, w, h, clip=None):
        clip = normal(clip) if clip else None
        if w <= 0 or h <= 0 or w > 1 << 20 or h > 1 << 20:
            return
        a = rgba[:, :, 3].astype(np.int64)
        pre = [(rgba[:, :, k].astype(np.int64) * a + 127) // 255 for k in range(3)] + [a]
        x0, x1, y0, y1 = self.span(x, y, w, h)
        for py in range(y0, y1):
            ya, yb, fy = self.sample(py - y, h, ih)
            for px in range(x0, x1):
                xa, xb, fx = self.sample(px - x, w, iw)
                v = []
                for p in pre:
                    top = int(p[ya, xa]) * (256 - fx) + int(p[ya, xb]) * fx
                    bot = int(p[yb, xa]) * (256 - fx) + int(p[yb, xb]) * fx
                    v.append((top * (256 - fy) + bot * fy + 32768) >> 16)
                if clip:
                    cov = shape_coverage(clip, None, px * 64, py * 64)
                    v = [min(t, 255) * cov // 16 for t in v]
                al = v[3]
                if al == 0:
                    continue
                d = int(self.canvas[py, px])
                out = 0
                for k, sh in enumerate((16, 8, 0)):
                    out |= min(v[k] + (((d >> sh) & 255) * (255 - al) + 127) // 255, 255) << sh
                self.canvas[py, px] = out

    def rounded(self, outer, inner, argb):
        o = normal(outer)
        i = normal(inner) if inner else None
        alpha = min(argb >> 24, 255)
        if alpha == 0:
            return
        cx0, cy0, cx1, cy1 = self.clip
        lo_x, hi_x = shape_span(o[0], o[2])
        lo_y, hi_y = shape_span(o[1], o[3])
        x0 = min(max(lo_x, cx0), cx1)
        x1 = min(max(hi_x, x0), cx1)
        y0 = min(max(lo_y, cy0), cy1)
        y1 = min(max(hi_y, y0), cy1)
        for py in range(y0, y1):
            for px in range(x0, x1):
                c = shape_coverage(o, i, px * 64, py * 64)
                if c:
                    self.put(px, py, argb, (alpha * c + 8) // 16)

    def gradient(self, area, dx, dy, stops):
        s = normal(area)
        dx = max(-65536, min(65536, dx))
        dy = max(-65536, min(65536, dy))
        x, y, w, h = s[0], s[1], s[2], s[3]
        length = w * abs(dx) // 65536 + h * abs(dy) // 65536
        cx, cy = x + w // 2, y + h // 2
        cx0, cy0, cx1, cy1 = self.clip
        x0 = min(max(x // 64, cx0), cx1)
        x1 = min(max((x + w + 63) // 64, x0), cx1)
        y0 = min(max(y // 64, cy0), cy1)
        y1 = min(max((y + h + 63) // 64, y0), cy1)
        for py in range(y0, y1):
            for px in range(x0, x1):
                cov = shape_coverage(s, None, px * 64, py * 64)
                if not cov:
                    continue
                t = trunc_div(product(px * 64 + 32 - cx, dx), 65536) + trunc_div(product(py * 64 + 32 - cy, dy), 65536) + length // 2
                c = pick(stops, t)
                a = (c >> 24) * cov // 16
                if a == 0:
                    continue
                d = int(self.canvas[py, px])
                out = 0
                for sh in (16, 8, 0):
                    p = ((c >> sh) & 255) * cov // 16
                    out |= min(p + (((d >> sh) & 255) * (255 - a) + 127) // 255, 255) << sh
                self.canvas[py, px] = out

    def shadow(self, shape, sigma, argb, hole, inside):
        s, h = normal(shape), normal(hole)
        alpha = min(argb >> 24, 255)
        if alpha == 0:
            return
        sx, sy, sw, sh = s[0], s[1], s[2], s[3]
        m = min(max(sigma, 0), 1 << 28) * 3 if sigma > 0 else 0
        cx0, cy0, cx1, cy1 = self.clip
        bx, by, bw, bh, bm = (h[0], h[1], h[2], h[3], 0) if inside else (sx, sy, sw, sh, m)
        x0 = min(max((bx - bm) // 64, cx0), cx1)
        x1 = min(max((bx + bw + bm + 63) // 64, x0), cx1)
        y0 = min(max((by - bm) // 64, cy0), cy1)
        y1 = min(max((by + bh + bm + 63) // 64, y0), cy1)
        times = lambda a, b: max(0, min(65536, a)) * max(0, min(65536, b)) // 65536
        for py in range(y0, y1):
            for px in range(x0, x1):
                covered = shape_coverage(h, None, px * 64, py * 64)
                shown = covered if inside else 16 - covered
                if shown == 0:
                    a = 0
                elif inside and sigma > 0:
                    fx = within_edges(sx, sx + sw, px * 64 + 32, sigma)
                    fy = within_edges(sy, sy + sh, py * 64 + 32, sigma)
                    a = times(times(65536 - times(fx, fy), alpha * 256), shown * 4096) // 256
                elif inside:
                    a = times(times((16 - shape_coverage(s, None, px * 64, py * 64)) * 4096, alpha * 256), shown * 4096) // 256
                elif sigma > 0:
                    fx = within_edges(sx, sx + sw, px * 64 + 32, sigma)
                    fy = within_edges(sy, sy + sh, py * 64 + 32, sigma)
                    a = times(times(times(fx, fy), alpha * 256), shown * 4096) // 256
                else:
                    a = times(times(shape_coverage(s, None, px * 64, py * 64) * 4096, alpha * 256), shown * 4096) // 256
                if a > 0:
                    self.put(px, py, argb, min(a, 255))

    def text(self, s, x, y, size, argb):
        scale = ((size << 16) + self.upem // 2) // self.upem
        pen = x
        prev = None
        for ch in s.decode("utf-8", "replace"):
            name = self.cmap.get(ord(ch))
            g = self.ids[name] if name else 0
            if prev is not None:
                k = self.kern.get((self.order[prev], self.order[g]), 0)
                pen += mul_fix(k, scale)
            prev = g
            # Glyphs are drawn at the nearest quarter of a pixel.
            at = (pen + 8) // 16 * 16
            key = (g, size, at & 63)
            if key not in self.drawn:
                self.face.set_char_size(size, size, 72, 72)
                self.face.set_transform(freetype.Matrix(65536, 0, 0, 65536), freetype.Vector(0, 0))
                self.face.load_glyph(g, freetype.FT_LOAD_NO_HINTING)
                sl = self.face.glyph
                self.drawn[key] = skia_glyph.draw(sl.outline, at & 63) + (sl.advance.x,)
            cov, left, top, advance = self.drawn[key]
            self.glyph(cov, (at >> 6) + left, y - top, argb)
            pen += advance
        return pen


LIMIT = 1 << 30


def cap(v):
    return max(-LIMIT, min(LIMIT, v))


def normal(s):
    """raster::shape::normal: clamped, radii scaled by a fraction until each side's corners fit."""
    x, y, w, h, r = s[0], s[1], s[2], s[3], s[4:]
    w = min(max(w, 0), LIMIT)
    h = min(max(h, 0), LIMIT)
    r = [min(max(v, 0), LIMIT) for v in r]

    def fit(side, total, limit):
        if total <= side or total == 0:
            return limit
        n, d = limit
        return (side, total) if side * d < n * total else (n, d)
    q = fit(w, r[0] + r[2], (1, 1))
    q = fit(h, r[3] + r[5], q)
    q = fit(w, r[4] + r[6], q)
    q = fit(h, r[7] + r[1], q)
    return (cap(x), cap(y), w, h) + tuple(v * min(q[0], q[1]) // q[1] for v in r)


def in_ellipse(dx, dy, rx, ry):
    if rx <= 0 or ry <= 0:
        return False
    a = min(max(dx, 0), LIMIT) * 1024 // rx
    b = min(max(dy, 0), LIMIT) * 1024 // ry
    return a <= 1024 and b <= 1024 and a * a + b * b <= 1024 * 1024


def inside(s, px, py):
    x, y, w, h, r = s[0], s[1], s[2], s[3], s[4:]
    x1, y1 = x + w, y + h
    if px < x or px >= x1 or py < y or py >= y1:
        return False
    if px < x + r[0] and py < y + r[1]:
        return in_ellipse(x + r[0] - px, y + r[1] - py, r[0], r[1])
    if px >= x1 - r[2] and py < y + r[3]:
        return in_ellipse(px - (x1 - r[2]), y + r[3] - py, r[2], r[3])
    if px >= x1 - r[4] and py >= y1 - r[5]:
        return in_ellipse(px - (x1 - r[4]), py - (y1 - r[5]), r[4], r[5])
    if px < x + r[6] and py >= y1 - r[7]:
        return in_ellipse(x + r[6] - px, py - (y1 - r[7]), r[6], r[7])
    return True


def shape_coverage(o, i, px, py):
    """The pixel at (px, py) (1/64 pixels): how many of its 16 sample points are in o and not i."""
    n = 0
    for k in range(16):
        sx, sy = px + 8 + 16 * (k % 4), py + 8 + 16 * (k // 4)
        if inside(o, sx, sy) and not (i and inside(i, sx, sy)):
            n += 1
    return n


PHI = [round(0.5 * (1 + math.erf(k / 16 / math.sqrt(2))) * 65536) for k in range(-64, 65)]
PHI[0], PHI[-1] = 0, 65536


def phi(t):
    t = max(-4096, min(4095, t)) + 4096
    k = min(t // 64, 127)
    f = max(0, min(64, t - k * 64))
    a = PHI[k]
    d = max(0, min(65536, PHI[k + 1] - a))
    return a + d * min(f * 1024, 65536) // 65536


def within_edges(lo, hi, p, sigma):
    s = max(1, min(1 << 30, sigma))
    a = trunc_div(max(-(1 << 31), min(1 << 31, lo - p)) * 1024, s)
    b = trunc_div(max(-(1 << 31), min(1 << 31, hi - p)) * 1024, s)
    return max(phi(b) - phi(a), 0)


def trunc_div(a, b):
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def product(e, d):
    e = max(-(1 << 31), min(1 << 31, e))
    d = max(-65536, min(65536, d))
    p = abs(e) * abs(d)
    return -p if (e < 0) != (d < 0) else p


def premultiplied(c):
    a = c >> 24
    out = a << 24
    for sh in (16, 8, 0):
        out |= ((((c >> sh) & 255) * a + 127) // 255) << sh
    return out


def mix(p, q, f):
    f = max(0, min(256, f))
    out = 0
    for sh in (24, 16, 8, 0):
        out |= min((((p >> sh) & 255) * (256 - f) + ((q >> sh) & 255) * f + 128) >> 8, 255) << sh
    return out


def pick(stops, t):
    FAR = 1 << 40
    stops = stops[:16]
    if not stops:
        return 0
    t = max(-FAR, min(FAR, t))
    at = max(-FAR, min(FAR, stops[0][1]))
    color = premultiplied(stops[0][0])
    if t <= at:
        return color
    for argb, pos in stops[1:]:
        nxt = max(max(-FAR, min(FAR, pos)), at)
        c = premultiplied(argb)
        if t < nxt:
            span = max(nxt - at, 1)
            f = trunc_div(max(0, min(span, t - at)) * 256, span)
            return mix(color, c, f)
        at, color = nxt, c
    return color


def shape_span(a, n):
    return cap(a) // 64, (cap(a) + max(cap(n), 0) + 63) // 64


def number(v):
    return str(v)


def case(rng, font_bytes):
    w, h = rng.randrange(1, 90), rng.randrange(1, 70)
    script = [f"canvas {w} {h} #{rng.randrange(1 << 24):06x}".encode()]
    ops = [("canvas", w, h, int(script[0].split(b"#")[1], 16))]
    script += [f"data {len(font_bytes)}".encode() + b"\n" + font_bytes + b"font"]
    for _ in range(rng.randrange(1, 12)):
        k = rng.randrange(11)
        coord = lambda m: rng.choice([rng.randrange(-20, m + 20), rng.randrange(-1 << 41, 1 << 41), 0])
        size = lambda m: rng.choice([rng.randrange(-5, m + 10), rng.randrange(0, 1 << 41), 0, 1])
        color = rng.choice([rng.randrange(1 << 32), rng.randrange(1 << 24) | 0xFF000000, rng.randrange(1 << 24)])
        if k == 0:
            r = (coord(w), coord(h), size(w), size(h))
            script.append(f"fill {r[0]} {r[1]} {r[2]} {r[3]} #{color:08x}".encode())
            ops.append(("fill",) + r + (color,))
        elif k == 1:
            r = (coord(w), coord(h), size(w), size(h))
            script.append(f"clip {r[0]} {r[1]} {r[2]} {r[3]}".encode())
            ops.append(("clip",) + r)
        elif k == 2:
            script.append(b"unclip")
            ops.append(("unclip",))
        elif k == 3:
            iw, ih = rng.randrange(1, 12), rng.randrange(1, 12)
            px = np.array([[[rng.randrange(256), rng.randrange(256), rng.randrange(256),
                             rng.choice([0, 255, rng.randrange(256)])] for _ in range(iw)] for _ in range(ih)], np.uint8)
            r = (rng.randrange(-10, w), rng.randrange(-10, h), rng.choice([iw, rng.randrange(1, 2 * w + 2)]),
                 rng.choice([ih, rng.randrange(1, 2 * h + 2)]))
            raw = px.tobytes()
            script.append(f"data {len(raw)}".encode() + b"\n" + raw + f"image {r[0]} {r[1]} {r[2]} {r[3]} {iw} {ih}".encode())
            ops.append(("image", px, iw, ih) + r)
        elif k == 10:
            def box():
                bx, by = rng.randrange(-10 * 64, w * 64), rng.randrange(-10 * 64, h * 64)
                bw, bh = rng.randrange(-64, (w + 4) * 64), rng.randrange(-64, (h + 4) * 64)
                return (bx, by, bw, bh) + tuple(rng.choice([0, 0, rng.randrange(0, 20 * 64)]) for _ in range(8))
            o = box()
            hole = rng.choice([box(), (o[0] - rng.randrange(0, 300), o[1] - rng.randrange(0, 300)) + o[2:], (0, 0, 0, 0) + (0,) * 8])
            sigma = rng.choice([0, rng.randrange(1, 64), rng.randrange(64, 12 * 64), rng.randrange(-100, 0)])
            words = lambda t: " ".join(str(v) for v in t)
            inside = rng.random() < 0.4
            script.append(f"shadow {words(o)} {sigma} #{color:08x} {words(hole)} {int(inside)}".encode())
            ops.append(("shadow", o, sigma, color, hole, inside))
        elif k == 9:
            sx, sy = rng.randrange(-10 * 64, w * 64), rng.randrange(-10 * 64, h * 64)
            sw, sh = rng.randrange(-64, (w + 4) * 64), rng.randrange(-64, (h + 4) * 64)
            radius = lambda: rng.choice([0, 0, rng.randrange(0, 30 * 64)])
            area = (sx, sy, sw, sh) + tuple(radius() for _ in range(8))
            dx, dy = rng.choice([(0, 65536), (65536, 0), (0, -65536), (46341, 46341), (-30000, 58000),
                                 (rng.randrange(-70000, 70000), rng.randrange(-70000, 70000))])
            stops = [(rng.choice([rng.randrange(1 << 32), rng.randrange(1 << 24) | 0xFF000000]),
                      rng.choice([rng.randrange(-200 * 64, 200 * 64), rng.randrange(0, 60 * 64)]))
                     for _ in range(rng.randrange(0, 20))]
            words = " ".join(str(v) for v in area)
            st = " ".join(f"#{c:08x} {p}" for c, p in stops)
            script.append(f"gradient {words} {dx} {dy} {st}".encode())
            ops.append(("gradient", area, dx, dy, stops))
        elif k in (6, 7, 8):
            def shape():
                big = rng.random() < 0.1
                sw = rng.randrange(-64, (w + 4) * 64) if not big else rng.randrange(-1 << 41, 1 << 41)
                sh = rng.randrange(-64, (h + 4) * 64) if not big else rng.randrange(-1 << 41, 1 << 41)
                sx = rng.randrange(-10 * 64, w * 64)
                sy = rng.randrange(-10 * 64, h * 64)
                radius = lambda: rng.choice([0, rng.randrange(0, 40 * 64), rng.randrange(-64, 64), rng.randrange(0, 1 << 41)])
                return (sx, sy, sw, sh) + tuple(radius() for _ in range(8))
            words = lambda t: " ".join(str(v) for v in t)
            if k == 6:
                o = shape()
                script.append(f"round {words(o)} #{color:08x}".encode())
                ops.append(("rounded", o, None, color))
            elif k == 7:
                o = shape()
                d = [rng.randrange(0, 6 * 64) for _ in range(4)]
                i = (o[0] + d[3], o[1] + d[0], o[2] - d[1] - d[3], o[3] - d[0] - d[2]) + tuple(max(v - d[0], 0) for v in o[4:])
                if rng.random() < 0.3:
                    i = shape()
                script.append(f"ring {words(o)} {words(i)} #{color:08x}".encode())
                ops.append(("rounded", o, i, color))
            else:
                iw, ih = rng.randrange(1, 8), rng.randrange(1, 8)
                px = np.array([[[rng.randrange(256), rng.randrange(256), rng.randrange(256),
                                 rng.choice([0, 255, rng.randrange(256)])] for _ in range(iw)] for _ in range(ih)], np.uint8)
                r = (rng.randrange(-10, w), rng.randrange(-10, h), rng.randrange(1, 2 * w + 2), rng.randrange(1, 2 * h + 2))
                c = shape()
                raw = px.tobytes()
                script.append(f"data {len(raw)}".encode() + b"\n" + raw + f"imagein {words(r)} {iw} {ih} {words(c)}".encode())
                ops.append(("imagein", px, iw, ih, r, c))
        else:
            s = b" ".join(rng.choice(WORDS) for _ in range(rng.randrange(1, 4)))
            x, y = rng.randrange(-200, w * 64), rng.randrange(-5, h + 20)
            sz = rng.choice([7, 9.5, 12, 13.25, 16, 24, 40]) * 64
            sz = int(sz)
            script.append(f"text {x} {y} {sz} #{color:08x} ".encode() + s)
            ops.append(("text", x, y, sz, color, s))
    return b"\n".join(script) + b"\n", ops


def run_model(model, ops):
    for op in ops:
        k = op[0]
        if k == "canvas":
            model.new(*op[1:])
        elif k == "fill":
            model.fill(*op[1:])
        elif k == "clip":
            model.set_clip(*op[1:])
        elif k == "unclip":
            H, W = model.canvas.shape
            model.clip = (0, 0, W, H)
        elif k == "shadow":
            model.shadow(*op[1:])
        elif k == "gradient":
            model.gradient(*op[1:])
        elif k == "rounded":
            model.rounded(*op[1:])
        elif k == "imagein":
            px, iw, ih, r, c = op[1:]
            model.image(px, iw, ih, *r, clip=c)
        elif k == "image":
            px, iw, ih, x, y, w, h = op[1:]
            model.image(px, iw, ih, x, y, w, h)
        else:
            x, y, sz, color, s = op[1:]
            model.text(s, x, y, sz, color)
    c = model.canvas
    return np.stack([(c >> 16) & 255, (c >> 8) & 255, c & 255], axis=-1).astype(np.uint8)


def parse_ppm(out):
    parts = out.split(b"\n", 3)
    w, h = (int(v) for v in parts[1].split())
    return np.frombuffer(parts[3], np.uint8).reshape(h, w, 3)


def main():
    fonts = [a for a in sys.argv[1:] if a.endswith(".ttf")] or [FONT]
    binary = arg("--binary", BINARY)
    cases = int(arg("--cases", "300"))
    rng = random.Random(int(arg("--seed", "1")))
    font_bytes = open(fonts[0], "rb").read()
    face = freetype.Face(fonts[0])
    tt = TTFont(fonts[0])
    bad = 0
    pixels = 0
    for n in range(cases):
        script, ops = case(rng, font_bytes)
        out = subprocess.run([binary], input=script, capture_output=True, timeout=120).stdout
        ours = parse_ppm(out)
        want = run_model(Model(face, tt), ops)
        pixels += want.shape[0] * want.shape[1]
        if ours.shape != want.shape or not np.array_equal(ours, want):
            bad += 1
            if bad <= 5:
                diff = "shape" if ours.shape != want.shape else f"{int((ours != want).any(axis=-1).sum())} pixels"
                print(f"FAIL  case {n}: {diff} differ; ops {[o[0] for o in ops]}")
                open(f"raster_case_{n}.txt", "wb").write(script)
    print(f"{'ok   ' if bad == 0 else 'FAIL '} {cases} scripts ({pixels} pixels), {cases - bad} identical to the model")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
