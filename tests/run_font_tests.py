#!/usr/bin/env python3
"""Checks the `font` crate (through `glyphdump`) against fontTools and FreeType.

For each font given:
- metrics: every code point in the font's best Unicode cmap gets the same glyph, advance and
  left side bearing as fontTools reads, and the header values match;
- kerning: every pair in the font's `kern` table, and as many pairs that aren't, give the same
  value as fontTools reads;
- rendering: glyphs (printable ASCII and Latin-1, and a spread of the rest) at several pixel
  sizes and pen shifts, against FreeType without hinting (`FT_LOAD_NO_HINTING`, gray). Both
  bitmaps are placed by their own left and top, and compared pixel by pixel. A glyph passes if
  no pixel differs by more than TOLERANCE levels of 255 (0: the crate follows FreeType's
  arithmetic, so every byte should match), and the advance matches.

A font with CFF outlines is checked the same way (its charstrings against FreeType's CFF
driver). A font with neither (bitmaps only) must be refused as unsupported.
FreeType is freetype-py's bundled build (2.13.2 when this was written).

Usage: run_font_tests.py FONT.ttf... [--binary PATH] [--glyphs N] [-v]
"""
import io
import copy, os, random, subprocess, sys

import freetype
import numpy as np
from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
BINARY = os.path.join(HERE, "..", "bazel-bin", "glyphdump", "glyphdump")
SIZES = [8, 11, 12, 13, 16, 20, 24, 32, 48, 96]
TOLERANCE = 0


def arg(name, default):
    if name in sys.argv:
        return sys.argv[sys.argv.index(name) + 1]
    return default


def dump(binary, words, font_bytes):
    line = " ".join(str(w) for w in words).encode() + b"\n"
    return subprocess.run([binary], input=line + font_bytes, capture_output=True, timeout=600).stdout


def check_metrics(binary, path, data, tt):
    cmap = tt.getBestCmap() or {}
    order = tt.getGlyphOrder()
    ids = {name: i for i, name in enumerate(order)}
    cps = sorted(cmap)
    out = dump(binary, ["metrics"] + cps, data).decode().split("\n")
    head = [int(v) for v in out[0].split()]
    want = [tt["head"].unitsPerEm, tt["hhea"].ascent, tt["hhea"].descent, tt["hhea"].lineGap, tt["maxp"].numGlyphs]
    # A font that says to use its typographic metrics (OS/2 fsSelection bit 7) has those.
    os2 = tt["OS/2"] if "OS/2" in tt else None
    if os2 is not None and os2.version >= 4 and os2.fsSelection & 0x80:
        want[1:4] = [os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap]
    bad = 0
    if head != want:
        print(f"FAIL  {path}: header {head}, want {want}")
        bad += 1
    hmtx = tt["hmtx"].metrics
    for cp, line in zip(cps, out[1:]):
        _, g, adv, lsb = (int(v) for v in line.split())
        name = cmap[cp]
        wg = ids[name]
        wadv, wlsb = hmtx[name]
        if (g, adv, lsb) != (wg, wadv, wlsb):
            bad += 1
            if bad < 10:
                print(f"FAIL  {path}: U+{cp:04X} gives glyph {g} ({adv}, {lsb}), want {wg} ({wadv}, {wlsb})")
    # Code points not in the font map to glyph 0.
    missing = [cp for cp in (0x1, 0xFFFE, 0x10FFFD, 0xE01EF) if cp not in cmap]
    out2 = dump(binary, ["metrics"] + missing, data).decode().split("\n")[1:]
    for cp, line in zip(missing, out2):
        if int(line.split()[1]) != 0:
            bad += 1
            print(f"FAIL  {path}: U+{cp:04X} is not in the font but gives glyph {line.split()[1]}")
    print(f"{'ok   ' if bad == 0 else 'FAIL '} {os.path.basename(path)}: metrics of {len(cps)} code points")
    return bad == 0


# Features HarfBuzz applies by default that move or change glyphs other than by kerning: off, so
# that what it does to a pair is the `kern` feature's pair adjustment alone.
NOT_KERN = ["liga", "clig", "calt", "rlig", "ccmp", "locl", "dist", "mark", "mkmk", "curs", "abvm", "blwm"]


