#!/usr/bin/env python3
"""CSS transitions as time passes, against Chromium: pages whose classes change at set times, laid
out by `boxdump`'s `moves` at others, each element's box and values compared.

    tests/run_transition_tests.py [--random N] [--seed S] [-k WORDS] [--show]

Chromium's transitions are paused as they start, and moved to each time by hand, so both sides are
exact. The cases below are every property the engine draws, the easings, delays, lists and
shorthands, turning round, stopping and starting again part way, inheritance, `display` and the
other discrete properties; then N random ones. It also checks when a page says it is to be laid
out again: never once Chromium has nothing running. It needs boxdump built and Playwright's Chromium.
"""
import argparse, json, os, random, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_box_tests as t

W, H = 800, 600
HEAD = """<!DOCTYPE html><style>
body { margin: 0; font: 16px/20px 'DejaVu Sans' }
#a { position: relative; width: 200px; height: 100px }
%s
</style>"""

CHROMIUM = r"""
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const cases = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: %d, height: %d } });
  await page.mouse.move(790, 590);
  const out = [];
  for (const [html, steps] of cases) {
    await page.setContent(html);
    out.push(await page.evaluate(steps => {
      const began = new Map();
      const to = now => {
        // Those that started since are at their start.
        for (const a of document.getAnimations()) if (!began.has(a)) { began.set(a, last); a.pause(); a.currentTime = 0; }
        for (const [a, at] of began) {
          if (a.playState === 'finished' || a.playState === 'idle') { continue; }
          const end = a.effect.getComputedTiming().endTime;
          if (now - at >= end) a.finish(); else a.currentTime = now - at;
        }
        last = now;
      };
      let last = 0;
      document.body.offsetWidth;
      const found = [];
      for (const [now, id, cls] of steps) {
        document.body.offsetWidth;
        to(now);
        if (id !== null) { document.getElementById(id).className = cls; continue; }
        const got = { at: now, live: document.getAnimations().length > 0, boxes: [], values: {} };
        for (const e of document.querySelectorAll('*')) {
          const r = e.getBoundingClientRect(), none = !e.getClientRects().length;
          got.boxes.push(none ? null : [r.left + scrollX, r.top + scrollY, r.width, r.height]);
          if (!e.id) continue;
          const s = getComputedStyle(e);
          got.values[e.id] = [s.opacity, none ? 'no box' : e.checkVisibility({ visibilityProperty: true }) ? 'visible' : 'hidden', s.display, s.color, s.backgroundColor, s.fontSize, s.borderTopLeftRadius, s.zIndex, s.position];
        }
        found.push(got);
      }
      // Colors that aren't in sRGB, in it.
      const probe = document.body.appendChild(document.createElement('i'));
      probe.style.transition = 'none';
      for (const got of found) for (const v of Object.values(got.values)) for (const k of [3, 4]) {
        if (/^(rgb|color\(srgb )/.test(v[k])) continue;
        probe.style.color = 'color(from ' + v[k] + ' srgb r g b / alpha)';
        v[k] = getComputedStyle(probe).color;
      }
      return found;
    }, steps));
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
""" % (W, H)

TIMES = [0, 60, 250, 500, 910, 1000, 1200]


def chromium(cases):
    with tempfile.TemporaryDirectory() as d:
        js, data = os.path.join(d, 'moves.js'), os.path.join(d, 'cases.json')
        open(js, 'w').write(CHROMIUM)
        json.dump(cases, open(data, 'w'))
        r = subprocess.run(['node', js, data], capture_output=True, timeout=1800)
        if r.returncode:
            sys.exit(r.stderr.decode()[-2000:])
        return json.loads(r.stdout)


