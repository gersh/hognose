#!/usr/bin/env python3
"""Property tests of the boxes layout on random documents, without a reference browser.

For every random document (the generator run_box_tests.py compares with Chromium):
  crash      boxdump exits cleanly and every number it prints is within the layout's range;
  start      a block-level box starts inside its parent's box (no generated margin is negative);
  contain    a block-level box ends above its parent's bottom (no generated height is fixed);
  stack      block-level siblings come one below the other, and cells left to right;
  page       the page is as wide as the viewport and as tall as every box needs.
For "fitting" documents (percentage widths near the top only, short words, small atoms and
tables, no inline padding), whose content always fits the viewport:
  nest       every non-empty box, inline ones too, lies within its parent's box from left
             to right;
  overflow   nothing reaches past the page's right edge.
And for "extreme" documents (huge and negative lengths, deep nesting, very long words, many
columns), only `crash`: layout is total, so it must finish and stay within range.

Usage: run_box_props.py [--count N] [--seed S]
"""
import argparse, os, random, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_box_tests as t

TOL = 1.0
FAR = 2 ** 36 / 64  # layout clamps every length to ±2^36 1/64 px
BLOCK = {'html', 'body', 'div', 'p', 'h1', 'h2', 'h3', 'blockquote', 'pre', 'ul', 'ol', 'li',
         'table', 'tbody', 'thead', 'tfoot', 'tr', 'td', 'th', 'caption', 'dl', 'dt', 'dd'}
SHORT = 'lorem ipsum dolor sit amet sed do ut et magna enim ad minim quis ex ea Ut'.split()


def fitting_document(rng):
    """Like run_box_tests.random_document, but nothing in it is wider than its container."""
    saved_words = t.WORDS
    style = t.random_style

    def fit_style(rng, block, depth=0):
        s = style(rng, block)
        # Percentage widths at the top only, so containers stay wide enough for any word.
        for w in ['200px', '300px', '120px']:
            s = s.replace('width:%s' % w, 'width:75%')
        if depth > 0:
            s = s.replace('width:50%', '').replace('width:75%', '')
        return s

    def inline_style(rng):
        # No inline padding: padding after the last word on a line can't wrap, so it may stick
        # out past the edge (it does in browsers too).
        s = style(rng, False)
        for p in ['padding:0 2px', 'padding:0 4px', 'padding:0 8px']:
            s = s.replace(p, '')
        return s

    def _inline(rng, depth):
        parts = []
        for _ in range(rng.randint(1, 4)):
            r = rng.random()
            if r < 0.5 or depth > 2:
                parts.append(t.random_text(rng, rng.randint(1, 12)))
            elif r < 0.75:
                tag = rng.choice(['span', 'b', 'i', 'em', 'code', 'a'])
                parts.append('<%s%s>%s</%s>' % (tag, inline_style(rng), _inline(rng, depth + 1), tag))
            elif r < 0.85:
                parts.append('<br>')
            else:
                parts.append('<span style="display:inline-block;width:%dpx;height:%dpx;background:#888"></span>'
                             % (rng.randint(5, 40), rng.randint(5, 40)))
        return ' '.join(parts)

    def fit_block(rng, depth):
        r = rng.random()
        if depth > 3 or r < 0.4:
            tag = rng.choice(['p', 'div', 'h1', 'h2', 'h3', 'blockquote'])
            return '<%s%s>%s</%s>' % (tag, fit_style(rng, True, depth), _inline(rng, 0), tag)
        if r < 0.55:
            tag = rng.choice(['ul', 'ol'])
            items = ''.join('<li>%s</li>' % _inline(rng, 1) for _ in range(rng.randint(1, 4)))
            return '<%s%s>%s</%s>' % (tag, fit_style(rng, True, depth), items, tag)
        if r < 0.62 and depth == 0:
            cols = rng.randint(1, 3)
            rows = ''.join('<tr>%s</tr>' % ''.join('<td>%s</td>' % t.random_text(rng, rng.randint(1, 4))
                                                   for _ in range(cols)) for _ in range(rng.randint(1, 3)))
            return '<table%s>%s</table>' % (rng.choice(['', ' border=1', ' cellpadding=4']), rows)
        kids = ''.join(fit_block(rng, depth + 1) for _ in range(rng.randint(1, 4)))
        return '<div%s>%s</div>' % (fit_style(rng, True, depth), kids)

    t.WORDS = SHORT
    try:
        body = ''.join(fit_block(rng, 0) for _ in range(rng.randint(1, 6)))
    finally:
        t.WORDS = saved_words
    return ("<!DOCTYPE html><html><head><style>body{font-family:'DejaVu Sans'}</style></head><body>%s</body></html>"
            % body)


