#!/usr/bin/env python3
"""A page whose pictures come after it was laid out: is it laid out again only if it has to be, and
is what it shows then what a layout from scratch shows?

    python3 tests/run_gui_kept_tests.py [-k NAME] [--sites N|all] [--bin DIR]

Each page is opened in the `gui` binary, over VNC at 1280 x 836, by typing its address, and served
by a server here that sends what is under /late/ only after the page has been laid out (`LATE`
seconds), in a network namespace with no way out (tools/top100_actions.py). Then

- the layouts it took are counted (HOGNOSE_TRACE_LAYOUT): the gui says when it lays a page out, and
  when it draws one again on the layout it has. Seconds depend on the machine; these don't;
- its frames at the top, three pages down and at the end must be, pixel for pixel, those after it
  was zoomed in and back, which lays it out twice from scratch with every picture there.

The made pages have one of each thing that can come late; each says how many layouts it may take.
--sites opens the first N snapshots of the top 100 too (tools/top100.py takes them), or `all`: those
have no count, only the frames. `--bin` is the folder with gui/gui.
"""
import argparse, json, os, shutil, struct, sys, tempfile, time, urllib.parse, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import rfb
import snapshot
import top100
import top100_actions as act
from top100_actions import BAR, H, W

LATE = 1.0
CONTROL, ENTER = 0xffe3, 0xff0d