def check_gpos_kerning(binary, path, data, tt, rng):
    """Without a `kern` table, kerning is from `GPOS`: each pair's adjustment of the first
    glyph's advance as HarfBuzz shapes the pair with only `kern` on."""
    if "GPOS" not in tt:
        return True
    import uharfbuzz as hb
    font = hb.Font(hb.Face(hb.Blob(open(path, "rb").read())))
    cmap = tt.getBestCmap() or {}
    hmtx = tt["hmtx"].metrics
    latin = [cp for cp in sorted(cmap) if 0x20 < cp < 0x250]
    if not latin:
        return True
    pairs = [(a, b) for a in latin if a < 0x7f for b in latin if b < 0x7f]
    for _ in range(3000):
        pairs.append((rng.choice(latin), rng.choice(latin)))
    features = {"kern": True, **{f: False for f in NOT_KERN}}
    want = []
    for a, b in pairs:
        buf = hb.Buffer()
        buf.add_codepoints([a, b])
        buf.direction, buf.script = "ltr", "Latn"
        hb.shape(font, buf, features)
        g = [i.codepoint for i in buf.glyph_infos]
        if g != [tt.getGlyphID(cmap[a]), tt.getGlyphID(cmap[b])]:
            want.append(None)
            continue
        want.append(buf.glyph_positions[0].x_advance - hmtx[cmap[a]][0])
    out = dump(binary, ["kern"] + [x for a, b in pairs for x in (a, b)], data).decode().split()
    checked = [(w, int(o)) for w, o in zip(want, out) if w is not None]
    bad = sum(1 for w, o in checked if w != o) + (len(out) != len(pairs))
    kerned = sum(1 for w, _ in checked if w != 0)
    print(f"{'ok   ' if bad == 0 else 'FAIL '} {os.path.basename(path)}: GPOS kerning of {len(checked)} pairs, {kerned} kerned ({bad} wrong)")
    if bad and "-v" in sys.argv:
        for (a, b), w, o in [(p, w, o) for p, w, o in zip(pairs, want, out) if w is not None and w != int(o)][:10]:
            print(f"      {chr(a)}{chr(b)}: HarfBuzz {w}, ours {o}")
    return bad == 0


def attachments(tt):
    """The `mark`, `mkmk`, `abvm` and `blwm` features' attachment subtables (types 4, 5 and 6,
    format 1, also through extension lookups) in lookup order, as fontTools reads them."""
    if "GPOS" not in tt:
        return []
    g = tt["GPOS"].table
    wanted = set()
    for fr in g.FeatureList.FeatureRecord if g.FeatureList else []:
        if fr.FeatureTag in ("mark", "mkmk", "abvm", "blwm"):
            wanted.update(fr.Feature.LookupListIndex)
    out = []
    for i in sorted(wanted):
        lk = g.LookupList.Lookup[i]
        for st in lk.SubTable:
            kind = lk.LookupType
            if kind == 9:
                kind, st = st.ExtensionLookupType, st.ExtSubTable
            if kind in (4, 5, 6) and st.Format == 1:
                out.append((kind, st))
    return out


def attach_want(subtables, gid, prev, mark, to_mark, component):
    """Where the first subtable that covers both glyphs puts `mark` after `prev`."""
    for kind, st in subtables:
        if (kind == 6) != to_mark:
            continue
        marks = st.MarkCoverage.glyphs if kind != 6 else st.Mark1Coverage.glyphs
        bases = {4: lambda: st.BaseCoverage.glyphs, 5: lambda: st.LigatureCoverage.glyphs, 6: lambda: st.Mark2Coverage.glyphs}[kind]()
        names = [n for n in marks]
        mname, pname = gid[mark], gid[prev]
        if mname not in names or pname not in bases:
            continue
        rec = (st.MarkArray if kind != 6 else st.Mark1Array).MarkRecord[names.index(mname)]
        bi = bases.index(pname)
        if kind == 4:
            a = st.BaseArray.BaseRecord[bi].BaseAnchor[rec.Class]
        elif kind == 6:
            a = st.Mark2Array.Mark2Record[bi].Mark2Anchor[rec.Class]
        else:
            comps = st.LigatureArray.LigatureAttach[bi].ComponentRecord
            if not comps:
                continue
            c = len(comps) - 1 if component == 0 else min(component, len(comps)) - 1
            a = comps[c].LigatureAnchor[rec.Class]
        if a is None:
            continue
        return (a.XCoordinate - rec.MarkAnchor.XCoordinate, a.YCoordinate - rec.MarkAnchor.YCoordinate)
    return None


