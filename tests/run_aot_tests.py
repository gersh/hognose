#!/usr/bin/env python3
"""run_aot_tests.py [CASES | --planted BAZEL]: runs the module of the translator's tests as native code, and compares.

`aotcheck` runs each call of a script on wasm/aot/tests/small.wasm in several ways: on the interpreter alone, on the
interpreter with functions compiled when they first run, and with its functions as native code, given much fuel or very
little at a time. All must give the same results and traps, the same memory and globals, and the same host calls. The
interpreter is compared with wasmtime by run_wasm_diff.py. Then come modules that native code must not run, or that
must trap: a changed module, and one with an invalid function.

Of most functions the proofs don't say what they compute. So `--planted BAZEL` puts bugs in the translator that the proofs
rightly accept, one at a time, builds `aotcheck` with BAZEL, and checks that these tests fail. Then come bugs in the
functions of `exact.py`, which are proved to compute what their Wasm does: those builds must fail. BAZEL may be a program that
takes its place. Run it on a clean tree.
"""
import os
import random
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT + '/wasm/aot')
sys.dont_write_bytecode = True
from reader import F32, F64, I32, I64, Module, leb

MODULE = ROOT + '/wasm/aot/tests/small.wasm'
CHECK = os.environ.get("CHECK", ROOT + "/bazel-bin/aotcheck/aotcheck")
WAYS = [('alone', 1 << 40), ('lazy', 1 << 40), ('lazy', 97), ('native', 1 << 40), ('native', 1000), ('native', 97), ('native', 23), ('native', 1)]

# Those that the proofs accept, for the tests to catch. The first two spare the functions that are proved to compute what
# their Wasm does.
SPARED = 'self.f in self.crates.exact.functions'
PLANTED = [
    ('unsigned less is greater', '            t, name = BINARY[op]\n',
     "            t, name = BINARY[op]\n            name = name if %s else name.replace('lt_u', 'gt_u')\n" % SPARED),
    ('an operand is not copied before its local is set', '                self.settle(i)\n',
     '                if %s:\n                    self.settle(i)\n' % SPARED),
    ('a saved frame loses a local', '        bits = self.live.get(at, -1)\n',
     '        bits = self.live.get(at, -1)\n        bits = bits & ~4 if bits > 0 else bits\n'),
    ('a call that has begun is made again after a pause', '% (at, after, args)', '% (at, at, args)'),
    ('a loop that is entered after a pause gets a wrong local', "'v[%d]' % i", "'v[%d]' % (i - (i > 0 and i == len(self.locals) - 1))"),
    ('a pause on the way to a loop that is entered', "tick = '(entering || %s)' % tick", 'pass'),
]
# And those that the proofs refuse, in the functions with a claim.
REFUSED = [
    ('unsigned less and greater are swapped', "'eq ne lt_s lt_u gt_s gt_u le_s", "'eq ne lt_s gt_u gt_s lt_u le_s"),
    ('an operand is not copied before its local is set, anywhere', '                self.settle(i)\n', ''),
    ('the sign of a byte is taken from 16 bits', "'ld8s': ('ld8', 'i32_ext8')", "'ld8s': ('ld8', 'i32_ext16')"),
    ('a value is stored 4 bytes off', "STORE[op], a.word(), off,", "STORE[op], a.word(), off + 4,"),
    ('a branch is taken when its condition is 0', "'if %s { %s }' % (test, self.branch(", "'if !(%s) { %s }' % (test, self.branch("),
]

INTS = [0, 1, 2, 3, 7, 8, 31, 32, 33, 63, 64, 100, 255, 256, 0x7fff, 0x8000, 0xffff, 0x10000]
VALUES = {
    I32: INTS + [0x7fffffff, 0x80000000, 0x80000001, 0xffffffff, 0xfffffffe, 0x12345678],
    I64: INTS + [2 ** 31, 2 ** 32 - 1, 2 ** 32, 2 ** 63 - 1, 2 ** 63, 2 ** 64 - 1, 0x123456789abcdef0],
    F32: [struct.unpack('<I', struct.pack('<f', x))[0] for x in (0.0, -0.0, 1.0, -1.5, 2.5, 3.5, 1e10, -1e20, 2147483648.0, 1e-40)]
         + [0x7f800000, 0xff800000, 0x7fc00000, 0x7fa00001, 0xffc00000],
    F64: [struct.unpack('<Q', struct.pack('<d', x))[0] for x in (0.0, -0.0, 1.0, -1.5, 2.5, 0.1, 2147483647.5, -2147483649.0, 1e19, 1e300, 5e-324)]
         + [0x7ff0000000000000, 0xfff0000000000000, 0x7ff8000000000000, 0x7ff4000000000001],
}
ADDRESSES = [0, 1, 16, 17, 20, 24, 100, 65500, 65520, 65527, 65528, 65532, 65535, 65536, 0x7fffffff, 0xfffffff0, 0xffffffff]


