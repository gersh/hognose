#!/usr/bin/env python3
"""Compares hognose's layout of a page with Chromium's, and says where they part.

    python3 tools/pagecheck.py PAGE [--width 1280] [--height 800] [--tolerance 2]
        [--keep-scripts] [--keep-fonts] [-n 20] [--inspect 3] [--png DIR]

PAGE is a file or an http(s) URL. A URL's linked style sheets are fetched and put inline, and
its images (PNG, GIF, JPEG) are fetched and given to both browsers, so both lay out the same
document: `boxdump` (hognose's layout, as the GUI does it) and Chromium (through Playwright).
By default scripts are taken out (hognose's layout is compared before any script runs) and
every font is DejaVu Sans, so that the fonts are the same too: --keep-scripts and
--keep-fonts leave them.

It prints every element whose border box differs by more than the tolerance, first the ones
whose children all match (where a difference is made; their ancestors often differ only
because of them), each with its path (`div#main.a.b`), our box and Chromium's. For the first few (--inspect) it adds what hognose's
inspector says of the element: its boxes, computed values and the rules that match it, as
the GUI's F12 panel shows them. With --png DIR it saves both renderings, ours.png and
chromium.png, side by side as compare.png too.

It needs boxdump built (bazel build -c opt //boxdump) and Playwright's Chromium, as the box
tests do.
"""
import argparse, base64, json, os, re, subprocess, sys, tempfile, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import run_box_tests as T

IMAGE_TYPES = {b'\x89PNG': '.png', b'GIF8': '.gif', b'\xff\xd8\xff': '.jpg'}


def image_type(data):
    """The extension a snapshot gives an image with these bytes: PNG, GIF, JPEG, or SVG (an
    `<svg` in its first 4096 bytes, as boxes::svg_file reads it); None for any other."""
    ext = next((e for magic, e in IMAGE_TYPES.items() if data.startswith(magic)), None)
    if ext is None and b'<svg' in data[:4096]:
        ext = '.svg'
    return ext
# The most background images a snapshot fetches.
MAX_BACKGROUNDS = 40


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'pagecheck'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(), r.headers.get_content_charset() or 'utf-8'