def png(w, h, rgb):
    """A w x h PNG of one colour, its lower half darker."""
    raw = b''.join(b'\0' + bytes(c // (1 if y < h // 2 else 2) for c in rgb) * w for y in range(h))
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')


def svg(attributes):
    return f"<svg xmlns='http://www.w3.org/2000/svg' {attributes}><rect width='100%' height='100%' fill='#0a0'/></svg>".encode()


FILES = {
    '/late/green.png': (png(60, 40, (0, 170, 0)), 'image/png'),
    '/late/blue.png': (png(90, 30, (0, 0, 255)), 'image/png'),
    '/late/big.png': (png(180, 60, (0, 0, 255)), 'image/png'),
    '/late/sized.svg': (svg("width='50' height='70'"), 'image/svg+xml'),
    '/late/shape.svg': (svg("viewBox='0 0 20 10'"), 'image/svg+xml'),
    '/late/loose.svg': (svg("width='40'"), 'image/svg+xml'),
    '/late/frame.html': (b"<body style='margin:0; background:#0a0'><p>in the frame", 'text/html'),
    # These don't wait: a layout has asked for them, or the page before.
    '/soon/green.png': (png(60, 40, (0, 170, 0)), 'image/png'),
    '/soon/blue.png': (png(90, 30, (0, 0, 255)), 'image/png'),
    '/soon/shape.svg': (svg("viewBox='0 0 20 10'"), 'image/svg+xml'),
}
# An image that fails, late: it holds the load up as real ones do, so that the page is laid out first.
GONE = "<img src=/late/none.png width=30 height=20 alt='not there'>"
BEHIND = '<style>.b { width: 200px; height: 100px; border: 3px solid red; background: url(/soon/green.png) }</style><div class=b>text</div>'
SCRIPT = '<script>document.body.appendChild(document.createElement("p")).textContent = "from a script"</script>'
TALL = '<p>after</p>' + '<p>Some words of a long page.</p>' * 60

# Each page, and the most layouts it may take.
PAGES = {
    # What a layout doesn't read: the one made before it came is kept.
    'background': (BEHIND + GONE, 1),
    'background_sizes': ('<style>div { width: 150px; height: 90px; margin: 5px; background: url(/soon/shape.svg) no-repeat } .c { background-size: cover } .d { background-size: 50% auto; background-position: right bottom }</style><div></div><div class=c></div><div class=d></div>' + GONE, 1),
    'background_unasked': (BEHIND, 1),
    'mask': ('<style>.m { width: 120px; height: 90px; background: #a0a; mask: url(/soon/green.png) no-repeat }</style><div class=m></div>' + GONE, 1),
    'before': ('<style>p::before { content: url(/soon/blue.png) "x" }</style><p>text</p>' + GONE, 1),
    'failed': (GONE + '<img src=/late/no.png alt="some longer text in its place"><img src=/late/no.gif>', 1),
    'failed_background': ('<style>.b { height: 50px; background: #eee url(/soon/none.png) }</style><div class=b></div>' + GONE, 1),
    'frame': ('<iframe src=/late/frame.html width=300 height=120></iframe>' + BEHIND, 1),
    'container': ('<style>.c { container-type: inline-size; width: 50% } @container (min-width: 300px) { p { color: #00f; font-size: 2em } }</style><div class=c><p>in a container</p></div>' + BEHIND + GONE, 1),
    'image_and_failed': (BEHIND + '<img src=/late/none.png>' + GONE, 1),
    # What it reads: it is laid out again, once for the load's pictures and once for its styles'.
    'image': ('<img src=/late/green.png>', 2),
    'image_sized': ('<img src=/late/green.png width=300 height=80 alt=words>' + BEHIND, 2),
    'image_ratio': ('<img src=/late/blue.png style="width: 50%; height: auto">' + GONE, 2),
    'image_fit': ('<img src=/late/blue.png width=120 height=120 style="object-fit: contain; object-position: left">', 2),
    'image_density': ('<img srcset="/late/big.png 2x, /late/none.png 4x">', 2),
    'image_svg': ('<img src=/late/sized.svg><img src=/late/shape.svg><img src=/late/loose.svg>', 2),
    'image_in_flex': ('<div style="display: flex"><img src=/late/green.png><p>beside it</p><img src=/late/none.png></div>', 2),
    'poster': ('<video poster=/late/blue.png controls></video>', 2),
    'svg_image': ('<svg width=200 height=100><image href=/late/green.png width=200 height=100 /></svg>', 2),
    'marker': ('<style>li { list-style-image: url(/soon/blue.png) }</style><ul><li>one<li>two</ul>' + GONE, 2),
    'marker_in_container': ('<style>.c { container-type: inline-size; width: 50% } @container (min-width: 300px) { li { color: #00f } } li { list-style-image: url(/soon/blue.png) }</style><div class=c><ul><li>one<li>two</ul></div>' + GONE, 2),
    'marker_svg': ('<style>li { list-style: inside url(/soon/shape.svg) }</style><ul><li>one<li>two</ul>' + GONE, 2),
    'content': ('<style>.c { content: url(/soon/blue.png) }</style><div><span class=c>gone</span> beside it</div>' + GONE, 2),
    'content_image': ('<style>img { content: url(/soon/blue.png) }</style><p><img src=/late/green.png alt=words> beside it</p>', 3),
    'content_failed': ('<style>.c { content: url(/soon/none.png) }</style><p><span class=c>gone</span><img class=c src=/late/green.png alt=words> beside it</p>', 2),
    # One more for the page as parsed, if that shows while its scripts run.
    'scripted': (BEHIND + GONE + SCRIPT, 2),
    'scripted_image': (BEHIND + '<img src=/late/green.png>' + SCRIPT, 3),
    'canvas': (BEHIND + GONE + '<canvas id=c width=150 height=80></canvas><script>const x = document.getElementById("c").getContext("2d"); x.fillStyle = "#00f"; x.fillRect(0, 0, 100, 60)</script>', 2),
}


class Site(act.Web):
    """The server: the made pages and their files, those under /late/ late."""
    HEADERS = ''

    def answer(self, method, url, body):
        path = urllib.parse.urlsplit(url).path
        if path.startswith('/late/'):
            time.sleep(LATE)
        if path in FILES:
            return '200 OK', FILES[path][1], FILES[path][0]
        name = path.strip('/')
        if name in PAGES:
            return '200 OK', 'text/html', ('<!DOCTYPE html><style>body { margin: 8px; font-family: "DejaVu Sans" }</style>' + PAGES[name][0] + TALL).encode()
        if name in OTHERS:
            return '200 OK', 'text/html', OTHERS[name].encode()
        return '404 Not Found', 'text/plain', b''


class Window(act.Window):
    def said(self, what):
        """How often the gui has said `what`. (Its output and this file share their place in it.)"""
        size = os.fstat(self.err.fileno()).st_size
        return os.pread(self.err.fileno(), size, 0).count(what)

    def command(self, key):
        self.c.key(CONTROL, True)
        self.c.tap(ord(key))
        self.c.key(CONTROL, False)

    def type(self, url):
        self.command('l')
        for ch in url.encode():
            self.c.tap(ch)
        self.c.tap(ENTER)

    def go(self, url):
        """Opens `url`, and waits until it is loaded."""
        self.look()
        before = self.c.fb[BAR:].copy()
        self.type(url)
        until = time.time() + 60
        while not self.loading() and (self.c.fb[BAR:] == before).all() and time.time() < until:
            self.look()
            time.sleep(0.01)
        self.calm()

    def calm(self):
        """Waits until the page is loaded and has been still for a while."""
        for _ in range(2):
            self.settle(120)
            time.sleep(0.3)

    def frames(self):
        out = [self.page()]
        for key in (act.PAGE_DOWN,) * 3 + (act.END,):
            self.key(key)
            out.append(self.page())
        self.key(act.HOME)
        return out

    def relay(self, keys):
        """Has the page laid out from scratch, by zooming away and back with Ctrl and `keys`."""
        laid = self.said(b'gui: laid out')
        for k in keys:
            self.command(k)
            self.calm()
        assert self.said(b'gui: laid out') >= laid + 2, 'zooming did not lay the page out'


def differ(a, b):
    """Where the frames of `a` and `b` differ, in words; None if they don't."""
    for k, (x, y) in enumerate(zip(a, b)):
        off = (x != y)
        if off.any():
            rows = off.any(axis=1).nonzero()[0]
            return f'{int(off.sum())} pixels of frame {k} differ from a layout from scratch, in rows {rows[0]} to {rows[-1]}'
    return None


def same(w, keys='=0'):
    """The page shows what it does when laid out from scratch."""
    shown = w.frames()
    w.relay(keys)
    why = differ(shown, w.frames())
    assert why is None, why


def made(w, name):
    laid, kept = w.said(b'gui: laid out'), w.said(b'gui: kept its layout')
    w.go(f'https://kept.test/{name}')
    laid, kept = w.said(b'gui: laid out') - laid, w.said(b'gui: kept its layout') - kept
    same(w)
    assert 0 < laid <= PAGES[name][1], f'{laid} layouts, where {PAGES[name][1]} will do (and {kept} kept)'
    return f'{laid} laid out, {kept} kept'


# ---- What the user or the page does as it loads ----

OTHERS = {
    'fading': '<!DOCTYPE html><style>body { margin: 0 } a { display: block; height: 100px; background: #f00; transition: background-color 3s linear } a:hover { background: #00f }</style><a>over</a>' + BEHIND + GONE,
    'hovering': '<!DOCTYPE html><style>body { margin: 0 } a { display: block; height: 60px; background: #f00 } a:hover { height: 120px; background: #00f }</style><a>over</a>' + BEHIND + GONE,
    'typing': '<!DOCTYPE html><style>body { margin: 0 } input { width: 300px; height: 40px; font-size: 24px }</style><input>' + BEHIND + GONE,
    'growing': '<!DOCTYPE html><div id=a></div>' + BEHIND + GONE + '<script>setTimeout(() => { document.getElementById("a").innerHTML = "<div style=\'height: 70px; background: #a0a\'></div>" }, 300)</script>',
    'sheet': '<!DOCTYPE html>' + BEHIND + GONE + '<script>setTimeout(() => { const s = document.createElement("style"); s.textContent = ".b { height: 250px }"; document.head.appendChild(s) }, 300)</script>',
}


def case_fading(w):
    """On a page whose layout was kept, the first thing pointed at fades: its transition has the
    page as it was laid out to start from."""
    w.go('https://kept.test/fading')
    assert w.said(b'gui: kept its layout') > 0, 'the layout was not kept'
    start = time.time()
    w.c.pointer(600, BAR + 50, 0)
    seen = set()
    while time.time() < start + 5:
        w.look()
        seen.add(int(w.c.fb[BAR + 50, 1000]) & 0xffffff)
        time.sleep(0.05)
    between = [p for p in seen if 0x20 < p >> 16 < 0xe0 and 0x20 < p & 0xff < 0xe0]
    assert len(between) >= 3, f'it did not fade: {sorted(hex(p) for p in seen)}'
    assert 0x0000ff in seen, 'it did not get there'


def during(w, name, act_on, keys='=0'):
    """Opens page `name` and does `act_on` once it shows, before its pictures are in."""
    w.type(f'https://kept.test/{name}')
    time.sleep(LATE / 2)
    act_on()
    w.calm()
    same(w, keys)


def case_typing(w):
    """What is typed as the pictures load is there when they are in."""
    def type_it():
        w.c.click(100, BAR + 20)
        for ch in b'mmmm':
            w.c.tap(ch)
    during(w, 'typing', type_it)
    dark = int(((w.c.fb[BAR + 4:BAR + 36, 4:200] & 0xff) < 0x60).sum())
    assert dark > 100, f'the typed text is gone ({dark} dark pixels)'


def case_marker_room(w):
    """Items in a container are as tall as the images that mark them: the layout that found the
    container's size was made without those, and isn't the page's."""
    w.go('https://kept.test/marker_in_container')
    page = w.c.fb[BAR:]
    rows = int((((page == 0x0000ff) | (page == 0x00007f)).any(axis=1)).sum())
    assert rows == 60, f'two markers 30 pixels tall take {rows} rows'


def case_zooming_in(w):
    """Zoomed as the pictures load, the page is laid out for that."""
    during(w, 'background', lambda: w.command('='), '0=')


def case_zooming_out(w):
    during(w, 'image_ratio', lambda: w.command('-'), '0-')


def case_hovering(w):
    """What the pointer is over as the pictures load is styled so when they are in."""
    during(w, 'hovering', lambda: w.c.pointer(600, BAR + 30, 0))
    page = w.c.fb[BAR:]
    assert page[110, 1000] == 0x0000ff, 'the link is not as tall as when pointed at'


def case_resizing(w):
    """A window that changes its size as the pictures load shows the page laid out for it."""
    w.c.set_encodings([rfb.RAW, rfb.EXTENDED_DESKTOP_SIZE])
    during(w, 'image_ratio', lambda: w.c.set_desktop_size(1000, 700))
    assert w.c.fb.shape == (700, 1000), f'the window is {w.c.fb.shape}'
    # Half the page's width, and a third of that tall.
    page = w.c.fb[BAR:]
    wide = int(((page == 0x0000ff) | (page == 0x00007f)).any(axis=0).sum())
    assert 470 <= wide <= 492, f'the image is {wide} pixels wide'


def case_tab_behind(w):
    """A page whose pictures come while another tab is shown has them when it is shown again."""
    def leave():
        w.command('t')
        time.sleep(2 * LATE)
        w.look()
        assert not (w.c.fb == 0x0000ff).any(), 'the page is still shown'
        w.command('w')
    during(w, 'image_ratio', leave)
    assert (w.c.fb == 0x0000ff).any(), 'the image is not there'


def case_growing(w):
    """What a script does as soon as the load is over shows."""
    w.go('https://kept.test/growing')
    time.sleep(0.5)
    same(w)
    assert (w.c.fb == 0xaa00aa).any(), "the script's block is not there"


def case_sheet(w):
    """So does a style sheet a script adds."""
    w.go('https://kept.test/sheet')
    time.sleep(0.5)
    same(w)
    red = (w.c.fb[BAR:, 9] == 0xff0000).sum()
    assert red > 240, f'the box is {red} pixels high'


# ---- Running them ----

def main():
    act.alone(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument('-k')
    ap.add_argument('--sites', default='0')
    ap.add_argument('--bin', default=os.path.join(ROOT, 'bazel-bin'))
    a = ap.parse_args()
    snapshot.make(os.path.join(ROOT, 'jsdom/engine/engine.wasm'))
    os.environ['HOGNOSE_TRACE_LAYOUT'] = '1'
    gui = os.path.realpath(os.path.join(a.bin, 'gui/gui'))
    folder = tempfile.mkdtemp()
    certificates = act.Certificates(folder)
    runs = [(n, lambda w, n=n: made(w, n), None) for n in PAGES]
    runs += [(n[5:], f, None) for n, f in sorted(globals().items()) if n.startswith('case_')]
    if a.sites != '0':
        names = [s['domain'] for s in json.load(open(top100.LIST)) if os.path.exists(os.path.join(top100.CACHE, s['domain'], 'page.html'))]
        for d in names if a.sites == 'all' else names[:int(a.sites)]:
            runs.append((d, None, d))
    runs = [r for r in runs if not a.k or a.k in r[0]]
    passed = 0
    try:
        for name, f, domain in runs:
            web = w = None
            start = time.time()
            try:
                if domain:
                    (html, images), _ = top100.snapshot(domain, False)
                    web = act.Web(domain, html, images, certificates)
                else:
                    web = Site('kept.test', '', [], certificates)
                w = Window(gui, web, None, certificates.roots)
                if domain:
                    w.go(f'https://{domain}/')
                    said = f"{w.said(b'gui: laid out')} laid out, {w.said(b'gui: kept its layout')} kept"
                    same(w)
                else:
                    said = f(w)
                passed += 1
                print(f'pass  {name}  {said or ""} ({time.time() - start:.1f} s)', flush=True)
            except Exception as e:
                print(f'FAIL  {name}: {type(e).__name__}: {e}', flush=True)
            finally:
                if w:
                    w.close()
                if web:
                    web.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print(f'{passed}/{len(runs)} pages with late pictures passed')
    sys.exit(0 if passed == len(runs) else 1)


if __name__ == '__main__':
    main()
