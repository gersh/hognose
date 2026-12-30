#!/usr/bin/env python3
"""Times scripts on QuickJS-ng under jsrun (the verified interpreter) and natively.

    bazel build -c opt //jsrun && python3 jsrun/bench/run.py QUICKJS [--baseline [FILE]] [--record [FILE]]

QUICKJS is the checkout with build-wasi/qjs and build-native/qjs. Each script runs three times on
each; the best time counts, and the outputs must match. --baseline also prints how many times faster
than the recorded runs this one is, and --record adds it to them (tools/bench_baseline.py).
"""
import argparse, hashlib, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))
import bench_baseline
JSRUN = os.path.join(HERE, '..', '..', 'bazel-bin', 'jsrun', 'jsrun')
ap = argparse.ArgumentParser()
ap.add_argument('quickjs')
bench_baseline.options(ap)
a = ap.parse_args()
root = a.quickjs


def best(cmd):
    t, out = None, None
    for _ in range(3):
        s = time.time()
        r = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL)
        d = time.time() - s
        out = (r.returncode, r.stdout)
        t = d if t is None else min(t, d)
    return t, out


times, same = {}, True
for name in ['startup', 'dom', 'json', 'regex', 'fib']:
    path = os.path.join(HERE, name + '.js')
    ours, out = best([JSRUN, os.path.join(root, 'build-wasi', 'qjs'), path, '--', name + '.js'])
    native, want = best([os.path.join(root, 'build-native', 'qjs'), path])
    print('%-8s jsrun %7.3fs  native %6.3fs  %5.0fx  %s' % (name, ours, native, ours / native, 'same output' if out == want else 'DIFFERENT: %r %r' % (out, want)), flush=True)
    times[name] = {'ours': ours, 'native': native}
    same = same and out == want
if a.baseline:
    bench_baseline.compare(a.baseline, 'jsrun', times)
if a.record and same:
    engine = hashlib.sha256(open(os.path.join(root, 'build-wasi', 'qjs'), 'rb').read()).hexdigest()
    bench_baseline.record(a.record, 'jsrun', times, qjs_sha256=engine)
sys.exit(0 if same else 1)
