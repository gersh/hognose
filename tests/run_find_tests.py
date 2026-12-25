#!/usr/bin/env python3
"""Find in page against Chromium's: for each case, a page and a query, `boxdump find` prints
the matches `boxes::find` finds and their boxes, and Chromium's own find (`window.find`, as
Ctrl+F searches) selects each of its matches in turn, whose client rectangles are its boxes.
They must find as many matches, in the same order, each with as many pieces, and each piece's
left, top, width and height within the tolerance (default 2 pixels).

Then, for selections dragged between two points (`boxdump select`), Chromium's selection
between the carets at those points (`caretRangeFromPoint`): the same text, a run of line breaks
counted as one (Chromium's `toString` puts a blank line between paragraphs, which the display
list doesn't know of), and the same area lit on each line (Chromium has a box per text node; we
have one per line and font).

    tests/run_find_tests.py [--tolerance PX] [-v]

It needs boxdump built (bazel build -c opt //boxdump) and Playwright's Chromium.
"""
import argparse, json, os, re, subprocess, sys, tempfile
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

# Selections: a page and two points (pixels) dragged between.
TWO = "<p style='font-size:40px; margin:0'>hello wide world</p><p style='font-size:40px; margin:0'>second line</p>"
SELECTIONS = [
    ('to the middle of a word', TWO, (1, 25), (174, 25)),
    ('a whole line', TWO, (1, 25), (330, 25)),
    ('across lines', TWO, (120, 25), (100, 70)),
    ('backwards', TWO, (300, 70), (60, 25)),
    ('across elements', '<p style="font-size:30px">a <b>bold</b>er <i>it</i>alic</p>', (10, 40), (160, 40)),
    ('within a word', '<p style="font-size:24px">unbelievable</p>', (30, 30), (100, 30)),
]

SELECT_SCRIPT = r"""
const { chromium } = require('playwright');
const cases = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: %d, height: %d } });
  const out = [];
  for (const c of cases) {
    await page.setContent(c.html);
    out.push(await page.evaluate(([a, b]) => {
      const p = document.caretRangeFromPoint(a[0], a[1]), q = document.caretRangeFromPoint(b[0], b[1]);
      const r = document.createRange();
      if (p.compareBoundaryPoints(Range.START_TO_START, q) <= 0) { r.setStart(p.startContainer, p.startOffset); r.setEnd(q.startContainer, q.startOffset); }
      else { r.setStart(q.startContainer, q.startOffset); r.setEnd(p.startContainer, p.startOffset); }
      getSelection().removeAllRanges(); getSelection().addRange(r);
      return [getSelection().toString(), Array.from(r.getClientRects()).filter((x) => x.width > 0).map((x) => [x.left, x.top, x.width, x.height])];
    }, [c.from, c.to]));
  }
  console.log(JSON.stringify(out));
  await browser.close();
})();
""" % (W, H)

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


def chromium(cases, script=SCRIPT):
    with tempfile.TemporaryDirectory() as d:
        js, data = os.path.join(d, 'find.js'), os.path.join(d, 'cases.json')
        open(js, 'w').write(script)
        if script == SCRIPT:
            json.dump([{'html': STYLE + h, 'query': q} for _, h, q in cases], open(data, 'w'))
        else:
            json.dump([{'html': STYLE + h, 'from': a, 'to': b} for _, h, a, b in cases], open(data, 'w'))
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


def by_line(boxes):
    """Boxes united line by line (by top): the area a selection paints."""
    lines = {}
    for x, y, w, h in boxes:
        k = round(y)
        l = lines.get(k)
        lines[k] = [min(l[0], x), y, max(l[0] + l[2], x + w) - min(l[0], x), max(l[3], h)] if l else [x, y, w, h]
    return [lines[k] for k in sorted(lines)]


def one_break(text):
    return re.sub(r'\n+', '\n', text)


def selected(html, a, b):
    data = t.boxdump_input(STYLE + html, 'select %d %d %d %d %d %d' % (W, H, a[0], a[1], b[0], b[1]))
    r = subprocess.run([t.BOXDUMP], input=data, capture_output=True, timeout=60)
    if r.returncode != 0:
        return None
    line, _, text = r.stdout.decode().partition('\n')
    pieces = [p.split() for p in line[len('match'):].split(',') if p.strip()]
    return text, [[int(v) / 64 for v in p] for p in pieces]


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
    sel_bad = 0
    for (name, html, a_, b_), (want_text, want) in zip(SELECTIONS, chromium(SELECTIONS, SELECT_SCRIPT)):
        got = selected(html, a_, b_)
        want_text, want = one_break(want_text), by_line(want)
        if got is not None:
            got = (got[0], by_line(got[1]))
        problem = None
        if got is None:
            problem = 'boxdump failed'
        elif got[0] != want_text:
            problem = 'text %r, Chromium %r' % (got[0], want_text)
        elif len(got[1]) != len(want):
            problem = '%d boxes, Chromium %d' % (len(got[1]), len(want))
        else:
            for gp, wp in zip(got[1], want):
                if any(abs(x - y) > a.tolerance for x, y in zip(gp, wp)):
                    problem = '%s, Chromium %s' % ([round(v, 1) for v in gp], [round(v, 1) for v in wp])
                    break
        if problem:
            sel_bad += 1
            print('FAIL  select %s: %s' % (name, problem))
        else:
            print('pass  select %s (%r)' % (name, want_text))
    print('%d/%d selections match Chromium' % (len(SELECTIONS) - sel_bad, len(SELECTIONS)))
    sys.exit(1 if bad or sel_bad else 0)


if __name__ == '__main__':
    main()
