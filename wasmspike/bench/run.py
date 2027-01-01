#!/usr/bin/env python3
"""Runs each benchmark under wasmspike and under wasmtime (tests/requirements.txt), checks that the
results and instruction counts agree, and prints the time per instruction.

    bazel build -c opt //wasmspike && python3 wasmspike/bench/run.py
"""
import os, subprocess, sys, tempfile, time
import wasmtime

HERE = os.path.dirname(os.path.abspath(__file__))
SPIKE = os.path.join(HERE, '..', '..', 'bazel-bin', 'wasmspike', 'wasmspike')

ok = True
for name in ['loop', 'sieve']:
    wasm = wasmtime.wat2wasm(open(os.path.join(HERE, name + '.wat')).read())
    cfg = wasmtime.Config()
    cfg.consume_fuel = True
    engine = wasmtime.Engine(cfg)
    store = wasmtime.Store(engine)
    store.set_fuel(10**12)
    inst = wasmtime.Instance(store, wasmtime.Module(engine, wasm), [])
    t = time.time()
    want = inst.exports(store)['run'](store) % 2**32
    jit = time.time() - t
    steps = 10**12 - store.get_fuel()
    t = time.time()
    out = subprocess.run([SPIKE], input=wasm, capture_output=True, check=True).stdout.decode()
    spent = time.time() - t
    got = dict(line.split(' ', 1) for line in out.strip().split('\n'))
    same = got.get('result') == str(want) and got.get('steps') == str(steps)
    ok = ok and same
    print('%-6s %11d instructions  wasmspike %.2fs (%.1f ns each)  wasmtime %.3fs  %s'
          % (name, steps, spent, spent * 1e9 / steps, jit, 'agree' if same else 'DIFFER: ' + out))
sys.exit(0 if ok else 1)
