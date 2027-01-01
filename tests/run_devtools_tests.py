#!/usr/bin/env python3
"""Tests the developer tools through `boxdump`: view source and the inspector.

    python3 tests/run_devtools_tests.py [--random N] [--seed S] [--jobs N] [FILES...]

View source: the page `boxdump source` makes of a document must show its text exactly. Its
lines, read back from the page (each line's `<div>`, less its number, unescaped), must be the
document's lines, tabs as four spaces; its numbers must count from 1; and every run it colours
as a tag must start one (`<`) or end one (`>` or `/>`). Checked on the box test pages (tests/boxes/*.html, or FILES) and on N
random documents of HTML-ish bytes (default 300).

The inspector: for each element of the box test pages at 800x600, what `boxdump inspect`
says (its border box, its margins, borders and padding, and its display, float, font size,
color and background) is compared with Chromium's getBoundingClientRect and
getComputedStyle. An element with no box of its own says its margins, borders and padding as its
style has them, and those are compared. How many values can't be compared is printed.
`boxdump inspectall` says it of every element of a page at once; for one element of each page,
`boxdump inspect`, which lays the page out for that element alone, must say the same.
Lengths match within half a pixel; colors exactly. The differences known and left (KNOWN) are
printed but don't fail the run, as long as ours is what is written there. Pages run N at a time
(default: one for each CPU), in one Chromium.

It needs boxdump built (bazel build -c opt //boxdump) and Playwright's Chromium.
"""
import argparse, base64, glob, json, os, random, re, subprocess, sys, tempfile, threading
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import run_box_tests as T