class Chromium:
    """`fetch` through a page loaded in Chromium (tools/chromium_fetch.js), for sites that refuse
    this script: the document as served, and its parts as the browser received them."""

    def __init__(self, shot=None):
        self.shot = shot
        self.opened = False
        self.status = None
        self.process = subprocess.Popen(['node', os.path.join(ROOT, 'tools/chromium_fetch.js')],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def fetch(self, url):
        ask = {'get': url} if self.opened else {'open': url, 'shot': self.shot}
        self.process.stdin.write(json.dumps(ask) + '\n')
        self.process.stdin.flush()
        r = json.loads(self.process.stdout.readline() or '{"error": "Chromium stopped"}')
        if 'error' in r:
            raise OSError(r['error'])
        if not self.opened:
            self.opened, self.status = True, r['status']
        elif r['status'] >= 400:
            raise OSError(f"HTTP {r['status']}")
        charset = re.search(r'charset=["\']?([\w-]+)', r['type'])
        self.url = r['url']
        return base64.b64decode(r['body']), charset.group(1) if charset else 'utf-8'

    def close(self):
        self.process.stdin.close()
        self.process.wait(30)


def load(page, fetch=fetch):
    """The page's HTML, its base URL (None for a file) and the images it uses, as
    [(src as rewritten, bytes)]."""
    if not re.match(r'https?://', page):
        html = open(page, encoding='utf-8', errors='replace').read()
        folder = os.path.dirname(os.path.abspath(page))
        images = []
        for src in sorted(set(re.findall(r'<img\b[^>]*\bsrc=["\']?([^"\' >]+)', html, re.I))):
            path = os.path.join(folder, src)
            if os.path.isfile(path):
                images.append((src, open(path, 'rb').read()))
        return html, None, images
    body, charset = fetch(page)
    html = body.decode(charset, errors='replace')
    # A page that only sends the reader on at once (`<meta http-equiv=refresh content="0;
    # URL=...">`, as mail.ru's does) is followed, as a browser would, up to three times.
    for _ in range(3):
        m = re.search(r'<meta\b[^>]*http-equiv=["\']?refresh["\']?[^>]*content=["\']\s*0\s*[;,]\s*url\s*=\s*[\'"]?([^"\'>]+)', html, re.I)
        if not m:
            break
        page = urllib.parse.urljoin(page, m.group(1).strip().replace('&amp;', '&'))
        body, charset = fetch(page)
        html = body.decode(charset, errors='replace')
    images, seen = [], {}

    def get(url):
        """The image at absolute `url` as the snapshot names it, fetched once; None if it
        could not be fetched or isn't a PNG, GIF, JPEG or SVG."""
        if url not in seen:
            seen[url] = None
            try:
                data, _ = fetch(url)
                ext = image_type(data)
                if ext:
                    seen[url] = f'img{len(images)}{ext}'
                    images.append((seen[url], data))
            except Exception:
                pass
        return seen[url]

    backgrounds = []

    def css_urls(css, base):
        """`css` with its url() images fetched (up to MAX_BACKGROUNDS of them) and named as the
        snapshot has them, the others made absolute, so that neither browser loads them."""
        def one(m):
            u = m.group(2).strip()
            if u.startswith('data:'):
                return m.group(0)
            url = urllib.parse.urljoin(base, u.replace('&amp;', '&'))
            if url not in seen and len(backgrounds) >= MAX_BACKGROUNDS:
                return f'url("{url}")'
            if url not in seen:
                backgrounds.append(url)
            name = get(url)
            return f'url("{name or url}")'
        return re.sub(r"url\(\s*([\"']?)([^\"')]+)\1\s*\)", one, css)

    def sheet(m):
        tag = m.group(0)
        if not re.search(r'rel=["\']?stylesheet', tag, re.I):
            return tag
        href = re.search(r'href=["\']?([^"\' >]+)', tag, re.I)
        if not href:
            return tag
        media = re.search(r'media=["\']([^"\']+)', tag, re.I)
        url = urllib.parse.urljoin(page, href.group(1).replace('&amp;', '&'))
        try:
            css, cs = fetch(url)
        except Exception as e:
            # Dropped, so that neither browser has it.
            print(f'(could not fetch the sheet {href.group(1)}: {e})', file=sys.stderr)
            return ''
        m_attr = f' media="{media.group(1)}"' if media else ''
        return f'<style{m_attr}>{css_urls(css.decode(cs, errors="replace"), url)}</style>'
    html = re.sub(r'<style\b([^>]*)>(.*?)</style\s*>', lambda m: f'<style{m.group(1)}>{css_urls(m.group(2), page)}</style>', html, flags=re.S | re.I)
    html = re.sub(r'<link\b[^>]*>', sheet, html, flags=re.I)
    html = re.sub(r'(\bstyle=")([^"]*)(")', lambda m: m.group(1) + css_urls(m.group(2), page) + m.group(3), html, flags=re.I)

    def image(m):
        src = m.group(2).replace('&amp;', '&')
        return m.group(1) + (get(urllib.parse.urljoin(page, src)) or src) + m.group(3)
    return html, page, images


def prepare(html, keep_scripts, keep_fonts):
    if not keep_scripts:
        html = re.sub(r'<script\b.*?</script\s*>', '', html, flags=re.S | re.I)
        # Chromium parses with scripting on, so <noscript> content is raw text that
        # never renders; we parse with scripting off. Drop it so the trees match.
        html = re.sub(r'<noscript\b.*?</noscript\s*>', '', html, flags=re.S | re.I)
    if not keep_fonts:
        # The pseudo-elements too: `*` doesn't match them, and an icon font's ::before would
        # otherwise fall back to a face that only Chromium has (Liberation Serif, here).
        force = "<style>%s{font-family:'DejaVu Sans' !important}</style>" % ','.join(
            # Ids no page has, for a specificity that beats a page's own `!important` rules.
            '*:not(#_a#_b#_c)' + p for p in ('', '::before', '::after', '::marker'))
        # After the doctype, which must stay first (or the page would be in quirks mode), where
        # nothing of the page's can swallow it (an unclosed <style> above </head> would).
        m = re.match(r'\s*<!doctype[^>]*>', html, re.I)
        at = m.end() if m else 0
        if not html[at:].startswith(force):
            html = html[:at] + force + html[at:]
        # And before </head> too, after the page's own style sheets.
        if html.count(force) < 2 and re.search(r'</head\s*>', html, re.I):
            html = re.sub(r'</head\s*>', force + '</head>', html, count=1, flags=re.I)
    return html


def fmt(b):
    return 'none' if b is None else '%.1f %.1f %.1f×%.1f' % tuple(b)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('page')
    ap.add_argument('--width', type=int, default=1280)
    ap.add_argument('--height', type=int, default=800)
    ap.add_argument('--tolerance', type=float, default=2)
    ap.add_argument('--keep-scripts', action='store_true')
    ap.add_argument('--keep-fonts', action='store_true')
    ap.add_argument('-n', type=int, default=20, help='how many differing elements to list')
    ap.add_argument('--inspect', type=int, default=3, help='how many to inspect')
    ap.add_argument('--png', help='a folder for ours.png, chromium.png and compare.png')
    ap.add_argument('--in-order', action='store_true',
                    help='list the differing elements in document order, not causes first')
    a = ap.parse_args()
    if not os.path.exists(T.BOXDUMP):
        sys.exit('build boxdump first: bazel build -c opt //boxdump')
    html, base, images = load(a.page)
    html = prepare(html, a.keep_scripts, a.keep_fonts)
    W, H = a.width, a.height
    ours = T.ours(html, W, H, images, with_parents=True)
    if ours is None:
        sys.exit('boxdump failed on the page')
    _, rects, parents = ours
    shot = None
    if a.png:
        os.makedirs(a.png, exist_ok=True)
        shot = os.path.abspath(os.path.join(a.png, 'chromium.png'))
    case = ('page', html, W, H, images) + ((shot,) if shot else ())
    theirs = T.chromium([case])[0]['rects']
    if len(theirs) != len(rects):
        print(f'(the element counts differ: ours {len(rects)}, Chromium {len(theirs)}: the trees parse '
              'differently, so the comparison below may pair the wrong elements)')
    bad = []
    for i, ((tag, r), c) in enumerate(zip(rects, theirs)):
        cb = c[1:] if c[1] is not None else None
        if r is None and cb is None:
            continue
        if (r is None) != (cb is None) or any(abs(x - y) > a.tolerance for x, y in zip(r, cb)):
            bad.append(i)
    badset = set(bad)
    # An element that differs though its children all match is where a difference is made (a
    # box placed or sized wrongly); its ancestors often differ only because it does.
    has_bad_child = {parents[i] for i in bad}
    first = [i for i in bad if i not in has_bad_child]
    rest = [i for i in bad if i in has_bad_child]
    if a.in_order:
        first, rest = bad, []
    r = subprocess.run([T.BOXDUMP], input=T.boxdump_input(html, 'labels', ()), capture_output=True, timeout=300)
    labels = r.stdout.decode('utf-8', 'replace').splitlines()

    def path(i):
        chain, k = [], i
        while k >= 0 and len(chain) < 64:
            chain.append(labels[k] if k < len(labels) else rects[k][0])
            k = parents[k]
        return ' > '.join(reversed(chain))

    total = sum(1 for (tag, r), c in zip(rects, theirs) if r is not None or c[1] is not None)
    print(f'{a.page} at {W}×{H}: {len(bad)} of {total} laid-out elements differ by more than {a.tolerance}px')
    if not bad:
        print('the layouts match')
    shown = 0
    for title, group in (('likely causes (their children all match)', first),
                         ('around those (a child differs too)', rest)):
        if not group or shown >= a.n:
            continue
        print(f'\n{title}:')
        for i in group:
            if shown >= a.n:
                break
            shown += 1
            c = theirs[i]
            print(f'  #{i} {path(i)}')
            print(f'      ours     {fmt(rects[i][1])}')
            print(f'      Chromium {fmt(c[1:] if c[1] is not None else None)}')
    for i in first[:a.inspect]:
        r = subprocess.run([T.BOXDUMP], input=T.boxdump_input(html, f'inspect {W} {H} {i}', images),
                           capture_output=True, timeout=300)
        print(f'\ninspector, #{i}:')
        for line in r.stdout.decode('utf-8', 'replace').splitlines():
            print('  ' + line)
    if a.png:
        r = subprocess.run([T.BOXDUMP], input=T.boxdump_input(html, f'paint {W} {H} 0', images),
                           capture_output=True, timeout=300)
        ppm = os.path.join(a.png, 'ours.ppm')
        open(ppm, 'wb').write(r.stdout)
        try:
            from PIL import Image
            ours_im = Image.open(ppm).convert('RGB')
            ours_im.save(os.path.join(a.png, 'ours.png'))
            os.unlink(ppm)
            them = Image.open(shot).convert('RGB')
            both = Image.new('RGB', (ours_im.width + them.width + 8, max(ours_im.height, them.height)), (255, 0, 255))
            both.paste(ours_im, (0, 0))
            both.paste(them, (ours_im.width + 8, 0))
            both.save(os.path.join(a.png, 'compare.png'))
            print(f'\nsaved {a.png}/ours.png, chromium.png and compare.png (ours on the left)')
        except ImportError:
            print(f'\nsaved {ppm} and {shot} (Pillow is not installed, so no PNG of ours)')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