def check_attachment(binary, path, data, tt, rng):
    """`GPOS` mark attachment: for marks on bases, on each component of ligatures, and on
    marks, the offset we read is the one fontTools' reading of the same subtables gives."""
    subtables = attachments(tt)
    if not subtables:
        return True
    order = tt.getGlyphOrder()
    gid = {i: n for i, n in enumerate(order)}
    ids = {n: i for i, n in enumerate(order)}
    quads = []
    for kind, st in subtables:
        marks = st.MarkCoverage.glyphs if kind != 6 else st.Mark1Coverage.glyphs
        bases = {4: lambda: st.BaseCoverage.glyphs, 5: lambda: st.LigatureCoverage.glyphs, 6: lambda: st.Mark2Coverage.glyphs}[kind]()
        for _ in range(150):
            m, b = ids[rng.choice(marks)], ids[rng.choice(bases)]
            for c in ((0, 1, 2, 3, 9) if kind == 5 else (0,)):
                quads.append((b, m, 1 if kind == 6 else 0, c))
    # Pairs no subtable covers: none.
    for _ in range(100):
        quads.append((rng.randrange(len(order)), rng.randrange(len(order)), rng.randrange(2), 0))
    want = [attach_want(subtables, gid, b, m, t == 1, c) for b, m, t, c in quads]
    out = dump(binary, ["attach"] + [x for q in quads for x in q], data).decode().splitlines()
    got = [None if o == "none" else tuple(int(v) for v in o.split()) for o in out]
    bad = sum(1 for w, o in zip(want, got) if w != o) + (len(got) != len(quads))
    kinds = sorted(set(k for k, _ in subtables))
    placed = sum(1 for w in want if w is not None)
    print(f"{'ok   ' if bad == 0 else 'FAIL '} {os.path.basename(path)}: mark attachment (types {kinds}) of {len(quads)} pairs, {placed} placed ({bad} wrong)")
    if bad and "-v" in sys.argv:
        for q, w, o in [(q, w, o) for q, w, o in zip(quads, want, got) if w != o][:10]:
            print(f"      {gid[q[0]]} {gid[q[1]]} {q[2:]}: fontTools {w}, ours {o}")
    return bad == 0


def check_kerning(binary, path, data, tt, rng):
    if "kern" not in tt:
        return check_gpos_kerning(binary, path, data, tt, rng)
    cmap = tt.getBestCmap() or {}
    by_name = {}
    for cp, name in sorted(cmap.items()):
        by_name.setdefault(name, cp)
    table = {}
    for sub in tt["kern"].kernTables:
        if getattr(sub, "format", None) == 0 and sub.coverage & 1:
            table = sub.kernTable
            break
    pairs = [(by_name[a], by_name[b], v) for (a, b), v in table.items() if a in by_name and b in by_name]
    cps = list(by_name.values())
    for _ in range(len(pairs) + 100):
        a, b = rng.choice(cps), rng.choice(cps)
        pairs.append((a, b, table.get((cmap[a], cmap[b]), 0)))
    out = dump(binary, ["kern"] + [x for a, b, _ in pairs for x in (a, b)], data).decode().split()
    bad = sum(1 for (a, b, v), got in zip(pairs, out) if int(got) != v)
    if len(out) != len(pairs):
        bad += 1
    print(f"{'ok   ' if bad == 0 else 'FAIL '} {os.path.basename(path)}: kerning of {len(pairs)} pairs ({bad} wrong)")
    return bad == 0


