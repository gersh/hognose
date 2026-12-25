#!/usr/bin/env python3
"""Find in page against Chromium's: for each case, a page and a query, `boxdump find` prints
the matches `boxes::find` finds and their boxes, and Chromium's own find (`window.find`, as
Ctrl+F searches) selects each of its matches in turn, whose client rectangles are its boxes.
They must find as many matches, in the same order, each with as many pieces, and each piece's
left, top, width and height within the tolerance (default 2 pixels).

    tests/run_find_tests.py [--tolerance PX] [-v]

It needs boxdump built (bazel build -c opt //boxdump) and Playwright's Chromium.
"""
import argparse, json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_box_tests as t

W, H = 800, 600
STYLE = "<!doctype html><style>body { font-family: 'DejaVu Sans'; margin: 8px }</style>"
CASES = [
    ('one word', '<p>The quick brown fox jumps over the lazy dog.</p>', 'fox'),
    ('every case', '<p>Fox, fox and FOX.</p><p>foxes</p>', 'fox'),
    ('across words', '<p>The quick brown fox.</p>', 'quick brown'),
    ('split by elements', '<p>a <b>bold</b>er <i>it</i>alic</p>', 'bolder'),
    ('sizes', '<h1>Big title</h1><p style="font-size: 11px">small title</p>', 'title'),
    ('across a line break', '<p style="width: 120px">one two three four five six seven</p>', 'four five'),
    ('none', '<p>nothing here</p>', 'absent'),
    ('serif and centered', '<p style="font-family: \'DejaVu Serif\'; text-align: center">centered serif text</p>', 'serif'),
    ('many', '<p>' + ' '.join(['ab'] * 40) + '</p>', 'ab'),
    ('in a table', '<table><tr><td>left cell</td><td>right cell</td></tr></table>', 'cell'),
]

SCRIPT = r"""
const { chromium } = require('playwright');
const cases = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: %d, height: %d } });
  const out = [];
  for (const c of cases) {
    await page.setContent(c.html);
    out.push(await page.evaluate((q) => {
      const found = [];
      getSelection().removeAllRanges();
      for (let i = 0; i < 200 && window.find(q, false, false, false); i++) {
        const r = getSelection().getRangeAt(0);
        found.push(Array.from(r.getClientRects()).filter((x) => x.width > 0).map((x) => [x.left, x.top + scrollY, x.width, x.height]));
      }
      return found;
    }, c.query));
  }
  console.log(JSON.stringify(out));
  await browser.close();
})();
""" % (W, H)


def chromium(cases):
    with tempfile.TemporaryDirectory() as d:
        js, data = os.path.join(d, 'find.js'), os.path.join(d, 'cases.json')
        open(js, 'w').write(SCRIPT)
        json.dump([{'html': STYLE + h, 'query': q} for _, h, q in cases], open(data, 'w'))
        r = subprocess.run(['node', js, data], capture_output=True, text=True, timeout=300,
                           env=dict(os.environ, NODE_PATH=subprocess.run(['npm', 'root', '-g'], capture_output=True, text=True).stdout.strip()))
        if r.returncode != 0:
            sys.exit('chromium failed: ' + r.stderr)
        return json.loads(r.stdout)


def ours(html, query):
    q = query.encode()
    data = t.boxdump_input(STYLE + html, 'find %d %d' % (W, H)) + b'query %d\n' % len(q) + q
    r = subprocess.run([t.BOXDUMP], input=data, capture_output=True, timeout=60)
    if r.returncode != 0:
        return None
    found = []
    for line in r.stdout.decode().splitlines():
        pieces = [p.split() for p in line[len('match'):].split(',') if p.strip()]
        found.append([[int(v) / 64 for v in p] for p in pieces])
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tolerance', type=float, default=2)
    ap.add_argument('-v', action='store_true')
    a = ap.parse_args()
    theirs = chromium(CASES)
    bad = 0
    for (name, html, query), want in zip(CASES, theirs):
        got = ours(html, query)
        problem = None
        if got is None:
            problem = 'boxdump failed'
        elif len(got) != len(want):
            problem = '%d matches, Chromium finds %d' % (len(got), len(want))
        else:
            for i, (g, w) in enumerate(zip(got, want)):
                if len(g) != len(w):
                    problem = 'match %d: %d pieces, Chromium has %d' % (i, len(g), len(w))
                    break
                for gp, wp in zip(g, w):
                    if any(abs(x - y) > a.tolerance for x, y in zip(gp, wp)):
                        problem = 'match %d: %s, Chromium %s' % (i, [round(v, 1) for v in gp], [round(v, 1) for v in wp])
                        break
                if problem:
                    break
        if problem:
            bad += 1
            print('FAIL  %s: %s' % (name, problem))
        else:
            print('pass  %s (%d matches)' % (name, len(want)))
            if a.v:
                print('      ', got)
    print('%d/%d find cases match Chromium' % (len(CASES) - bad, len(CASES)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
