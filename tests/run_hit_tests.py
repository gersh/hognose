#!/usr/bin/env python3
"""Tests `boxes::hit::hit`, which finds the element a click lands on, against Chromium's
document.elementFromPoint: on each hand-written page in tests/boxes (no images) and on random
documents, at a grid of points over the viewport. A point counts as agreeing when both name the
same element; on the pages of EXACT every point must, or the run fails. Usage: run_hit_tests.py [--random N] [--step PX] [--show]"""

import argparse
import json
import os
import random
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(__file__))
from run_box_tests import BOXDUMP, boxdump_input, random_document  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 800, 600
# What these are about is what is hit: `pointer-events`, clips and stacking.
EXACT = {'pointer-events.html', 'pointer-events-svg.html', 'pointer-events-svg-more.html', 'clip-in-between.html', 'negative-z.html', 'negative-z-root.html'}


def ours(html, points):
    cmd = 'hit %d %d %s' % (W, H, ' '.join('%d %d' % p for p in points))
    r = subprocess.run([BOXDUMP], input=boxdump_input(html, cmd, ()), capture_output=True, timeout=120)
    if r.returncode != 0:
        return None
    return [int(v) for v in r.stdout.split()]


def theirs(pages):
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
        json.dump([{'html': h, 'width': W, 'height': H, 'points': p} for h, p in pages], f)
    try:
        r = subprocess.run(['node', os.path.join(HERE, 'hit_chromium.js'), f.name], capture_output=True, timeout=1200)
        return json.loads(r.stdout)
    finally:
        os.unlink(f.name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--random', type=int, default=40)
    ap.add_argument('--step', type=int, default=9)
    ap.add_argument('--show', action='store_true')
    ap.add_argument('--limit', type=int, default=8, help='how many differing points --show lists')
    ap.add_argument('--only', metavar='NAME', help='only this page of tests/boxes (no random ones)')
    args = ap.parse_args()
    if args.only:
        args.random = 0
    points = [(x, y) for y in range(1, H, args.step) for x in range(1, W, args.step)]
    pages = []
    folder = os.path.join(HERE, 'boxes')
    for name in sorted(os.listdir(folder)):
        if args.only and name != args.only:
            continue
        if name.endswith('.html') and name not in ('images.html', 'image-limits.html', 'svg-files.html', 'masks.html', 'webfonts.html', 'webfonts-woff2.html'):
            pages.append((name, open(os.path.join(folder, name)).read()))
    rng = random.Random(11)
    for k in range(args.random):
        pages.append(('random %d' % k, random_document(rng)))
    want = theirs([(h, points) for _, h in pages])
    agree = total = 0
    wrong = []
    for (name, html), w in zip(pages, want):
        got = ours(html, points)
        if got is None:
            print('FAIL', name, 'boxdump failed')
            wrong.append(name)
            continue
        same = sum(1 for a, b in zip(got, w) if a == b)
        agree += same
        total += len(points)
        if name in EXACT and same < len(points):
            wrong.append(name)
        if args.show or name.endswith('.html'):
            print('%-14s %5.1f%% of points agree' % (name, 100 * same / len(points)))
            if args.show:
                bad = [(p, a, b) for p, a, b in zip(points, got, w) if a != b][:args.limit]
                for p, a, b in bad:
                    print('   at %s ours %d chromium %d' % (p, a, b))
    print('hit: %.1f%% of %d points agree with Chromium (%d pages)' % (100 * agree / max(total, 1), total, len(pages)))
    if wrong:
        print('FAIL: not every point agrees on %s' % ', '.join(wrong))
        sys.exit(1)


if __name__ == '__main__':
    main()
