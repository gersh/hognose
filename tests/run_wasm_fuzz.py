#!/usr/bin/env python3
"""Differential fuzz of wasmcheck against wasm-tools (`wasm-tools validate --features=wasm2,-simd`).

Mutates modules from the spec tests (see run_wasm_tests.py for making OUT) and, if given,
others such as QuickJS's, and checks that wasmcheck and wasm-tools accept the same ones.
wasm-tools doesn't say whether a module is malformed or invalid, so only acceptance is
compared. A module wasm-tools refuses for one of its implementation limits (a module that is
valid by the specification) is counted apart, not as a disagreement.

    python3 tests/run_wasm_fuzz.py OUT [--seed N] [--cases N] [--smith] [extra.wasm ...]

With --smith, half the cases are instead random modules from `wasm-tools smith` (WebAssembly 2.0
features only), half of those with invalid functions in them, and some of those mutated too.
"""
import glob, json, os, random, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CHECK = os.path.join(HERE, '..', 'bazel-bin', 'wasmcheck', 'wasmcheck')

def arg(name, default):
    if name in sys.argv:
        return int(sys.argv[sys.argv.index(name) + 1])
    return default

def corpus(root, extra):
    mods = []
    for f in sorted(glob.glob(os.path.join(root, '*', '*.json'))):
        d = os.path.dirname(f)
        for c in json.load(open(f))['commands']:
            if c.get('filename', '').endswith('.wasm'):
                mods.append(open(os.path.join(d, c['filename']), 'rb').read())
    big = [open(p, 'rb').read() for p in extra]
    return mods, big

def leb(n):
    out = bytearray()
    while True:
        b = n & 0x7f
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)

def mutate(rng, m):
    m = bytearray(m)
    for _ in range(rng.choice([1, 1, 1, 2, 3])):
        if len(m) <= 8:
            m += bytes([rng.randrange(256)])
            continue
        i = rng.randrange(8, len(m))
        r = rng.random()
        if r < 0.35:
            m[i] = rng.randrange(256)
        elif r < 0.5:
            m[i] ^= 1 << rng.randrange(8)
        elif r < 0.6:
            m[i] = rng.choice([0x00, 0x01, 0x0b, 0x7f, 0x80, 0xff, 0x40, 0x41, 0x60, 0x70, 0x6f, 0xfc, 0x20])
        elif r < 0.7:
            m.insert(i, rng.randrange(256))
        elif r < 0.8:
            del m[i:i + rng.randrange(1, 4)]
        elif r < 0.87:
            m[i:i + 1] = leb(rng.choice([0, 1, 2, 63, 64, 127, 128, 0xffff, 2**32 - 1, rng.randrange(2**32)]))
        elif r < 0.93:
            del m[i:]
        else:
            j = rng.randrange(8, len(m))
            m[i:i] = m[j:j + rng.randrange(1, 16)]
    return bytes(m)

SMITH = ['--simd-enabled', 'false', '--relaxed-simd-enabled', 'false', '--gc-enabled', 'false',
         '--exceptions-enabled', 'false', '--threads-enabled', 'false', '--memory64-enabled', 'false',
         '--tail-call-enabled', 'false', '--custom-page-sizes-enabled', 'false',
         '--extended-const-enabled', 'false', '--wide-arithmetic-enabled', 'false',
         '--shared-everything-threads-enabled', 'false', '--custom-descriptors-enabled', 'false',
         '--branch-hinting-enabled', 'false', '--compact-imports-enabled', 'false',
         '--multibyte-array-access-enabled', 'false', '--acquire-release-atomics-enabled', 'false',
         '--max-memories', '1']

def smith(rng):
    seed = bytes(rng.randrange(256) for _ in range(rng.randrange(100, 20000)))
    flags = SMITH + (['--allow-invalid-funcs', 'true'] if rng.random() < 0.5 else [])
    r = subprocess.run(['wasm-tools', 'smith'] + flags, input=seed, capture_output=True)
    return r.stdout if r.returncode == 0 else None

LIMITS = ('limit', 'too many', 'exceeds', 'too large', 'out of bounds')

def main():
    root = sys.argv[1]
    extra = [a for a in sys.argv[2:] if a.endswith('.wasm') or os.path.basename(a) == 'qjs']
    seed, cases = arg('--seed', 1), arg('--cases', 2000)
    rng = random.Random(seed)
    mods, big = corpus(root, extra)
    agree = limited = 0
    bad = []
    accepted = 0
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'case.wasm')
        for n in range(cases):
            m = None
            if '--smith' in sys.argv and rng.random() < 0.5:
                m = smith(rng)
                if m is not None and rng.random() < 0.3:
                    m = mutate(rng, m)
            if m is None:
                base = rng.choice(big) if big and rng.random() < 0.1 else rng.choice(mods)
                m = mutate(rng, base)
            open(path, 'wb').write(m)
            ours = subprocess.run([CHECK], input=m, capture_output=True).stdout.decode(errors='replace').strip()
            ref = subprocess.run(['wasm-tools', 'validate', '--features=wasm2,-simd', path], capture_output=True)
            theirs = ref.returncode == 0
            mine = ours.startswith('valid')
            accepted += mine
            if mine == theirs:
                agree += 1
            elif mine and any(w in ref.stderr.decode(errors='replace') for w in LIMITS):
                limited += 1
            else:
                bad.append((n, ours, ref.stderr.decode(errors='replace').strip().split('\n')[0], m))
    for n, ours, theirs, m in bad[:20]:
        name = os.path.join(HERE, 'fuzz-%d-%d.wasm' % (seed, n))
        open(name, 'wb').write(m)
        print('case %d: wasmcheck %r, wasm-tools %r (%s)' % (n, ours, theirs or 'valid', name))
    print('seed %d: %d cases, %d agree, %d refused by a wasm-tools limit, %d disagree; %d accepted'
          % (seed, cases, agree, limited, len(bad), accepted))
    sys.exit(1 if bad else 0)

main()
