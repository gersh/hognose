#!/usr/bin/env python3
"""Real sites: does hognose show them as Chromium does?

    python3 tests/run_site_tests.py [--refresh] [--gui] [--show DIR] [-k NAME] [--update]

The sites are in tests/sites.json, each with the scores it must keep. Each run compares a
snapshot of every site, so that a site changing doesn't change the result: the first run (or
--refresh) fetches the page, puts its linked style sheets inline and fetches its images, and
keeps all of it in tests/sites/cache/ (not in git: the pages are the sites', not ours). The
snapshot is laid out as tools/pagecheck.py does it, scripts out and every font DejaVu Sans, by
`boxdump` and by Chromium (Playwright's), at the site's size. Two scores:

- boxes: the share of laid-out elements whose border box is within 2 pixels of Chromium's;
- tiles: the share of the first screen's 8×8-pixel tiles whose mean colour is within 24 (of
  255, in each channel) of Chromium's. A tile is the size of a few letters, so text drawn by
  two rasterizers matches, while a box in the wrong place, a missing image or a wrong colour
  doesn't.

With --gui each site is also opened live in `gui` (scripts and all, through the https helper)
and its first screen is read over VNC: it must load (not the error page) and is scored in tiles
against Chromium's live screenshot, with the page's own fonts, so the number is lower.

A site fails when a score falls below its baseline in sites.json; --update writes the scores
of this run as the new baselines (after a fix makes them better). --show saves each site's
renderings side by side (ours on the left).
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import run_box_tests as T
import pagecheck

SITES = os.path.join(ROOT, 'tests/sites.json')
CACHE = os.path.join(ROOT, 'tests/sites/cache')
TILE, TOLERANCE = 8, 24


def snapshot(site, refresh):
    """The site's prepared HTML and images, from the cache or fetched."""
    folder = os.path.join(CACHE, site['name'])
    page = os.path.join(folder, 'page.html')
    if refresh or not os.path.exists(page):
        html, _, images = pagecheck.load(site['url'])
        if os.path.isdir(folder):
            shutil.rmtree(folder)
        os.makedirs(folder)
        open(page, 'w', encoding='utf-8').write(html)
        json.dump([src for src, _ in images], open(os.path.join(folder, 'images.json'), 'w'))
        for k, (src, data) in enumerate(images):
            open(os.path.join(folder, f'image{k}'), 'wb').write(data)
    # The cache holds the page as served; preparing it here means a change to
    # prepare() applies without fetching the sites again.
    html = pagecheck.prepare(open(page, encoding='utf-8').read(), False, False)
    srcs = json.load(open(os.path.join(folder, 'images.json')))
    images = [(src, open(os.path.join(folder, f'image{k}'), 'rb').read()) for k, src in enumerate(srcs)]
    return html, images


def tiles(a, b):
    """The share of 8×8 tiles whose mean colours are within the tolerance, over the smaller of
    the two images (both RGB)."""
    from PIL import Image
    w, h = min(a.width, b.width) // TILE, min(a.height, b.height) // TILE
    if w == 0 or h == 0:
        return 0.0
    sa = a.crop((0, 0, w * TILE, h * TILE)).resize((w, h), Image.BOX)
    sb = b.crop((0, 0, w * TILE, h * TILE)).resize((w, h), Image.BOX)
    pa, pb = sa.load(), sb.load()
    good = 0
    for y in range(h):
        for x in range(w):
            if all(abs(p - q) <= TOLERANCE for p, q in zip(pa[x, y], pb[x, y])):
                good += 1
    return good / (w * h)


def side_by_side(a, b, path):
    from PIL import Image
    both = Image.new('RGB', (a.width + b.width + 8, max(a.height, b.height)), (255, 0, 255))
    both.paste(a, (0, 0))
    both.paste(b, (a.width + 8, 0))
    both.save(path)


def still_scores(site, html, images, show):
    """(boxes, tiles) for a snapshot."""
    from PIL import Image
    W, H = site['width'], site['height']
    ours = T.ours(html, W, H, images, with_parents=True)
    if ours is None:
        return 0.0, 0.0
    _, rects, _ = ours
    tmp = tempfile.mkdtemp()
    try:
        shot = os.path.join(tmp, 'chromium.png')
        theirs = T.chromium([('page', html, W, H, images, shot)])[0]['rects']
        laid = good = 0
        for (tag, r), c in zip(rects, theirs):
            cb = c[1:] if c[1] is not None else None
            if r is None and cb is None:
                continue
            laid += 1
            if (r is None) == (cb is None) and (r is None or all(abs(x - y) <= 2 for x, y in zip(r, cb))):
                good += 1
        if len(rects) != len(theirs):
            print(f"  ({site['name']}: the trees differ, {len(rects)} elements to Chromium's {len(theirs)})")
        boxes = good / laid if laid and len(rects) == len(theirs) else 0.0
        r = subprocess.run([T.BOXDUMP], input=T.boxdump_input(html, f'paint {W} {H} 0', images),
                           capture_output=True, timeout=600)
        ppm = os.path.join(tmp, 'ours.ppm')
        open(ppm, 'wb').write(r.stdout)
        a = Image.open(ppm).convert('RGB')
        b = Image.open(shot).convert('RGB')
        if show:
            side_by_side(a, b, os.path.join(show, f"{site['name']}.png"))
        return boxes, tiles(a, b)
    finally:
        shutil.rmtree(tmp)


