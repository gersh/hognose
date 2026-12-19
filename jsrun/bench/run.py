#!/usr/bin/env python3
"""Times scripts on QuickJS-ng under jsrun (the verified interpreter) and natively.

    bazel build -c opt //jsrun && python3 jsrun/bench/run.py QUICKJS

QUICKJS is the checkout with build-wasi/qjs and build-native/qjs. Each script runs three times on
each; the best time counts, and the outputs must match.
"""
import os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
JSRUN = os.path.join(HERE, '..', '..', 'bazel-bin', 'jsrun', 'jsrun')
root = sys.argv[1]


def best(cmd):
    t, out = None, None
    for _ in range(3):
        s = time.time()
        r = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL)
        d = time.time() - s
        out = (r.returncode, r.stdout)
        t = d if t is None else min(t, d)
    return t, out


for name in ['startup', 'dom', 'json', 'regex', 'fib']:
    path = os.path.join(HERE, name + '.js')
    ours, a = best([JSRUN, os.path.join(root, 'build-wasi', 'qjs'), path, '--', name + '.js'])
    native, b = best([os.path.join(root, 'build-native', 'qjs'), path])
    print('%-8s jsrun %7.3fs  native %6.3fs  %5.0fx  %s' % (name, ours, native, ours / native, 'same output' if a == b else 'DIFFERENT: %r %r' % (a, b)))