def freetype_glyph(face, g, size, shift):
    face.set_pixel_sizes(size, size)
    face.set_transform(freetype.Matrix(65536, 0, 0, 65536), freetype.Vector(shift, 0))
    face.load_glyph(g, freetype.FT_LOAD_NO_HINTING | freetype.FT_LOAD_RENDER)
    s = face.glyph
    b = s.bitmap
    a = np.array(b.buffer, dtype=np.int32).reshape(b.rows, b.pitch)[:, :b.width] if b.rows else np.zeros((0, 0), np.int32)
    return s.bitmap_left, s.bitmap_top, a, s.advance.x


def parse_glyphs(out, count):
    res = []
    at = 0
    for _ in range(count):
        nl = out.index(b"\n", at)
        left, top, w, h, adv = (int(v) for v in out[at:nl].split())
        at = nl + 1
        a = np.frombuffer(out[at:at + w * h], np.uint8).reshape(h, w).astype(np.int32) if w and h else np.zeros((0, 0), np.int32)
        at += w * h
        res.append((left, top, a, adv))
    return res


def compare(ours, theirs):
    """The largest difference of the two bitmaps, each placed by its left and top."""
    (l1, t1, a1), (l2, t2, a2) = ours, theirs
    if a1.size == 0 and a2.size == 0:
        return 0
    boxes = [(l, t, a) for l, t, a in ((l1, t1, a1), (l2, t2, a2)) if a.size]
    left = min(l for l, _, _ in boxes)
    top = max(t for _, t, _ in boxes)
    right = max(l + a.shape[1] for l, _, a in boxes)
    bottom = min(t - a.shape[0] for _, t, a in boxes)
    canvas = []
    for l, t, a in ((l1, t1, a1), (l2, t2, a2)):
        c = np.zeros((top - bottom, right - left), np.int32)
        if a.size:
            c[top - t:top - t + a.shape[0], l - left:l - left + a.shape[1]] = a
        canvas.append(c)
    return int(np.abs(canvas[0] - canvas[1]).max())


def check_rendering(binary, path, data, tt, count, rng, verbose):
    face = freetype.Face(path)
    n = tt["maxp"].numGlyphs
    cmap = tt.getBestCmap() or {}
    ids = {name: i for i, name in enumerate(tt.getGlyphOrder())}
    glyphs = sorted({ids[cmap[cp]] for cp in list(range(0x20, 0x7F)) + list(range(0xA0, 0x100)) if cp in cmap})
    rest = [g for g in range(n) if g not in set(glyphs)]
    glyphs += rng.sample(rest, min(count, len(rest)))
    total = exact = within = 0
    worst = (0, None)
    diffs = []
    for size in SIZES:
        for shift in (0, 21):
            # Each glyph twice: the second comes from glyphdump's cache, and must be the same.
            out = dump(binary, ["glyphs", size * 64, shift] + glyphs + glyphs, data)
            ours = parse_glyphs(out, 2 * len(glyphs))
            for (l, t, a, adv), (l2, t2, a2, adv2) in zip(ours, ours[len(glyphs):]):
                if (l, t, adv) != (l2, t2, adv2) or not np.array_equal(a, a2):
                    print(f"FAIL  {os.path.basename(path)}: a cached glyph differs at {size}px")
                    return False
            ours = ours[:len(glyphs)]
            for g, (l, t, a, adv) in zip(glyphs, ours):
                fl, ft, fa, fadv = freetype_glyph(face, g, size, shift)
                d = compare((l, t, a), (fl, ft, fa))
                total += 1
                diffs.append(d)
                exact += d == 0
                ok = d <= TOLERANCE and adv == fadv
                within += ok
                if d > worst[0] or adv != fadv:
                    worst = max(worst, (d if adv == fadv else 999, (g, size, shift, adv, fadv)))
                if not ok and verbose:
                    print(f"      glyph {g} at {size}px shift {shift}: differs by {d}, advance {adv} vs {fadv}")
    d = np.array(diffs)
    print(f"{'ok   ' if within == total else 'FAIL '} {os.path.basename(path)}: {total} bitmaps ({len(glyphs)} glyphs x {len(SIZES)} sizes x 2 shifts): "
          f"{exact} identical, {within} within {TOLERANCE}; 99th percentile of the largest difference {int(np.percentile(d, 99))}, worst {worst}")
    return within == total