def extreme_document(rng):
    big = lambda: rng.choice(['99999999px', '-99999999px', '1e9px', '-50000px', '100000%', '0', '1e30px'])
    parts = []
    for _ in range(rng.randint(1, 8)):
        r = rng.random()
        if r < 0.2:
            depth = rng.randint(100, 2000)
            parts.append('<div style="padding:%s">' % rng.choice(['1px', '3px', '0']) * depth + 'deep' + '</div>' * depth)
        elif r < 0.35:
            parts.append('<p>%s</p>' % ('x' * rng.randint(1000, 20000)))
        elif r < 0.5:
            cols = rng.randint(50, 400)
            parts.append('<table border=1><tr>%s</tr><tr><td colspan=%d>wide</td></tr></table>'
                         % ('<td>c</td>' * cols, rng.choice([2, 1000, 65535, 0])))
        elif r < 0.65:
            parts.append('<span style="display:inline-block;width:%s;height:%s;margin:%s">a</span>'
                         % (big(), big(), big()))
        elif r < 0.8:
            parts.append('<div style="width:%s;margin:%s;padding:%s;border:%s solid red;font-size:%s;line-height:%s">'
                         'text <b style="font-size:%s">b</b> <img width=%s height=%s></div>'
                         % (big(), big(), big(), big(), rng.choice(['100000px', '0', '-5px', '1e9px']),
                            rng.choice(['-5', '1e9', '0', '99999px']), big(), rng.choice(['99999999', '-1', '0']),
                            rng.choice(['99999999', '-1', '0'])))
        else:
            parts.append('<ol start=%d>%s</ol>' % (rng.choice([-5, 0, 2 ** 31, 10 ** 18]),
                                                   '<li>i</li>' * rng.randint(1, 50)))
    return '<!DOCTYPE html><html><body>%s</body></html>' % ''.join(parts)


def check(name, html, fits, failures, only_crash=False):
    o = t.ours(html, 800, 600, with_parents=True)
    if o is None:
        failures.append((name, 'crash', 'boxdump failed'))
        return
    (pw, ph), rects, parents = o
    for k, (tag, r) in enumerate(rects):
        if r is not None and any(abs(v) > FAR + 1 for v in r):
            failures.append((name, 'crash', '%d %s out of range %s' % (k, tag, r)))
    if only_crash:
        return
    if abs(pw - 800) > TOL:
        failures.append((name, 'page', 'width %s' % pw))
    by_parent = {}
    for k, (tag, r) in enumerate(rects):
        if r is None:
            continue
        x, y, w, h = r
        if y + h > ph + TOL:
            failures.append((name, 'page', '%d %s ends at %.2f below the page %.2f' % (k, tag, y + h, ph)))
        if fits and x + w > pw + TOL:
            failures.append((name, 'overflow', '%d %s right edge %.2f' % (k, tag, x + w)))
        p = parents[k]
        if p < 0 or rects[p][1] is None:
            continue
        ptag, (px, py, pw_, ph_) = rects[p]
        if tag in BLOCK:
            by_parent.setdefault(p, []).append(k)
            if x < px - TOL or y < py - TOL:
                failures.append((name, 'start', '%d %s at %.2f,%.2f outside %d %s at %.2f,%.2f'
                                 % (k, tag, x, y, p, ptag, px, py)))
            if y + h > py + ph_ + TOL:
                failures.append((name, 'contain', '%d %s ends at %.2f below %d %s at %.2f'
                                 % (k, tag, y + h, p, ptag, py + ph_)))
        # Empty rects (a <br>, an empty span) are left out of their parent's, as in browsers.
        if fits and w > 0 and h > 0 and (x < px - TOL or x + w > px + pw_ + TOL):
            failures.append((name, 'nest', '%d %s %.2f..%.2f outside %d %s %.2f..%.2f'
                             % (k, tag, x, x + w, p, ptag, px, px + pw_)))
    for p, kids in by_parent.items():
        for a, b in zip(kids, kids[1:]):
            (ta, (xa, ya, wa, ha)), (tb, (xb, yb, wb, hb)) = rects[a], rects[b]
            if ta in ('td', 'th') and tb in ('td', 'th'):
                if xb < xa + wa - TOL:
                    failures.append((name, 'stack', 'cell %d overlaps cell %d' % (b, a)))
            elif ta != 'caption' and yb < ya + ha - TOL:
                failures.append((name, 'stack', '%d %s starts at %.2f above the end %.2f of %d %s'
                                 % (b, tb, yb, ya + ha, a, ta)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--count', type=int, default=300)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    failures = []
    for i in range(a.count):
        check('random-%d' % i, t.random_document(rng), False, failures)
        check('fitting-%d' % i, fitting_document(rng), True, failures)
    for i in range(a.count // 10):
        check('extreme-%d' % i, extreme_document(rng), False, failures, only_crash=True)
    kinds = {}
    for name, kind, what in failures:
        kinds[kind] = kinds.get(kind, 0) + 1
        if kinds[kind] <= 5:
            print('%s: %s: %s' % (name, kind, what))
    docs = 2 * a.count + a.count // 10
    print('documents: %d (%d random, %d fitting, %d extreme)' % (docs, a.count, a.count, a.count // 10))
    print('property failures: %d %s' % (len(failures), kinds or ''))
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()