class Lines(HTMLParser):
    """The text of each `<div>` of a view-source page, its number apart, and its tags' text."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines, self.numbers, self.tags = [], [], []
        self.cur = None
        self.span = []
    def handle_starttag(self, tag, attrs):
        if tag == 'div':
            self.cur = ['', '']
        elif tag == 'span' and self.cur is not None:
            cls = dict(attrs).get('class')
            self.span.append(cls)
            if cls == 't':
                self.tags.append('')
    def handle_endtag(self, tag):
        if tag == 'div' and self.cur is not None:
            self.numbers.append(self.cur[0])
            self.lines.append(self.cur[1])
            self.cur = None
        elif tag == 'span' and self.span:
            self.span.pop()
    def handle_data(self, d):
        if self.cur is None:
            return
        if self.span and self.span[-1] == 'n':
            self.cur[0] += d
        else:
            self.cur[1] += d
            if self.span and self.span[-1] == 't':
                self.tags[-1] += d


def boxdump(text, command, images=(), timeout=300):
    """What `boxdump` prints, or None if it fails. Its input is 40 MB of fonts, so it is written at
    once: `subprocess` feeds a pipe 4 KB at a time, which takes longer than the layout."""
    if command == 'source':
        # (Nothing is laid out, so it needs no fonts.)
        h = text.encode()
        data = b'source\nhtml %d\n' % len(h) + h
    else:
        data = T.boxdump_input(text, command, images)
    p = subprocess.Popen([T.BOXDUMP], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    late = threading.Timer(timeout, p.kill)
    late.start()
    try:
        # (It prints nothing until it has read everything.)
        at = 0
        while at < len(data):
            at += p.stdin.write(memoryview(data)[at:])
        p.stdin.close()
        out = p.stdout.read()
    except BrokenPipeError:
        out = None
    finally:
        rc = p.wait()
        late.cancel()
        p.stdout.close()
    return out if rc == 0 else None


def source_of(text):
    out = boxdump(text, 'source')
    return None if out is None else out.decode('utf-8')


def check_source(text):
    """None if the view-source page of `text` shows it exactly, else what is wrong."""
    page = source_of(text)
    if page is None:
        return 'boxdump failed'
    p = Lines()
    p.feed(page)
    want = text.replace('\r', '').replace('\t', '    ').split('\n')
    if p.lines != want:
        for k, (a, b) in enumerate(zip(p.lines, want)):
            if a != b:
                return f'line {k + 1} shows {a!r}, not {b!r}'
        return f'{len(p.lines)} lines shown, not {len(want)}'
    if [n.strip() for n in p.numbers] != [str(k + 1) for k in range(len(want))]:
        return 'the line numbers are wrong'
    # A run in the tags' colour starts a tag, or ends one after its attributes.
    for t in p.tags:
        if not t[:1] in ('<', '>', '/'):
            return f'a run coloured as a tag that neither starts nor ends one: {t!r}'
    return None


PIECES = ['<', '>', '</', '<!--', '-->', '<!DOCTYPE html>', '<p>', '<a href="x">', "<b class='y'>",
          '<script>', '</script>', '<style>', '</style>', 'if (a < b) {}', '&amp;', '&', '\n', '\r\n',
          '\t', ' ', '"', "'", '=', 'text', 'é', '日本', '<div id=z>', '/>', '<?xml?>', '<!x>', '--']


def random_doc(rng):
    return ''.join(rng.choice(PIECES) for _ in range(rng.randint(0, 60)))


def px(s):
    return float(s[:-2]) if s.endswith('px') else None


def _gamma(x):
    """A linear sRGB component encoded, 0 to 1."""
    x = min(max(x, 0.0), 1.0)
    return 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055


def _oklab(L, a, b):
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def _lab(L, a, b):
    """CIE Lab (D50) to linear sRGB."""
    fy = (L + 16) / 116
    fx, fz = fy + a / 500, fy - b / 200
    e, k = 216 / 24389, 24389 / 27
    finv = lambda t: t ** 3 if t ** 3 > e else (116 * t - 16) / k
    X, Y, Z = 0.3457 / 0.3585 * finv(fx), (fy ** 3 if L > k * e else L / k), (1 - 0.3457 - 0.3585) / 0.3585 * finv(fz)
    # Bradford D50 to D65, then XYZ to linear sRGB.
    X, Y, Z = (0.955473421488075 * X - 0.02309845494876471 * Y + 0.06325924320057072 * Z,
               -0.0283697093338637 * X + 1.0099953980813041 * Y + 0.021041441191917323 * Z,
               0.012314014864481998 * X - 0.020507649298898964 * Y + 1.330365926242124 * Z)
    return (3.2409699419045226 * X - 1.537383177570094 * Y - 0.4986107602930034 * Z,
            -0.9692436362808796 * X + 1.8759675015077202 * Y + 0.04155505740717559 * Z,
            0.05563007969699366 * X - 0.20397695888897652 * Y + 1.0569715142428786 * Z)


def color(s):
    """A getComputedStyle color as ours prints it. The colors `color-mix()` gives (`color(srgb
    ...)`, `oklab()`, `lab()`) become 8-bit sRGB too."""
    m = re.match(r'(color\(srgb|oklab\(|lab\() ?([-\d.e]+) ([-\d.e]+) ([-\d.e]+)(?: / ([\d.]+))?\)', s)
    if m:
        x, y, z = (float(m.group(k)) for k in (2, 3, 4))
        rgb = {'color(srgb': lambda: (x, y, z), 'oklab(': lambda: tuple(map(_gamma, _oklab(x, y, z))),
               'lab(': lambda: tuple(map(_gamma, _lab(x, y, z)))}[m.group(1).replace(' ', '')]()
        s = 'rgba(%d, %d, %d, %s)' % (*(round(min(max(c, 0), 1) * 255) for c in rgb), m.group(5) or '1')
    m = re.match(r'rgba?\((\d+), (\d+), (\d+)(?:, ([\d.]+))?\)', s)
    if not m:
        return s
    r, g, b = (int(m.group(k)) for k in (1, 2, 3))
    a = float(m.group(4)) if m.group(4) else 1.0
    if a == 0:
        return 'transparent'
    out = '#%02x%02x%02x' % (r, g, b)
    if a < 1:
        # To 8 bits, halves up as hognose and Blink round: 0.3 is 77 (Python's `round` would
        # give 76, halves to even).
        out += '%02x' % int(a * 255 + 0.5)
    return out


def ours_values(text):
    """The values to compare from `boxdump inspect`'s lines."""
    v = {}
    lines = text.splitlines()
    if len(lines) > 1:
        m = re.search(r'  ([-\d.]+)px × ([-\d.]+)px at ([-\d.]+)px, ([-\d.]+)px', lines[1])
        v['rect'] = [float(m.group(k)) for k in (3, 4, 1, 2)] if m else None
    for line in lines:
        m = re.match(r'\S.*  margin (.+)  border (.+)  padding (.+)$', line)
        if m and 'margin' not in v:
            for name, part in zip(('margin', 'border', 'padding'), m.groups()):
                v[name] = [float(x[:-2]) for x in part.split()]
        m = re.match(r'display: ([\w-]+); float: ([\w-]+);', line)
        if m:
            v['display'], v['float'] = m.groups()
        m = re.match(r'font: (?:bold )?(?:italic )?([\d.]+)px .*; color: (\S+); background: (\S+)$', line)
        if m:
            v['font-size'] = float(m.group(1))
            v['color'], v['background-color'] = m.group(2), m.group(3)
        # An element with no box of its own (an inline one, or one that isn't shown) has no line of
        # its box's: what its style says is compared, each side a length or what is written there.
        m = re.match(r'margin: (.+); padding: (.+)$', line)
        if m:
            for name, part in zip(('margin', 'padding'), m.groups()):
                v.setdefault(name, [side(x) for x in re.findall(r'\w+\(.*?\)|\S+', part)])
        m = re.match(r'border: (.+)$', line)
        if m:
            v.setdefault('border', [side(x.split()[0]) for x in m.group(1).split(' / ')])
    return v