def check_color(binary, path, data, tt, rng, count=None):
    """A color bitmap font's glyph images (`CBLC` and `CBDT`): each glyph's strike, metrics and
    PNG bytes against fontTools', for every glyph (or `--glyphs` of them, at random)."""
    strikes = tt["CBLC"].strikes
    glyphs = list(range(len(tt.getGlyphOrder())))
    count = int(arg("--glyphs", "0")) if count is None else count
    if count:
        glyphs = sorted(rng.sample(glyphs, min(count, len(glyphs))))
    bad = drawn = 0
    for size in (16, 48, 300):
        # The strike the font crate chooses: the smallest at or above the size, else the largest.
        sizes = sorted(s.bitmapSizeTable.ppemX for s in strikes)
        want = next((p for p in sizes if p >= size), sizes[-1])
        k = [s.bitmapSizeTable.ppemX for s in strikes].index(want)
        data_k = tt["CBDT"].strikeData[k]
        names = tt.getGlyphOrder()
        out = dump(binary, ["color", size * 64] + glyphs, data).decode().split("\n")
        for g, line in zip(glyphs, out):
            img = data_k.get(names[g])
            if img is None:
                expect = f"{g} none"
            else:
                img.decompile() if hasattr(img, "decompile") and not hasattr(img, "metrics") else None
                m = img.metrics
                png = img.imageData
                expect = " ".join(str(v) for v in [g, want, m.width, m.height, m.BearingX, m.BearingY, len(png), sum(png) % 2**32])
                drawn += 1
            if line.strip() != expect:
                bad += 1
                if bad <= 5:
                    print(f"      glyph {g} at {size}px: ours {line.strip()!r}, fontTools {expect!r}")
    print(f"{'ok   ' if bad == 0 else 'FAIL '} {os.path.basename(path)}: color images of {len(glyphs)} glyphs at 3 sizes, {drawn} drawn ({bad} wrong)")
    return bad == 0


def check_joins(binary, path, data, tt):
    """A color font's emoji sequences: every sequence its `ccmp` ligatures make (from the
    components' code points), and some with variation selectors, joined by the font crate as
    HarfBuzz shapes them."""
    import uharfbuzz as hb
    cmap = tt.getBestCmap()
    rev = {}
    for cp, name in sorted(cmap.items(), reverse=True):
        rev[name] = cp
    order = tt.getGlyphOrder()
    index = {name: k for k, name in enumerate(order)}
    seqs = []
    gsub = tt["GSUB"].table
    for lookup in gsub.LookupList.Lookup:
        for st in lookup.SubTable:
            st = getattr(st, "ExtSubTable", st)
            for first, ligs in getattr(st, "ligatures", {}).items():
                for lig in ligs:
                    comps = [first] + lig.Component
                    if all(c in rev for c in comps):
                        seqs.append([rev[c] for c in comps])
    seqs += [[0x2764, 0xFE0F], [0x1F3F3, 0xFE0F, 0x200D, 0x1F308], [0x31, 0xFE0F, 0x20E3],
             [0x1F44D, 0x200D, 0x1F44D], [0x1F1FA], [0x1F1FA, 0x1F1F8, 0x1F1EF, 0x1F1F5],
             [0x1F469, 0x1F3FD, 0x200D, 0x1F4BB, 0x1F600]]
    face = hb.Face(data)
    font = hb.Font(face)
    args = ["join"]
    for s in seqs:
        args += s + [0]
    out = dump(binary, args, data).decode().split("\n")
    bad = 0
    for s, line in zip(seqs, out):
        buf = hb.Buffer()
        buf.add_codepoints(s)
        buf.guess_segment_properties()
        hb.shape(font, buf, {})
        # HarfBuzz keeps a joiner that joins nothing as a hidden glyph (the space's); the font
        # crate drops it.
        hidden = index.get(cmap.get(0x20), -1) if 0x200D in s else -1
        want = " ".join(str(i.codepoint) for i in buf.glyph_infos if i.codepoint != hidden)
        if line.strip() != want:
            bad += 1
            if bad <= 5:
                print(f"      {[hex(c) for c in s]}: ours {line.strip()!r}, HarfBuzz {want!r}")
    print(f"{'ok   ' if bad == 0 else 'FAIL '} {os.path.basename(path)}: {len(seqs)} emoji sequences joined ({bad} wrong)")
    return bad == 0