def exports(b):
    """The exported functions' names and numbers."""
    i, out = 8, {}
    while i < len(b):
        kind = b[i]
        n, i = leb(b, i + 1)
        end = i + n
        if kind == 7:
            count, i = leb(b, i)
            for _ in range(count):
                n, i = leb(b, i)
                name, i = b[i:i + n].decode(), i + n
                what = b[i]
                f, i = leb(b, i + 1)
                if what == 0:
                    out[name] = f
        i = end
    return out


def calls(m, names, r, cases):
    """The script's calls. Each name is that of an exported function."""
    out = []

    def call(name, *args):
        out.append('call %s %s' % (name, ' '.join('%x' % a for a in args)))
    for name, f in names.items():
        params = m.type(f)[0]
        if name[0] in 'nm' and name[1:].isalnum() and all(c in '0123456789abcdef' for c in name[1:]):
            for _ in range(cases):
                call(name, *[r.choice(VALUES[t]) if r.random() < 0.8 else r.getrandbits(64 if t in (I64, F64) else 32) for t in params])
            if name[0] == 'm':
                for a in ADDRESSES:
                    call(name, a, *[r.choice(VALUES[t]) for t in params[1:]])
    small = [0, 1, 2, 3, 5, 9]
    for n in small + [1000, 100000]:
        call('sum', n)
    for n in small:
        for k in small:
            call('nested', n, 7 * k)
    for n in list(range(12)) + [2 ** 32 - 1]:
        call('table', n)
        call('indirect', n, 40 + n)
        call('indirect64', n, 2 ** 40 + n)
        call('indirect0', n, 3 * n)
    for x in (0, 1, 5, 10, 11, 100, 2 ** 32 - 1, 2 ** 32 - 2, 2 ** 31):
        for y in VALUES[F64]:
            call('ifs', x, y)
    for n in (0, 1, 2, 10, 17):
        call('fib', n)
    # Around the depth where native code leaves the rest to the interpreter, and to the end of its stack.
    for n in (0, 1, 2, 30, 590, 597, 598, 599, 600, 601, 602, 605, 1200, 1201, 3000):
        call('even', n)
        call('deep', n)
        call('under', n % 700, 0x3f800000)
    call('endless', 0)
    for n in (1, 2, 5, 40):
        call('hosts', n)
    for n in (0, 1, 1, 1, 5, 0):
        call('grown', n)
    for _ in range(3 * cases):
        a = [r.choice([0, 5, 16, 100, 65530, 65536, 70000, 4 * 65536 - 8, 2 ** 32 - 1]) for _ in range(3)]
        call('copy', *a)
        call('fill', *a)
    for k in (0, 1, 2 ** 31):
        call('select', 5, 6, k)
        call('typed', VALUES[F64][2], VALUES[F64][12], k)
        call('unreachable', k)
        call('dead', k)
        call('globals', 17 + k)
    call('tee', 3, 2 ** 32 - 1)
    call('tees', 3, 11)
    for x, most in [(0, 5), (5, 5), (6, 5), (300, 200), (2 ** 32 - 1, 2 ** 31)]:
        call('clamp', x, most)
        call('larger', x, 2 ** 64 - most)
        call('larger', most, x)
        call('kept', 30000, x, most)
        call('kept', 2 ** 32 - 9, x, most)
    for x in VALUES[F64]:
        call('saturate', x)
    for x in VALUES[F32]:
        call('saturate64', x)
    for _ in range(cases):
        for name in names:
            if name in ('big', 'both') or name[0] == 'r' and name[1:].isdigit():
                call('budget', r.choice([0, 0, 1, 3]))
                call(name, r.getrandbits(32), r.choice(VALUES[I32]))
    return out


def run(how, slice_, module, script):
    text = '\n'.join(['start %s %x %s' % (how, slice_, module.hex())] + script + ['counts', ''])
    try:
        done = subprocess.run([CHECK], input=text.encode(), capture_output=True, timeout=60 + len(script) / 100)
    except subprocess.TimeoutExpired:
        print('FAIL %s, %d fuel at a time: no end' % (how, slice_))
        sys.exit(1)
    lines = done.stdout.decode().split('\n')[:-1]
    if done.returncode != 0 or len(lines) != len(script) + 2:
        print('FAIL %s %d: aotcheck exits with %d after %d of %d lines %s' % (
            how, slice_, done.returncode, len(lines), len(script) + 2, done.stderr.decode()[-300:]))
        sys.exit(1)
    return lines


