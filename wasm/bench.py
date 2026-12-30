#!/usr/bin/env python3
"""Times wasmspec on the spike's benchmarks (wasmspike/bench), against wasmtime's results and
instruction counts (its fuel), and prints the time per instruction.

    bazel build -c opt //wasmspec && python3 wasm/bench.py [--baseline [FILE]] [--record [FILE]]

--baseline also prints how many times faster than the recorded runs this one is, and --record adds
it to them (tools/bench_baseline.py).
"""
import argparse, os, subprocess, sys, time
import wasmtime

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(HERE, '..', 'bazel-bin', 'wasmspec', 'wasmspec')
BENCH = os.path.join(HERE, '..', 'wasmspike', 'bench')
sys.path.insert(0, os.path.join(HERE, '..', 'tools'))
import bench_baseline

ap = argparse.ArgumentParser()
bench_baseline.options(ap)
a = ap.parse_args()
ok, times = True, {}
for name in ['loop', 'sieve']:
    wasm = wasmtime.wat2wasm(open(os.path.join(BENCH, name + '.wat')).read())
    cfg = wasmtime.Config()
    cfg.consume_fuel = True
    engine = wasmtime.Engine(cfg)
    store = wasmtime.Store(engine)
    store.set_fuel(10**12)
    inst = wasmtime.Instance(store, wasmtime.Module(engine, wasm), [])
    want = inst.exports(store)['run'](store) % 2**32
    steps = 10**12 - store.get_fuel()
    script = 'module - %s\ninvoke - %s\n' % (wasm.hex(), b'run'.hex())
    t = time.time()
    out = subprocess.run([SPEC], input=script.encode(), capture_output=True, check=True).stdout.decode()
    spent = time.time() - t
    got = out.split('\n')[1].split()
    same = got[:1] == ['ok'] and int(got[1], 16) == want
    ok = ok and same
    times[name] = {'ours': spent}
    print('%-6s %11d instructions  wasmspec %.2fs (%.1f ns each)  %s'
          % (name, steps, spent, spent * 1e9 / steps, 'agree' if same else 'DIFFER: ' + out))
if a.baseline:
    bench_baseline.compare(a.baseline, 'wasm', times)
if a.record and ok:
    bench_baseline.record(a.record, 'wasm', times)
sys.exit(0 if ok else 1)