# Words whose shaping takes each part of the Indic model: conjuncts (akhn, rkrf), reph, the
# pre-base matra before half forms, nukta forms, joiners, vowel signs on independent vowels.
DEVANAGARI_WORDS = [
    "क्ष", "त्र", "ज्ञ", "श्र", "र्क", "कि", "क्ति", "द्ध", "हिन्दी", "संस्कृत", "नमस्ते", "प्रकृति",
    "स्त्री", "स्प", "द्व", "ह्य", "ट्ट", "कर्म", "र्कि", "क़", "ऩ्य", "ऱ्य", "अॅ", "आई",
    "क\u094d\u200dष", "क\u094d\u200cष", "र\u094d\u200dक", "र\u094d\u0907", "\u093f", "\u094dक",
    "कं्", "क्\u093c", "धर्मार्थ", "उज्ज्वल", "विश्वविद्यालय", "ज़िन्दगी", "मैं", "फ़्रांस",
    "र्क्\u200d", "र्र्फ़",
]


def devanagari_sequences(rng, n):
    """`n` random sequences of up to 7 Devanagari code points, weighted to make conjuncts: consonants
    (Ra often), viramas, matras (the pre-base one often), signs, nuktas, joiners, independent
    vowels, stress marks, and the broken clusters marks make without a base."""
    cons = list(range(0x915, 0x93A)) + [0x958, 0x959, 0x95E]
    pool = [(cons, 10), ([0x94D], 8), (list(range(0x93E, 0x94D)) + [0x93F] * 3, 5),
            ([0x902, 0x901, 0x903], 2), ([0x93C], 1), ([0x200D, 0x200C], 1), ([0x930], 4),
            (list(range(0x905, 0x915)), 1), ([0x951, 0x952], 0.3)]
    groups, weights = [p for p, _ in pool], [w for _, w in pool]
    return [[rng.choice(rng.choices(groups, weights)[0]) for _ in range(rng.randint(1, 7))] for _ in range(n)]


def check_devanagari(binary, path, data, tt, rng, randoms=1500):
    """Devanagari shaped (`shaping::deva` through `glyphdump shape`) glyph for glyph as HarfBuzz
    shapes it, words and random sequences, by the font's `dev2` script and again, in a copy
    without it, by `deva` (the old model: the halant after the last consonant)."""
    import uharfbuzz as hb
    cmap = tt.getBestCmap()
    index = {name: k for k, name in enumerate(tt.getGlyphOrder())}
    seqs = [[ord(c) for c in w] for w in DEVANAGARI_WORDS] + devanagari_sequences(rng, randoms)
    copies = [("", data)]
    scripts = [s.ScriptTag for s in tt["GSUB"].table.ScriptList.ScriptRecord]
    if "dev2" in scripts and "deva" in scripts:
        old = TTFont(io.BytesIO(data))
        records = old["GSUB"].table.ScriptList.ScriptRecord
        old["GSUB"].table.ScriptList.ScriptRecord = [s for s in records if s.ScriptTag != "dev2"]
        old["GSUB"].table.ScriptList.ScriptCount -= 1
        buf = io.BytesIO()
        old.save(buf)
        copies.append((" (deva only)", buf.getvalue()))
    good = True
    for label, font_data in copies:
        font = hb.Font(hb.Face(font_data))
        args = ["shape"]
        for s in seqs:
            args += s + [0]
        out = dump(binary, args, font_data).decode().split("\n")
        bad = 0
        for s, line in zip(seqs, out):
            buf = hb.Buffer()
            buf.add_codepoints(s)
            buf.direction, buf.script = "ltr", "Deva"
            hb.shape(font, buf, {})
            # HarfBuzz keeps a joiner as a hidden glyph (the space's); the shaper drops it.
            hidden = index.get(cmap.get(0x20), -1) if 0x200C in s or 0x200D in s else -1
            want = " ".join(str(i.codepoint) for i in buf.glyph_infos if i.codepoint != hidden)
            if line.strip() != want:
                bad += 1
                if bad <= 5:
                    print(f"      {''.join(map(chr, s))} {[hex(c) for c in s]}: ours {line.strip()!r}, HarfBuzz {want!r}")
        if len(out) < len(seqs):
            bad += len(seqs) - len(out)
        print(f"{'ok   ' if bad == 0 else 'FAIL '} {os.path.basename(path)}{label}: {len(DEVANAGARI_WORDS)} Devanagari words and {randoms} random sequences shaped ({bad} wrong)")
        good &= bad == 0
    return good


