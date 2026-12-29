#!/usr/bin/env python3
"""Differential test of selectors against Chromium: cssdump --match on random pages and random
selectors that nest functional pseudo-classes (`:is()`, `:where()`, `:not()`, `:has()`,
`:nth-child(of)`) with whole complex selectors inside; and cssdump's cascade on pairs of rules,
which compares their specificities.

  tests/run_selector_tests.py [--runs N] [--seed S] [--binary PATH]
"""
import argparse
import json
import os
import random
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Tags whose nesting the HTML parser keeps as written, one of them a custom element's.
TAGS = ['div', 'span', 'section', 'em', 'b', 'x-a']
CLASSES = ['a', 'b', 'c', 'd']
IDS = ['x', 'y']
CONTROLS = ['<input>', '<input required>', '<input type=checkbox checked>', '<input type=radio>',
            '<input disabled>', '<input placeholder=p>', '<input readonly value=v>', '<textarea></textarea>',
            '<button>b</button>', '<select><option>1<option selected>2</select>',
            '<fieldset disabled><legend><input></legend><input></fieldset>', '<input type=email value=q>',
            '<details><summary>s</summary></details>', '<progress></progress>', '<a href=#>l</a>']
SIMPLE = [':first-child', ':last-child', ':only-child', ':empty', ':root', ':first-of-type',
          ':last-of-type', ':only-of-type', ':nth-child(2n+1)', ':nth-child(even)', ':nth-last-child(2)',
          ':nth-of-type(2)', ':nth-child(-n + 3)', ':scope', ':any-link', ':hover', ':target']
FORMS = [':required', ':optional', ':checked', ':disabled', ':enabled', ':read-only', ':read-write',
         ':placeholder-shown', ':indeterminate', ':valid', ':invalid', ':defined', ':link']
# What a forgiving list drops and another is invalid for.
WRONG = [':nope', '::before', '', '1a', '.a >', ':is(.a', '> .a', '.a,', ':not()', ':has()', 'a:nope(b)']


def page(rng):
    def inside(depth):
        out = []
        for _ in range(rng.randint(0 if depth else 2, 5 if depth < 4 else 0)):
            r = rng.random()
            if r < 0.1:
                out.append('t')
            elif r < 0.25:
                out.append(rng.choice(CONTROLS))
            else:
                a = ''
                if rng.random() < 0.15:
                    a += ' id=' + rng.choice(IDS)
                if rng.random() < 0.6:
                    a += ' class="%s"' % ' '.join(rng.sample(CLASSES, rng.randint(1, 2)))
                if rng.random() < 0.15:
                    a += ' data-x=' + rng.choice(['u', 'v'])
                t = rng.choice(TAGS)
                out.append(f'<{t}{a}>{inside(depth + 1)}</{t}>')
        return ''.join(out)
    return '<!DOCTYPE html><html><head></head><body>' + inside(0) + '</body></html>'


def compound(rng, deep, in_has):
    head = rng.choice(TAGS + ['*', 'input']) if rng.random() < 0.35 else ''
    rest = []
    for _ in range(rng.choice([0, 1, 1, 2]) if head else rng.choice([1, 1, 2])):
        r = rng.random()
        if r < 0.35:
            rest.append('.' + rng.choice(CLASSES))
        elif r < 0.4:
            rest.append('#' + rng.choice(IDS))
        elif r < 0.45:
            rest.append(rng.choice(['[data-x]', '[data-x=u]', '[class~="a"]']))
        elif r < 0.55:
            rest.append(rng.choice(SIMPLE))
        elif r < 0.6:
            rest.append(rng.choice(FORMS))
        elif deep > 0:
            f = rng.choice(['is', 'where', 'not', 'not', 'has', 'has', 'nth-child', 'nth-last-child'])
            if f == 'has' and in_has and rng.random() < 0.95:
                f = 'is'
            args = [complex_(rng, deep - 1, in_has or f == 'has', f == 'has') for _ in range(rng.choice([1, 1, 2]))]
            if rng.random() < 0.06:
                args.insert(rng.randint(0, len(args)), rng.choice(WRONG))
            args = rng.choice([',', ', ']).join(args)
            rest.append(f':{f}({rng.choice(["1", "2n", "odd", "-n+2"])} of {args})' if 'nth' in f else f':{f}({args})')
        else:
            rest.append('.' + rng.choice(CLASSES))
    return head + ''.join(rest)


def complex_(rng, deep, in_has=False, relative=False):
    s = rng.choice(['> ', '+ ', '~ ', '>']) if relative and rng.random() < 0.5 else ''
    s += compound(rng, deep, in_has)
    for _ in range(rng.choice([0, 0, 0, 1, 1, 2])):
        s += rng.choice([' ', ' ', ' > ', ' + ', ' ~ ', '>', '~']) + compound(rng, deep, in_has)
    return s


def chromium(query):
    r = subprocess.run(['node', os.path.join(ROOT, 'tests/selectors_chromium.js')], input=json.dumps(query),
                       capture_output=True, text=True, timeout=1800, check=True)
    return json.loads(r.stdout)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--runs', type=int, default=3000)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--binary', default=os.path.join(ROOT, 'bazel-bin/cssdump/cssdump'))
    ap.add_argument('--failures', type=int, default=5)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    pages = [page(rng) for _ in range(max(args.runs // 20, 1))]
    match = [(rng.choice(pages), complex_(rng, rng.choice([0, 1, 2, 3]))) for _ in range(args.runs)]
    win = []
    for _ in range(args.runs // 2):
        a, b = complex_(rng, 2), complex_(rng, 2)
        win.append((rng.choice(pages), a + '{display:table-cell}' + b + '{display:list-item}'))
    want = chromium({'match': match, 'win': win})
    failed = found = invalid = 0

    def fail(kind, html, what, w, g):
        nonlocal failed
        failed += 1
        if failed <= args.failures:
            print(f'FAIL {kind}: {what}\n  page {html}\n  want {w}\n  got  {g}')
    for (html, selector), w in zip(match, want['match']):
        r = subprocess.run([args.binary, '--match', selector], input=html.encode(), capture_output=True)
        text = r.stdout.decode()
        got = None if text.strip() == 'invalid' else [int(x) for x in text.split()]
        found += bool(w)
        invalid += w is None
        if r.returncode != 0 or got != w:
            fail('match', html, selector, w, got)
    both = ('table-cell', 'list-item')
    for (html, css), w in zip(win, want['win']):
        styled = html.replace('<head>', '<head><style>' + css + '</style>')
        r = subprocess.run([args.binary], input=styled.encode(), capture_output=True)
        lines = [x.strip() for x in r.stdout.decode().splitlines() if '<style>' not in x]
        # Chromium computes another `display` for the root and in and around form controls.
        w = [x if x in both and any(y.startswith(f'<{t}>') for t in TAGS) else '' for x, y in zip(w, lines)]
        got = [x.split(' ')[1] if x.split(' ')[1] in both and any(x.startswith(f'<{t}>') for t in TAGS) else ''
               for x in lines]
        if r.returncode != 0 or got != w:
            fail('cascade', html, css, w, got)
    total = len(match) + len(win)
    print(f'{found} of {len(match)} selectors match something, {invalid} are invalid')
    print(f'{total - failed}/{total} selector tests passed')
    sys.exit(0 if failed == 0 else 1)


if __name__ == '__main__':
    main()