def side(s):
    """A length in pixels as a number, and anything else (`auto`, `5%`) as it is."""
    return s if px(s) is None else px(s)


def compare(ours, theirs):
    """The values that differ: [(name, ours, Chromium's)], how many were compared, and the names
    of those left out: what the inspector doesn't say, says as a percentage or `auto` where
    Chromium says what it came to in pixels, or says only as `calc(...)`."""
    bad, n, out = [], 0, []
    st = theirs['style']
    if not st.get('font-size'):
        # Chromium computes no style for an element inside a replaced one (a video's
        # <source>): there is nothing to compare.
        return bad, n, out
    if theirs['rect'] is not None or ours.get('rect') is not None:
        n += 1
        a, b = ours.get('rect'), theirs['rect']
        if (a is None) != (b is None) or (a and any(abs(x - y) > 0.5 for x, y in zip(a, b))):
            bad.append(('rect', a, b))
    for name in ('margin', 'border', 'padding'):
        sides = ('top', 'right', 'bottom', 'left')
        want = [side(st[f'{name}-{s}-width' if name == 'border' else f'{name}-{s}']) for s in sides]
        if name not in ours or any(x == 'calc(...)' or isinstance(x, str) and not isinstance(w, str)
                                   for x, w in zip(ours[name], want)):
            out.append(name)
            continue
        n += 1
        if len(ours[name]) != 4 or any(x != w if isinstance(x, str) or isinstance(w, str) else abs(x - w) > 0.5
                                       for x, w in zip(ours[name], want)):
            bad.append((name, ours[name], want))
    for name in ('display', 'float', 'color', 'background-color'):
        if name in ours:
            n += 1
            want = color(st[name]) if 'color' in name else st[name]
            if ours[name] != want:
                bad.append((name, ours[name], want))
        else:
            out.append(name)
    if 'font-size' in ours:
        n += 1
        if abs(ours['font-size'] - px(st['font-size'])) > 0.5:
            bad.append(('font-size', ours['font-size'], st['font-size']))
    else:
        out.append('font-size')
    return bad, n, out


# Differences known and left, by page, element and value, and what ours is there: anything else fails.
KNOWN = {
    # A `<style>` inside an `<svg>` is `inline` to getComputedStyle (HTML's sheet is for HTML elements
    # only) and `none` in hognose, so the text browser doesn't show its CSS; neither browser draws it.
    ('svg-fill-rule.html', 21, 'display'): 'none',
    ('svg-page-rules.html', 14, 'display'): 'none',
    ('svg-sizes.html', 8, 'display'): 'none',
    ('svg-styles.html', 5, 'display'): 'none',
    # The `<text>` set along an arc (and its `<textPath>`) is 0.7 px wider at the left than ours. Its
    # first glyph is turned 42 degrees there, and Chromium's box of a glyph on a path reaches further
    # from its pen than the glyph's own extent (getExtentOfChar) does; the boxes agree within 1 px
    # (box tests) and the pixels exactly.
    ('svg-text-path.html', 12, 'rect'): [17.66, 56.91, 151.73, 75.06],
    ('svg-text-path.html', 13, 'rect'): [17.66, 56.91, 151.73, 75.06],
    # The padding of an absolutely positioned box in an inline element, 5%, is 5% of that element's
    # width, 4.19px, and both browsers lay it out so (its box agrees); getComputedStyle in Chromium
    # says 20px, 5% of the block around, which it isn't.
    ('inline-containing-block.html', 168, 'padding'): [4.19, 4.19, 4.19, 4.19],
    # An element under `display: contents` has no margins, borders or padding in hognose, whatever
    # its style says; neither browser draws them.
    ('spacing-percent-contents.html', 17, 'margin'): [0, 0, 0, 0],
    ('spacing-percent-contents.html', 17, 'border'): [0, 0, 0, 0],
    ('spacing-percent-contents.html', 17, 'padding'): [0, 0, 0, 0],
}