def main():
    # A collection (.ttc) is read as its first font, by us and by both references.
    paths = [a for a in sys.argv[1:] if a.endswith((".ttf", ".otf", ".ttc"))]
    binary = arg("--binary", BINARY)
    count = int(arg("--glyphs", "200"))
    verbose = "-v" in sys.argv
    rng = random.Random(1)
    ok = True
    for path in paths:
        data = open(path, "rb").read()
        tt = TTFont(path, fontNumber=0) if path.endswith(".ttc") else TTFont(path)
        refused = dump(binary, ["metrics"], data).decode()
        if refused.startswith("error"):
            # Only a font without outlines may be refused.
            fine = "glyf" not in tt and "CFF " not in tt and refused.strip() == "error unsupported"
            print(f"{'ok   ' if fine else 'FAIL '} {os.path.basename(path)}: refused ({refused.strip()}), tables {sorted(t for t in tt.keys() if t != 'GlyphOrder')[:6]}...")
            ok &= fine
            continue
        ok &= check_metrics(binary, path, data, tt)
        if "CBDT" in tt and "glyf" not in tt:
            # Color bitmaps only: their images, not outlines, are checked.
            ok &= check_color(binary, path, data, tt, rng)
            ok &= check_joins(binary, path, data, tt)
            # And with a second strike, a copy of the first at half its size, so which strike a
            # size takes is checked: the smallest at or above it, else the largest.
            two = TTFont(io.BytesIO(data))
            extra = copy.deepcopy(two["CBLC"].strikes[0])
            extra.bitmapSizeTable.ppemX = extra.bitmapSizeTable.ppemY = max(extra.bitmapSizeTable.ppemX // 2, 1)
            two["CBLC"].strikes.append(extra)
            two["CBDT"].strikeData.append(copy.deepcopy(two["CBDT"].strikeData[0]))
            buf = io.BytesIO()
            two.save(buf)
            print(f"      {os.path.basename(path)} with a second strike:")
            ok &= check_color(binary, path, buf.getvalue(), TTFont(io.BytesIO(buf.getvalue())), random.Random(2), 300)
            continue
        ok &= check_kerning(binary, path, data, tt, rng)
        ok &= check_attachment(binary, path, data, tt, rng)
        if 0x915 in (tt.getBestCmap() or {}) and "GSUB" in tt:
            ok &= check_devanagari(binary, path, data, tt, random.Random(3))
        ok &= check_rendering(binary, path, data, tt, count, rng, verbose)
        if path.endswith(".ttc"):
            continue
        # The same font as WOFF 1.0 (each table zlib-compressed, as fontTools writes it): read
        # as the font it holds, checked against the same references.
        w = TTFont(path)
        w.flavor = "woff"
        buf = io.BytesIO()
        w.save(buf)
        woff = buf.getvalue()
        print(f"      {os.path.basename(path)} as WOFF ({len(woff)} bytes):")
        ok &= check_metrics(binary, path, woff, tt)
        ok &= check_kerning(binary, path, woff, tt, rng)
        ok &= check_rendering(binary, path, woff, tt, max(count // 4, 1), rng, verbose)
        cut = dump(binary, ["metrics"], woff[: len(woff) // 2]).decode().strip()
        fine = cut.startswith("error")
        print(f"{'ok   ' if fine else 'FAIL '} {os.path.basename(path)}: a WOFF cut in half is refused ({cut[:40]})")
        ok &= fine
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
