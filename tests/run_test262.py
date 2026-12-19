#!/usr/bin/env python3
"""Runs a slice of test262 on QuickJS-ng under jsrun (the verified interpreter) and natively.

    python3 tests/run_test262.py QUICKJS TEST262 [DIR...] [-j N] [-v]

QUICKJS is the QuickJS-ng checkout with build-wasi/qjs and build-native/qjs; TEST262 a checkout
of tc39/test262 at the commit QuickJS-ng pins; DIRs are folders under TEST262/test (all of
test/ by default). A sparse, shallow checkout is enough:

    git init test262 && cd test262 && git remote add origin https://github.com/tc39/test262
    git config core.sparseCheckout true
    printf 'harness/\ntest/built-ins/JSON/\n...\n' > .git/info/sparse-checkout
    git fetch --depth 1 --filter=blob:none origin e4fbf57745c6aae3d1f12f181ecef78b1665d812
    git checkout FETCH_HEAD

Each test is put together as test262's own runners do: the harness files (assert.js, sta.js,
doneprintHandle.js for async tests, and the test's includes), then the test, with 'use strict'
first for strict-only tests. It runs once, as a script; module tests are skipped. A test passes
if it exits 0, or for a negative test if it fails with the expected error, or for an async test
if it prints Test262:AsyncTestComplete. Both engines run every test, and the point is that they
agree: QuickJS-ng's own failures (it isn't a complete engine) count against neither.
"""
import collections, concurrent.futures, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
JSRUN = os.path.join(HERE, '..', 'bazel-bin', 'jsrun', 'jsrun')


def meta(src):
    m = re.search(r'/\*---(.*?)---\*/', src, re.S)
    text = m.group(1) if m else ''
    flags = re.search(r'flags:\s*\[(.*?)\]', text)
    includes = re.search(r'includes:\s*\[(.*?)\]', text, re.S)
    inc_list = [x.strip() for x in includes.group(1).split(',') if x.strip()] if includes else []
    if not includes:
        block = re.search(r'includes:\s*\n((?:\s*-\s*\S+\s*\n)+)', text)
        if block:
            inc_list = re.findall(r'-\s*(\S+)', block.group(1))
    neg = re.search(r'negative:\s*\n\s*phase:\s*(\w+)\s*\n\s*type:\s*(\w+)', text)
    return ([f.strip() for f in flags.group(1).split(',')] if flags else [], inc_list,
            (neg.group(1), neg.group(2)) if neg else None)


def judge(r, flags, neg):
    out = r.stdout.decode(errors='replace')
    err = r.stderr.decode(errors='replace')
    if neg:
        return r.returncode != 0 and neg[1] in out + err
    if 'async' in flags:
        return 'Test262:AsyncTestComplete' in out and 'Test262:AsyncTestFailure' not in out
    return r.returncode == 0


def run_one(args):
    root, t262, path, tmp = args
    src = open(path, encoding='utf-8', errors='replace').read()
    flags, includes, neg = meta(src)
    if 'module' in flags:
        return path, 'module', None, None
    if 'raw' in flags:
        whole = src
    else:
        parts = ['"use strict";\n'] if 'onlyStrict' in flags else []
        names = ['assert.js', 'sta.js'] + (['doneprintHandle.js'] if 'async' in flags else []) + includes
        for n in names:
            parts.append(open(os.path.join(t262, 'harness', n), encoding='utf-8').read())
        parts.append(src)
        whole = '\n'.join(parts)
    f = os.path.join(tmp, re.sub(r'[^A-Za-z0-9]', '_', os.path.relpath(path, t262)))
    open(f, 'w', encoding='utf-8').write(whole)
    results = []
    for cmd in ([JSRUN, '--fuel', '20000000000', os.path.join(root, 'build-wasi', 'qjs'), 't.js=' + f, '--', 't.js'],
                [os.path.join(root, 'build-native', 'qjs'), f]):
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
            results.append(judge(r, flags, neg))
        except subprocess.TimeoutExpired:
            results.append(None)
    os.unlink(f)
    return path, 'ran', results[0], results[1]


def main():
    root, t262 = sys.argv[1], sys.argv[2]
    jobs = int(sys.argv[sys.argv.index('-j') + 1]) if '-j' in sys.argv else 4
    rest = [a for i, a in enumerate(sys.argv[3:]) if not a.startswith('-') and sys.argv[2 + i] != '-j']
    dirs = rest or ['.']
    paths = []
    for d in dirs:
        for dp, _, names in os.walk(os.path.join(t262, 'test', d)):
            paths += [os.path.join(dp, n) for n in names if n.endswith('.js') and '_FIXTURE' not in n]
    paths.sort()
    tmp = tempfile.mkdtemp()
    by = collections.defaultdict(collections.Counter)
    differ = []
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        for path, kind, ours, native in pool.map(run_one, [(root, t262, p, tmp) for p in paths]):
            group = '/'.join(os.path.relpath(path, os.path.join(t262, 'test')).split('/')[:2])
            c = by[group]
            if kind == 'module':
                c['module (skipped)'] += 1
                continue
            c['tests'] += 1
            c['jsrun passes'] += ours is True
            c['native passes'] += native is True
            if ours == native:
                c['agree'] += 1
            else:
                differ.append('%s: jsrun %s, native %s' % (os.path.relpath(path, t262), ours, native))
    for d in differ if '-v' in sys.argv else differ[:40]:
        print(d)
    total = collections.Counter()
    print('\n%-34s %7s %8s %8s %8s %8s' % ('', 'tests', 'jsrun', 'native', 'agree', 'modules'))
    for g in sorted(by):
        c = by[g]
        total.update(c)
        print('%-34s %7d %8d %8d %8d %8d' % (g, c['tests'], c['jsrun passes'], c['native passes'], c['agree'], c['module (skipped)']))
    print('%-34s %7d %8d %8d %8d %8d' % ('all', total['tests'], total['jsrun passes'], total['native passes'], total['agree'], total['module (skipped)']))


main()
