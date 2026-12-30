"""A model of how glyphs are drawn (font/src/edges.rt): FreeType's outline, its curves cut into
lines as Skia's edge builder cuts them, each end at a quarter of a pixel vertically, and the area
under the lines added up by FreeType's walk (`gray_render_line`). For run_raster_tests.py.

Coordinates are 24.8, y up. TrueType's quadratic curves only.
"""
import math

import numpy as np

ONE = 65536


def snap(y):
    return (y + 32) // 64 * 64


def between(a, b, t):
    return a + (((b - a) * t + ONE // 2) >> 16)


def quadratic(p0, p1, p2):
    """The points after `p0` of a curve that only rises or only falls (SkQuadraticEdge)."""
    dx = abs((2 * p1[0] - p0[0] - p2[0]) >> 2)
    dy = abs((2 * p1[1] - p0[1] - p2[1]) >> 2)
    far = (max(dx, dy) + min(dx, dy) // 2 + 16) >> 5
    k = min(max(far.bit_length() // 2 if far > 0 else 0, 1), 6)
    n = 1 << k
    return [tuple(((n - i) ** 2 * p0[j] + 2 * i * (n - i) * p1[j] + i * i * p2[j]) >> (2 * k) for j in (0, 1))
            for i in range(1, n)] + [p2]


def curve(p0, p1, p2):
    """As `quadratic`, for any: cut first where it turns up or down (SkChopQuadAtYExtrema)."""
    a, b = p0[1] - p1[1], p0[1] - 2 * p1[1] + p2[1]
    if a * (p1[1] - p2[1]) >= 0:
        return quadratic(p0, p1, p2)
    if b < 0:
        a, b = -a, -b
    t = a * ONE // b
    l = [between(p0[j], p1[j], t) for j in (0, 1)]
    r = [between(p1[j], p2[j], t) for j in (0, 1)]
    m = (between(l[0], r[0], t), between(l[1], r[1], t))
    return quadratic(p0, (l[0], m[1]), m) + quadratic(m, (r[0], m[1]), p2)


def polygons(points, tags, contours):
    """The outline's contours as lists of points, the first again at the end."""
    out, first = [], 0
    for end in contours:
        pts = points[first:end + 1]
        on = [bool(t & 1) for t in tags[first:end + 1]]
        first = end + 1
        if len(pts) < 2:
            continue
        # The points the format leaves out, halfway between two off the curve.
        full = []
        for i in range(len(pts)):
            full.append((pts[i], on[i]))
            q, qon = pts[(i + 1) % len(pts)], on[(i + 1) % len(pts)]
            if not on[i] and not qon:
                full.append((((pts[i][0] + q[0]) >> 1, (pts[i][1] + q[1]) >> 1), True))
        at = next(i for i, f in enumerate(full) if f[1])
        full = full[at:] + full[:at + 1]
        poly, i = [full[0][0]], 1
        while i < len(full):
            if full[i][1]:
                poly.append(full[i][0])
                i += 1
            else:
                poly += curve(poly[-1], full[i][0], full[i + 1][0])
                i += 2
        out.append(poly)
    return out


def walk(cover, area, x1, y1, x2, y2):
    """Adds a line's cover and area to each cell it crosses."""
    def add(ex, ey, a, b):
        cover[ey, ex] += a
        area[ey, ex] += a * b
    ex1, ey1, ex2, ey2 = x1 >> 8, y1 >> 8, x2 >> 8, y2 >> 8
    fx1, fy1, dx, dy = x1 & 255, y1 & 255, x2 - x1, y2 - y1
    if dy == 0:
        return
    rx = 0xFFFFFFFF // abs(dx) if dx else 0
    ry = 0xFFFFFFFF // abs(dy)
    prod = dx * fy1 - dy * fx1
    while (ex1, ey1) != (ex2, ey2):
        if dx == 0:
            fy2 = 256 if dy > 0 else 0
            add(ex1, ey1, fy2 - fy1, 2 * fx1)
            fy1 = 256 - fy2
            ey1 += 1 if dy > 0 else -1
        elif prod - dx * 256 > 0 and prod <= 0:
            fy2 = -prod * rx >> 32
            prod -= dy * 256
            add(ex1, ey1, fy2 - fy1, fx1)
            fx1, fy1, ex1 = 256, fy2, ex1 - 1
        elif prod - dx * 256 + dy * 256 > 0 and prod - dx * 256 <= 0:
            prod -= dx * 256
            fx2 = -prod * ry >> 32
            add(ex1, ey1, 256 - fy1, fx1 + fx2)
            fx1, fy1, ey1 = fx2, 0, ey1 + 1
        elif prod + dy * 256 >= 0 and prod - dx * 256 + dy * 256 <= 0:
            prod += dy * 256
            fy2 = prod * rx >> 32
            add(ex1, ey1, fy2 - fy1, fx1 + 256)
            fx1, fy1, ex1 = 0, fy2, ex1 + 1
        else:
            fx2 = prod * ry >> 32
            prod += dx * 256
            add(ex1, ey1, -fy1, fx1 + fx2)
            fx1, fy1, ey1 = fx2, 256, ey1 - 1
    add(ex1, ey1, (y2 & 255) - fy1, fx1 + (x2 & 255))


def draw(outline, shift):
    """The coverage of `outline` (freetype-py's, 26.6) moved right by `shift` 64ths, and its
    top left corner: columns right of the pen, rows above the baseline."""
    pts = [(x + shift, y) for x, y in outline.points]
    if not pts:
        return np.zeros((0, 0), np.uint8), 0, 0
    left, right = min(p[0] for p in pts) // 64, math.ceil(max(p[0] for p in pts) / 64)
    bottom, top = min(p[1] for p in pts) // 64, math.ceil(max(p[1] for p in pts) / 64)
    w, h = right - left, top - bottom
    if w <= 0 or h <= 0:
        return np.zeros((0, 0), np.uint8), 0, 0
    cover, area = np.zeros((h + 1, w + 1), np.int64), np.zeros((h + 1, w + 1), np.int64)
    moved = [((x - left * 64) * 4, (y - bottom * 64) * 4) for x, y in pts]
    for poly in polygons(moved, outline.tags, outline.contours):
        for a, b in zip(poly, poly[1:]):
            walk(cover, area, a[0], snap(a[1]), b[0], snap(b[1]))
    v = (np.cumsum(cover, axis=1) * 512 - area) >> 9
    v = np.minimum(np.where(v < 0, ~v, v), 255)
    return v[:h, :w][::-1].astype(np.uint8), left, top
