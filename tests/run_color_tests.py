#!/usr/bin/env python3
"""Compares colors with Chromium's: what each of tests/css/colors.txt's values and of many made-up
ones computes to, and the pixel it paints, for `cssdump --colors` and for Chromium.

  tests/run_color_tests.py [--binary PATH] [--random N] [--seed S] [--show N] [--group NAME]
                           [--save FOLDER]

The groups:
  list       tests/css/colors.txt: numbers within 0.00006 or 0.00003 of them
  syntax     colors written in every way the grammar has, and broken ones: the same ones are valid,
             numbers as below
  values     each function and space, in range and out of it, with `none`
  mixes      color-mix(), relative colors, alpha(), contrast-color() and light-dark(), nested
  system     every system color, in a light and a dark scheme: the same text
  context    currentcolor and light-dark() on elements of both schemes
  gradients  made-up gradients, 256 pixels across, drawn by boxdump: each pixel within 2 of 255
  pages      the color pages of tests/boxes (PAGES), drawn by boxdump: the share of pixels within 2

A number agrees within 0.002 or a thousandth of it, whichever is more (Chromium keeps single
precision), and a pixel within 1 of 255. How many agree to the digit is printed too. What is known to
differ is in `known`, with the reason, and counted.
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SPACES = ['srgb', 'srgb-linear', 'display-p3', 'display-p3-linear', 'a98-rgb', 'prophoto-rgb', 'rec2020', 'xyz', 'xyz-d50', 'xyz-d65']
MIX_RECTANGULAR = ['srgb', 'srgb-linear', 'lab', 'oklab', 'xyz', 'xyz-d50', 'xyz-d65', 'display-p3', 'a98-rgb', 'prophoto-rgb', 'rec2020', 'display-p3-linear']
MIX_POLAR = ['hsl', 'hwb', 'lch', 'oklch']
HUES = ['', ' shorter hue', ' longer hue', ' increasing hue', ' decreasing hue']
NAMES = ['red', 'white', 'black', 'rebeccapurple', 'gray', 'transparent', 'lime', 'Navy', 'papayawhip']
# The box pages about colors, with the least share of pixels that agree: what is left is the
# edges of glyphs and of round shapes.
PAGES = {
    'canvas-translucent.html': 99, 'color-declared.html': 98, 'color-inherit.html': 100, 'color-mix.html': 100, 'color-relative.html': 100,
    'color-scheme-first.html': 99, 'color-scheme-meta.html': 99, 'color-scheme.html': 99, 'color-spaces.html': 100, 'controls-dark.html': 98,
    'gradient-hints.html': 99, 'gradient-spaces.html': 99, 'iframe-scheme.html': 99, 'light-dark.html': 100,
    'svg-color-inherit.html': 99, 'svg-colors.html': 99,
}
SYSTEM = """AccentColor AccentColorText ActiveText ButtonBorder ButtonFace ButtonText Canvas CanvasText Field FieldText
GrayText Highlight HighlightText LinkText Mark MarkText SelectedItem SelectedItemText VisitedText ActiveBorder ActiveCaption
AppWorkspace Background ButtonHighlight ButtonShadow CaptionText InactiveBorder InactiveCaption InactiveCaptionText
InfoBackground InfoText Menu MenuText Scrollbar ThreeDDarkShadow ThreeDFace ThreeDHighlight ThreeDLightShadow ThreeDShadow
Window WindowFrame WindowText -webkit-link -webkit-activelink""".split()


class Make:
    """Made-up colors."""

    def __init__(self, seed):
        self.r = random.Random(seed)

    def pick(self, *a):
        return self.r.choice(a)

    def number(self, lo, hi):
        """A number about between `lo` and `hi`, sometimes outside."""
        wide = (hi - lo) * (0.3 if self.r.random() < 0.15 else 0)
        x = self.r.uniform(lo - wide, hi + wide)
        return f'{x:.{self.pick(0, 1, 2, 3, 4)}f}' if hi - lo > 2 else f'{x:.{self.pick(1, 2, 3, 4)}f}'

    def channel(self, lo, hi, whole, none=0.06, percent=0.35):
        if self.r.random() < none:
            return 'none'
        if percent and self.r.random() < percent:
            return self.number(-100 if lo < 0 else 0, 100) + '%'
        return self.number(lo, hi)

    def hue(self, none=0.06):
        if self.r.random() < none:
            return 'none'
        k = self.r.random()
        if k < 0.5:
            return self.number(0, 360)
        if k < 0.75:
            return self.number(-400, 800) + 'deg'
        return self.pick(self.number(0, 1) + 'turn', self.number(0, 6.3) + 'rad', self.number(0, 400) + 'grad')

    def alpha(self, slash=' / '):
        k = self.r.random()
        if k < 0.5:
            return ''
        return slash + (self.number(0, 1) if k < 0.75 else self.number(0, 100) + '%' if k < 0.95 or slash == ', ' else 'none')

    def legacy(self):
        k = self.r.randrange(7)
        if k == 0:
            return '#' + ''.join(self.pick(*'0123456789abcdefABCDEF') for _ in range(self.pick(3, 4, 6, 8)))
        if k == 1:
            return self.pick(*NAMES)
        if k == 2:
            return f'rgb{self.pick("", "a")}({self.number(0, 255)}, {self.number(0, 255)}, {self.number(0, 255)}{self.alpha(", ")})'
        if k == 3:
            return f'rgb({self.number(0, 100)}%, {self.number(0, 100)}%, {self.number(0, 100)}%{self.alpha(", ")})'
        if k == 4:
            return f'hsl{self.pick("", "a")}({self.hue(0)}, {self.number(0, 100)}%, {self.number(0, 100)}%{self.alpha(", ")})'
        if k == 5:
            return f'rgb({self.channel(0, 255, 255)} {self.channel(0, 255, 255)} {self.channel(0, 255, 255)}{self.alpha()})'
        return f'{self.pick("hsl", "hwb")}({self.hue()} {self.channel(0, 100, 100)} {self.channel(0, 100, 100)}{self.alpha()})'

    def modern(self):
        k = self.r.randrange(5)
        if k == 0:
            return f'lab({self.channel(0, 100, 100)} {self.channel(-125, 125, 125)} {self.channel(-125, 125, 125)}{self.alpha()})'
        if k == 1:
            return f'oklab({self.channel(0, 1, 1)} {self.channel(-.4, .4, .4)} {self.channel(-.4, .4, .4)}{self.alpha()})'
        if k == 2:
            return f'lch({self.channel(0, 100, 100)} {self.channel(0, 150, 150)} {self.hue()}{self.alpha()})'
        if k == 3:
            return f'oklch({self.channel(0, 1, 1)} {self.channel(0, .4, .4)} {self.hue()}{self.alpha()})'
        return f'color({self.pick(*SPACES)} {self.channel(0, 1, 1)} {self.channel(0, 1, 1)} {self.channel(0, 1, 1)}{self.alpha()})'

    def plain(self):
        return self.legacy() if self.r.random() < 0.5 else self.modern()

    def share(self):
        return '' if self.r.random() < 0.5 else ' ' + self.pick('0%', '100%', f'{self.r.uniform(0, 100):.1f}%', f'calc({self.r.randrange(90)}% + 5%)')

    def deep(self, depth):
        """A color, which has others in it while `depth` lasts."""
        if depth == 0 or self.r.random() < 0.25:
            return self.pick('currentcolor', self.plain(), self.plain(), self.plain())
        a = self.deep(depth - 1)
        k = self.r.randrange(8)
        if k < 3:
            how = self.pick(*MIX_RECTANGULAR) if self.r.random() < .5 else self.pick(*MIX_POLAR) + self.pick(*HUES)
            return f'color-mix({"" if self.r.random() < .05 else "in " + how + ", "}{a}{self.share()}, {self.deep(depth - 1)}{self.share()})'
        if k < 6:
            f, names, sizes = self.pick(
                ('rgb', 'rgb', (255,) * 3), ('hsl', 'hsl', (360, 100, 100)), ('hwb', 'hwb', (360, 100, 100)),
                ('lab', 'lab', (100, 125, 125)), ('oklab', 'lab', (1, .4, .4)), ('lch', 'lch', (100, 150, 360)),
                ('oklch', 'lch', (1, .4, 360)), ('color', 'rgb', (1,) * 3), ('color', 'xyz', (1,) * 3))
            space = ''
            if f == 'color':
                space = ' ' + self.pick(*(SPACES[:7] if names == 'rgb' else SPACES[7:]))
            used = []
            for c, size in zip(names, sizes):
                j = self.r.random()
                used.append(c if j < .5 else f'calc({c} * {self.r.uniform(0, 2):.2f})' if j < .7 else
                            f'calc({c} + {self.r.uniform(-.3, .3) * size:.3f})' if j < .85 else self.number(0, size))
            j = self.r.random()
            alpha = '' if j < .5 else ' / alpha' if j < .7 else ' / calc(alpha * .5)' if j < .85 else ' / ' + self.number(0, 1)
            return f'{f}(from {a}{space} {" ".join(used)}{alpha})'
        if k == 6:
            return self.pick(f'alpha(from {a} / {self.number(0, 1)})', f'alpha(from {a} / calc(alpha * .5))')
        return self.pick(f'light-dark({a}, {self.deep(depth - 1)})', f'contrast-color({a})')

    def broken(self, s):
        """`s` with something changed, which may leave it a color."""
        bits = re.findall(r'[-\w.%#]+|\s+|.', s)
        for _ in range(self.pick(1, 1, 2)):
            i = self.r.randrange(len(bits))
            k = self.r.randrange(7)
            if k == 0:
                del bits[i]
            elif k == 1:
                bits.insert(i, self.r.choice(bits))
            elif k == 2:
                bits[i] = self.pick(',', '/', ' ', '(', ')', '%', '10px', '10deg', 'none', 'calc(1 + 2)', 'calc(1%)', 'from', 'in', 'red', '-5', '1e3', 'infinity', 'calc(infinity)', '+3', '.5', 'auto')
            elif k == 3:
                bits[i] = bits[i].upper()
            elif k == 4:
                bits.insert(i, self.pick(' ', '/**/', ',', '/', 'none', '50%', '0'))
            elif k == 5:
                j = self.r.randrange(len(bits))
                bits[i], bits[j] = bits[j], bits[i]
            else:
                bits[i] = bits[i] + self.pick('%', 'deg', 'e1', '0', 'x')
            if not bits:
                bits = [' ']
        return ''.join(bits).replace('\n', ' ').replace('\t', ' ')


def corpus(args):
    """(group, scheme, color, value), each."""
    m = Make(args.seed)
    n = args.random
    out = [('list', *c) for c in listed()]
    for _ in range(n):
        s = m.pick(m.plain, m.plain, lambda: m.deep(1))()
        out.append(('syntax', 'light', 'black', s if m.r.random() < .2 else m.broken(s)))
    for _ in range(n):
        out.append(('values', 'light', 'black', m.plain()))
    for _ in range(n):
        out.append(('mixes', m.pick('light', 'dark'), m.pick('black', m.plain()), m.deep(m.pick(1, 1, 2, 3))))
    for w in SYSTEM:
        for v in (w, w.upper(), f'color-mix(in srgb, {w}, red)'):
            out += [('system', s, 'black', v) for s in ('light', 'dark')]
    for _ in range(n // 4):
        out.append(('context', m.pick('light', 'dark', 'dark light', 'only dark', 'normal', 'light dark'), m.plain(),
                    m.pick('currentcolor', 'light-dark(currentcolor, red)', f'light-dark({m.plain()}, {m.plain()})',
                           f'color-mix(in oklab, currentcolor, {m.pick(*SYSTEM)})', 'oklch(from currentcolor l c h / .5)')))
    return [c for c in out if args.group in (None, c[0])]


def listed():
    """tests/css/colors.txt: a value a line, or `scheme | color | value`."""
    for line in open(os.path.join(ROOT, 'tests/css/colors.txt'), encoding='utf-8'):
        line = line.rstrip('\n')
        if line and not line.startswith('# '):
            p = line.split(' | ')
            yield tuple(p) if len(p) == 3 else ('light', 'black', line)


NUMBER = re.compile(r'(?<![-\w#])-?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?')


def agree(a, b, part=1e-3, turn=0):
    """Whether two texts are the same but for what numbers may differ by: `part` of them, and hues
    by `turn` degrees too."""
    if NUMBER.sub('#', a) != NUMBER.sub('#', b):
        return False
    hue = re.match(r'(ok)?lch\(', b)
    for k, (x, y) in enumerate(zip(NUMBER.findall(a), NUMBER.findall(b))):
        x, y = float(x), float(y)
        gap = abs(x - y)
        if hue and k == 2:
            gap = min(gap, 360 - gap)
        if gap > max(2 * part, abs(y) * part, (turn or .05) if hue and k == 2 else 0):
            return False
    return True


def functions(value):
    """Each color function in another one, and `currentcolor`."""
    for m in re.finditer(r'(?<!^)[-a-z]+\(|currentcolor', value):
        end, depth = m.end(), int(m[0][-1] == '(')
        while end < len(value) and depth:
            depth += (value[end] == '(') - (value[end] == ')')
            end += 1
        if not re.match(r'calc|min|max', m[0]):
            yield value[m.start():end]


def answer(scheme, color, value, binary):
    """Our line for one color."""
    return subprocess.run([binary, '--colors'], input=f'{scheme}\t{color}\t{value}\n'.encode(), capture_output=True).stdout.decode().strip()


def gray(scheme, color, value, binary, most=1):
    """Whether our color `value` paints a gray, its channels at most `most` apart."""
    m = re.search(r'\t#(..)(..)(..)..$', answer(scheme, color, value, binary))
    c = [int(x, 16) for x in m.groups()] if m else [0, 99]
    return max(c) - min(c) <= most


def known(scheme, color, value, ours, theirs, binary):
    """Why this difference is left, if it is one that is."""
    if theirs is None or ours is None:
        return None
    if re.search(r'infinity|e\+3[78]', theirs) and agree(ours, theirs):
        return 'what an infinite channel paints: Chromium computes with infinities, and mostly paints white'
    if 'NaN' in theirs:
        return 'an infinite channel, which Chromium makes no number of'
    if theirs.startswith('rgba(') and theirs.endswith(', 1)') and ours == 'rgb(' + theirs[5:-4] + ')':
        return 'an alpha short of 1 that is a whole byte: Chromium writes `rgb()` for / .999 and `rgba(..., 1)` for / 99.9%, and here it is always `rgb()`'
    if re.search(r'hsla?\([^(,]+ (1[0-9][0-9]\S*% |\S+ 1[0-9][0-9]\S*%)', value) and not value.startswith('hsl'):
        return 'hsl() with a percentage over 100% in another color: Chromium cuts it only where it stands alone'
    if re.search(r'\* 1\.00\)', value) and ours.replace(' 0', ' none') == theirs.replace(' 0', ' none'):
        return 'a channel that is `none` times 1, which Chromium leaves `none`'
    if re.match(r'(rgb|hsl)a?\(', color) and 'currentcolor' in value:
        whole = answer(scheme, 'black', color, binary).split('\t')[0]
        if agree(answer(scheme, whole, value, binary).split('\t')[0], theirs, 5e-3):
            return 'currentcolor after an rgb() or hsl() with fractions: one of Chromium\'s two parsers of them keeps whole bytes only'
    if re.search(r'hsl|hwb|lch', value) and any(gray(scheme, color, v, binary) for v in functions(value)):
        return 'the hue of a gray that a conversion leaves, which is of the last digits of its channels'
    return None


def shots(pages, width=800, height=600):
    """Each page as Chromium draws it and as boxdump does: [(theirs, ours)], RGB images."""
    import base64, io
    from PIL import Image
    sys.path.insert(0, os.path.join(ROOT, 'tests'))
    import run_box_goldens as g
    js = """const { chromium } = require('playwright'); (async () => {
      const b = await chromium.launch();
      for (const html of JSON.parse(require('fs').readFileSync(0, 'utf8'))) {
        // (A page of its own: a scheme that a <meta> gives would stay.)
        const p = await b.newPage({ viewport: { width: %d, height: %d } });
        await p.setContent(html); console.log((await p.screenshot()).toString('base64')); await p.close(); }
      await b.close(); })();""" % (width, height)
    r = subprocess.run(['node', '-e', js], input=json.dumps(pages), capture_output=True, text=True, check=True)
    g.W, g.H = width, height
    return [(Image.open(io.BytesIO(base64.b64decode(s))).convert('RGB'), g.paint(page, []))
            for s, page in zip(r.stdout.split(), pages)]


def unlike(s, colors, binary):
    """Why the gradient `s` of `colors` may be drawn another way, if there is a reason."""
    m = re.search(r'in (oklch|lch|hsl|hwb)( increasing| decreasing| longer)?', s)
    if m and any(gray('light', 'black', c, binary, 12) for c in colors):
        return "the hue that a gray stop starts from: it has none (Color 4 §4.4), and so takes the other stop's; Chromium often gives it one"
    if m and m[2]:
        hues = [re.match(r'(?:ok)?lch\(\S+ \S+ ([-.\d]+|none)', answer('light', 'black', f'color-mix(in {m[1]}, {c}, {c})', binary)) for c in colors]
        hues = [h and h[1] for h in hues]
        if any(a == 'none' or b == 'none' or a and a == b for a, b in zip(hues, hues[1:])):
            return 'two stops of one hue, the long way round: none of it or a full turn, which in Chromium the last digit decides'
    places = [float(p) for p in re.findall(r' ([-.\d]+)%(?=[,)])', re.sub(r'\([^()]*\)', '', s[s.index('('):-1]) + ',')]
    if s.startswith('repeating') and len(places) > 1 and max(places) - min(places) < 2 or s.startswith('repeating') and places and 98 < places[0] < 102:
        return 'one that repeats within a few pixels: which color a pixel gets is a matter of rounding'
    return None


def gradients(args):
    """Strips of made-up gradients, as both draw them: the number that fail."""
    m = Make(args.seed + 1)
    strips, colors = [], []
    for _ in range(max(args.random // 10, 1)):
        a = m.plain if m.r.random() < .5 else m.legacy
        how = m.pick('', '', ' in ' + m.pick(*MIX_RECTANGULAR), ' in ' + m.pick(*MIX_POLAR) + m.pick(*HUES))
        stops, last = [], None
        colors.append([])
        for k in range(m.pick(1, 2, 2, 3, 4, 10)):
            if k and last and m.r.random() < .25:
                stops.append(f'{m.r.uniform(0, 100):.1f}%')
            last = m.r.random() < .7
            colors[-1].append(a())
            stops.append(colors[-1][-1] + ('' if m.r.random() < .6 else f' {m.r.uniform(-10, 110):.1f}%'))
        strips.append(f'{m.pick("", "", "", "repeating-")}linear-gradient(to right{how}, {", ".join(stops)})')
    failed = exact = pixels = 0
    left = {}
    for at in range(0, len(strips), 100):
        part = strips[at:at + 100]
        page = '<!DOCTYPE html><body style="margin:0;background:#fff">' + ''.join(
            f'<div style="width:256px;height:4px;background:{s}"></div>' for s in part)
        theirs, ours = shots([page], 256, 400)[0]
        for k, s in enumerate(part):
            x = [theirs.getpixel((i, k * 4 + 1)) for i in range(256)]
            y = [ours.getpixel((i, k * 4 + 1)) for i in range(256)]
            if s.startswith('repeating'):
                # Where a period starts is kept to 1/64 of a pixel, which adds up over many: what
                # comes up between a pixel's neighbors will do.
                y = [tuple(min(max(p, min(c)), max(c)) for p, c in zip(x[i], zip(*y[max(i - 1, 0):i + 2]))) for i in range(256)]
            gaps = [max(abs(p - q) for p, q in zip(u, v)) for u, v in zip(x, y)]
            pixels += 256
            exact += sum(g <= 1 for g in gaps)
            # A pixel that a sudden change of color goes through may be on either side of it.
            steps = [i for i in range(1, 256) if max(abs(p - q) for p, q in zip(x[i - 1], x[i])) > 12]
            bad = [i for i, g in enumerate(gaps) if g > 2 and not any(abs(i - j) <= 1 for j in steps)]
            # At a sharp bend a few are more than 2 off.
            if len(bad) < 4 and max(gaps[i] for i in bad or [0]) < 5:
                bad = []
            why = bad and unlike(s, colors[at + k], args.binary)
            if why:
                left[why] = left.get(why, 0) + 1
            elif bad:
                failed += 1
                if failed <= args.show:
                    print(f'FAIL gradients: {s}\n  at {bad[0]} of {len(bad)}: want {x[bad[0]]}, got {y[bad[0]]}')
    print(f'gradients: {len(strips) - failed - sum(left.values())}/{len(strips)} agree, {exact / max(pixels, 1):.2%} of pixels within 1' + (f', {sum(left.values())} known to differ' if left else ''))
    for why, count in left.items():
        print(f'  {count}: {why}')
    return failed, len(strips)


def pages(args):
    """The color pages as both draw them: the number that fail."""
    names = sorted(PAGES)
    failed = 0
    for name, (theirs, ours) in zip(names, shots([open(os.path.join(ROOT, 'tests/boxes', n), encoding='utf-8').read() for n in names])):
        a, b = theirs.tobytes(), ours.tobytes()
        near = sum(max(abs(a[i] - b[i]), abs(a[i + 1] - b[i + 1]), abs(a[i + 2] - b[i + 2])) <= 2 for i in range(0, len(a), 3))
        share = 300 * near / len(a)
        if share < PAGES[name]:
            failed += 1
        print(f'pages: {name} {share:.2f}% of pixels' + (f', less than {PAGES[name]}' if share < PAGES[name] else ''))
        if args.save:
            theirs.save(os.path.join(args.save, name + '.theirs.png'))
            ours.save(os.path.join(args.save, name + '.ours.png'))
    return failed, len(names)


def over_white(rgba):
    v = [int(rgba[i:i + 2], 16) for i in (1, 3, 5, 7)]
    return [(c * v[3] + 255 * (255 - v[3])) / 255 for c in v[:3]]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--binary', default=os.path.join(ROOT, 'bazel-bin/cssdump/cssdump'))
    ap.add_argument('--random', type=int, default=4000)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--show', type=int, default=20)
    ap.add_argument('--group')
    ap.add_argument('--save', help='a folder for the pages as both draw them')
    args = ap.parse_args()
    cases = corpus(args)
    r = subprocess.run(['node', os.path.join(ROOT, 'tests/colors_chromium.js')],
                       input=json.dumps([c[1:] for c in cases]), capture_output=True, text=True, check=True)
    theirs = json.loads(r.stdout)
    # A scheme of two words is light: that is what is preferred.
    dark = lambda s: 'dark' if 'dark' in s and 'light' not in s else 'light'
    lines = ''.join(f'{dark(s)}\t{c}\t{v}\n' for _, s, c, v in cases)
    r = subprocess.run([args.binary, '--colors'], input=lines.encode(), capture_output=True)
    ours = r.stdout.decode().splitlines()
    if r.returncode != 0 or len(ours) != len(cases):
        print(f'FAIL cssdump: {r.returncode}, {len(ours)} lines for {len(cases)}')
        sys.exit(1)
    totals, left, shown, failed = {}, {}, 0, 0
    for (group, scheme, color, value), got, (text, pixel) in zip(cases, ours, theirs):
        t = totals.setdefault(group, [0, 0, 0, 0])
        t[0] += 1
        got, _, paint = got.partition('\t')
        want = 'INVALID' if text is None else text
        same = got == want
        ok = same or group != 'system' and agree(got, want, 3e-5 if group == 'list' else 1e-3)
        painted = ok and (text is None or all(abs(a - b) <= 1.5 for a, b in zip(over_white(paint), pixel)))
        t[2] += same
        if ok and painted:
            t[1] += 1
            continue
        why = known(dark(scheme), color, value, got, want, args.binary)
        if why:
            t[3] += 1
            left[why] = left.get(why, 0) + 1
            continue
        failed += 1
        if shown < args.show:
            shown += 1
            print(f'FAIL {group}: {scheme} | {color} | {value}\n  want {want} {pixel}\n  got  {got} {paint}')
    for group, (n, good, same, other) in totals.items():
        print(f'{group}: {good}/{n} agree, {same} to the digit' + (f', {other} known to differ' if other else ''))
    for why, n in left.items():
        print(f'  {n}: {why}')
    total = len(cases)
    for name, run in (('gradients', gradients), ('pages', pages)):
        if args.group in (None, name):
            bad, n = run(args)
            failed += bad
            total += n
    print(f'{total - failed}/{total} color tests passed')
    sys.exit(0 if failed == 0 else 1)


if __name__ == '__main__':
    main()
