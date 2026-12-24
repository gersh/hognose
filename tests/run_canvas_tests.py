#!/usr/bin/env python3
"""Canvas drawing against Chromium: the same drawings by jspage (`--fonts`) and by Chromium
(Playwright), text in the same fonts (DejaVu, which Chromium is given with @font-face), and
gradients.

    python3 tests/run_canvas_tests.py [-v]

Each case draws on a 240x80 canvas and is compared channel by channel (RGBA): the share of
values within 32 of Chromium's (of 255), which must be at least 99%. measureText's numbers for a set of
strings and fonts are compared too: the width within 0.1 px, the bounding boxes within 1 px.
"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
JSPAGE = os.path.join(ROOT, 'bazel-bin', 'jspage', 'jspage')
ENGINE = os.path.join(ROOT, 'jsdom', 'engine', 'engine.wasm')
FONTS = os.path.abspath(os.path.join(ROOT, 'third_party', 'dejavu'))
W, H = 240, 80

# (name, drawing): `F` names the families, as each browser has them.
CASES = [
    ('sans, filled', "x.font = '20px ' + F.sans; x.fillText('Hello, world', 10, 40);"),
    ('serif bold', "x.font = 'bold 28px ' + F.serif; x.fillText('Typography', 8, 50);"),
    ('monospace', "x.font = '16px ' + F.mono; x.fillText('let x = 42;', 6, 30);"),
    ('kerning', "x.font = '36px ' + F.sans; x.fillText('AVAWAY To', 4, 55);"),
    ('centered and right', "x.font = '18px ' + F.sans; x.textAlign = 'center'; x.fillText('center', 120, 25);"
     " x.textAlign = 'right'; x.fillText('right', 236, 60);"),
    ('baselines', "x.font = '14px ' + F.sans; for (const [i, b] of ['top', 'middle', 'alphabetic', 'bottom'].entries())"
     " { x.textBaseline = b; x.fillText(b, 4 + i * 58, 40); }"),
    ('colour and alpha', "x.font = 'bold 30px ' + F.serif; x.fillStyle = 'rgba(0, 0, 255, 0.5)'; x.fillText('Blue', 10, 50);"),
    ('stroked', "x.font = 'bold 40px ' + F.sans; x.lineWidth = 1.5; x.strokeText('Ring', 20, 60);"),
    ('rotated', "x.font = '18px ' + F.sans; x.translate(120, 40); x.rotate(-0.3); x.fillText('Rotated', -35, 6);"),
    ('scaled', "x.font = '12px ' + F.serif; x.scale(2, 1.5); x.fillText('wide', 10, 30);"),
    ('maxWidth', "x.font = '24px ' + F.sans; x.fillText('Squeezed into less', 10, 45, 120);"),
    ('accents and Greek', "x.font = '20px ' + F.serif; x.fillText('Café ñ Ωμέγα', 8, 45);"),
    ('linear gradient', "const g = x.createLinearGradient(10, 0, 230, 0); g.addColorStop(0, 'red');"
     " g.addColorStop(0.5, 'rgba(0, 255, 0, 0.5)'); g.addColorStop(1, 'blue'); x.fillStyle = g; x.fillRect(0, 0, 240, 80);"),
    ('diagonal gradient, rotated', "const g = x.createLinearGradient(0, 0, 60, 40); g.addColorStop(0, '#fff');"
     " g.addColorStop(1, '#000'); x.translate(120, 40); x.rotate(0.5); x.fillStyle = g; x.fillRect(-60, -30, 120, 60);"),
    ('radial gradient', "const g = x.createRadialGradient(120, 40, 5, 120, 40, 60); g.addColorStop(0, 'yellow');"
     " g.addColorStop(1, 'rgba(255, 0, 0, 0)'); x.fillStyle = g; x.fillRect(0, 0, 240, 80);"),
    ('two-circle radial', "const g = x.createRadialGradient(60, 30, 10, 140, 40, 70); g.addColorStop(0, 'white');"
     " g.addColorStop(0.3, 'orange'); g.addColorStop(1, 'navy'); x.fillStyle = g; x.fillRect(0, 0, 240, 80);"),
    ('cone outside the circles', "const g = x.createRadialGradient(40, 40, 30, 100, 40, 10); g.addColorStop(0, 'red');"
     " g.addColorStop(1, 'blue'); x.fillStyle = g; x.fillRect(0, 0, 240, 80);"),
    ('conic gradient', "const g = x.createConicGradient(0.3, 120, 40); g.addColorStop(0, 'red'); g.addColorStop(0.5, 'lime');"
     " g.addColorStop(1, 'red'); x.fillStyle = g; x.beginPath(); x.arc(120, 40, 38, 0, 7); x.fill();"),
    ('gradient stroke and text', "const g = x.createLinearGradient(0, 0, 240, 0); g.addColorStop(0, 'green');"
     " g.addColorStop(1, 'purple'); x.strokeStyle = g; x.lineWidth = 6; x.strokeRect(10, 10, 220, 60);"
     " x.fillStyle = g; x.font = 'bold 30px ' + F.sans; x.fillText('Gradient', 40, 52);"),
    ('gradient at half alpha, hard stops', "const g = x.createLinearGradient(0, 0, 240, 0); g.addColorStop(0.5, 'red');"
     " g.addColorStop(0.5, 'blue'); x.globalAlpha = 0.5; x.fillStyle = g; x.fillRect(0, 0, 240, 80);"),
]

MEASURE = [
    ('20px', 'sans', 'Hello, world'), ('bold 28px', 'serif', 'Typography'), ('16px', 'mono', 'let x = 42;'),
    ('36px', 'sans', 'AVAWAY To'), ('11px', 'serif', 'small text'), ('bold 64px', 'sans', 'Big'),
    ('20px', 'serif', 'Café ñ Ωμέγα'), ('13px', 'sans', ''),
]

SCRIPT = """
const out = {};
const c = document.createElement('canvas'); c.width = %d; c.height = %d;
const draw = (code) => { const x = c.getContext('2d'); x.reset ? x.reset() : (c.width = c.width);
  x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, c.width, c.height); new Function('x', 'F', code)(x, F);
  const d = x.getImageData(0, 0, c.width, c.height).data; let s = '';
  for (let i = 0; i < d.length; i++) s += (d[i] < 16 ? '0' : '') + d[i].toString(16); return s; };