def ours(html, steps):
    lines = ''.join('%d%s\n' % (now, '' if i is None else ' %s %s' % (i, cls)) for now, i, cls in steps).encode()
    data = t.boxdump_input(html, 'moves %d %d' % (W, H)) + b'steps %d\n' % len(lines) + lines
    r = subprocess.run([t.BOXDUMP], input=data, capture_output=True, timeout=120)
    if r.returncode:
        sys.exit('boxdump failed: %r' % r.stderr[-500:])
    found = []
    for line in r.stdout.decode().splitlines():
        w = line.split(' ')
        if w[0] == 'at':
            found.append({'at': int(w[1]), 'next': int(w[2]), 'boxes': [], 'values': {}})
        elif w[0].startswith('='):
            found[-1]['values'][w[0][1:]] = w[1:]
        elif w[0] != 'page' and found:
            found[-1]['boxes'].append(None if w[2] == '-' else [int(x) / 64 for x in w[2:6]])
    return found


def argb(s):
    """A computed color as (a, r, g, b), a of 255."""
    n = s[s.index('(') + 1:-1].replace('/', ' ').replace(',', ' ').split()
    if s.startswith('color('):
        n = [str(min(max(0 if x == 'none' else float(x), 0), 1) * 255) for x in n[1:4]] + n[4:]
    return (float(n[3]) * 255 if len(n) > 3 else 255, float(n[0]), float(n[1]), float(n[2]))


def differ(a, b, near=0.13):
    """What is unlike in our layout `a` and Chromium's `b` at one time."""
    out = []
    if len(a['boxes']) != len(b['boxes']):
        return ['%d elements for %d' % (len(a['boxes']), len(b['boxes']))]
    for k, (x, y) in enumerate(zip(a['boxes'], b['boxes'])):
        if (x is None) != (y is None) or (x and any(abs(p - q) > near + max(y[2:]) / 3000 for p, q in zip(x, y))):
            out.append('element %d: box %s for %s' % (k, x, y and [round(v, 2) for v in y]))
    for i, want in b['values'].items():
        got = a['values'].get(i)
        if got is None:
            out.append('no #' + i)
            continue
        opacity, visibility, display, color, background, size, radius, z, position = want
        if (got[2] == '1') != (display != 'none'):
            out.append('#%s: display %s' % (i, display))
            continue
        if abs(int(got[0]) - float(opacity) * 255) > 1.01:
            out.append('#%s: opacity %.3f for %s' % (i, int(got[0]) / 255, opacity))
        if visibility != 'no box' and (got[1] == '1') != (visibility == 'visible'):
            out.append('#%s: visible %s for %s' % (i, got[1], visibility))
        for name, mine, theirs in [('color', got[3], color), ('background', got[4], background)]:
            c = int(mine)
            c = (c >> 24 & 255, c >> 16 & 255, c >> 8 & 255, c & 255)
            d = argb(theirs)
            # A color that is nearly transparent is kept too coarsely to compare.
            slack = 1.6 if d[0] > 250 else 300 / max(d[0], 1)
            if abs(c[0] - d[0]) > 1.6 or (d[0] > 3 and any(abs(p - q) > slack for p, q in zip(c[1:], d[1:]))):
                out.append('#%s: %s %s for %s' % (i, name, c, theirs))
        if abs(int(got[5]) / 64 - float(size[:-2])) > 0.05:
            out.append('#%s: font size %s for %s' % (i, int(got[5]) / 64, size))
        if '%' not in radius and abs(int(got[6]) / 64 - float(radius.split('px')[0])) > 0.05:
            out.append('#%s: radius %s for %s' % (i, int(got[6]) / 64, radius))
        if position != 'static' and got[7] != ('-' if z == 'auto' else z):
            out.append('#%s: z-index %s for %s' % (i, got[7], z))
    if not b['live'] and a['next'] != -1:
        out.append('is to be laid out again in %d ms, with nothing to change' % a['next'])
    return out


