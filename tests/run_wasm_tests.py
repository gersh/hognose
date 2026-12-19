#!/usr/bin/env python3
"""Runs wasmcheck on the WebAssembly 2.0 spec tests' binary modules.

The tests are the spec repository's test/core at tag wg-2.0 (Apache-2.0), turned into JSON and
.wasm files with `wasm-tools json-from-wast`:

    git clone --filter=blob:none --sparse https://github.com/WebAssembly/spec && cd spec
    git sparse-checkout set test/core && git checkout wg-2.0
    for f in test/core/*.wast; do n=$(basename $f .wast); mkdir -p OUT/$n
      wasm-tools json-from-wast $f -o OUT/$n/$n.json --wasm-dir OUT/$n/; done

    python3 tests/run_wasm_tests.py OUT [-v]

Each `module` (and each `assert_unlinkable` or `assert_uninstantiable`, which are valid) must be
valid, each binary `assert_malformed` malformed, and each binary `assert_invalid` invalid. Text
modules (`.wat`) are the text format's tests, and are skipped. SIMD is tested in its own folder,
which isn't run.
"""
import collections, glob, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CHECK = os.path.join(HERE, '..', 'bazel-bin', 'wasmcheck', 'wasmcheck')
WANT = {'module': 'valid', 'assert_unlinkable': 'valid', 'assert_uninstantiable': 'valid',
        'assert_malformed': 'malformed', 'assert_invalid': 'invalid'}

def main():
    root = sys.argv[1]
    verbose = '-v' in sys.argv
    total = collections.Counter()
    passed = collections.Counter()
    failures = []
    for f in sorted(glob.glob(os.path.join(root, '*', '*.json'))):
        d = os.path.dirname(f)
        for c in json.load(open(f))['commands']:
            want = WANT.get(c['type'])
            if want is None or not c.get('filename', '').endswith('.wasm'):
                continue
            wasm = open(os.path.join(d, c['filename']), 'rb').read()
            out = subprocess.run([CHECK], input=wasm, capture_output=True).stdout.decode(errors='replace').strip()
            got = out.split(':', 1)[0]
            total[want] += 1
            if got == want:
                passed[want] += 1
            else:
                failures.append('%s:%d %s %s (expected %r), got %s' % (os.path.basename(f), c['line'], c['type'], c['filename'], c.get('text', ''), out))
    for f in failures if verbose else failures[:40]:
        print(f)
    print()
    for k in ['valid', 'malformed', 'invalid']:
        print('%-10s %5d/%5d' % (k, passed[k], total[k]))
    print('%-10s %5d/%5d' % ('all', sum(passed.values()), sum(total.values())))
    sys.exit(0 if not failures else 1)

main()
