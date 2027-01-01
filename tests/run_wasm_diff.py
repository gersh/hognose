#!/usr/bin/env python3
"""Differential execution: random modules from `wasm-tools smith`, run on wasmspec and wasmtime.

    python3 tests/run_wasm_diff.py [--seed N] [--cases N] [-v]

Each module (WebAssembly 2.0 without SIMD, no imports, every item exported, NaNs canonicalized,
loops bounded by `--ensure-termination`) is instantiated on both; then each exported function is
called in turn with zero arguments, and every exported global read after each call. The two must
agree on instantiation, on each call's results or trap (the kind of trap, by its message), and
on the globals. A module over this implementation's limits (memories past 1 GiB) is counted
apart. Exhausting the call stack depends on each engine's limits, so a module stops
being compared once either one exhausts it.

Needs wasmtime (tests/requirements.txt) and wasm-tools
(`cargo install --locked wasm-tools --version 1.264.0`).
"""
import os, random, struct, subprocess, sys, tempfile
import wasmtime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(HERE, '..', 'bazel-bin', 'wasmspec', 'wasmspec')

FLAGS = ['--simd-enabled', 'false', '--relaxed-simd-enabled', 'false', '--threads-enabled', 'false',
         '--tail-call-enabled', 'false', '--memory64-enabled', 'false', '--exceptions-enabled', 'false',
         '--gc-enabled', 'false', '--custom-page-sizes-enabled', 'false', '--wide-arithmetic-enabled', 'false',
         '--extended-const-enabled', 'false', '--shared-everything-threads-enabled', 'false',
         '--custom-descriptors-enabled', 'false', '--branch-hinting-enabled', 'false',
         '--compact-imports-enabled', 'false', '--multibyte-array-access-enabled', 'false',
         '--acquire-release-atomics-enabled', 'false', '--max-memories', '1', '--max-tables', '2',
         '--max-imports', '0', '--export-everything', 'true', '--ensure-termination',
         '--canonicalize-nans', 'true', '--allow-start-export', 'false']

KINDS = [('divide by zero', 'integer divide by zero'), ('integer overflow', 'integer overflow'),
         ('invalid conversion', 'invalid conversion to integer'), ('unreachable', 'unreachable'),
         ('out of bounds memory', 'out of bounds memory access'), ('indirect call type', 'indirect call type mismatch'),
         ('uninitialized element', 'uninitialized element'),
         # wasmtime says "undefined element: out of bounds table access" for both.
         ('undefined element', 'table bounds'), ('out of bounds table', 'table bounds'), ('call stack exhausted', 'exhausted'),
         ('stack overflow', 'exhausted'), ('null reference', 'uninitialized element')]


def kind(msg):
    m = msg.lower()
    for k, v in KINDS:
        if k in m:
            return v
    return 'trap?' + msg[:80]


def to_bits(t, v):
    if t == wasmtime.ValType.i32():
        return v % (1 << 32)
    if t == wasmtime.ValType.i64():
        return v % (1 << 64)
    if t == wasmtime.ValType.f32():
        return None if v != v else struct.unpack('<I', struct.pack('<f', v))[0]
    if t == wasmtime.ValType.f64():
        return None if v != v else struct.unpack('<Q', struct.pack('<d', v))[0]
    if isinstance(v, wasmtime.Val):
        v = v.value
    return 'ref' if v is not None else 0


def same(want, got_hex, t):
    got = int(got_hex, 16)
    if want is None:  # a NaN
        if t == wasmtime.ValType.f32():
            return got & 0x7f800000 == 0x7f800000 and got & 0x7fffff
        return got & 0x7ff0000000000000 == 0x7ff0000000000000 and got & 0xfffffffffffff
    if want == 'ref':
        return got != 0
    return want == got


def smith(rng, more=()):
    seed = bytes(rng.randrange(256) for _ in range(rng.randrange(100, 8000)))
    r = subprocess.run(['wasm-tools', 'smith', *FLAGS, *more], input=seed, capture_output=True)
    return r.stdout if r.returncode == 0 else None


