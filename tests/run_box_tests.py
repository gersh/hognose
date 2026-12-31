#!/usr/bin/env python3
"""Lays out pages with `boxdump` and with Chromium and compares every element's border box.

    tests/run_box_tests.py [--random N] [--seed S] [--tolerance PX] [--show] [FILES...]

The pages are tests/boxes/*.html (or FILES), each at 800x600 and at 360x640, then N random
documents. The fonts are the DejaVu faces in third_party/dejavu, which Chromium finds installed
under the same names; the pages name them explicitly. An element matches if its left, top,
width and height are all within the tolerance (default 1 pixel). An element neither lays out
(display: none, or not rendered) matches if it has no box in both.

It needs boxdump built (bazel build -c opt //boxdump) and Playwright's Chromium.
"""
import argparse, base64, glob, json, os, random, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOXDUMP = os.path.join(ROOT, 'bazel-bin/boxdump/boxdump')
FACES = ['DejaVuSans.ttf', 'DejaVuSans-Bold.ttf', 'DejaVuSerif.ttf', 'DejaVuSerif-Bold.ttf',
         'DejaVuSansMono.ttf', 'DejaVuSansMono-Bold.ttf']
FONTS = [open(os.path.join(ROOT, 'third_party/dejavu', f), 'rb').read() for f in FACES]
# The fallbacks, for characters the faces lack, as Chromium finds them installed.
FONTS += [open(os.path.join(ROOT, 'third_party/freefont', f), 'rb').read() for f in ['FreeSans.ttf', 'FreeSerif.ttf']]
# WenQuanYi Zen Hei (Chinese, Japanese, Korean) isn't vendored: it is used where it is installed,
# as it is beside Chromium on the test machine.
# Nor are Loma (Thai) and Unifont (Khmer, Myanmar, Telugu and more), whose outlines are CFF,
# and Noto Color Emoji (color PNG glyphs). A
# missing one's place is taken by FreeSans, which is tried before them.
for path in ['/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc', '/usr/share/fonts/opentype/tlwg/Loma.otf',
             '/usr/share/fonts/opentype/unifont/unifont.otf',
             '/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf']:
    FONTS.append(open(path, 'rb').read() if os.path.isfile(path) else FONTS[6])
SIZES = [(800, 600), (360, 640)]


def web_fonts(html, files):
    """The page's `@font-face` rules whose fonts are among `files`, as boxdump's `webfont`
    records: (family, style, bytes, lowest and highest weight), style 2 for italic."""
    out = []
    for rule in re.findall(r'@font-face\s*\{([^}]*)\}', html):
        family = re.search(r'font-family:\s*(?:"([^"]*)"|\'([^\']*)\'|([^;]*))', rule)
        name = next(g for g in family.groups() if g is not None).strip().lower()
        weight = re.search(r'font-weight:\s*([a-z0-9 ]+)', rule)
        weight = [{'normal': 400, 'bold': 700}.get(w, int(w) if w.isdigit() else 400)
                  for w in weight.group(1).split()] if weight else [400]
        italic = re.search(r'font-style:\s*(italic|oblique)', rule) is not None
        for src in re.findall(r'url\(\s*["\']?([^"\')\s]+)', rule):
            if src in files:
                out.append((name, 2 * italic, files[src], min(weight), max(weight)))
                break
    return out


def boxdump_input(html, command, images=()):
    out = bytearray(command.encode() + b'\n')
    for f in FONTS:
        out += b'font %d\n' % len(f) + f
    fonts = {src: data for src, data in images if re.search(r'\.(woff2?|ttf|otf)$', src)}
    for name, style, data, low, high in web_fonts(html, fonts):
        out += b'webfont %d %d %s %d %d\n' % (len(data), style, name.replace(' ', '_').encode(), low, high) + data
    for src, data in images:
        if src in fonts:
            continue
        out += b'image %d %s\n' % (len(data), src.encode()) + data
    h = html.encode()
    out += b'html %d\n' % len(h) + h
    return bytes(out)


def ours(html, w, h, images=(), with_parents=False):
    r = subprocess.run([BOXDUMP], input=boxdump_input(html, 'boxes %d %d' % (w, h), images),
                       capture_output=True, timeout=60)
    if r.returncode != 0:
        return None
    lines = r.stdout.decode().splitlines()
    page = [int(v) / 64 for v in lines[0].split()[1:]]
    rects = []
    parents = []
    for l in lines[1:]:
        p = l.split()
        rects.append((p[1], None if p[2] == '-' else [int(v) / 64 for v in p[2:6]]))
        parents.append(int(p[-1]))
    if with_parents:
        return page, rects, parents
    return page, rects


