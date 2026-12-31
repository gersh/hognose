#!/usr/bin/env python3
"""Runs the WebAssembly 2.0 spec tests' modules and calls on wasmspec.

The tests come as JSON and .wasm files, as tests/run_wasm_tests.py describes (OUT is that
folder). For each .wast file this writes a wasmspec script of its modules, registrations and
calls, runs it, and checks each answer:

    python3 tests/run_wasm_spec.py OUT [-v] [NAME...]

- `module`: must instantiate (and its start function return).
- `assert_return`: the results must be the expected values (bit for bit, except the NaN patterns
  nan:canonical and nan:arithmetic).
- `assert_trap`, `assert_exhaustion`: must trap, with the expected message (one a prefix of the
  other: the tests sometimes add detail, like "uninitialized element 2").
- `assert_unlinkable`, `assert_uninstantiable`: must fail to link, or trap while instantiating.
- `action`, `register`: must succeed.

`assert_malformed` and `assert_invalid` are run_wasm_tests.py's.
"""
import collections, glob, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(HERE, '..', 'bazel-bin', 'wasmspec', 'wasmspec')


def bits(v):
    t, x = v['type'], v.get('value')
    if t in ('funcref', 'externref'):
        if x == 'null':
            return 0
        return int(x) + 1
    n = int(x)
    width = 32 if t in ('i32', 'f32') else 64
    return n % (1 << width)


def matches(v, got):
    t, x = v['type'], v.get('value')
    if isinstance(x, str) and x.startswith('nan:'):
        if t == 'f32':
            exp, frac, quiet = 0x7f800000, 0x007fffff, 0x00400000
        else:
            exp, frac, quiet = 0x7ff0000000000000, 0x000fffffffffffff, 0x0008000000000000
        if got & exp != exp or got & frac == 0:
            return False
        if x == 'nan:canonical':
            return got & frac == quiet
        return got & quiet != 0
    if t == 'funcref' and x != 'null':
        return got != 0
    return got == bits(v)


def name(n):
    return n.encode().hex() if n else '-'


def module_name(c):
    return name(c.get('module') or c.get('name'))


def action_line(a):
    if a['type'] == 'get':
        return 'get %s %s' % (module_name(a), (a['field'].encode().hex() or '-'))
    args = ' '.join('%x' % bits(v) for v in a.get('args', []))
    return ('invoke %s %s %s' % (module_name(a), (a['field'].encode().hex() or '-'), args)).rstrip()


def same_message(want, got):
    return got.startswith(want) or want.startswith(got)


def scripts(root, only=()):
    """For each .wast file: its name, a wasmspec script of it, and the command of the JSON behind each line."""
    for f in sorted(glob.glob(os.path.join(root, '*', '*.json'))):
        test = os.path.basename(f)[:-5]
        if only and test not in only:
            continue
        d = os.path.dirname(f)
        lines, checks = [], []
        for c in json.load(open(f))['commands']:
            t = c['type']
            if t in ('module', 'assert_unlinkable', 'assert_uninstantiable', 'assert_trap') and 'filename' in c:
                fn = c['filename'] if c['filename'].endswith('.wasm') else c.get('binary_filename', '')
                if not fn.endswith('.wasm'):
                    continue
                hexed = open(os.path.join(d, fn), 'rb').read().hex()
                lines.append('module %s %s' % (name(c.get('name')) if t == 'module' else '-', hexed))
            elif t == 'register':
                lines.append('register %s %s' % (c['as'].encode().hex(), name(c.get('name'))))
            elif t in ('assert_return', 'assert_trap', 'assert_exhaustion', 'action'):
                lines.append(action_line(c['action']))
            else:
                continue
            checks.append(c)
        yield test, lines, checks


def right(c, got):
    """Whether `got` is what command `c` must answer."""
    t = c['type']
    if t == 'module' or t == 'register' or t == 'action':
        return got.startswith('ok')
    if t == 'assert_return':
        words = got.split()
        want = c['expected']
        return words[:1] == ['ok'] and len(words) == 1 + len(want) and all(
            matches(v, int(w, 16)) for v, w in zip(want, words[1:]))
    if t == 'assert_exhaustion':
        return got == 'exhausted'
    if t == 'assert_unlinkable':
        return got.startswith('unlinkable')
    # assert_trap and assert_uninstantiable
    return got.startswith('trap: ') and same_message(c['text'], got[6:])


def failure(test, c, got):
    what = c.get('expected', c.get('text', ''))
    return '%s:%d %s %s: want %s, got %s' % (
        test, c['line'], c['type'], c.get('action', {}).get('field', c.get('filename', '')), what, got[:200])


def main():
    root = sys.argv[1]
    verbose = '-v' in sys.argv
    only = [a for a in sys.argv[2:] if a != '-v']
    total = collections.Counter()
    passed = collections.Counter()
    failures = []
    for test, lines, checks in scripts(root, only):
        run = subprocess.run([SPEC], input=''.join(l + '\n' for l in lines).encode(), capture_output=True)
        answers = run.stdout.decode(errors='replace').split('\n')
        for i, c in enumerate(checks):
            got = answers[i] if i < len(answers) else '(no answer: exit %d %s)' % (run.returncode, run.stderr[-200:])
            total[c['type']] += 1
            if right(c, got):
                passed[c['type']] += 1
            else:
                failures.append(failure(test, c, got))
    for x in failures if verbose else failures[:60]:
        print(x)
    print()
    for k in sorted(total):
        print('%-22s %6d/%6d' % (k, passed[k], total[k]))
    print('%-22s %6d/%6d' % ('all', sum(passed.values()), sum(total.values())))
    sys.exit(0 if not failures else 1)


if __name__ == '__main__':
    main()
