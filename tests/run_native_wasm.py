#!/usr/bin/env python3
"""run_native_wasm.py spec OUT [NAME...] | fuzz [--cases N]: Wasm's own tests, through the translator. Both take [--seed N].

`wasm/aot/translate.py` turns every module here into native code, and `tests/native_modules.py` builds one program of
them all, without proofs. It uses `bazel build -c opt`, or the command in the variable BUILD.

- `spec` runs the scripts of the WebAssembly 2.0 spec tests, as tests/run_wasm_spec.py has them (OUT is its folder), once for
  each module of a script that has translated functions, with that module as native code.
- `fuzz` compares random modules with wasmtime, as tests/run_wasm_diff.py does, and calls their functions with random
  arguments, which must end as on the interpreter alone. It needs what that one needs.

A run gets all its fuel at once, and then little at a time, so that native code stops and goes on in many places.
Functions that the translator leaves to the interpreter, such as those with more than one result, run there.
"""
import collections
import os
import random
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import native_modules
import run_wasm_spec
from reader import F32, F64, I32, I64, Module

SPEC = os.path.join(native_modules.ROOT, 'bazel-bin', 'wasmspec', 'wasmspec')
# Modules with little that the translator leaves to the interpreter.
MOSTLY = ['--multi-value-enabled', 'false', '--reference-types-enabled', 'false', '--min-funcs', '3', '--max-globals', '1',
          '--min-memories', '1']
SLICES = [1, 7, 50, 1000]
VALUES = [0, 1, 2, 3, 7, 8, 31, 32, 33, 64, 255, 65535, 65536, 2 ** 31 - 1, 2 ** 31, 2 ** 32 - 1, 2 ** 32, 2 ** 63 - 1, 2 ** 63,
          2 ** 64 - 1, 0x3f800000, 0x7fc00000, 0x7fa00001, 0xff800000, 0x3ff0000000000000, 0xfff8000000000000, 0x7ff4000000000001]


def answers(program, lines, first=''):
    done = subprocess.run([program], input=(first + ''.join(x + '\n' for x in lines)).encode(), capture_output=True, timeout=900)
    got = done.stdout.decode(errors='replace').split('\n')[:-1]
    return got + ['(no answer: exit %d %s)' % (done.returncode, done.stderr.decode()[-200:])] * (len(lines) - len(got))


def natively(program, k, lines, at, slice_):
    """The answers with the module of line `at`, which is the program's module `k`, as native code."""
    lines = [x.replace('module', 'native', 1) if i == at else x for i, x in enumerate(lines)]
    return answers(program, ['slice %x' % slice_] + lines if slice_ else lines, '%d\n' % k)[1 if slice_ else 0:]


def spec(root, only, r):
    modules, runs = [], []
    for test, lines, checks in run_wasm_spec.scripts(root, only):
        for i, line in enumerate(lines):
            if checks[i]['type'] == 'module':
                b = native_modules.wrapped(bytes.fromhex(line.split()[2]))
                lines[i] = ' '.join(line.split()[:2] + [b.hex()])
                modules.append(b)
                runs.append((test, lines, checks, i))
    program, counts = native_modules.build(modules)
    bad, done, passed = [], collections.Counter(), 0
    for k, (test, lines, checks, at) in enumerate(runs):
        if not counts[k]:
            continue
        done[test] += 1
        for slice_ in (0, r.choice(SLICES)):
            for c, got in zip(checks, natively(program, k, lines, at, slice_)):
                if run_wasm_spec.right(c, got):
                    passed += 1
                else:
                    bad.append('module %d, slice %d: %s' % (at, slice_, run_wasm_spec.failure(test, c, got)))
    print('%d of %d modules have native code, %d functions, in %d scripts' % (sum(done.values()), len(modules), sum(counts), len(done)))
    print('%d answers are right, %d wrong' % (passed, len(bad)))
    return bad


def fuzz(cases, r):
    import run_wasm_diff
    modules = [native_modules.wrapped(b) for b in (run_wasm_diff.smith(r, MOSTLY) for _ in range(cases)) if b]
    program, counts = native_modules.build(modules)
    bad, agree, calls = [], 0, 0
    for k, b in enumerate(modules):
        if not counts[k]:
            continue
        slice_ = r.choice([0] + SLICES)
        d = run_wasm_diff.compare(b, lambda lines: natively(program, k, lines, 0, slice_))
        if d not in (None, 'limited'):
            bad.append('module %d, slice %d: %s' % (k, slice_, d))
        agree += d is None
        m, script = Module(b), ['module - ' + b.hex()]
        names = [(n, f) for n, f in native_modules.exports(b) if all(t in (I32, I64, F32, F64) for t in m.type(f)[0])]
        for _ in range(4):
            for name, f in names:
                script.append(' '.join(['invoke - %s' % (name.hex() or '-')] + [
                    '%x' % ((r.choice(VALUES) if r.random() < 0.7 else r.getrandbits(64)) % 2 ** (32 if t in (I32, F32) else 64))
                    for t in m.type(f)[0]]))
        want = answers(SPEC, script)
        for slice_ in (0, r.choice(SLICES)):
            for x, a, got in zip(script, want, natively(program, k, script, 0, slice_)):
                calls += 1
                if a != got:
                    bad.append('module %d, slice %d: %s: alone %s, natively %s' % (k, slice_, x[:200], a, got))
                    break
    print('%d of %d modules have native code, %d functions; %d agree with wasmtime' % (sum(map(bool, counts)), len(modules), sum(counts), agree))
    print('%d answers compared with those of the interpreter alone' % calls)
    return bad


def main():
    args = sys.argv[1:]

    def flag(name, default):
        if name not in args:
            return default
        i = args.index(name)
        value = int(args[i + 1])
        del args[i:i + 2]
        return value
    r, cases = random.Random(flag('--seed', 1)), flag('--cases', 400)
    if args[:1] == ['spec'] and len(args) > 1:
        bad = spec(args[1], args[2:], r)
    elif args == ['fuzz']:
        bad = fuzz(cases, r)
    else:
        sys.exit(__doc__)
    for x in bad[:60]:
        print('FAIL', x)
    print('%d failed' % len(bad) if bad else 'all pass')
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