INNER = '<div id="a"><span id="c">text</span><div id="d">more</div></div><div id="z">after</div>'
ONE = [(0, 'a', 'on')] + [(x, None, '') for x in TIMES]
# Properties with two values each.
PAIRS = [
    ('opacity', '1', '0.2'), ('opacity', '', '0'), ('color', 'red', 'rgb(0, 100, 255)'), ('color', '', 'rgba(0,0,255,.5)'),
    ('color', 'oklch(.7 .2 30)', 'oklch(.6 .2 250)'), ('background-color', 'red', 'lab(50 40 -60)'), ('background-color', 'rgb(0 0 255 / .4)', 'color(display-p3 0 1 0)'),
    ('background-color', 'color-mix(in oklab, red, white)', 'oklab(.5 .1 none)'), ('background-color', 'color-mix(in srgb, currentcolor, white)', 'blue'),
    ('color-scheme', 'light; background-color: light-dark(red, lime)', 'dark; background-color: light-dark(red, lime)'),
    ('box-shadow', '0 0 0 2px red', '0 0 0 9px oklch(.7 .1 200)'), ('background-color', '', 'green'), ('background-color', 'rgba(255,0,0,.2)', 'blue'), ('background', 'white', '#123456'),
    ('width', '100px', '300px'), ('width', '10%', '300px'), ('width', '10em', 'calc(50% - 20px)'), ('width', 'auto', '300px'),
    ('width', '10vw', '20rem'), ('height', '50px', '150px'), ('height', '0', 'auto'), ('min-width', '0', '400px'), ('max-width', 'none', '50px'),
    ('max-height', '20px', '80px'), ('min-height', '100px', '10em'),
    ('margin', '0', '10px 20px'), ('margin-left', '', '-30px'), ('margin-top', '5px', '2em'), ('margin-left', 'auto', '30px'),
    ('padding', '0', '20px'), ('padding', '4px', '1em 10%'), ('border', '0 solid red', '10px solid blue'), ('border', 'none', '4px solid red'),
    ('border-width', '1px', '6px; border-style: solid'), ('border-radius', '0', '20px'), ('border-radius', '10px', '50%'), ('border-radius', '4px 8px', '30px'),
    ('top', '0', '40px'), ('left', '10px', '25%'), ('left', 'auto', '30px'), ('right', '10px', '-10px'), ('inset', '0', '10px 20px 30px'),
    ('transform', 'none', 'translateX(100px)'), ('transform', '', 'translate(50%, 20px) scale(2)'), ('transform', 'scale(1)', 'scale(1.5, .5)'),
    ('transform', 'rotate(0)', 'rotate(90deg)'), ('transform', 'scale(2)', 'translateY(30px)'), ('transform', 'translateX(-100%)', 'none'),
    ('transform', 'translate3d(0,-10px,0)', 'translateZ(0)'), ('transform', 'matrix(1,0,0,1,10,10)', 'rotate(45deg)'), ('transform', 'skewX(20deg)', 'none'),
    ('translate', 'none', '40px 10%'), ('scale', 'none', '2'), ('rotate', '0deg', '45deg'), ('transform-origin', '0 0; transform: scale(2)', '100% 50%; transform: scale(2)'),
    ('font-size', '16px', '32px'), ('font-size', 'medium', '2em'), ('font-size', '100%', 'small'), ('line-height', '1', '3'), ('line-height', '20px', '40px'),
    ('line-height', 'normal', '40px'), ('letter-spacing', 'normal', '4px'), ('letter-spacing', '0.1em', '0.5em'), ('word-spacing', '0', '10px'), ('text-indent', '0', '50px'), ('text-indent', '10%', '50px'),
    ('visibility', 'visible', 'hidden'), ('visibility', 'hidden', 'visible'), ('visibility', 'collapse', 'hidden'),
    ('z-index', '1', '10'), ('z-index', 'auto', '10'), ('z-index', '-3', '4'), ('order', '0', '3'), ('position', 'relative', 'absolute'), ('float', 'none', 'right'),
    ('display', 'block', 'inline-block'), ('display', 'none', 'block'), ('display', 'block', 'none'), ('display', 'block', 'flex'),
    ('box-sizing', 'content-box; padding: 10px', 'border-box; padding: 10px'),
    ('aspect-ratio', 'auto; height: auto', '1; height: auto'),
]


