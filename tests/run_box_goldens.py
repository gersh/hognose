#!/usr/bin/env python3
"""Screenshot goldens for the boxes layout and painter.

Each tests/boxes/*.html page is painted by boxdump at 800x600 and compared, pixel for pixel,
with tests/boxes/golden/NAME.png. A difference fails the test; `--update` writes the goldens
afresh (look at them before committing).

`--chromium` also takes a screenshot of each page in Chromium and prints how many pixels
match it within a tolerance (anti-aliasing and hinting differ, so this is a score, not a
test), and with `--diff DIR` writes ours | Chromium's | the difference side by side.
"""
import argparse, glob, io, json, os, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_box_tests as t
from PIL import Image, ImageChops

W, H = 800, 600
GOLDEN = os.path.join(t.ROOT, 'tests/boxes/golden')


def paint(html, images):
    r = subprocess.run([t.BOXDUMP], input=t.boxdump_input(html, 'paint %d %d 0' % (W, H), images),
                       capture_output=True, timeout=120)
    if r.returncode != 0:
        return None
    return Image.open(io.BytesIO(r.stdout)).convert('RGB')


SHOT_JS = r"""
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const cases = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: %d, height: %d } });
  let current = null;
  await page.route('http://boxes.test/**', route => {
    const path = decodeURIComponent(route.request().url().replace(/^http:\/\/[^/]*\/\d*\/?/, ''));
    if (path === 'page.html') return route.fulfill({ contentType: 'text/html', body: current.html });
    const data = current.images[path];
    if (data === undefined) return route.fulfill({ status: 404, body: '' });
    // SVG is drawn only when served as SVG.
    const svg = /\.svg$/i.test(path) ? { contentType: 'image/svg+xml' } : {};
    return route.fulfill({ ...svg, body: Buffer.from(data, 'base64') });
  });
  for (const [k, c] of cases.entries()) {
    current = c;
    await page.goto(`http://boxes.test/${k}/page.html`, { waitUntil: 'load' });
    // Animations as tests/boxes_chromium.js settles them: those that end at their end, endless
    // ones at their start.
    await page.evaluate(() => {
      for (const a of document.getAnimations()) {
        try { a.finish(); } catch (e) { a.pause(); a.currentTime = 0; }
      }
    });
    await page.screenshot({ path: c.out });
  }
  await browser.close();
})();
""" % (W, H)


def chromium_shots(pages, folder):
    import base64
    cases = [{'html': html, 'out': os.path.join(folder, name + '.png'),
              'images': {s: base64.b64encode(d).decode() for s, d in images}} for name, html, images in pages]
    js = os.path.join(folder, 'shot.js')
    with open(js, 'w') as f:
        f.write(SHOT_JS)
    data = os.path.join(folder, 'cases.json')
    with open(data, 'w') as f:
        json.dump(cases, f)
    env = dict(os.environ, NODE_PATH=os.environ.get('NODE_PATH', ''))
    subprocess.run(['node', js, data], check=True, timeout=600, cwd=t.ROOT, env=env)
    return {name: Image.open(os.path.join(folder, name + '.png')).convert('RGB') for name, _, _ in pages}


def similarity(a, b, tolerance=48):
    diff = ImageChops.difference(a, b).convert('L').point(lambda v: 255 if v > tolerance else 0)
    bad = diff.histogram()[255]
    return 1 - bad / (a.width * a.height), diff


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('files', nargs='*')
    ap.add_argument('--update', action='store_true')
    ap.add_argument('--chromium', action='store_true')
    ap.add_argument('--diff', metavar='DIR')
    a = ap.parse_args()
    files = a.files or sorted(glob.glob(os.path.join(t.ROOT, 'tests/boxes/*.html')))
    os.makedirs(GOLDEN, exist_ok=True)
    pages, failed = [], 0
    for f in files:
        name = os.path.splitext(os.path.basename(f))[0]
        html = open(f).read()
        images = t.page_images(html, os.path.dirname(os.path.abspath(f)))
        pages.append((name, html, images))
        ours = paint(html, images)
        if ours is None:
            print('%s: boxdump failed' % name)
            failed += 1
            continue
        golden = os.path.join(GOLDEN, name + '.png')
        if a.update:
            ours.save(golden)
            print('%s: written' % name)
        elif not os.path.exists(golden):
            print('%s: no golden (run with --update)' % name)
            failed += 1
        else:
            g = Image.open(golden).convert('RGB')
            box = ImageChops.difference(ours, g).getbbox() if g.size == ours.size else (0, 0) + ours.size
            if box:
                print('%s: differs from its golden in %s' % (name, box))
                failed += 1
    if not a.update:
        print('goldens: %d of %d match' % (len(pages) - failed, len(pages)))
    if a.chromium:
        with tempfile.TemporaryDirectory() as tmp:
            shots = chromium_shots(pages, tmp)
            scores = []
            for name, html, images in pages:
                ours = paint(html, images)
                if ours is None:
                    continue
                score, diff = similarity(ours, shots[name])
                scores.append(score)
                print('%-14s %.1f%% of pixels match Chromium' % (name, 100 * score))
                if a.diff:
                    os.makedirs(a.diff, exist_ok=True)
                    side = Image.new('RGB', (3 * W, H), 'white')
                    side.paste(ours, (0, 0))
                    side.paste(shots[name], (W, 0))
                    side.paste(diff.convert('RGB'), (2 * W, 0))
                    side.save(os.path.join(a.diff, name + '.png'))
            if scores:
                print('mean: %.1f%% of pixels match Chromium' % (100 * sum(scores) / len(scores)))
    sys.exit(1 if failed and not a.update else 0)


if __name__ == '__main__':
    main()