def page_images(html, folder):
    """The images a test page names that are in `folder`, as (src, bytes)."""
    out = []
    names = re.findall(r'(?:src|poster|data)="([^"]+)"', html)
    names += re.findall(r'url\(\s*["\']?([^"\')\s]+)', html)
    for candidates in re.findall(r'srcset="([^"]+)"', html):
        names += [c.split()[0].rstrip(',') for c in candidates.split(',') if c.split()]
    for src in sorted(set(names)):
        # (`?2` after a name makes it another image to `srcset`, which reuses one already loaded.)
        path = os.path.join(folder, src.split('?')[0])
        if os.path.isfile(path):
            out.append((src, open(path, 'rb').read()))
    return out


def chromium(cases):
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
        json.dump([{'html': c[1], 'width': c[2], 'height': c[3],
                    'images': {src: base64.b64encode(data).decode() for src, data in (c[4] if len(c) > 4 else ())},
                    'screenshot': c[5] if len(c) > 5 else None}
                   for c in cases], f)
        name = f.name
    try:
        r = subprocess.run(['node', os.path.join(ROOT, 'tests/boxes_chromium.js'), name],
                           capture_output=True, timeout=1800, check=True)
    finally:
        os.unlink(name)
    return json.loads(r.stdout)


WORDS = ('lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor '
         'incididunt ut labore et dolore magna aliqua Ut enim ad minim veniam quis nostrud '
         'exercitation ullamco laboris nisi aliquip ex ea commodo consequat').split()
FAMILIES = ["'DejaVu Sans'", "'DejaVu Serif'", "'DejaVu Sans Mono'"]


def random_text(rng, n):
    return ' '.join(rng.choice(WORDS) for _ in range(n))


def random_style(rng, block):
    s = []
    if rng.random() < 0.3:
        s.append('font-size:%dpx' % rng.choice([10, 12, 13, 14, 16, 18, 20, 24, 32]))
    if rng.random() < 0.2:
        s.append('font-family:%s' % rng.choice(FAMILIES))
    if rng.random() < 0.2:
        s.append('line-height:%s' % rng.choice(['1', '1.5', '2', '20px', '30px', 'normal']))
    if rng.random() < 0.3:
        s.append('background:#%06x' % rng.randrange(1 << 24))
    if block:
        for p in ['margin', 'padding']:
            if rng.random() < 0.4:
                s.append('%s:%s' % (p, ' '.join('%dpx' % rng.choice([0, 1, 2, 5, 8, 10, 16, 20])
                                                for _ in range(rng.randint(1, 4)))))
        if rng.random() < 0.3:
            s.append('border:%dpx solid #%06x' % (rng.choice([1, 2, 3, 5]), rng.randrange(1 << 24)))
        if rng.random() < 0.2:
            s.append('width:%s' % rng.choice(['50%', '200px', '75%', '300px', '120px']))
        if rng.random() < 0.15:
            s.append('text-align:%s' % rng.choice(['left', 'center', 'right']))
        if rng.random() < 0.1:
            s.append('margin-left:auto;margin-right:auto')
    else:
        if rng.random() < 0.2:
            s.append('font-weight:bold')
        if rng.random() < 0.15:
            s.append('padding:0 %dpx' % rng.choice([2, 4, 8]))
    return ' style="%s"' % ';'.join(s) if s else ''


def random_inline(rng, depth):
    parts = []
    for _ in range(rng.randint(1, 4)):
        r = rng.random()
        if r < 0.5 or depth > 2:
            parts.append(random_text(rng, rng.randint(1, 12)))
        elif r < 0.75:
            tag = rng.choice(['span', 'b', 'i', 'em', 'code', 'a'])
            parts.append('<%s%s>%s</%s>' % (tag, random_style(rng, False), random_inline(rng, depth + 1), tag))
        elif r < 0.85:
            parts.append('<br>')
        else:
            parts.append('<span style="display:inline-block;width:%dpx;height:%dpx;background:#888"></span>'
                         % (rng.randint(5, 80), rng.randint(5, 40)))
    return ' '.join(parts)