out.cases = CASES.map(([n, code]) => draw(code));
const x = c.getContext('2d');
out.measure = MEASURE.map(([f, fam, t]) => { x.font = f + ' ' + F[fam]; const m = x.measureText(t);
  return [m.width, m.actualBoundingBoxLeft, m.actualBoundingBoxRight, m.actualBoundingBoxAscent,
    m.actualBoundingBoxDescent, m.fontBoundingBoxAscent, m.fontBoundingBoxDescent]; });
""" % (W, H)


def ours():
    page = ("<script>const F = {sans: 'sans-serif', serif: 'serif', mono: 'monospace'};\n"
            "const CASES = %s, MEASURE = %s;\n%s\nconsole.log('RESULT ' + JSON.stringify(out));</script>"
            % (json.dumps(CASES), json.dumps(MEASURE), SCRIPT))
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'text.html')
        open(path, 'w').write(page)
        p = subprocess.run([JSPAGE, '--fonts', FONTS, ENGINE, path], capture_output=True, timeout=600)
    for line in p.stdout.decode().splitlines():
        if line.startswith('RESULT '):
            return json.loads(line[7:])
    raise SystemExit('jspage printed no result: ' + p.stderr.decode()[:500])


def chromium():
    faces = ''.join("@font-face{font-family:%s;src:url(%s/%s.ttf)}" % (n, FONTS, f) + "\n"
                    for n, f in [('HS', 'DejaVuSans'), ('HS', 'DejaVuSans-Bold'), ('HR', 'DejaVuSerif'),
                                 ('HR', 'DejaVuSerif-Bold'), ('HM', 'DejaVuSansMono'), ('HM', 'DejaVuSansMono-Bold')])
    # The bold faces under the same family, with their weight.
    faces = faces.replace("DejaVuSans-Bold.ttf)}", "DejaVuSans-Bold.ttf);font-weight:bold}")
    faces = faces.replace("DejaVuSerif-Bold.ttf)}", "DejaVuSerif-Bold.ttf);font-weight:bold}")
    faces = faces.replace("DejaVuSansMono-Bold.ttf)}", "DejaVuSansMono-Bold.ttf);font-weight:bold}")
    page = ("<style>%s</style>" % faces + "".join("<p style='font-family:%s;font-weight:%s'>a</p>" % (f, w)
            for f in ('HS', 'HR', 'HM') for w in ('normal', 'bold')))
    js = """
const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto('file://' + process.argv[2]);
  await p.evaluate(() => document.fonts.ready);
  const r = await p.evaluate((args) => { const [CASES, MEASURE] = args;
    const F = {sans: 'HS', serif: 'HR', mono: 'HM'};
    %s
    return out; }, [%s, %s]);
  console.log(JSON.stringify(r)); await b.close();
})();
""" % (SCRIPT, json.dumps(CASES), json.dumps(MEASURE))
    with tempfile.TemporaryDirectory() as tmp:
        html = os.path.join(tmp, 'faces.html')
        open(html, 'w').write(page)
        script = os.path.join(tmp, 'run.js')
        open(script, 'w').write(js)
        p = subprocess.run(['node', script, html], capture_output=True, timeout=300)
    if p.returncode:
        raise SystemExit('Chromium failed: ' + p.stderr.decode()[:500])
    return json.loads(p.stdout)


def main():
    verbose = '-v' in sys.argv
    a, b = ours(), chromium()
    failures = 0
    for (name, _), mine, theirs in zip(CASES, a['cases'], b['cases']):
        pa = [int(mine[i:i + 2], 16) for i in range(0, len(mine), 2)]
        pb = [int(theirs[i:i + 2], 16) for i in range(0, len(theirs), 2)]
        close = sum(abs(u - v) <= 32 for u, v in zip(pa, pb)) / max(1, len(pb))
        ink = sum(pb[3::4]) / 255
        ok = len(pa) == len(pb) and close >= 0.99 and ink > 0
        failures += not ok
        print('%s  %-20s %6.2f%% of pixels (Chromium covers %.0f)' % ('pass' if ok else 'FAIL', name, close * 100, ink))
    for (font, fam, text), mine, theirs in zip(MEASURE, a['measure'], b['measure']):
        width_ok = abs(mine[0] - theirs[0]) <= 0.1
        boxes_ok = all(abs(u - v) <= 1 for u, v in zip(mine[1:], theirs[1:]))
        ok = width_ok and boxes_ok
        failures += not ok
        if not ok or verbose:
            print('%s  measureText(%r) in %s %s: %s, Chromium %s' % ('pass' if ok else 'FAIL', text, font, fam,
                  [round(v, 2) for v in mine], [round(v, 2) for v in theirs]))
    print('%d failed' % failures)
    sys.exit(1 if failures else 0)


main()
