#!/usr/bin/env python3
"""How far a page scrolls (CSS Overflow 3 §2.2 and §3.3): the page's height as `boxdump` lays it
out against Chromium's `scrollHeight`, at 800x600, and whether the user can scroll it.

    tests/run_scroll_tests.py [--random N] [--seed S] [--show]

The cases are every combination in `cases` below: boxes that clip on one axis or both, inside one
another, positioned, out to the left or above, transformed, empty; lines that run out of their
box; and `overflow` on the root and the body. Then N random trees of such boxes. It needs
boxdump built and Playwright's Chromium.
"""
import argparse, itertools, json, os, random, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_box_tests as t

W, H = 800, 600
HEAD = "<!DOCTYPE html><style>body{margin:0;font:16px/20px 'DejaVu Sans'}</style>"

CHROMIUM = r"""
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const cases = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: %d, height: %d } });
  await page.mouse.move(400, 300);
  const out = [];
  for (const [html, keys] of cases) {
    // (The End key's scroll of the page before may still be running.)
    if (keys) await page.goto('about:blank');
    await page.setContent(html);
    const height = await page.evaluate(() => document.scrollingElement.scrollHeight);
    // Whether the page itself scrolls for its reader: asked of its End key, where it could.
    let locked = null;
    if (keys && height > %d) {
      await page.keyboard.press('End');
      for (let k = 0; k < 12 && locked !== false; k++) {
        locked = await page.evaluate(() => new Promise(done => requestAnimationFrame(() => done(document.scrollingElement.scrollTop === 0))));
      }
    }
    out.push([height, locked]);
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})();
""" % (W, H, H)


def chromium(pages):
    with tempfile.TemporaryDirectory() as d:
        js, data = os.path.join(d, 'scroll.js'), os.path.join(d, 'cases.json')
        open(js, 'w').write(CHROMIUM)
        json.dump(pages, open(data, 'w'))
        r = subprocess.run(['node', js, data], capture_output=True, timeout=1800, check=True)
        return json.loads(r.stdout)


def ours(html):
    r = subprocess.run([t.BOXDUMP], input=t.boxdump_input(html, 'scroll %d %d' % (W, H)), capture_output=True, timeout=60)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    height, locked = r.stdout.split()[:2]
    return int(height), locked == b'locked'