def random_block(rng, depth):
    r = rng.random()
    if depth > 3 or r < 0.35:
        tag = rng.choice(['p', 'div', 'h1', 'h2', 'h3', 'blockquote', 'pre'])
        body = random_inline(rng, 0) if tag != 'pre' else random_text(rng, 8) + '\n' + random_text(rng, 5)
        return '<%s%s>%s</%s>' % (tag, random_style(rng, True), body, tag)
    if r < 0.5:
        tag = rng.choice(['ul', 'ol'])
        items = ''.join('<li>%s</li>' % random_inline(rng, 1) for _ in range(rng.randint(1, 4)))
        return '<%s%s>%s</%s>' % (tag, random_style(rng, True), items, tag)
    if r < 0.6:
        rows = []
        cols = rng.randint(1, 4)
        for _ in range(rng.randint(1, 4)):
            rows.append('<tr>%s</tr>' % ''.join('<td>%s</td>' % random_text(rng, rng.randint(1, 6))
                                                for _ in range(cols)))
        return '<table%s>%s</table>' % (rng.choice(['', ' border=1', ' cellpadding=4', ' border=1 cellspacing=0']),
                                        ''.join(rows))
    kids = ''.join(random_block(rng, depth + 1) for _ in range(rng.randint(1, 4)))
    if rng.random() < 0.3:
        kids = random_text(rng, 4) + kids + random_text(rng, 3)
    return '<div%s>%s</div>' % (random_style(rng, True), kids)


def random_document(rng):
    body = ''.join(random_block(rng, 0) for _ in range(rng.randint(1, 6)))
    return ("<!DOCTYPE html><html><head><style>body{font-family:'DejaVu Sans'}</style></head><body>%s</body></html>"
            % body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('files', nargs='*')
    ap.add_argument('--random', type=int, default=0)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--tolerance', type=float, default=1.0)
    ap.add_argument('--show', action='store_true')
    ap.add_argument('--causes', action='store_true',
                    help='print one likely root cause per page: the last element whose box starts '
                         'in the right place but differs, before the first one that starts in the wrong place')
    ap.add_argument('--save', metavar='DIR', help='write each random document to DIR')
    a = ap.parse_args()
    files = a.files or sorted(glob.glob(os.path.join(ROOT, 'tests/boxes/*.html')))
    cases = []
    for f in files:
        html = open(f).read()
        images = page_images(html, os.path.dirname(os.path.abspath(f)))
        for w, h in SIZES:
            cases.append(('%s@%d' % (os.path.basename(f), w), html, w, h, images))
    rng = random.Random(a.seed)
    for i in range(a.random):
        cases.append(('random-%d' % i, random_document(rng), 800, 600))
        if a.save:
            with open(os.path.join(a.save, 'random-%d.html' % i), 'w') as f:
                f.write(cases[-1][1])
    theirs = chromium(cases)
    pages_ok = elements = elements_ok = 0
    for case, t in zip(cases, theirs):
        name, html, w, h = case[:4]
        o = ours(html, w, h, case[4] if len(case) > 4 else ())
        if o is None:
            print('%s: boxdump failed' % name)
            continue
        _, mine = o
        bad = []
        if len(mine) != len(t['rects']):
            print('%s: %d elements here, %d in Chromium' % (name, len(mine), len(t['rects'])))
            continue
        for k, ((tag, m), c) in enumerate(zip(mine, t['rects'])):
            c = c[1:] if c[1] is not None else None
            elements += 1
            if m is None and (c is None or (c[2] == 0 and c[3] == 0)):
                elements_ok += 1
                continue
            if m is None or c is None or max(abs(x - y) for x, y in zip(m, c)) > a.tolerance:
                bad.append((k, tag, m, c))
            else:
                elements_ok += 1
        if not bad:
            pages_ok += 1
        elif a.causes:
            def starts_right(b):
                return b[2] is not None and b[3] is not None and abs(b[2][0] - b[3][0]) <= a.tolerance \
                    and abs(b[2][1] - b[3][1]) <= a.tolerance
            first_wrong = next((i for i, b in enumerate(bad) if not starts_right(b)), len(bad))
            pick = [b for b in bad[:first_wrong] if starts_right(b)]
            k, tag, m, c = pick[-1] if pick else bad[first_wrong]
            fm = 'none' if m is None else ' '.join('%.2f' % v for v in m)
            fc = 'none' if c is None else ' '.join('%.2f' % v for v in c)
            print('%-14s %3d %-10s ours %-34s chromium %s' % (name, k, tag, fm, fc))
        elif a.show:
            print('%s: %d elements differ' % (name, len(bad)))
            for k, tag, m, c in bad[:12]:
                fm = 'none' if m is None else ' '.join('%.2f' % v for v in m)
                fc = 'none' if c is None else ' '.join('%.2f' % v for v in c)
                print('   %3d %-10s ours %-34s chromium %s' % (k, tag, fm, fc))
    print('pages: %d of %d with every box within %gpx of Chromium\'s' % (pages_ok, len(cases), a.tolerance))
    print('elements: %d of %d (%.1f%%)' % (elements_ok, elements, 100.0 * elements_ok / max(1, elements)))


if __name__ == '__main__':
    main()