def cases():
    """(name, css, body, steps) for each case."""
    for p, x, y in PAIRS:
        for how in ['all 1s linear', '%s 1s linear' % p.split(';')[0], 'all 1s linear allow-discrete']:
            yield ('%s from %s to %s, %s' % (p, x or 'nothing', y, how),
                   '#a { %s transition: %s } #a.on { %s: %s }' % ('%s: %s;' % (p, x) if x else '', how, p, y), INNER, ONE)
    # In flex and grid containers.
    for p, x, y in [('flex-grow', '0', '1'), ('flex-basis', '50px', '300px'), ('flex', '1 1 0', '3 1 0'), ('flex-shrink', '1', '0'), ('gap', '0', '20px'),
                    ('flex-grow', '1', '0.2')]:
        yield ('%s from %s to %s' % (p, x, y),
               'section { display: flex; width: 600px; gap: 0; transition: 1s linear } #a { width: auto; transition: 1s linear; %s: %s } #a.on, #a.on section { %s: %s } #d { width: 100px; flex: 1 1 0 }' % (p, x, p, y),
               '<section><div id="a">one</div><div id="d">two</div></section><div id="z">after</div>', ONE)
    for x, y in [('0fr', '1fr'), ('100px 1fr', '300px 2fr'), ('1fr 1fr', '3fr 1fr'), ('100px', '100px 100px'), ('10% 1fr', '200px 1fr'), ('auto', '1fr'), ('minmax(0, 1fr) 100px', 'minmax(0, 2fr) 300px')]:
        for axis in ['rows', 'columns']:
            yield ('grid-template-%s from %s to %s' % (axis, x, y),
                   '#a { display: grid; height: auto; width: 500px; transition: grid-template-%s 1s linear; grid-template-%s: %s } #a.on { grid-template-%s: %s } #a > * { overflow: hidden; min-height: 0 }' % (axis, axis, x, axis, y), INNER, ONE)
    # Easing.
    for e in ['ease', 'linear', 'ease-in', 'ease-out', 'ease-in-out', 'step-start', 'step-end', 'steps(4)', 'steps(3, jump-start)', 'steps(3, jump-both)', 'steps(4, jump-none)',
              'cubic-bezier(.4, 0, .2, 1)', 'cubic-bezier(.5, -1, .5, 2)', 'linear(0, .8 30%, 1)', 'cubic-bezier(2, 0, 0, 1)', 'steps(0)']:
        for d in ['', '300ms', '-300ms']:
            yield ('easing %s, delay %s' % (e, d or 'none'), '#a { left: 0; opacity: .9; visibility: hidden; transition: all 1s %s %s } #a.on { left: 100px; opacity: .1; visibility: visible }' % (e, d), INNER,
                   [(0, 'a', 'on')] + [(x, None, '') for x in [0, 100, 299, 300, 301, 500, 700, 999, 1000, 1200, 1299, 1300]])
    # The lists and the shorthand.
    for css in ['transition: left 1s, opacity .5s', 'transition: all 1s linear, left 0s', 'transition: left 0s, all 1s', 'transition: 1s', 'transition: .5s .5s', 'transition: left 1s 100ms ease-in, opacity 300ms steps(3)',
                'transition: none', 'transition: left 1s, none 1s', 'transition: left 1s, 5px', 'transition: 1s 2s 3s', 'transition: left opacity 1s', 'transition: -1s left', 'transition: left 1s -2s',
                'transition-property: left, opacity, width; transition-duration: 1s, .4s', 'transition-property: left; transition-duration: 1s, 2s, 3s', 'transition-duration: 1s', 'transition-property: left',
                'transition-property: opacity, unknown, left; transition-duration: 1s, 9s, .3s', 'transition-property: left, left; transition-duration: 1s, .2s', 'transition-property: none; transition-duration: 1s',
                'transition: left 1s; transition-delay: 200ms', 'transition-delay: 200ms; transition: left 1s', '-webkit-transition: left 1s linear', 'transition: inset 1s linear', 'transition: LEFT 1S LINEAR',
                'transition: all 1s linear; transition: left', 'transition: left 1s !important; transition: none', '--t: 1s; transition: left var(--t) linear', 'transition: var(--none, opacity 1s)', 'transition: var(--none)',
                'transition: inherit', 'transition: initial', 'transition: left 1e3ms linear', 'transition: left 1', 'transition: left 0.5s ease 0s, opacity .25s ease-out .25s', 'transition: margin 1s, left 1s',
                'transition: left calc(1s / 2) linear', 'transition: normal left 1s', 'transition: allow-discrete left 1s linear', 'transition-behavior: allow-discrete; transition-duration: 1s']:
        yield ('list: ' + css, '#a { left: 0; opacity: .9; %s } #a.on { left: 100px; opacity: .1; width: 300px; float: right }' % css, INNER, [(0, 'a', 'on')] + [(x, None, '') for x in [0, 100, 250, 450, 550, 900, 1100, 2100]])
    # Whose declaration says so: the one after the change, by the cascade.
    for a, b in [('transition: left 1s linear', 'transition: none'), ('', 'transition: left 1s linear'), ('transition: left 1s linear', 'transition: left .2s linear'), ('left: 0 !important; transition: 1s', 'left: 90px !important')]:
        yield ('said before %r, after %r' % (a, b), '#a { left: 0; %s } #a.on { left: 100px; %s }' % (a, b), INNER,
               [(0, 'a', 'on'), (100, None, ''), (500, None, ''), (600, 'a', ''), (700, None, ''), (900, None, ''), (1700, None, '')])
    # Turned round, stopped and sent elsewhere part way.
    base = '#a { left: 0; opacity: 1; transform: none; color: red; transition: 1s %s } #a.on { left: 100px; opacity: .2; transform: translateX(50px) rotate(30deg); color: blue } #a.off { left: -50px; transform: scale(2) } #a.still { left: 100px; transition: none } #a.quick { left: 100px; transition-duration: .1s }'
    for ease in ['linear', 'ease', 'linear 200ms', 'linear -200ms', 'ease-in 100ms', 'steps(4)']:
        for back in [[(300, '')], [(300, ''), (400, 'on')], [(300, ''), (400, 'on'), (500, '')], [(300, 'off')], [(300, 'off'), (600, 'on')], [(300, 'still')], [(300, 'still'), (400, '')],
                     [(300, 'quick')], [(300, 'on more')], [(1300, '')], [(1300, ''), (1400, 'on')], [(100, '')], [(990, '')], [(300, 'off'), (500, ''), (700, 'off')]]:
            steps = [(0, 'a', 'on')]
            for at, c in back:
                steps += [(at - 1, None, ''), (at, 'a', c), (at, None, ''), (at + 50, None, '')]
            last = steps[-1][0]
            steps += [(last + x, None, '') for x in [100, 250, 450, 700, 1100, 1300]]
            yield ('%s, then %s' % (ease, ', '.join('%s at %d' % (c or 'back', at) for at, c in back)), base % ease, INNER, steps)
    # A border's width is in whole pixels where it is turned round from too.
    for t in ['1s ease -100ms', '1s linear', '700ms steps(3)']:
        steps = [(0, 'a', 'on')]
        for at, c in [(110, ''), (250, 'on'), (500, ''), (620, 'on')]:
            steps += [(at, 'a', c), (at + 30, None, ''), (at + 90, None, '')]
        yield 'border turned round, %s' % t, '#a { border: solid red; transition: all %s } #a.on { border: 0.6px solid red }' % t, INNER, steps
    # Inherited, relative to a font size, `currentcolor`, a custom property.
    deep = '<div id="a"><div id="c">one <b id="e">two</b></div><div id="d" style="width: 10em; height: 1em">three</div></div><div id="z">after</div>'
    turns = ONE + [(1300, 'a', ''), (1500, None, ''), (1600, 'a', 'on'), (1900, None, ''), (2700, None, '')]
    for css in ['#a { color: red; transition: color 1s linear } #a.on { color: blue }', '#a { font-size: 10px; transition: 1s linear } #a.on { font-size: 30px }',
                '#a { font-size: 10px } #a.on { font-size: 30px } #d { transition: 1s linear }',
                '#a { visibility: hidden; transition: visibility 0s .5s } #a.on { visibility: visible } #d { visibility: visible }', 
                '#a { color: red; background: currentcolor; transition: background-color 1s linear } #a.on { color: blue }', '#a { color: red; background: currentcolor; transition: color 1s linear } #a.on { color: blue }',
                '#a { border: 5px solid; color: red; transition: 1s linear } #a.on { color: blue; border-width: 10px }', '#a { --x: 10px; left: var(--x); transition: left 1s linear } #a.on { --x: 100px }',
                '#d { transition: 1s linear } #a.on #d { margin-left: 50px; opacity: .5 }', '#c { transition: 1s linear; margin-left: 10px } #a.on #c { margin-left: inherit } #a { margin-left: 40px }',
                '#a { direction: rtl; margin-inline-start: 0; transition: margin-inline-start 1s linear; width: 100px } #a.on { margin-inline-start: 50px }',
                '#a { direction: rtl; margin-right: 0; transition: margin-left 1s linear; width: 100px } #a.on { margin-right: 50px }', '#a::before { content: ""; display: block; height: 10px; transition: 1s linear } #a.on::before { height: 60px }',
                '#a::before { content: ""; display: block; height: 10px; transition: 1s linear } #a.on::before { height: 60px } #a.on::after { content: "x" } #c::after { content: "yy"; transition: 1s linear } #a.on #c::after { padding: 10px }']:
        yield (css, css, deep, turns)
    # An element that changes with one above it starts at once, to the value it comes to (§3's
    # "after-change style"). Chromium starts it anew in each frame, from what is above it then,
    # so it is given a page that says the same without the second transition.
    for css, plain in [('#a { color: red; transition: color 1s linear } #a * { transition: color 1s linear } #a.on { color: blue }', '#a { color: red; transition: color 1s linear } #a.on { color: blue }'),
                       ('#a { color: red } #a * { transition: 1s linear } #a.on { color: blue }', '#a { color: red } #c, #d { transition: 1s linear } #a.on { color: blue }'),
                       ('#a { font-size: 10px; transition: 1s linear } #a.on { font-size: 30px } #d { transition: 1s linear }', '#a { font-size: 10px; transition: 1s linear } #a.on { font-size: 30px }'),
                       ('#a { visibility: hidden; transition: visibility 1s } #a.on { visibility: visible } #d { transition: 1s }', '#a { visibility: hidden; transition: visibility 1s } #a.on { visibility: visible }')]:
        yield ('in step: ' + css, css, deep, turns, plain)
    # Shown and hidden.
    for css in ['#a { display: none; opacity: 0; transition: opacity 1s linear } #a.on { display: block; opacity: 1 }', '#a { opacity: 0; transition: 1s linear } #a.on { opacity: 1 } #a.on.gone { display: none }',
                '#a { display: block; opacity: 1; transition: display 1s allow-discrete, opacity 1s linear } #a.on { display: none; opacity: 0 }', '#a { display: block; opacity: 1; transition: all .5s allow-discrete .2s } #a.on { display: none; opacity: 0 }',
                '#a { display: block; opacity: 1; transition: display 1s, opacity 1s linear } #a.on { display: none; opacity: 0 }', '#a { display: block; transition: display 1s allow-discrete } #a.on { display: flex } #a.gone { display: none }',
                '#a { content-visibility: visible; transition: content-visibility 1s allow-discrete; } #a.on { content-visibility: hidden }', '#a { transition: float 1s allow-discrete, left 1s } #a.on { float: right; left: 10px }']:
        yield (css, css, INNER, [(0, 'a', 'on'), (0, None, ''), (300, None, ''), (499, None, ''), (500, None, ''), (650, None, ''), (800, 'a', ''), (900, None, ''), (1000, 'a', 'on gone'), (1100, None, ''), (1900, None, ''), (2100, 'a', 'on'), (2200, None, ''), (3300, None, '')])


