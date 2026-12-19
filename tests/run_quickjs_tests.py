#!/usr/bin/env python3
"""Runs QuickJS-ng's own tests (its tests/*.js) on jsrun, the verified interpreter, and on a
native build of the same QuickJS-ng, and compares them.

    python3 tests/run_quickjs_tests.py QUICKJS [-v] [NAME...]

QUICKJS is a QuickJS-ng checkout with `build-wasi/qjs` (built for wasm32-wasip1, as JS_PLAN.md's
W0 describes) and `build-native/qjs` (an ordinary build). Each test runs as `qjs tests/NAME`
from the checkout three ways: natively, under jsrun with every file of tests/ in its file system,
and, as the reference for the same .wasm, under wasmtime (`pip install wasmtime`) with the
checkout preopened as `/`. A test passes on an engine if it exits 0. jsrun must agree with
wasmtime on the exit status; where the WebAssembly build itself differs from the native one
(no threads, no workers, no host files), the native result is only reported. The tests that
QuickJS's own tests.conf leaves out are left out here too.
"""
import os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
JSRUN = os.path.join(HERE, '..', 'bazel-bin', 'jsrun', 'jsrun')
WASMTIME = '''
import sys, wasmtime
root, args = sys.argv[1], sys.argv[2:]
cfg = wasmtime.WasiConfig(); cfg.argv = ['qjs'] + args; cfg.preopen_dir(root, '/')
e = wasmtime.Engine(); s = wasmtime.Store(e); s.set_wasi(cfg)
l = wasmtime.Linker(e); l.define_wasi()
i = l.instantiate(s, wasmtime.Module.from_file(e, root + '/build-wasi/qjs'))
try:
    i.exports(s)['_start'](s); sys.exit(0)
except wasmtime.ExitTrap as x:
    sys.exit(x.code)
'''


def excluded(root):
    out, on = set(), False
    for line in open(os.path.join(root, 'tests.conf')):
        line = line.strip()
        if line.startswith('['):
            on = line == '[exclude]'
        elif on and line:
            out.add(line)
    return out


def files(root):
    out = []
    for d, _, names in os.walk(os.path.join(root, 'tests')):
        for n in names:
            p = os.path.join(d, n)
            out.append('%s=%s' % (os.path.relpath(p, root), p))
    return out


def main():
    root = sys.argv[1]
    verbose = '-v' in sys.argv
    only = [a for a in sys.argv[2:] if a != '-v']
    skip = excluded(root)
    tests = sorted('tests/' + n for n in os.listdir(os.path.join(root, 'tests')) if n.endswith('.js'))
    tests = [t for t in tests if t not in skip and t != 'tests/assert.js' and (not only or os.path.basename(t) in only)]
    fs = files(root)
    counts = {'all pass': 0, 'wasm fails as wasmtime does': 0, 'differ from wasmtime': 0}
    native_differs = 0
    slow = []
    for t in tests:
        native = subprocess.run([os.path.join(root, 'build-native', 'qjs'), t], cwd=root, capture_output=True, timeout=600)
        start = time.time()
        try:
            ours = subprocess.run([JSRUN, os.path.join(root, 'build-wasi', 'qjs')] + fs + ['--', t],
                                  capture_output=True, timeout=1200, stdin=subprocess.DEVNULL)
            code, err = ours.returncode, ours.stderr.decode(errors='replace')
        except subprocess.TimeoutExpired:
            code, err = 'timeout', ''
        took = time.time() - start
        slow.append((took, t))
        ref = subprocess.run([sys.executable, '-c', WASMTIME, root, t], capture_output=True, timeout=1200,
                             stdin=subprocess.DEVNULL).returncode
        if code == ref == native.returncode == 0:
            kind = 'all pass'
        elif code == ref:
            kind = 'wasm fails as wasmtime does'
        else:
            kind = 'differ from wasmtime'
        counts[kind] += 1
        if ref != native.returncode:
            native_differs += 1
        if kind != 'all pass' or verbose:
            print('%-46s %-28s native %s, wasmtime %s, jsrun %s (%.1fs)' % (t, kind, native.returncode, ref, code, took))
            if kind == 'differ from wasmtime':
                print('    jsrun:  ' + err.strip()[-300:])
    print()
    for k, v in counts.items():
        print('%-10s %d' % (k, v))
    print('%d where the WebAssembly build differs from the native one' % native_differs)
    print('slowest: ' + ', '.join('%s %.1fs' % (os.path.basename(t), s) for s, t in sorted(slow)[-5:]))
    sys.exit(1 if counts['differ from wasmtime'] else 0)


main()