def ours_all(text, W, H, imgs):
    """What the inspector says of each element of the page, in tree order, or None."""
    said = boxdump(text, f'inspectall {W} {H}', imgs)
    if said is None:
        return None
    out, at = [], 0
    while at < len(said):
        end = said.index(b'\n', at)
        word, k, n = said[at:end].split()
        assert word == b'element' and int(k) == len(out)
        at = end + 1 + int(n)
        out.append(said[end + 1:at].decode('utf-8', 'replace'))
    return out


def check_page(name, page, theirs):
    """(The differences, each (element, tag, value, ours, Chromium's), how many values were
    compared, and how many were left out) for a page, or a string saying why there is no comparing."""
    text, W, H, imgs = page
    ours = ours_all(text, W, H, imgs)
    if ours is None:
        return 'boxdump failed'
    if len(ours) != len(theirs):
        return f'{len(ours)} elements, not {len(theirs)}'
    k = random.Random(name).randrange(len(ours))
    one = boxdump(text, f'inspect {W} {H} {k}', imgs)
    if one is None or one.decode('utf-8', 'replace') != ours[k]:
        return f'`inspect` and `inspectall` differ on element {k}'
    out, total, left = [], 0, 0
    for k, (o, t) in enumerate(zip(ours, theirs)):
        bad, n, others = compare(ours_values(o), t)
        total += n
        left += len(others)
        out += [(k, t['tag'], *b) for b in bad]
    return out, total, left


def chromium(cases, jobs):
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
        json.dump([{'html': h, 'width': w, 'height': ht,
                    'images': {src: base64.b64encode(d).decode() for src, d in imgs}}
                   for h, w, ht, imgs in cases], f)
        name = f.name
    try:
        r = subprocess.run(['node', os.path.join(ROOT, 'tests/devtools_chromium.js'), name, str(jobs)],
                           capture_output=True, timeout=1800, check=True)
    finally:
        os.unlink(name)
    return json.loads(r.stdout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--random', type=int, default=300)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 1)
    ap.add_argument('files', nargs='*')
    a = ap.parse_args()
    files = a.files or sorted(glob.glob(os.path.join(ROOT, 'tests/boxes/*.html')))
    failed = 0
    # View source.
    docs = [(os.path.basename(f), open(f, encoding='utf-8').read()) for f in files]
    rng = random.Random(a.seed)
    docs += [(f'random {k}', random_doc(rng)) for k in range(a.random)]
    ok = 0
    pool = ThreadPoolExecutor(a.jobs)
    for (name, _), why in zip(docs, pool.map(lambda d: check_source(d[1]), docs)):
        if why:
            failed += 1
            print(f'FAIL  view source of {name}: {why}')
        else:
            ok += 1
    print(f'view source: {ok}/{len(docs)} documents shown exactly')
    # The inspector.
    W, H = 800, 600
    pages = []
    for f in files:
        text = open(f, encoding='utf-8').read()
        pages.append((text, W, H, T.page_images(text, os.path.dirname(f))))
    theirs_all = chromium(pages, a.jobs)
    agree = total = left = 0
    names = [os.path.basename(f) for f in files]
    for name, found in zip(names, pool.map(check_page, names, pages, theirs_all)):
        if isinstance(found, str):
            failed += 1
            print(f'FAIL  {name}: {found}')
            continue
        bad, n, others = found
        total += n
        left += others
        agree += n - len(bad)
        for k, tag, value, x, y in bad:
            known = (name, k, value) in KNOWN and KNOWN[name, k, value] == x
            if not known:
                failed += 1
            print(f'{"known" if known else "differs"}  {name} #{k} {tag} {value}: ours {x}, Chromium {y}')
    print(f'inspector: {agree}/{total} values agree with Chromium, {left} not compared')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