def rand(r):
    """A random page and what happens to it."""
    pool = [x for x in PAIRS if x[0] not in ('display', 'position', 'float', 'aspect-ratio', 'visibility')]
    # What is inherited doesn't change above an element with a transition of its own: see `cases`.
    passed = ('color', 'font-size', 'line-height', 'letter-spacing', 'word-spacing', 'text-indent')
    own = [x for x in pool if x[0] not in passed]
    def decls(n, above=False):
        return '; '.join('%s: %s' % (p, r.choice([x, y]) or 'initial') for p, x, y in r.sample(own if above else pool, n))
    def how():
        item = lambda: '%s %s %s %s' % (r.choice(['all', 'all', 'left', 'width', 'transform', 'opacity', 'margin', 'font-size', 'color']), r.choice(['1s', '.3s', '700ms', '0s']), r.choice(['linear', 'ease', 'steps(3)', 'ease-in-out']), r.choice(['', '', '200ms', '-100ms']))
        return 'transition: ' + ', '.join(item() for _ in range(r.randint(1, 3)))
    css = []
    for s in ['#a', '#c', '#d']:
        css.append('%s { %s; %s }' % (s, decls(r.randint(1, 4), s == '#a'), how() if r.random() < .8 else ''))
    for s in ['#a.x', '#a.y', '#a.x #c', '#a.y #d', '#d.x', '#d.y']:
        css.append('%s { %s; %s }' % (s, decls(r.randint(1, 4), s in ('#a.x', '#a.y')), how() if r.random() < .15 else ''))
    now, steps = 0, []
    for _ in range(r.randint(2, 6)):
        steps.append((now, r.choice(['a', 'a', 'd']), r.choice(['', 'x', 'y', 'x y'])))
        for _ in range(r.randint(1, 3)):
            now += r.choice([0, 30, 110, 250, 480, 900])
            steps.append((now, None, ''))
    return '\n'.join(css), INNER, steps


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--random', type=int, default=300)
    p.add_argument('--seed', type=int, default=1)
    p.add_argument('-k', default='')
    p.add_argument('--show', action='store_true')
    a = p.parse_args()
    all_cases = list(cases())
    for k in range(a.random):
        css, body, steps = rand(random.Random(a.seed * 100003 + k))
        all_cases.append(('random %d' % k, css, body, steps))
    all_cases = [c for c in all_cases if a.k in c[0]]
    pages = [(HEAD % c[1] + c[2], c[3]) for c in all_cases]
    want = chromium([(HEAD % c[-1] + c[2], c[3]) if len(c) == 5 else p for c, p in zip(all_cases, pages)])
    bad = 0
    for (name, *_), (html, steps), theirs in zip(all_cases, pages, want):
        mine = ours(html, steps)
        said = []
        if len(mine) != len(theirs):
            said.append('%d layouts for %d' % (len(mine), len(theirs)))
        for x, y in zip(mine, theirs):
            said += ['at %d: %s' % (x['at'], d) for d in differ(x, y)]
        # Said to be at rest, it stays as it is until a class changes.
        shown = [k for k, s in enumerate(steps) if s[1] is None]
        for k in range(1, min(len(mine), len(theirs))):
            if mine[k - 1]['next'] == -1 and shown[k] == shown[k - 1] + 1 and differ(mine[k - 1], dict(theirs[k], live=True)):
                said.append('at %d: said to be at rest, though what comes at %d is another' % (mine[k - 1]['at'], mine[k]['at']))
        if said:
            bad += 1
            if bad <= 40 or a.show:
                print('FAIL', name)
                if a.show:
                    print(html, steps)
                for s in said[:30 if a.show else 3]:
                    print('    ', s)
    print('%d of %d cases as Chromium has them' % (len(all_cases) - bad, len(all_cases)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
