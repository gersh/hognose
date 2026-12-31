#!/usr/bin/env python3
"""run_native_tests.py QUICKJS [--seed N] [NAME...]: the script engines as native code against the interpreter alone.

    bazel build -c opt //jsrun //jspage

Runs each of QuickJS-ng's own tests and the benches (jsrun/bench) on `jsrun`, and each page of jsdom/tests/pages on
`jspage`: with the module that was translated, and with a copy of it that has an empty custom section more, which so
runs on the interpreter alone. Then the native one again, stopped after random amounts of fuel, large and small. All must
print the same and exit the same. QUICKJS is as for run_quickjs_tests.py, which compares the results with wasmtime's.

The proofs say that native code is safe, not that it computes what the module does. This test, run_aot_tests.py and
run_native_wasm.py are what says so. BIN names another folder than bazel-bin to take the programs from.
"""
import concurrent.futures
import os
import random
import shutil
import subprocess
import sys
import tempfile

import run_page_tests

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.environ.get('BIN', os.path.join(HERE, '..', 'bazel-bin'))
JSRUN, JSPAGE = os.path.join(BIN, 'jsrun', 'jsrun'), os.path.join(BIN, 'jspage', 'jspage')
BENCH = os.path.join(HERE, '..', 'jsrun', 'bench')
SLICES = [30_000_000, 300_000, 3_000]       # the most fuel at a time
LONGEST = 900                               # seconds


def alone(path, tmp):
    """A copy of module `path` that runs on the interpreter alone, since its sum is another one."""
    copy = os.path.join(tmp, 'alone-' + os.path.basename(path))
    with open(copy, 'wb') as f:
        f.write(open(path, 'rb').read() + b'\0\1\0')
    return copy


def run(command, cwd=None):
    try:
        r = subprocess.run(command, cwd=cwd, capture_output=True, stdin=subprocess.DEVNULL, timeout=LONGEST)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return 'no end', b'', b''


def scripts(root):
    """The commands for each script, given the module and more options."""
    files = []
    for d, _, names in os.walk(os.path.join(root, 'tests')):
        for n in names:
            path = os.path.join(d, n)
            files.append('%s=%s' % (os.path.relpath(path, root), path))
    for n in sorted(os.listdir(os.path.join(root, 'tests'))):
        if n.endswith('.js') and n != 'assert.js':
            yield n, lambda module, more, n=n: [JSRUN, *more, module, *files, '--', 'tests/' + n]
    for n in sorted(os.listdir(BENCH)):
        if n.endswith('.js'):
            yield 'bench/' + n, lambda module, more, n=n: [JSRUN, *more, module, os.path.join(BENCH, n), '--', n]


def page(name, module, more):
    options, tmp = run_page_tests.options(name)
    got = run([JSPAGE, '--tree', *more, *options, module, os.path.join(run_page_tests.PAGES, name)])
    if tmp:
        got += (open(os.path.join(tmp, 'storage'), 'rb').read(),)
        shutil.rmtree(tmp)
    return got


def main():
    args, seed = sys.argv[1:], 1
    if '--seed' in args:
        at = args.index('--seed')
        seed = int(args[at + 1])
        del args[at:at + 2]
    root, only = args[0], args[1:]
    r, bad, count = random.Random(seed), 0, 0
    with tempfile.TemporaryDirectory() as tmp:
        qjs = os.path.join(root, 'build-wasi', 'qjs')
        qjs_alone = alone(qjs, tmp)
        engine = os.path.join(tmp, 'engine.wasm')
        shutil.copy(run_page_tests.ENGINE, engine)
        engine_alone = alone(engine, tmp)
        for e in (engine, engine_alone):
            code, _, err = run([JSPAGE, '--snapshot', e])
            if code != 0:
                print('FAIL  no snapshot of %s: %s' % (e, err.decode()))
                bad += 1
        jobs = [(n, lambda module, more, c=c: run(c({0: qjs, 1: qjs_alone}[module], more))) for n, c in scripts(root)]
        jobs += [('page ' + n, lambda module, more, n=n: page(n, {0: engine, 1: engine_alone}[module], more))
                 for n in sorted(os.listdir(run_page_tests.PAGES)) if n.endswith('.html')]
        jobs = [(n, f, [r.randrange(s // 2, s) for s in SLICES]) for n, f in jobs if not only or any(o in n for o in only)]

        def check(job):
            name, f, slices = job
            want, wrong = f(1, []), []
            for more in [[]] + [['--slice', str(s)] for s in slices]:
                got = f(0, more)
                if got != want:
                    wrong.append((' '.join(more) or 'at once', got))
            return name, want, wrong
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            for name, want, wrong in pool.map(check, jobs):
                count += 1
                bad += bool(wrong)
                print('%s  %s' % ('FAIL' if wrong else 'pass', name), flush=True)
                for how, got in wrong:
                    print('    native, %s: %s\n    alone: %s' % (how, str(got)[-300:], str(want)[-300:]))
    print('%d scripts and pages, %d failed' % (count, bad))
    sys.exit(bad > 0)


if __name__ == '__main__':
    main()