def planted(bazel):
    path, missed = ROOT + '/wasm/aot/translate.py', 0
    with open(path) as f:
        text = f.read()
    for what, old, new in PLANTED + REFUSED:
        assert text.count(old) == 1, old
        try:
            with open(path, 'w') as f:
                f.write(text.replace(old, new))
            built = subprocess.run([bazel, 'build', '-c', 'opt', '//aotcheck'], cwd=ROOT, capture_output=True)
        finally:
            with open(path, 'w') as f:
                f.write(text)
        if built.returncode != 0:
            verdict = 'REFUSED' if b"goals that its tactic doesn't prove" in built.stdout + built.stderr else 'NOT BUILT'
        else:
            found = subprocess.run([sys.executable, __file__], capture_output=True, text=True)
            verdict = 'CAUGHT' if found.returncode == 1 and 'FAIL' in found.stdout else 'MISSED'
        missed += verdict != ('REFUSED' if (what, old, new) in REFUSED else 'CAUGHT')
        print(verdict, what, flush=True)
    print('build //aotcheck again: it still has the last bug')
    sys.exit(missed > 0)


def main():
    if '--planted' in sys.argv:
        planted(sys.argv[sys.argv.index('--planted') + 1])
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 12
    module = open(MODULE, 'rb').read()
    m, names, bad = Module(module), exports(module), 0
    script = calls(m, names, random.Random(1), cases)

    def expect(what, ok):
        nonlocal bad
        if not ok:
            bad += 1
            print('FAIL', what)
    want = None
    for how, slice_ in WAYS:
        got = run(how, slice_, module, script)
        natives, counts = got[0], got[-1].split()
        got = got[1:-1]
        if want is None:
            want = got
            expect('no call may be refused: %s' % next((a + ' ' + b for a, b in zip(script, got) if b.startswith('error')), ''),
                   not any(x.startswith('error') for x in got))
        wrong = [(c, a, b) for c, a, b in zip(script, want, got) if a != b]
        for c, a, b in wrong[:5]:
            print('  %s\n    alone %s\n    here  %s' % (c, a, b))
        expect('%s, %d fuel at a time: %d calls differ' % (how, slice_, len(wrong)), not wrong)
        # All functions but the imports and the one with memory.grow run as native code.
        expect('%s: native functions, %s' % (how, natives), natives == ('ok %x' % (len(m.funcs) - 3) if how == 'native' else 'ok 0'))
        expect('%s, %d: pauses, %s' % (how, slice_, counts[1]), (int(counts[1], 16) > 1000) == (slice_ < 100000))
        print('%-6s %13d fuel: %d calls, %d pauses, %d host calls' % (how, slice_, len(script), int(counts[1], 16), int(counts[2], 16)))

    traps = {w.split(' |')[0] for w in want if w.startswith('trap')}
    expect('kinds of traps: %s' % sorted(traps), len(traps) >= 7)

    # Another module gets no native code, though it differs in one byte of a constant.
    at = module.rindex(bytes([0x41, 0xe8, 0x07]))      # i32.const 1000
    other = module[:at + 1] + bytes([0xe9]) + module[at + 2:]
    expect('a changed module runs natively', run('native', 10 ** 9, other, ['call fib a'])[0] == 'ok 0')

    # An invalid function is refused when it is first called, and does no harm before.
    _, p, end = m.body(names['n6a'])                    # its export calls it, last of all
    f = leb(module, module.rindex(0x10, p, end) + 1)[0]
    _, p, end = m.body(f)                               # i32.add: its body becomes i64.add
    at = module.index(0x6a, p, end)
    invalid = module[:at] + bytes([0x7c]) + module[at + 1:]
    expect('decode takes an invalid function', run('alone', 10 ** 9, invalid, [])[0].startswith('error'))
    for how in ('lazy', 'native'):
        got = run(how, 10 ** 9, invalid, ['call n6b 5 3', 'call n6a 5 3', 'call n6b 9 3'])
        expect('%s: an invalid function: %s' % (how, got), got[1].startswith('ok 2 ') and got[2].startswith('trap: ') and got[3].startswith('ok 6 '))
    print('%d checks failed' % bad if bad else 'all pass')
    sys.exit(bad > 0)


if __name__ == '__main__':
    main()