def cases():
    """(name, page) for each case."""
    tall = '<div style="height:3000px;width:50px">x</div>'
    clips = ['visible', 'hidden', 'clip', 'auto', 'scroll', 'hidden auto', 'visible hidden', 'visible clip', 'clip visible']
    for o in clips:
        for h in ['0', '40px', '700px']:
            yield 'one box, overflow %s, height %s' % (o, h), '<div style="overflow:%s;height:%s">%s</div>' % (o, h, tall)
        for p in ['absolute', 'relative', 'fixed', 'static']:
            yield 'overflow %s, position %s' % (o, p), '<div style="position:relative"><div style="position:%s;top:0;height:0;overflow:%s">%s</div></div>' % (p, o, tall)
    # Clips that don't meet, down and across.
    for a, b in itertools.product(['hidden', 'visible', 'visible clip', 'clip visible'], repeat=2):
        yield 'apart down %s / %s' % (a, b), '<div style="height:0;overflow:%s"><div style="height:3000px"></div><div style="overflow:%s;height:50px"><p>text</p></div></div>' % (a, b)
        yield 'apart across %s / %s' % (a, b), '<div style="width:100px;height:900px;overflow:%s"><div style="margin-left:300px;height:1000px;width:80px;overflow:%s"><div style="height:2000px">t</div></div></div>' % (a, b)
        # An absolute box passes the clips between it and its containing block, and so does what is in it.
        for pos in ['absolute', 'fixed']:
            for inner in ['static', 'relative', 'absolute']:
                yield 'past a clip %s / %s, %s in %s' % (a, b, inner, pos), '<div style="overflow:%s;height:30px"><div style="overflow:%s;height:20px"><div style="position:%s;top:800px;width:200px"><a style="position:%s;display:block;height:400px">item</a></div></div></div>' % (a, b, pos, inner)
    # Out of the page to the left, above, and to the right.
    for pos, side, v in itertools.product(['absolute', 'relative', 'fixed'], ['left', 'top', 'right'], ['-20px', '-100px', '-5000px', '900px']):
        yield '%s %s %s' % (pos, side, v), '<div style="position:%s;%s:%s;width:100px;height:1500px">x</div>' % (pos, side, v)
    for m in ['margin-left:-300px', 'margin-top:-300px', 'margin-top:-3000px', 'margin-bottom:-500px', 'margin-bottom:500px', 'margin:900px 0 0 -500px']:
        yield m, '<div style="width:100px;height:1500px;%s">x</div>' % m
    # Boxes with no area.
    for size, pos in itertools.product(['width:0;height:0', 'width:0;height:900px', 'width:90px;height:0'], ['absolute', 'relative', 'static', 'fixed']):
        yield 'empty %s %s' % (size, pos), '<div style="position:%s;top:1200px;%s"></div>' % (pos, size)
        yield 'empty in a clip %s %s' % (size, pos), '<div style="overflow:hidden;height:10px;position:relative"><div style="position:%s;top:1200px;%s"></div></div>' % (pos, size)
        for ov in ['', 'overflow:clip visible', 'overflow:visible clip', 'transform:translateY(900px)']:
            yield 'empty %s %s, %s' % (size, pos, ov), '<p>x</p><div style="position:%s;top:900px;%s;%s"></div>' % (pos, size, ov)
            for w, text in itertools.product(['0', '50px'], ['', 'some words']):
                yield 'empty in a box %s wide, %s %s, %s, %s' % (w, size, pos, ov, text or 'no text'), '<div style="width:%s;height:100px;%s"><div style="position:%s;top:900px;%s">%s</div></div>' % (w, ov, pos, size, text)
    yield 'empty static after a tall one', '<div style="height:0;overflow:visible"><div style="height:1500px"></div><div></div></div>'
    # Transforms.
    for tr in ['translateY(900px)', 'translateY(-900px)', 'translateX(-900px)', 'scale(2)', 'scale(.5)', 'scaleY(3)', 'rotate(90deg)', 'rotate(45deg)', 'rotate(180deg)', 'skewY(45deg)', 'scale(0)', 'matrix(1,0,0,1,0,700)', 'perspective(300px) rotateX(30deg)']:
        for o in ['visible', 'hidden']:
            yield '%s, overflow %s' % (tr, o), '<div style="transform:%s;width:300px;height:400px;overflow:%s"><div style="height:700px;width:100px">x</div></div>' % (tr, o)
            yield '%s in overflow %s' % (tr, o), '<div style="height:100px;overflow:%s"><div style="transform:%s;width:300px;height:400px">x</div></div>' % (o, tr)
            yield '%s in a turned box, overflow %s' % (tr, o), '<div style="transform:rotate(30deg);width:200px;height:200px;overflow:%s"><div style="transform:%s;width:300px;height:400px">x</div></div>' % (o, tr)
    # Lines, inline boxes, floats and atoms out of a short box.
    text = 'one two three four five six seven eight nine ten ' * 40
    for o, inside in itertools.product(['visible', 'hidden'], [text, '<b style="padding:60px">%s</b>' % text, '<span style="display:inline-block;height:1300px;width:9px"></span>', '<span style="float:left;height:1300px;width:9px"></span>',
                                                              '<span style="position:relative;top:900px">moved</span>', '<span style="line-height:1900px">tall</span>', '<font style="font-size:900px">M</font>', 'a<br><br><br>']):
        yield 'lines, overflow %s: %s' % (o, inside[:40]), '<div style="height:500px;width:90px;overflow:%s"><div style="height:500px"></div>%s</div>' % (o, inside)
        yield 'lines at the end, overflow %s: %s' % (o, inside[:40]), '<div style="height:590px"></div><div style="height:0;width:90px;overflow:%s">%s</div>' % (o, inside)
    # Padding and margins at the end.
    for s in ['padding-bottom:100px', 'margin-bottom:100px', 'border-bottom:100px solid']:
        yield 'end %s' % s, '<div style="height:800px;%s"></div>' % s
        yield 'end %s in a float' % s, '<div style="float:left;width:10px;height:800px;%s"></div>' % s
        yield 'end %s, absolute' % s, '<div style="position:absolute;width:10px;height:800px;%s"></div>' % s
        yield 'end %s, on the body' % s, '<style>body{%s}</style><div style="height:800px"></div>' % s
        yield 'end %s, body of a height' % s, '<style>body{height:100px;%s}</style><div style="height:800px"></div>' % s
    # Containment keeps what overflows out.
    for c in ['layout', 'paint', 'size', 'strict', 'content', 'none']:
        yield 'contain %s' % c, '<div style="contain:%s;height:50px">%s</div>' % (c, tall)
    # A list, a table and controls.
    yield 'table', '<div style="height:0"><table><tr><td style="height:900px">x</table></div>'
    yield 'table clipped', '<div style="height:0;overflow:hidden"><table><tr><td style="height:900px">x</table></div>'
    yield 'flex column', '<div style="height:100px;display:flex;flex-direction:column"><div style="flex:none;height:900px"></div><div style="flex:none;height:90px;overflow:hidden"></div></div>'
    yield 'closed details', '<details><summary>s</summary><div style="height:3000px;position:absolute">x</div></details>'
    yield 'textarea', '<div style="height:590px"></div><textarea style="height:100px">' + 'a\n' * 90 + '</textarea>'
    yield 'hidden box', '<div style="visibility:hidden;height:1500px"></div>'
    yield 'clear box', '<div style="opacity:0;height:1500px"></div>'
    yield 'columns', '<div style="columns:2;height:100px"><div style="height:1000px"></div></div>'
    # The root's and the body's own `overflow`.
    for r, b in itertools.product(['visible', 'hidden', 'clip', 'auto', 'scroll', 'hidden auto', 'auto hidden', 'visible hidden'], repeat=2):
        yield 'root %s, body %s' % (r, b), '<style>html{overflow:%s}body{overflow:%s;height:100px}</style>%s' % (r, b, tall)
        yield 'short root %s, body %s' % (r, b), '<style>html{overflow:%s;height:0}body{overflow:%s;position:relative}</style><a href=/x style="position:absolute;top:900px;height:30px;width:9px">link</a>' % (r, b)
        yield 'full root %s, body %s' % (r, b), '<style>html{overflow:%s;height:100%%}body{overflow:%s;height:100%%}</style>%s' % (r, b, tall)
    for r, b in itertools.product(['', 'contain:paint', 'contain:layout', 'contain:style', 'display:flex', 'display:inline-block', 'position:absolute'], repeat=2):
        yield 'root {%s}, body {%s}' % (r, b), '<style>html{%s}body{overflow:hidden;height:100px;%s}</style>%s' % (r, b, tall)