def zero(t):
    if t in (wasmtime.ValType.f32(), wasmtime.ValType.f64()):
        return 0.0
    if t in (wasmtime.ValType.funcref(), wasmtime.ValType.externref()):
        return None
    return 0


def answers(lines):
    run = subprocess.run([SPEC], input=''.join(l + '\n' for l in lines).encode(), capture_output=True, timeout=120)
    return run.stdout.decode(errors='replace').split('\n')


def compare(wasm, answers=answers):
    """None if they agree; else what differs."""
    engine = wasmtime.Engine()
    store = wasmtime.Store(engine)
    # The same limits as ours, so that growing past them fails on both.
    store.set_limits(memory_size=1 << 30, table_elements=10_000_000)
    lines = ['module - ' + wasm.hex()]
    expect = []
    try:
        module = wasmtime.Module(engine, wasm)
    except Exception as e:
        return None  # wasmtime refuses it (limits); W1's fuzz compares validation.
    try:
        inst = wasmtime.Instance(store, module, [])
        expect.append(('module', 'ok', None))
    except Exception as e:
        expect.append(('module', kind(str(e)), None))
        inst = None
    calls = []
    if inst is not None:
        ex = inst.exports(store)
        names = [e.name for e in module.exports]
        funcs = [(n, ex[n]) for n in names if isinstance(ex[n], wasmtime.Func)]
        globs = [(n, ex[n]) for n in names if isinstance(ex[n], wasmtime.Global)]
        for n, f in funcs:
            ty = f.type(store)
            args = [zero(p) for p in ty.params]
            if any(p in (wasmtime.ValType.funcref(), wasmtime.ValType.externref()) for p in ty.params):
                continue
            argbits = ' '.join('0' for _ in args)
            lines.append(('invoke - %s %s' % (n.encode().hex() or '-', argbits)).rstrip())
            try:
                r = f(store, *args)
                n_res = len(ty.results)
                rs = [] if n_res == 0 else [r] if n_res == 1 else list(r)
                expect.append(('call ' + n, 'ok', [(to_bits(t, v), t) for t, v in zip(ty.results, rs)]))
            except Exception as e:
                k = kind(str(e))
                expect.append(('call ' + n, k, None))
                if k == 'exhausted':
                    break
            for g, gl in globs:
                lines.append('get - %s' % (g.encode().hex() or '-'))
                t = gl.type(store).content
                expect.append(('global ' + g, 'ok', [(to_bits(t, gl.value(store)), t)]))
    got = answers(lines)
    for i, (what, k, vals) in enumerate(expect):
        g = got[i] if i < len(got) else '(none)'
        if g == 'exhausted' or k == 'exhausted':
            return None
        if 'for this implementation' in g:
            return 'limited'
        if k == 'ok':
            w = g.split()
            if w[:1] != ['ok'] or (vals is not None and (len(w) != 1 + len(vals) or not all(same(v, x, t) for (v, t), x in zip(vals, w[1:])))):
                return '%s: wasmtime %s, wasmspec %s' % (what, vals, g)
        else:
            if not g.startswith('trap: ') or kind(g[6:]) != k:
                return '%s: wasmtime trap %s, wasmspec %s' % (what, k, g)
    return None


def arg(flag, default):
    return int(sys.argv[sys.argv.index(flag) + 1]) if flag in sys.argv else default


def main():
    rng = random.Random(arg('--seed', 1))
    cases = arg('--cases', 500)
    agree = skipped = limited = 0
    bad = []
    for i in range(cases):
        wasm = smith(rng)
        if wasm is None:
            skipped += 1
            continue
        d = compare(wasm)
        if d is None:
            agree += 1
        elif d == 'limited':
            limited += 1
        else:
            name = os.path.join(os.environ.get('DIFF_OUT', tempfile.gettempdir()), 'diff-%d.wasm' % i)
            open(name, 'wb').write(wasm)
            bad.append('%s: %s' % (name, d))
    for b in bad:
        print(b)
    print('agree %d, differ %d, over our limits %d, smith failed %d' % (agree, len(bad), limited, skipped))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