def chromium_live(url, W, H, path):
    script = """
const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: %d, height: %d } });
  await p.goto(process.argv[2], { waitUntil: 'load', timeout: 60000 });
  await p.waitForTimeout(1000);
  await p.screenshot({ path: process.argv[3] });
  await b.close();
})();
""" % (W, H)
    with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, dir=ROOT) as f:
        f.write(script)
        name = f.name
    try:
        subprocess.run(['node', name, url, path], capture_output=True, timeout=180, check=True)
    finally:
        os.unlink(name)


def gui_score(site, show):
    """(loaded, tiles) for the site opened live in gui, against Chromium live."""
    import rfb
    from PIL import Image
    from run_gui_tests import free_port
    W, H, BAR = site['width'], site['height'], 36
    helper = tempfile.mkdtemp()
    hp = subprocess.Popen(['sh', os.path.join(ROOT, 'tools/https-helper.sh'), helper],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    port = free_port()
    env = dict(os.environ, HOGNOSE_HELPER=helper)
    time.sleep(0.5)
    g = subprocess.Popen([os.path.join(ROOT, 'bazel-bin/gui/gui'), '--listen', f'127.0.0.1:{port}',
                          '--size', f'{W}x{H + BAR}', '--engine', os.path.join(ROOT, 'jsdom/engine/engine.wasm'),
                          site['url']], cwd=ROOT, stderr=subprocess.PIPE, env=env)
    try:
        for _ in range(600):
            line = g.stderr.readline()
            if b'listening' in line or not line:
                break
        c = rfb.socket_client('127.0.0.1', port, timeout=120)
        c.handshake()
        c.set_encodings([0])
        c.request(False)
        c.message()
        im = Image.new('RGB', (c.width, c.height))
        im.putdata([((q >> 16) & 255, (q >> 8) & 255, q & 255) for q in (rfb.to_rgb(c.fmt, v) for v in c.fb)])
        page = im.crop((0, BAR, W, BAR + H))
        tmp = tempfile.mkdtemp()
        shot = os.path.join(tmp, 'live.png')
        chromium_live(site['url'], W, H, shot)
        them = Image.open(shot).convert('RGB')
        shutil.rmtree(tmp)
        if show:
            side_by_side(page, them, os.path.join(show, f"{site['name']}-gui.png"))
        # The error page says so in its heading; the GUI's text isn't readable here, so look
        # for its look instead: a white page with a gray paragraph and nothing else.
        loaded = tiles(page, Image.new('RGB', page.size, (255, 255, 255))) < 0.995
        return loaded, tiles(page, them)
    finally:
        g.kill()
        g.wait()
        hp.kill()
        shutil.rmtree(helper, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--refresh', action='store_true')
    ap.add_argument('--gui', action='store_true')
    ap.add_argument('--update', action='store_true')
    ap.add_argument('--show')
    ap.add_argument('-k')
    a = ap.parse_args()
    if a.show:
        os.makedirs(a.show, exist_ok=True)
    sites = json.load(open(SITES))
    failed = 0
    for site in sites:
        if a.k and a.k not in site['name']:
            continue
        try:
            html, images = snapshot(site, a.refresh)
        except Exception as e:
            print(f"FAIL  {site['name']}: could not fetch it: {e}")
            failed += 1
            continue
        boxes, tl = still_scores(site, html, images, a.show)
        scores = {'boxes': boxes, 'tiles': tl}
        line = f"{site['name']:12} boxes {boxes * 100:5.1f}%  tiles {tl * 100:5.1f}%"
        if a.gui:
            try:
                loaded, g = gui_score(site, a.show)
            except Exception as e:
                loaded, g = False, 0.0
                line += f'  (gui: {type(e).__name__}: {e})'
            scores['gui'] = g
            line += f"  gui {'loaded' if loaded else 'NOT LOADED'} tiles {g * 100:5.1f}%"
            if not loaded:
                failed += 1
        base = site.get('baseline', {})
        worse = [k for k, v in scores.items() if k in base and v < base[k] - 0.002]
        if worse:
            failed += 1
            line += '  FAIL: below ' + ', '.join(f'{k} {base[k] * 100:.1f}%' for k in worse)
        print(line)
        if a.update:
            site.setdefault('baseline', {}).update({k: round(v, 3) for k, v in scores.items()})
    if a.update:
        json.dump(sites, open(SITES, 'w'), indent=2)
        open(SITES, 'a').write('\n')
    print(f'{"all sites kept their scores" if not failed else f"{failed} failed"}')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