def random_page(rng):
    def box(depth):
        s = ['width:%dpx' % rng.choice([0, 40, 200, 500]), 'height:%s' % rng.choice(['auto', '0', '30px', '300px', '900px'])]
        if rng.random() < .4:
            s.append('overflow:' + rng.choice(['hidden', 'auto', 'clip', 'visible clip', 'clip visible']))
        if rng.random() < .5:
            s.append('position:%s' % rng.choice(['absolute', 'relative', 'relative', 'fixed']))
            for side in rng.sample(['top', 'left', 'bottom', 'right'], rng.randint(0, 2)):
                s.append('%s:%dpx' % (side, rng.choice([-900, -60, 0, 20, 400, 1200])))
        if rng.random() < .2:
            s.append('transform:%s' % rng.choice(['translateY(400px)', 'translate(-300px,-300px)', 'scale(1.5)', 'rotate(90deg)', 'rotate(20deg)']))
        if rng.random() < .2:
            s.append('margin:%dpx' % rng.choice([-50, 10, 100]))
        if rng.random() < .15:
            s.append('float:left')
        inner = ''.join(box(depth + 1) if rng.random() < .7 else 'some words here ' for _ in range(rng.randint(0, 3))) if depth < 4 else 'end'
        return '<div style="%s">%s</div>' % (';'.join(s), inner)
    return ''.join(box(0) for _ in range(rng.randint(1, 3)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--random', type=int, default=300)
    ap.add_argument('--seed', type=int, default=3)
    ap.add_argument('--show', action='store_true', help='print each differing page')
    a = ap.parse_args()
    all_cases = list(cases())
    rng = random.Random(a.seed)
    named = len(all_cases)
    all_cases += [('random %d' % k, random_page(rng)) for k in range(a.random)]
    pages = [HEAD + h for _, h in all_cases]
    want = chromium([(p, 'root' in n) for (n, _), p in zip(all_cases, pages)])
    good = [0, 0]
    for k, ((name, _), html, (height, locked)) in enumerate(zip(all_cases, pages, want)):
        got = ours(html)
        if got is not None and abs(got[0] - height) <= 1 and locked in (None, got[1]):
            good[k >= named] += 1
            continue
        print('DIFF  %s: ours %s, Chromium %s' % (name, got, (height, locked)))
        if a.show:
            print('      ' + html[len(HEAD):])
    print('scroll: %d of %d cases, %d of %d random pages as Chromium' % (good[0], named, good[1], a.random))
    sys.exit(0 if good[0] == named and good[1] == a.random else 1)


if __name__ == '__main__':
    main()
